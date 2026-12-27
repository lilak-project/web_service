"""
An account's own preferences — kept on the account (users.preferences_json),
so they follow the person to any browser:

    lang    the UI language ('ko', 'en', …)
    entry   {service: project} — the project pressing that service opens
            straight away ('' = none: show the list, even if the service has
            a default entrance)
    favTags [tag, …] — the tags starred, first in every tags tab
    recent  ["svc" | "svc/project", …] — last opened, newest first (home)
    density 'compact' — the narrower service bar; absent means the wide one
    theme   'dark' — NEON's pages and the rack services in their dark theme; absent
            means bright. Written to the origin's localStorage (`lilak.theme`) on
            sign-in, which those pages read.
    neonSkin 'neon' | 'tong' — every NEON page in that skin, over each service's own
            default; absent means each service's own (watched screens NEON, operated ones
            TONG). Written to the origin's localStorage (`lilak.neon-skin`, removed when
            absent), which neon_ui/theme.ts reads.
    layout  this account's own service bar (order, groups, hidden, names);
            absent means the manager's default arrangement
    zone    the time zone a rack calendar reads and writes times in (IANA,
            'America/Chicago'); absent means the service's own (activity: Seoul)
    zones   [{zone, name}] — the zones that menu offers, in order (picked on its
            map); absent means the kit's five
    home    {set: <share set id>, over: {service: project}} — where this account's own
            writes land when nothing names a place (chat /todo, the Daily note, an MCP
            proposal from a token bound to no set): `over`, else the set's project of
            that service, else the service's main project. See home_project.
    me      {proj, id, names, emails} — the authors record that is this account, which pages
            mark as "me"; absent means none is chosen
"""
from __future__ import annotations

import json
from typing import Optional

from . import models


def get(user: models.User) -> dict:
    try:
        d = json.loads(user.preferences_json or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def put(user: models.User, **changes) -> dict:
    """Merge `changes` in; a None value drops that preference."""
    d = get(user)
    for k, v in changes.items():
        if v is None:
            d.pop(k, None)
        else:
            d[k] = v
    user.preferences_json = json.dumps(d, ensure_ascii=False)
    return d


def session_ok(user: models.User, payload: dict) -> bool:
    """False for a token issued before the account ended its sessions
    (`sessions_after`, set by 'sign out everywhere'). A token from before
    tokens carried `iat` counts as issued at 0."""
    after = get(user).get("sessions_after")
    return not after or float(payload.get("iat") or 0) >= float(after)


def with_entries(user: models.User, cards: list[dict], db=None) -> list[dict]:
    """Each multi-project card's `entry_project` as THIS account sees it. The service's default is
    the project marked main (registry.link_project: the manifest's entry_project, else the first
    there is), so a card whose one project is marked main opens it straight away. Given `db`, a
    project this account may not enter (default or its own choice) gives "" — the list — not a 403."""
    from . import permissions
    for s in cards:
        if s.get("multi_project"):
            e = entry_for(user, s["name"], s.get("entry_project") or s.get("link_project") or "")
            if e and db is not None and not permissions.can_enter_project(db, user, s["name"], e):
                e = ""
            s["entry_project"] = e
    return cards


def entry_for(user: models.User, svc: str, default: str = "") -> str:
    """The project this account opens a service at: its own choice when it has
    made one (an empty one — "show the list" — included), else the service's default.
    A choice of a project that is no longer there falls back to the default."""
    e = get(user).get("entry") or {}
    if svc not in e:
        return default
    mine = e[svc]
    if mine:
        from . import project_runtime as pr
        root = pr.projects_root(svc)
        if root.is_dir() and not (root / mine).is_dir():     # deleted or renamed since: not a dead end
            return default
    return mine


def find_set(key: str) -> Optional[dict]:
    """A share set by its id, or by its name (any case)."""
    from . import registry
    key = (key or "").strip()
    if not key:
        return None
    sets, _ = registry.share_sets()
    return next((s for s in sets if s.get("id") == key), None) \
        or next((s for s in sets if str(s.get("name") or "").lower() == key.lower()), None)


def home_project(user: models.User, svc: str, set_key: str = "") -> tuple[str, Optional[dict]]:
    """(project, set) where this account's write to `svc` lands. `set_key` (a set's
    name or id, `/todo @job …`) picks that set's project and nothing else; without it
    the account's own `home` decides, then the service's main project. KeyError for
    a set_key that names no set; "" when the place has no project of that service."""
    from . import registry
    if set_key:
        s = find_set(set_key)
        if not s:
            raise KeyError(set_key)
        return (s.get("members") or {}).get(svc, ""), s
    h = get(user).get("home") or {}
    s = find_set(h.get("set") or "")
    if (h.get("over") or {}).get(svc):
        return h["over"][svc], s
    if s and (s.get("members") or {}).get(svc):
        return s["members"][svc], s
    return registry.link_project(svc), s
