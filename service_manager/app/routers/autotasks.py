"""What runs by itself (app/autotasks.py): a manager's list, and the question a service's task asks.

  GET  /api/admin/auto   {tasks, services}
  PUT  /api/admin/auto   {key, state: on|paused|off}
  POST /api/admin/auto/task   a scheduled task and the MCP token that is its own → {token, client, …the list}
  POST /api/auto/check   {id} → {run}      a service the portal started, shown its PORTAL_SERVICE_KEY
"""
import hmac
import re
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import autotasks, idle, mcp_tokens, models, registry, security, senders, sync
from ..db import get_db
from ..deps import require_portal_admin
from . import issues, mcp

router = APIRouter(tags=["autotasks"])


def _subs() -> bool:
    return any(sync.read(s, k).get("role") == "sub" for s in registry.list_service_names() for k in [""] + sync.own_links(s))


def _view(db: Session) -> dict:
    good = db.query(models.McpToken).filter(models.McpToken.revoked_at.is_(None), models.McpToken.expires_at > datetime.utcnow()).all()
    tasks = autotasks.rows({str(t.id): t.client or t.name for t in good})
    # The portal's own that have nothing set to work on, and where the rest go.
    mode = issues.mode()
    more = {"portal/issues": {"set": mode != "off", "to": ["main" if mode == "sub" else "GitHub"]},
            "portal/sync": {"set": _subs(), "to": ["main"]}, "portal/idle": {"set": bool(idle.hours())}}
    now = {f"mcp:{t.id}": mcp_tokens.label(t.scope) for t in good}      # the token's own reach, a set by its name now
    for t in tasks:
        t.update(more.get(t["key"], {}))
        t.update({"scope": now[t["key"]]} if t["key"] in now else {})
    marks = {}
    for n in {x for t in tasks for x in [t["via"], *t["to"], *(p.split("/")[0] for p in (t.get("scope") or "").split(","))] if isinstance(x, str) and registry.valid_name(x) and registry.manifest_path(x).exists()}:
        m = registry.read_manifest(n)
        marks[n] = {"icon": m.get("icon"), "color": m.get("color"), "look": m.get("look") or "rack", "label": m.get("label") or n, "labels": m.get("labels") or {}}
    return {"tasks": tasks, "services": marks, "tools": [t["name"] for t in mcp.TOOLS], "kinds": list(senders.KINDS)}


@router.get("/api/admin/auto")
def state(_: models.User = Depends(require_portal_admin), db: Session = Depends(get_db)):
    return _view(db)


class StateBody(BaseModel):
    key: str
    state: str


@router.put("/api/admin/auto")
def put(b: StateBody, me: models.User = Depends(require_portal_admin), db: Session = Depends(get_db)):
    try:
        autotasks.put(b.key, b.state, me.display_name or me.username)
    except KeyError:
        raise HTTPException(404, "그런 작업이 없습니다.")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _view(db)


class TaskBody(BaseModel):
    key: str = ""                 # the written task this is made from (new:…), or one that gets a new token (mcp:…)
    name: str
    when: str = ""
    client: str                   # what the connection is called in the app: mcp-task-…
    scope: str = ""
    can_write: bool = False
    tools: list[str]
    kinds: list[str] = []         # what it leaves in the inbox: registered as a sender at once


DAYS = 365


@router.post("/api/admin/auto/task", status_code=201)
def make(b: TaskBody, me: models.User = Depends(require_portal_admin), db: Session = Depends(get_db)):
    if b.key.startswith("mcp:") and not re.fullmatch(r"mcp:[0-9]{1,18}", b.key):
        raise HTTPException(404, "그런 작업이 없습니다.")
    try:
        was = autotasks.written(b.key) if b.key else {}
    except KeyError:
        raise HTTPException(404, "그런 작업이 없습니다.")
    if b.key and not b.key.startswith(("new:", "mcp:")):
        raise HTTPException(400, "MCP를 거치는 작업만 토큰을 가집니다.")
    name, when = (" ".join(x.split()) for x in (b.name, b.when))
    if not 1 <= len(name) <= 60 or len(when) > 80:
        raise HTTPException(400, "작업 이름은 1~60자, 시각은 80자까지입니다.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", b.client):
        raise HTTPException(400, "MCP 이름은 영문·숫자로 시작하고 영문·숫자·- _ . 로 64자까지입니다.")
    known = {t["name"]: t for t in mcp.TOOLS}
    if not b.tools or not set(b.tools) <= set(known):
        raise HTTPException(400, "이 작업이 쓸 도구를 고르세요.")
    if not b.can_write and any(known[t]["write"] for t in b.tools):
        raise HTTPException(400, "쓰는 도구를 골랐습니다. 쓰기를 켜거나 그 도구를 빼세요.")
    if not set(b.kinds) <= set(senders.KINDS):
        raise HTTPException(400, "보내는 후보의 종류가 올바르지 않습니다.")
    old = int(b.key[4:]) if b.key.startswith("mcp:") else 0
    live = [t for t in mcp._live_tokens(db) if b.client in (t.client, t.name) and t.id != old]
    token = ""
    if was.get("existing"):
        # A connection the app already has becomes this task's: its token, reach and rights stay as they are.
        if not live:
            raise HTTPException(404, f"{b.client} 토큰이 없습니다.")
        t = live[0]
    elif live:
        raise HTTPException(409, f"{b.client} 이름을 쓰는 토큰이 이미 있습니다.")
    else:
        if len(b.scope) > 512:
            raise HTTPException(400, "범위가 너무 깁니다.")
        try:
            token = mcp_tokens.issue(db, b.client, me, b.can_write, DAYS, b.scope)
        except ValueError as e:
            raise HTTPException(400, str(e))
        t = db.query(models.McpToken).filter_by(token_hash=mcp_tokens.digest(token)).one()
        t.client = b.client
        if old and (gone := db.get(models.McpToken, old)):
            gone.revoked_at = gone.revoked_at or mcp_tokens._now()
            senders.drop(old)
        db.commit()
        if b.kinds:
            senders.register(t.id, t.name, me.email or me.username, name, b.kinds, "schedule", when)
    reach = list(dict.fromkeys(p.split("/")[0] for p in mcp_tokens.expand(t.scope)))
    autotasks.bind(b.key, t.id, {"name": name, "when": when, "to": was.get("to") or (["inbox"] if b.kinds else reach), "client": b.client,
                                 "scope": mcp_tokens.label(t.scope), "can_write": t.can_write, "tools": b.tools, "kinds": b.kinds},
                   me.display_name or me.username)
    return {**_view(db), "token": token, "client": b.client}


class CheckBody(BaseModel):
    id: str


@router.post("/api/auto/check")
def check(b: CheckBody, x_portal_service: str = Header(default=""), x_portal_service_key: str = Header(default="")):
    if not (x_portal_service and registry.valid_name(x_portal_service)
            and hmac.compare_digest(x_portal_service_key, security.service_key(x_portal_service))):
        raise HTTPException(403, "포털이 띄운 서비스만 물을 수 있습니다.")
    if b.id not in autotasks.declared(x_portal_service):
        raise HTTPException(404, "매니페스트의 capabilities.auto 에 없는 작업입니다.")
    return {"run": autotasks.go(f"{x_portal_service}/{b.id}")}
