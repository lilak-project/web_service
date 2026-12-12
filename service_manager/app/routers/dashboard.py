"""Home's dashboard (#56): what needs doing, over a map of this portal's connections, read-only.

  GET /api/dashboard/links → {todos, cards, links}
  card  {id, col, title, value, vkey, vargs, tone, href}   col: host → service → mcp;
        the page shows p_dash_v_<vkey>(…vargs) when vkey is set, else value
  link  {from, to, dashed, tone}              a line between neighbouring columns; tone: a broken (bad) or waiting (warn) one
  todo  {key, args, tone, tag, card, src, href}   p_dash_t_<key> on the page, tagged urgent / check /
        approve / expire / issue, from `src` (a column, inbox or issues); `href` opens a portal page

Hosts are this portal and the portals it syncs with; services, the ones a sync, a share set or an
MCP token reaches; MCP, the tokens. Nothing is asked of another server.
A manager sees everything; anyone else, the services of the sets they may enter and their own tokens.
"""
import socket
from datetime import datetime, timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import gitinfo, mcp_tokens, models, permissions, project_runtime, registry, sync
from ..adapters import managed
from ..db import get_db
from ..deps import require_portal_user

router = APIRouter(tags=["dashboard"])
HERE = "host:here"
REST = "svc:~rest"
MAIN = ("svc:note", "svc:inbox", "svc:jobboard", "svc:*")    # drawn on their own even when quiet


def _host(url: str) -> str:
    return (urlparse(url or "").hostname or url or "?").lower()


class _Map:
    def __init__(self):
        self.cards, self.links, self.todos = {}, [], []

    def card(self, cid, col, title, value="", tone="ok", href="", vkey="", vargs=()):
        c = self.cards.setdefault(cid, {"id": cid, "col": col, "title": title, "value": value, "tone": "ok", "href": href,
                                        "vkey": vkey, "vargs": [str(a) for a in vargs]})
        if tone == "bad" or (tone == "warn" and c["tone"] == "ok"):
            c["tone"] = tone
        return cid

    def link(self, a, b, dashed=False, tone="ok"):
        if not any(x["from"] == a and x["to"] == b for x in self.links):
            self.links.append({"from": a, "to": b, "dashed": bool(dashed), "tone": tone})

    def todo(self, cid, key, *args, tone="warn", tag="check", src="", href=""):
        self.todos.append({"card": cid, "key": key, "args": [str(a) for a in args], "tone": tone, "tag": tag,
                           "src": src or self.cards.get(cid, {}).get("col", ""), "href": href or self.cards.get(cid, {}).get("href", "")})

    def fold(self, keep: int = 7) -> None:
        """Past `keep` services, the quiet ones (no problem, no sync, not a main one) become one card, their lines its."""
        svcs = [c for c in self.cards.values() if c["col"] == "service"]
        if len(svcs) <= keep:
            return
        loud = lambda c: c["tone"] != "ok" or c["href"] or c["id"] in MAIN or any(t["card"] == c["id"] for t in self.todos)
        quiet = {c["id"] for c in svcs if not loud(c)}
        if len(quiet) < 2:
            return
        for cid in quiet:
            del self.cards[cid]
        self.card(REST, "service", "…", vkey="rest", vargs=[len(quiet)])
        links, self.links = self.links, []
        for x in links:
            self.link(REST if x["from"] in quiet else x["from"], REST if x["to"] in quiet else x["to"], x["dashed"], x["tone"])

    def svc(self, name: str, value="") -> str:
        n = len([d for d in project_runtime.projects_root(name).glob("*") if d.is_dir() and not d.name.startswith("_")]) if name != "*" else 0
        cid = self.card(f"svc:{name}", "service", name, value, vkey="projects" if n > 1 else "", vargs=[n])
        if value and not self.cards[cid]["value"]:
            self.cards[cid]["value"] = value
        self.link(HERE, cid)
        return cid


