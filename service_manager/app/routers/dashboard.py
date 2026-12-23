"""Home's dashboard (#56): the MCP connections of this portal, read-only.

  GET /api/dashboard/mcp → {here, mcps, services}
  here  {version, up, all}     this portal's version, services running / all
  mcp   {id, name, write, group, all, reach: [{svc, project}], state, days, expires, last, href}
        group: the share sets its scope names; all: no scope, whatever its owner enters;
        state: ok / wait (runs out within SOON days) / bad (ran out, or reaches nothing)

A manager sees every live token; anyone else their own, with only what they may enter.
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import gitinfo, mcp_tokens, models, permissions, project_runtime, registry
from ..adapters import managed
from ..db import get_db
from ..deps import require_portal_user

router = APIRouter(tags=["dashboard"])
SOON = 14


def _mcp(db: Session, t: models.McpToken, user: models.User, admin: bool, sets: list, now: datetime) -> dict:
    reach = [dict(zip(("svc", "project"), (p.split("/", 1) + [""])[:2])) for p in mcp_tokens.expand(t.scope)]
    reach = [r for r in reach if not r["svc"].startswith("set:")          # a set that is gone
             and (admin or permissions.can_enter_project(db, user, r["svc"], r["project"]))]
    keys = [p.strip()[4:] for p in (t.scope or "").split(",") if p.strip().startswith("set:")]
    names = [(mcp_tokens._set(sets, k) or {}).get("name") for k in keys] if reach else []
    left = t.expires_at - now
    every = not (t.scope or "").strip()
    return {"id": t.id, "name": t.client or t.name, "write": bool(t.can_write), "all": every, "reach": reach,
            "group": ", ".join(n for n in names if n),
            "state": "bad" if left <= timedelta(0) or not (reach or every) else "wait" if left <= timedelta(days=SOON) else "ok",
            "expired": left <= timedelta(0), "days": max(left.days, 0),
            "expires": f"{t.expires_at.isoformat()}Z", "last": f"{t.last_used_at.isoformat()}Z" if t.last_used_at else None,
            "href": f"mcp:{t.id}" if admin else "sets"}    # the MCP tab is a manager's; others renew in their set


@router.get("/api/dashboard/mcp")
def dashboard_mcp(user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    admin = permissions.is_admin(user)
    names = registry.list_service_names()
    up = sum(1 for n in names if managed.read_port(n) or any(project_runtime.read_port(n, d.name)
             for d in project_runtime.projects_root(n).glob("*") if d.is_dir()))
    q = db.query(models.McpToken).filter(models.McpToken.revoked_at.is_(None))
    if not admin:
        q = q.filter(models.McpToken.user_id == user.id)
    sets, now = registry.share_sets()[0], datetime.utcnow()
    mcps = [_mcp(db, t, user, admin, sets, now) for t in q]
    mcps.sort(key=lambda m: (m["all"], not m["group"], m["group"].lower(), [r["svc"] for r in m["reach"]], m["name"].lower()))
    marks = {}
    for n in {r["svc"] for m in mcps for r in m["reach"]}:
        f = registry.read_manifest(n) or {}
        marks[n] = {"icon": f.get("icon"), "color": f.get("color"), "look": f.get("look") or "rack",
                    "label": f.get("label") or n, "labels": f.get("labels") or {}}
    return {"here": {"version": gitinfo.portal_version() or "?", "up": up, "all": len(names)}, "mcps": mcps, "services": marks}
