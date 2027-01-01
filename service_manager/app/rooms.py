"""The groups a chat room belongs to and the people asked into it: `.access.json` in the room's project folder.

  {"groups": [share set id, …], "people": {username: when asked, UTC}, "talk": discussion mode, "tidy": put into notes once a day (app/room_tidy.py),
   "agent": {username: when, UTC} given the use of the room's agent} (both app/room_agent.py)

Written here only (PUT /api/chat/room). It counts only for a service with such rooms (`capabilities.owner_rooms`):
in any other service's folder the file means nothing, so nobody lets themselves in by leaving one there.
A group gives nobody a right of their own; someone asked in may enter the room, not change it.
"""
import json
from datetime import datetime
from threading import Lock

from . import models, project_runtime, registry

LOCK = Lock()


def has_rooms(svc: str) -> bool:
    return bool(registry.valid_name(svc) and (registry.read_manifest(svc).get("capabilities") or {}).get("owner_rooms"))


def read(svc: str, proj: str) -> dict:
    """Unreadable or absent: no group, nobody asked in."""
    try:
        d = json.loads((project_runtime.projects_root(svc) / proj / ".access.json").read_text("utf-8")) if proj and has_rooms(svc) else {}
        return {"groups": [str(g) for g in d.get("groups") or []], "people": {str(k): str(v) for k, v in (d.get("people") or {}).items()},
                "agent": {str(k): str(v) for k, v in (d.get("agent") or {}).items()}, "talk": bool(d.get("talk")), "tidy": bool(d.get("tidy"))}
    except (OSError, ValueError, AttributeError, TypeError):
        return {"groups": [], "people": {}, "agent": {}, "talk": False, "tidy": False}


def write(svc: str, proj: str, d: dict) -> None:
    registry._atomic_write_text(project_runtime.project_dir(svc, proj) / ".access.json", json.dumps(d, ensure_ascii=False))


def guest(user: models.User, svc: str, proj: str, what: str = "people") -> bool:
    """Asked into this room (`what="agent"`: given the use of its agent). An account made after that is a later one of
    the same name (as permissions.owner_allows)."""
    at = read(svc, proj)[what].get(user.username)
    try:
        return bool(at and user.created_at and user.created_at <= datetime.fromisoformat(at))
    except (ValueError, TypeError):
        return False


def in_group(sid: str) -> list[str]:
    """The room cards shown in this set's sidebar group: a room stands in every group it is in."""
    return [f"{svc}/{p['name']}" for svc in registry.list_service_names() if has_rooms(svc) for p in project_runtime.list_projects(svc)
            if sid in read(svc, p["name"])["groups"]]
