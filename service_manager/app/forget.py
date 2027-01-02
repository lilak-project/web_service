"""What a deleted project leaves behind, taken out (issue #45).

A project's card key is `svc/proj`; it is written in share sets, sidebar groups,
home.json, the manifest's main project and every account's prefs. Left there, a
deleted project keeps its place (and pulls the cards around it out of their group).
MCP token scopes are NOT touched: a scope emptied by this would mean "everything".
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import models, prefs, registry


def _drop(v: list, key: str) -> list:
    return [x for x in v if x != key]


def next_main(svc: str, proj: str) -> str:
    """The project that becomes the main one when `proj` goes: the first other one, or ""."""
    root = registry.service_dir(svc) / "projects"
    rest = sorted(d.name for d in root.iterdir() if d.is_dir() and d.name != proj) if root.is_dir() else []
    return rest[0] if rest else ""


def forget(db: Session, svc: str, proj: str, new_main: str = "") -> None:
    from .routers import home, service_groups

    key = f"{svc}/{proj}"
    m = registry.read_manifest(svc)
    if m.get("entry_project") == proj:
        if new_main:
            m["entry_project"] = new_main
        else:
            m.pop("entry_project", None)
        registry.write_manifest(svc, m)

    sets, stored = registry.share_sets()
    if stored and any((s.get("members") or {}).get(svc) == proj or key in (s.get("links") or []) for s in sets):
        for s in sets:
            if key in (s.get("links") or []):
                s["links"].remove(key)
            if (s.get("members") or {}).get(svc) == proj:
                s["members"].pop(svc)
        registry.write_share_sets(sets)

    d = service_groups._read()
    for g in d["groups"]:
        g["members"] = _drop(g.get("members") or [], key)
    service_groups._write(d)
    service_groups.sync_set_groups()

    h = home._read()
    for k in ("order", "hidden_services", "live_hidden", "live_public"):
        h[k] = _drop(h.get(k) or [], key)
    h.get("builtins", {}).pop(key, None)
    home._write(h)

    for user in db.query(models.User).all():
        p = prefs.get(user)
        changed = False
        if (p.get("entry") or {}).get(svc) == proj:
            p["entry"].pop(svc); changed = True
        if ((p.get("home") or {}).get("over") or {}).get(svc) == proj:
            p["home"]["over"].pop(svc); changed = True
        L = p.get("layout")
        if isinstance(L, dict) and key in str(L):
            for k in ("order", "hidden", "shown"):
                L[k] = _drop(L.get(k) or [], key)
            for g in L.get("groups") or []:
                g["members"] = _drop(g.get("members") or [], key)
            L["setOrder"] = {gid: _drop(v, key) for gid, v in (L.get("setOrder") or {}).items()}
            (L.get("labels") or {}).pop(key, None)
            changed = True
        if changed:
            prefs.put(user, **{k: p[k] for k in ("entry", "home", "layout") if k in p})
    db.commit()