def _sync(m: _Map) -> None:
    for svc in registry.list_service_names():
        for proj, cfg in [("", sync.read(svc))] + [(p, sync.read(svc, p)) for p in sync.own_links(svc)]:
            if cfg.get("role") == "sub" and cfg.get("main_url"):
                peer = m.card(f"host:{_host(cfg['main_url'])}", "host", _host(cfg["main_url"]), "main", href="sync")
                here = m.svc(svc, "sub ⇄ main" if cfg.get("two_way") else "sub ← main")
                m.link(peer, here, dashed=bool(cfg.get("last_error")), tone="bad" if cfg.get("last_error") else "ok")
                if cfg.get("last_error"):
                    m.card(here, "service", svc, tone="bad")
                    m.cards[here]["href"] = "sync"
                    m.todo(here, "sync_err", svc + (f"/{proj}" if proj else ""), str(cfg["last_error"])[:120], tone="bad", tag="urgent")
        for r in sync.read_list(svc, "sync-requests.json"):
            st = r.get("status")
            if st not in ("approved", "delivered", "pending"):
                continue
            peer = m.card(f"host:{_host(r.get('from_url', ''))}", "host", r.get("from_name") or _host(r.get("from_url", "")), "sub", href="sync")
            here = m.svc(svc, "main → sub")
            m.link(peer, here, dashed=st == "pending", tone="warn" if st == "pending" else "ok")
            if st == "pending":
                m.card(here, "service", svc, tone="warn")
                m.cards[here]["href"] = "sync"
                m.todo(here, "sync_wait", svc, m.cards[peer]["title"], tag="approve")


def _sets(m: _Map, db: Session, user: models.User, admin: bool) -> list:
    sets = []
    for st in registry.share_sets()[0]:
        members = st.get("members") or {}
        if admin or any(permissions.can_enter_project(db, user, s, p) for s, p in members.items() if p):
            sets.append(st)
            for s in members:
                m.svc(s, f"set:{st.get('name')}")
    return sets


def _mcp(m: _Map, db: Session, user: models.User, admin: bool, sets: list) -> None:
    q = db.query(models.McpToken).filter(models.McpToken.revoked_at.is_(None))
    if not admin:
        q = q.filter(models.McpToken.user_id == user.id)
    now = datetime.utcnow()
    toks = q.order_by(models.McpToken.name).all()
    for t in toks:
        tone = "bad" if t.expires_at <= now else "warn" if t.expires_at <= now + timedelta(days=14) else "ok"
        name = t.client or t.name
        cid = m.card(f"mcp:{t.id}", "mcp", name, f"{'write' if t.can_write else 'read'} · {mcp_tokens.label(t.scope) or '*'}",
                     tone, href=f"mcp:{t.id}" if admin else "sets")   # the MCP tab is a manager's; others renew in their set
        if tone != "ok":
            m.todo(cid, "tok_expired" if tone == "bad" else "tok_expiring", name, f"{t.expires_at:%Y-%m-%d}", tone=tone,
                   tag="urgent" if tone == "bad" else "expire")
        parts = [p.strip() for p in (t.scope or "").split(",") if p.strip()]
        reach = set()
        for p in parts:
            if p.startswith("set:"):
                st = next((s for s in sets if p[4:] in (s.get("id"), s.get("name"))), None)
                reach |= set((st or {}).get("members") or {})
            else:
                reach.add(p.split("/")[0])
        if not parts:                                     # everything its owner reaches: one card says so
            reach.add("*")
        m.cards[cid].update(vkey="tok_w" if t.can_write else "tok_r", vargs=["*" if not parts else str(len(reach))])
        for s in sorted(reach):
            m.link(m.svc(s), cid, tone=tone)                 # an expiring token's lines amber; read-only says so on the card


def _portal_waits(m: _Map, db: Session, user: models.User) -> None:
    """What waits on the portal itself: its own inbox (paths, access, sync, senders…) and open issues."""
    from . import inbox
    n = sum(1 for c in inbox._waiting(user, db) if c.get("status") != "held")
    if n:
        m.todo(HERE, "inbox", n, tag="approve", src="inbox", href="inbox")
    k = db.query(models.Report).filter(models.Report.status == "open").count()
    if k:
        m.todo(HERE, "issues", k, tone="ok", tag="issue", src="issues", href="feedback")


@router.get("/api/dashboard/links")
def dashboard_links(user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    admin = permissions.is_admin(user)
    m = _Map()
    names = registry.list_service_names()
    up = sum(1 for n in names if managed.read_port(n) or any(project_runtime.read_port(n, d.name)
             for d in project_runtime.projects_root(n).glob("*") if d.is_dir()))
    m.card(HERE, "host", socket.gethostname().split(".")[0] or "portal", vkey="here",
           vargs=[gitinfo.portal_version() or "?", up, len(names)])
    sets = _sets(m, db, user, admin)
    if admin:
        _sync(m)
    _mcp(m, db, user, admin, sets)
    if admin:
        _portal_waits(m, db, user)
    m.fold()
    rank = {"bad": 0, "warn": 1}
    return {"todos": sorted(m.todos, key=lambda t: rank.get(t["tone"], 2)),
            "cards": sorted(m.cards.values(), key=lambda c: (c["id"] != HERE, c["title"].lower())),
            "links": m.links}
