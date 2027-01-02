"""Portal chat — `/api/chat/*`: the speech bubbles over the cover.

Rooms: "portal" (everyone signed in) and "system" (each account's own: '# ' prefixes private notes,
other messages go to the configured agent, and the cover reads `/commands` there
before anything is sent) always exist. A project's room "svc/proj" exists once
someone who may enter the project opens it (POST /api/chat/rooms); only those
who may enter it read or write it. Messages are plain text with @mentions, an
optional reply, and files. `@agent <task>` in a project room hands the task to
that project's platform agent (/api/agent/runs); the message keeps the run, and
its answer is shown under it when the worker has one.

The client asks for what is new (`after=<last id>`) when /api/chat/events says something changed, and now and then anyway.
"""
import asyncio
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import config, models, permissions, prefs, project_runtime, registry, room_agent, room_files, room_live, room_sync, room_tidy, rooms as access, sync
from ..db import SessionLocal, get_db
from ..deps import _portal_user, require_portal_admin, require_portal_user
from . import agent, codex_events, codex_steer

router = APIRouter(tags=["portal-chat"])
router.include_router(codex_events.router)

PORTAL_ROOM = "portal"
SYSTEM_ROOM = "system"           # each account's own; stored as "system:<user id>"
MAX_FILE = 20 * 1024 * 1024
CODEX_RE = re.compile(r"^@codex(?:\s|$)", re.I)
AGENT_RE = room_agent.CALLED


def _uploads() -> Path:
    d = config.DATA_ROOT / "_portal" / "chat_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _check_room(db: Session, user: models.User, room: str) -> str:
    """The room as stored, if this account may use it."""
    if room == PORTAL_ROOM:
        return room
    if room == SYSTEM_ROOM:
        return f"{SYSTEM_ROOM}:{user.id}"
    svc, _, proj = room.partition("/")
    if not (registry.valid_name(svc) and registry.valid_name(proj)):
        raise HTTPException(400, "방 이름이 올바르지 않습니다.")
    if not permissions.can_enter_project(db, user, svc, proj):
        raise HTTPException(403, "이 프로젝트 방에 들어갈 권한이 없습니다.")
    if not db.query(models.ChatRoom).filter_by(key=room).first():
        raise HTTPException(404, "아직 열지 않은 방입니다.")
    return room


def _room_admin(db: Session, user: models.User, room: str) -> bool:
    """Who may clear someone else's message: a manager anywhere, a project's admin in its room."""
    if room.startswith(SYSTEM_ROOM + ":"):
        return room == f"{SYSTEM_ROOM}:{user.id}"
    svc, _, proj = room.partition("/")
    if not permissions.owner_allows(user, svc, proj):
        return False
    return permissions.is_admin(user) or (bool(proj) and permissions.is_project_admin(db, user, svc, proj))


def _members(db: Session, room: str) -> list:
    """The accounts that can read `room`: who an @mention can reach.
    # ponytail: asks can_enter_project per account — fine for tens of accounts; one
    # joined query over the grants when there are hundreds."""
    users = db.query(models.User).filter(models.User.is_active == True).order_by(models.User.username).all()  # noqa: E712
    if room == PORTAL_ROOM:
        return users
    if room.startswith(SYSTEM_ROOM + ":"):
        return [u for u in users if f"{SYSTEM_ROOM}:{u.id}" == room]
    svc, _, proj = room.partition("/")
    return [u for u in users if permissions.can_enter_project(db, u, svc, proj)]


def _mentions(db: Session, user: models.User, room: str, body: str) -> list[int]:
    """The account ids `body` @mentions, among the room's members, by id or by display name
    (longest name first, so `@kim.lee` is not also `@kim`). `@all` is every member, and only
    from someone who runs the room; 0 stands for it."""
    if "@" not in body:
        return []
    low, ids = body.lower(), []

    def take(name: str) -> bool:
        nonlocal low
        if not name:
            return False
        pat = re.compile(r"(?<![\w@])@" + re.escape(name.lower()) + r"(?![a-z0-9_])")   # `@lee님` is still lee
        hit = bool(pat.search(low))
        low = pat.sub(lambda m: " " * len(m.group()), low)
        return hit

    names = [(n, u.id) for u in _members(db, room) if u.id != user.id for n in {u.username, u.display_name} if n]
    for name, uid in sorted(names, key=lambda x: -len(x[0])):
        if take(name) and uid not in ids:
            ids.append(uid)
    if take("all") and _room_admin(db, user, room):
        ids.append(0)
    return ids


@router.get("/api/chat/members")
def members(room: str, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Who can be @mentioned here — names and icons only."""
    room = _check_room(db, user, room)
    return [_who(u) for u in _members(db, room)]


def _who(u: models.User) -> dict:
    return {"id": u.id, "username": u.username, "name": u.display_name or u.username,
            "shape": u.profile_shape, "color": u.profile_color, "admin": permissions.is_admin(u)}


class ReadBody(BaseModel):
    room: str
    id: int


@router.post("/api/chat/read")
def read(b: ReadBody, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """This account has read `room` up to message `id` — kept on the account, so the
    count is the same in every browser."""
    room = _check_room(db, user, b.room)
    seen = dict(prefs.get(user).get("chat_read") or {})
    if b.id > int(seen.get(room) or 0):
        seen[room] = b.id
        prefs.put(user, chat_read=seen)
        db.commit()
    return {"ok": True}


@router.get("/api/chat/unread")
def unread(db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Per room: messages since this account last read it, and how many of them mention
    it. A room never opened counts its mentions only — not its whole history."""
    from sqlalchemy import or_
    seen = prefs.get(user).get("chat_read") or {}
    # Asked every 20 s by every open cover: only the rooms something waits in are checked for
    # entry (once each), not every project of every service as rooms() lists them.
    # ponytail: the newest 500 candidates, counted here; a GROUP BY when rooms get busy.
    rows = db.query(models.ChatMessage).filter(
        models.ChatMessage.deleted == False,  # noqa: E712
        # Private assistant replies use the reader's account, unlike human messages.
        or_(models.ChatMessage.user_id != user.id,
            (models.ChatMessage.room == f"system:{user.id}") & models.ChatMessage.via.startswith("mcp-")),
        ~(models.ChatMessage.via.startswith("agent-") & models.ChatMessage.body.startswith(room_agent.WORKING)),
        or_(models.ChatMessage.room.in_(list(seen)), models.ChatMessage.mentions_json != "[]"),
    ).order_by(models.ChatMessage.id.desc()).limit(500).all()
    may: dict = {}

    def enters(room: str) -> bool:
        if room not in may:
            svc, _, proj = room.partition("/")
            may[room] = (room == PORTAL_ROOM or room == f"{SYSTEM_ROOM}:{user.id}"
                         or (bool(proj) and permissions.can_enter_project(db, user, svc, proj)))
        return may[room]

    out = {}
    for m in rows:
        if m.id <= int(seen.get(m.room) or 0) or not enters(m.room):
            continue
        at = json.loads(m.mentions_json or "[]")
        c = out.setdefault(SYSTEM_ROOM if m.room == f"system:{user.id}" else m.room, {"unread": 0, "mentions": 0})
        c["unread"] += m.room in seen
        c["mentions"] += (user.id in at or 0 in at)
    out = {k: v for k, v in out.items() if v["unread"] or v["mentions"]}
    return {"rooms": out, "unread": sum(v["unread"] for v in out.values()),
            "mentions": sum(v["mentions"] for v in out.values())}


def _project_rooms(db: Session, user: models.User) -> list[dict]:
    """Every project this account may enter, as a room would be named."""
    out = []
    for svc in registry.list_service_names():
        try:
            m = registry.read_manifest(svc)
        except Exception:  # a broken manifest is not a reason to lose the list
            continue
        if not (m.get("capabilities") or {}).get("multi_project"):
            continue
        for p in project_runtime.list_projects(svc):
            if permissions.can_enter_project(db, user, svc, p["name"]):
                out.append({"key": f"{svc}/{p['name']}", "service": svc, "project": p["name"],
                            "label": p.get("label") or p["name"], "service_label": m.get("label") or svc,
                            "service_labels": m.get("labels") or {}})
    return out


def _agent(svc: str, proj: str) -> str:
    """The agent connected to a chat room ('' none)."""
    return room_agent.connected(f"{svc}/{proj}").get("agent", "")


def _label(db: Session, key: str) -> dict:
    svc, _, proj = key.partition("/")
    try:
        m = registry.read_manifest(svc)
    except Exception:
        m = {}
    pl = next((p.get("label") for p in project_runtime.list_projects(svc) if p["name"] == proj), None) or proj
    return {"key": key, "service": svc, "project": proj, "label": pl, "service_label": m.get("label") or svc, "service_labels": m.get("labels") or {},
            "agent": _agent(svc, proj)}


def _groups(db: Session, user: models.User, svc: str, proj: str, every: bool = False) -> list[dict]:
    """The groups (share sets) a room is in, each with what of it this account may enter (`reach`, as card keys);
    one it may enter nothing of is left out unless `every`."""
    ids = access.read(svc, proj)["groups"]
    out = []
    for st in registry.share_sets()[0] if ids else []:
        if st.get("id") in ids:
            reach = _reach(db, user, st)
            if reach or every:
                out.append({"id": st["id"], "name": st["name"], "reach": reach})
    return out


def _reach(db: Session, user: models.User, st: dict) -> list[str]:
    return [f"{s}/{p}" if p else s for s, p in (st.get("members") or {}).items() if permissions.can_enter_project(db, user, s, p)]


@router.get("/api/chat/rooms")
def rooms(db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """The portal room, this account's system room, then the project rooms opened so
    far that it may enter. (A project with no room is offered by /api/chat/rooms/new.)"""
    # Rooms that had messages before rooms were opened by hand count as opened.
    have = {r.key for r in db.query(models.ChatRoom).all()}
    for (k,) in db.query(models.ChatMessage.room).distinct().all():
        if "/" in k and ":" not in k and k not in have:
            db.add(models.ChatRoom(key=k))
            have.add(k)
    db.commit()
    out = [{"key": PORTAL_ROOM}, {"key": SYSTEM_ROOM}]
    for k in sorted(have):
        svc, _, proj = k.partition("/")
        if permissions.can_enter_project(db, user, svc, proj):
            out.append({**_label(db, k), "groups": _groups(db, user, svc, proj)})
    return out


@router.get("/api/chat/rooms/new")
def new_rooms(db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Projects this account may enter that have no room yet."""
    have = {r.key for r in db.query(models.ChatRoom).all()}
    return [r for r in _project_rooms(db, user) if r["key"] not in have]


class MakeBody(BaseModel):
    label: str
    here: str = ""          # the card on screen ("svc/proj" or "svc"): the room joins its group


def new_room(db: Session, svc: str, label: str, user: models.User, name: str = "") -> str:
    """The project of a new room called `label`, under a name no room has or had (`name`, else the label, where it is one)."""
    from . import project_mgmt
    have = {p["name"] for p in project_runtime.list_projects(svc)} | {k.partition("/")[2] for (k,) in
            db.query(models.ChatMessage.room).filter(models.ChatMessage.room.startswith(svc + "/")).distinct()}
    names = [n for n in (name, label) if registry.valid_name(n)] + [f"room{i}" for i in range(1, len(have) + 2)]
    proj = project_mgmt.create_project(svc, project_mgmt.NewProject(name=next(n for n in names if n not in have)), user, db)["name"]
    project_runtime.set_label(svc, proj, label)
    return proj


@router.post("/api/chat/rooms/new", status_code=201)
def make_room(b: MakeBody, db: Session = Depends(get_db), user: models.User = Depends(require_portal_admin)):
    """A new chat room by the name typed for it: its project, its place, and the group of the service on screen."""
    label = b.label.strip()[:128]
    svc = next((s for s in registry.list_service_names() if access.has_rooms(s)), None)
    if not label or not svc:
        raise HTTPException(400, "방 이름이 필요합니다." if svc else "대화방 서비스가 설치되어 있지 않습니다.")
    proj = new_room(db, svc, label, user)
    st = next((s for s in registry.share_sets()[0] if s.get("id") and b.here in _reach(db, user, s)), None) if b.here else None
    if st:
        _set_access(svc, proj, user, groups=[st["id"]])
    return {**open_room(RoomBody(service=svc, project=proj), db, user), "groups": _groups(db, user, svc, proj)}


def _set_access(svc: str, proj: str, user: models.User, groups: list | None = None, ask: str = "", drop: str = "") -> None:
    from . import service_groups
    if groups is not None:
        room_agent.shut(f"{svc}/{proj}")
    with access.LOCK:
        d = access.read(svc, proj)
        if groups is not None:
            d["groups"] = groups
            d["agent"] = {}                 # given for the groups it was in
        d["people"].pop(drop, None)
        d["agent"].pop(drop, None)
        if ask:
            d["people"][ask] = datetime.utcnow().isoformat()
        access.write(svc, proj, d)
    if groups is not None:
        # What the agent read in the room's old groups is not carried into the new ones.
        (room_agent.folder(f"{svc}/{proj}") / "session.json").unlink(missing_ok=True)
        # its card stands in the group it is in; in none, with the other rooms
        service_groups.sync_set_groups()
        if not groups:
            service_groups.file_in_own_group(svc, proj, user.username)


def _live(db: Session, key: str, user: models.User) -> dict:
    """Is the agent a session kept open; to who may change that, whether it is there and how to start it."""
    on, mine = bool(room_live.read(key)), permissions.is_admin(user) and room_agent.connected(key).get("by") == user.username
    return {"on": on, "can": mine, **({"ready": room_live.ready(key), "command": room_live.command(key)} if on and mine else {})}


@router.get("/api/chat/room")
def room_info(room: str, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Who may read a room and the groups it is in; `choices`: the groups who runs it may put it in."""
    key = _check_room(db, user, room)
    svc, _, proj = key.partition("/")
    runs = access.has_rooms(svc) and _room_admin(db, user, key)
    asked = access.read(svc, proj)["people"]
    return {"can_change": runs, "agent": room_agent.status(db, key, user),
            "commands": [{**g, "can": runs and permissions.is_admin(user)} for g in room_agent.gates(key)] if access.has_rooms(svc) else [],
            "folders": room_agent.folders(key) if permissions.is_admin(user) else [], "can_folders": runs and permissions.is_admin(user), "groups": _groups(db, user, svc, proj, every=runs),
            "choices": [{"id": s["id"], "name": s["name"]} for s in registry.share_sets()[0] if s.get("id") and _reach(db, user, s)] if runs else [],
            "live": _live(db, key, user) if runs else None,
            "tidy": _tidy(db, key, user, runs),
            "linked": access.has_rooms(svc) and bool(sync.read(svc, proj).get("role")),       # read on another server too (app/room_sync.py)
            "can_lend": not room_live.read(key) and runs and _may_lend(db, key, user),
            "people": [{**_who(u), "asked": u.username in asked,
                        "agent": "role" if room_agent.by_role(db, key, u) and room_agent.may_use(db, key, u) else "given" if room_agent.may_use(db, key, u) else ""} for u in _members(db, key)]}


def _tidy(db: Session, key: str, user: models.User, runs: bool) -> dict | None:
    """Whether the room is put into notes each day, where to (named to who may enter there), and what is not in them yet."""
    if not room_agent.connected(key):
        return None
    use, to, M = room_agent.may_use(db, key, user), room_tidy.place(db, key), models.ChatMessage
    known = bool(to) and permissions.can_enter_project(db, user, *to.split("/", 1))
    return {"on": access.read(*key.split("/", 1))["tidy"], "can": runs and use, "use": use and known, "place": to if known else "", "none": not to,
            "new": bool(room_tidy.said(db, key)), "at": room_tidy._mark(key)["at"]}


def _may_lend(db: Session, key: str, user: models.User) -> bool:
    """Who gives others the use of the agent: who has it by role. (This computer is never open to those given it.)"""
    return room_agent.by_role(db, key, user)


class RoomKey(BaseModel):
    room: str


class AccessBody(BaseModel):
    room: str
    groups: Optional[list[str]] = None
    ask: str = ""           # a username to let in
    drop: str = ""          # one asked in before, no longer
    commands: Optional[dict[str, bool]] = None    # {a gate's id: open}: may the agent use this computer's files and commands
    folders: Optional[list[str]] = None           # all the folders of this computer the agent may read though it is shut
    agents: Optional[dict[str, bool]] = None      # {username: may use the agent}
    fresh: bool = False     # the agent starts a new conversation
    tidy: Optional[bool] = None     # put into notes once a day (app/room_tidy.py)
    live: Optional[bool] = None     # the agent is a session its manager keeps open (app/room_live.py), not one the portal starts


@router.put("/api/chat/room")
def change_room(b: AccessBody, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    key = _check_room(db, user, b.room)
    svc, _, proj = key.partition("/")
    if not access.has_rooms(svc) or not _room_admin(db, user, key):
        raise HTTPException(403, "이 방을 바꿀 권한이 없습니다.")
    groups = None
    if b.groups is not None:
        sets = {s["id"]: s for s in registry.share_sets()[0] if s.get("id")}
        groups = [g for g in dict.fromkeys(b.groups) if g in sets]
        had = access.read(svc, proj)["groups"]
        if any(g not in had and not _reach(db, user, sets[g]) for g in groups):
            raise HTTPException(403, "들어갈 수 없는 그룹입니다.")
    if b.commands:
        if not permissions.is_admin(user) or not set(b.commands) <= {g["id"] for g in room_agent.gates(key)}:
            raise HTTPException(403, "파일과 명령 허용은 매니저만 바꿀 수 있습니다.")
        for gid, on in b.commands.items():
            room_agent.set_gate(key, gid, on)
    if b.folders is not None:
        if not permissions.is_admin(user):
            raise HTTPException(403, "폴더는 포털 매니저만 바꿀 수 있습니다.")
        had = room_agent.folders(key)                  # one that is gone since stays until it is taken out
        try:
            room_agent.set_folders(key, list(dict.fromkeys(f if f in had else room_files.check(f) for f in b.folders[:20])))
        except room_files.Refused as e:
            raise HTTPException(400, str(e))
    if b.live is not None:
        if not permissions.is_admin(user) or room_agent.connected(key).get("by") != user.username:
            raise HTTPException(403, "켜 둔 세션은 agent를 연결한 포털 매니저만 바꿀 수 있습니다.")
        room_agent.stop(db, key)                       # what one was asked is not another's to answer
        room_live.put(key, b.live)
    if b.tidy is not None:
        if not room_agent.connected(key) or not room_agent.may_use(db, key, user):
            raise HTTPException(403, "이 방의 agent를 쓸 권한이 없습니다.")
        room_tidy.today(key)
        with access.LOCK:
            access.write(svc, proj, {**access.read(svc, proj), "tidy": b.tidy})
    if b.fresh:
        (room_agent.folder(key) / "session.json").unlink(missing_ok=True)
    if b.ask and not db.query(models.User).filter_by(username=b.ask, is_active=True).first():
        raise HTTPException(400, "그런 계정이 없습니다.")
    if groups is not None and set(groups) != set(access.read(svc, proj)["groups"]):
        room_tidy.skip(db, key)
    if groups is not None or b.ask or b.drop:
        _set_access(svc, proj, user, groups, b.ask, b.drop)
    if b.agents:
        if not _may_lend(db, key, user):
            raise HTTPException(403, "agent 사용 권한을 줄 수 없습니다.")
        real = {u.username for u in _members(db, key)}
        with access.LOCK:
            d = access.read(svc, proj)
            for name, on in b.agents.items():
                d["agent"].pop(name, None)
                if on and name in real:
                    d["agent"][name] = datetime.utcnow().isoformat()
            access.write(svc, proj, d)
    return room_info(b.room, db, user)


class TalkBody(BaseModel):
    room: str
    talk: bool


@router.put("/api/chat/agent/talk")
def set_talk(b: TalkBody, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Discussion mode on or off: anyone who writes in the room may."""
    key = _agent_room(db, user, b.room)
    with access.LOCK:
        svc, _, proj = key.partition("/")
        access.write(svc, proj, {**access.read(svc, proj), "talk": b.talk})
    return room_agent.status(db, key, user)


@router.post("/api/chat/agent/deliver")
def deliver(b: RoomKey, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Everything said since the agent last heard, handed over; taken back by /api/chat/agent/stop while it is held."""
    key = _agent_room(db, user, b.room)
    if not room_agent.may_use(db, key, user):
        raise HTTPException(403, "이 방의 agent를 쓸 권한이 없습니다.")
    n = len(room_agent.words(db, key))
    if not n or db.query(models.AgentRun).filter_by(room=key, status="held").first():
        raise HTTPException(409, "이미 전달하고 있습니다." if n else "새로 전달할 글이 없습니다.")
    m = models.ChatMessage(room=key, user_id=user.id, author_name=user.display_name or user.username, body=f"/deliver {n}")
    db.add(m)
    if not room_agent.start(db, key, m, held=True):
        db.rollback()
        raise HTTPException(409, "agent를 연결한 사람이 이 방에 들어올 수 없거나 매니저가 아닙니다. 방 설정에서 다시 연결해 주세요.")
    db.commit()
    room_agent.kick(key)
    return room_agent.status(db, key, user)


@router.post("/api/chat/agent/tidy")
def tidy_room(b: RoomKey, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Put what was said since the last time into the notes now."""
    key = _agent_room(db, user, b.room)
    if not room_agent.may_use(db, key, user):
        raise HTTPException(403, "이 방의 agent를 쓸 권한이 없습니다.")
    try:
        room_tidy.ask(db, key, user)
    except room_tidy.Refused as e:
        raise HTTPException(409, str(e))
    return room_agent.status(db, key, user)


@router.post("/api/chat/agent/stop")
def stop_agent(b: RoomKey, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Take a delivery back, or stop the agent: anyone who writes in the room may."""
    key = _agent_room(db, user, b.room)
    room_agent.stop(db, key)
    return room_agent.status(db, key, user)


def _agent_room(db: Session, user: models.User, room: str) -> str:
    key = _check_room(db, user, room)
    if not room_agent.connected(key):
        raise HTTPException(400, "agent를 연결한 방이 아닙니다.")
    return key


@router.get("/api/chat/attachments")
def attachments(room: str, before: int = 0, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """The pictures and files written in a room, newest first; `more`: ask again with it as `before` (0: that is all)."""
    q = db.query(models.ChatMessage).filter_by(room=_check_room(db, user, room), deleted=False).filter(models.ChatMessage.attachments_json != "[]")
    rows = (q.filter(models.ChatMessage.id < before) if before else q).order_by(models.ChatMessage.id.desc()).limit(40).all()
    return {"items": [{**a, "message": m.id, "author": m.author_name} for m in rows for a in json.loads(m.attachments_json or "[]")],
            "more": rows[-1].id if len(rows) == 40 else 0}


class RoomBody(BaseModel):
    service: str
    project: str


@router.post("/api/chat/rooms")
def open_room(b: RoomBody, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """Open a project's room. Anyone who may enter the project may; the room is then
    there for everyone else who may enter it too."""
    if not (registry.valid_name(b.service) and registry.valid_name(b.project)):
        raise HTTPException(400, "방 이름이 올바르지 않습니다.")
    if not permissions.can_enter_project(db, user, b.service, b.project):
        raise HTTPException(403, "이 프로젝트 방에 들어갈 권한이 없습니다.")
    key = f"{b.service}/{b.project}"
    if not db.query(models.ChatRoom).filter_by(key=key).first():
        db.add(models.ChatRoom(key=key, created_by=user.id))
        db.commit()
    return _label(db, key)


def _out(m: models.ChatMessage, runs: dict, by_id: dict, users: dict | None = None) -> dict:
    r = runs.get(m.run_id) if m.run_id else None
    u = (users or {}).get(m.user_id)
    reply = by_id.get(m.reply_to_id) if m.reply_to_id else None
    if reply and reply.room != m.room:      # rows from before send() checked: never quote another room
        reply = None
    return {
        "id": m.id, "room": m.room, "user_id": m.user_id, "author_name": m.author_name,
        # The author's account icon, drawn as the cover draws it (a manager's is black).
        "author_username": u.username if u else None,
        "author_shape": u.profile_shape if u else None,
        "author_color": u.profile_color if u else None,
        "author_admin": bool(u and permissions.is_admin(u)),
        "via": getattr(m, "via", "") or "",
        "body": "" if m.deleted else m.body, "deleted": m.deleted,
        "reply_to_id": m.reply_to_id,
        "reply_to_author": reply.author_name if reply else None,
        "reply_to_body": (reply.body[:120] if reply and not reply.deleted else None),
        "attachments": [] if m.deleted else json.loads(m.attachments_json or "[]"),
        "mentions": [] if m.deleted else json.loads(m.mentions_json or "[]"),
        "run": ({"id": r.id, "status": r.status, "result": r.result, "room": bool(r.room)} if r else None),
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


@router.get("/api/chat/messages")
def messages(room: str, after: int = 0, before: int = 0, db: Session = Depends(get_db),
             user: models.User = Depends(require_portal_user)):
    room = _check_room(db, user, room)
    q = db.query(models.ChatMessage).filter_by(room=room)
    # By when it was said: a word from another server comes in later than it was written (app/room_sync.py). `after` is by id, as it came.
    M = models.ChatMessage
    newest = (M.created_at.desc(), M.id.desc())
    if before:      # the 80 before that one: paging back through the room
        at = q.filter(M.id == before).with_entities(M.created_at).scalar()
        older = or_(M.created_at < at, and_(M.created_at == at, M.id < before)) if at else M.id < before
        rows = list(reversed(q.filter(older).order_by(*newest).limit(80).all()))
    elif after:
        rows = q.filter(models.ChatMessage.id > after).order_by(models.ChatMessage.id).limit(200).all()
    else:
        rows = list(reversed(q.order_by(*newest).limit(80).all()))
    # A pending agent answer has to come back on a later poll: hand back the
    # messages still waiting too, so the client can update them in place.
    waiting = (q.filter(models.ChatMessage.run_id.isnot(None), models.ChatMessage.id <= after)
               .order_by(models.ChatMessage.id.desc()).limit(20).all() if after else [])
    run_ids = {m.run_id for m in rows + waiting if m.run_id}
    runs = {r.id: r for r in db.query(models.AgentRun).filter(models.AgentRun.id.in_(run_ids)).all()} if run_ids else {}
    waiting = [m for m in waiting if runs.get(m.run_id)]
    reply_ids = {m.reply_to_id for m in rows if m.reply_to_id}
    by_id = {m.id: m for m in db.query(models.ChatMessage).filter(models.ChatMessage.id.in_(reply_ids)).all()} if reply_ids else {}
    uids = {m.user_id for m in rows + waiting if m.user_id}
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(uids)).all()} if uids else {}
    me = {"id": user.id, "name": user.display_name or user.username, "admin": _room_admin(db, user, room)}
    if room == f"system:{user.id}":
        me["system_notes"] = True
    me["agent"] = room_agent.status(db, room, user)
    if room == f"system:{user.id}" and permissions.is_admin(user) and codex_events.configured(user.id):
        me["codex"] = codex_events.status(user.id)
        me["steer"] = True
        me["interrupt"] = True
    return {"me": me,
            "messages": [_out(m, runs, by_id, users) for m in rows],
            "updates": [_out(m, runs, by_id, users) for m in waiting]}


def _may_hear(authorization: str, room: str) -> str:
    """The room as stored, if the bearer may (still) read it."""
    with SessionLocal() as db:
        return _check_room(db, _portal_user(authorization, db, delegated=False), room)


def _mark(key: str) -> tuple:
    """Another one whenever the room has something new to show."""
    M, R = models.ChatMessage, models.AgentRun
    with SessionLocal() as db:
        newest = db.query(func.max(M.id)).filter(M.room == key).scalar()
        gone = db.query(func.count(M.id)).filter(M.room == key, M.deleted == True).scalar()      # noqa: E712
        runs = db.query(R.id, R.status).join(M, M.run_id == R.id).filter(M.room == key).order_by(R.id.desc()).limit(20).all()
    agent_of = room_agent.connected(key)
    return newest, gone, [tuple(r) for r in runs], str(agent_of), bool(agent_of) and access.read(*key.split("/", 1))["talk"]


async def _changes(authorization: str, room: str, key: str):
    """SSE: `changed` and no word of what; the page then asks as it always does, with its rights looked at again."""
    # ponytail: looked at twice a second per open window, since the agent's worker is another process; have it call in when many windows are open.
    seen, n = None, 0
    while True:
        if n and n % 20 == 0:
            try:
                await run_in_threadpool(_may_hear, authorization, room)
            except HTTPException:
                return
            yield ": keepalive\n\n"
        now = await run_in_threadpool(_mark, key)
        if now != seen:
            seen = now
            yield "data: changed\n\n"
        n += 1
        await asyncio.sleep(.5)


@router.get("/api/chat/events")
def events(room: str, authorization: str = Header(default="")):
    # No `db` of the request: it would be held as long as the window is open.
    return StreamingResponse(_changes(authorization, room, _may_hear(authorization, room)), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


class SendBody(BaseModel):
    room: str
    body: str = ""
    reply_to_id: Optional[int] = None
    attachments: list[dict] = []


@router.post("/api/chat/interrupt")
def interrupt_chat(ids: list[int], db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    if not permissions.is_admin(user) or not codex_events.configured(user.id):
        raise HTTPException(403, "Codex 연결 계정만 사용할 수 있어요.")
    room = f"system:{user.id}"
    rows = db.query(models.ChatMessage).filter_by(room=room, user_id=user.id, deleted=False, via="").filter(
        models.ChatMessage.id.in_(ids[-200:])).all()
    requests = [m for m in rows if CODEX_RE.match(m.body)]
    if not requests:
        raise HTTPException(404, "중지할 요청을 찾을 수 없어요.")
    stopped = codex_steer.interrupt(requests)
    for mid in stopped:
        db.add(models.ChatMessage(room=room, user_id=user.id, author_name="Codex", via="codex-control",
                                  reply_to_id=mid, body="작업 중지 요청을 전달했어요."))
    db.commit()
    return {"ids": stopped}


@router.post("/api/chat/messages/{mid}/steer")
def steer_message(mid: int, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    if not permissions.is_admin(user) or not codex_events.configured(user.id):
        raise HTTPException(403, "Codex 연결 계정만 사용할 수 있어요.")
    m = db.get(models.ChatMessage, mid)
    if (not m or m.room != f"system:{user.id}" or m.user_id != user.id or m.deleted or m.via
            or not CODEX_RE.match(m.body)):
        raise HTTPException(404, "전달할 메시지를 찾을 수 없어요.")
    codex_steer.steer(m)
    return {"ok": True}


@router.post("/api/chat/messages")
def send(b: SendBody, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    return post(b, db, user)


def post(b: SendBody, db: Session, user: models.User, via: str = "") -> dict:
    """Send `b` as `user`. `via`: the program writing for them (the MCP chat_send tool
    passes its token's name) — never taken from a request, so a page cannot claim one."""
    room = _check_room(db, user, b.room)
    from datetime import timedelta
    if db.query(models.ChatMessage).filter(models.ChatMessage.user_id == user.id,
            models.ChatMessage.created_at > datetime.utcnow() - timedelta(minutes=1)).count() >= 30:
        raise HTTPException(429, "메시지를 너무 빨리 보내고 있습니다. 잠시 뒤에 다시 보내세요.")
    body = (b.body or "").strip()[:8000]
    note = b.room == SYSTEM_ROOM and not via and body.startswith(("# ", "- "))
    if (b.room == SYSTEM_ROOM and body and not note and not via and permissions.is_admin(user)
            and not CODEX_RE.match(body) and not re.match(r"^@claude(?:\s|$)", body, re.I)):
        if codex_events.configured(user.id):
            body = "@codex " + re.sub(r"^@codex", "", body, flags=re.I).lstrip()
    atts = [{k: str(a.get(k, ""))[:200] for k in ("id", "name", "type")} | {"size": int(a.get("size") or 0)}
            for a in (b.attachments or [])[:10] if isinstance(a, dict) and re.fullmatch(r"[0-9a-f]{32}(\.\w{1,8})?", str(a.get("id", "")))]
    if not body and not atts:
        raise HTTPException(400, "보낼 내용이 없습니다.")
    # A reply quotes its target (author, first words): only a message of THIS room may be one,
    # or a room you cannot read could be read a quote at a time through one you can.
    target = db.get(models.ChatMessage, b.reply_to_id) if b.reply_to_id else None
    if b.reply_to_id and (not target or target.room != room):
        raise HTTPException(400, "답글을 달 메시지가 이 방에 없습니다.")
    m = models.ChatMessage(room=room, user_id=user.id, author_name=user.display_name or user.username,
                           body=body, reply_to_id=b.reply_to_id, attachments_json=json.dumps(atts, ensure_ascii=False),
                           mentions_json=json.dumps(_mentions(db, user, room, body)), via=(via or "")[:64])
    with_agent = not via and room_agent.connected(room)
    if room.startswith(SYSTEM_ROOM + ":") and CODEX_RE.match(body) and not via:
        # The local relay reads only its token owner's private room.
        if not permissions.is_admin(user):
            raise HTTPException(403, "System 방의 Codex는 관리자만 사용할 수 있습니다.")
    elif room.startswith(SYSTEM_ROOM + ":") and body and not via and not note:
        try:
            r = agent.add_run(agent.RunBody(service="portal", project="", task=body), db=db, user=user)
        except HTTPException as e:
            if e.status_code == 403:
                raise HTTPException(403, "System 방의 agent는 지금은 매니저만 부를 수 있습니다.")
            raise
        m.run_id = r["id"]
    elif not with_agent and room != SYSTEM_ROOM and not room.startswith(SYSTEM_ROOM + ":") and AGENT_RE.search(body):
        if room == PORTAL_ROOM:
            raise HTTPException(400, "@agent는 프로젝트 방에서 부를 수 있습니다.")
        svc, _, proj = room.partition("/")
        task = AGENT_RE.sub(" ", body).strip()
        # The same gate a run started anywhere else goes through (keys, rights).
        r = agent.add_run(agent.RunBody(service=svc, project=proj, task=task), db=db, user=user)
        m.run_id = r["id"]
    db.add(m)
    # The room's own agent hears it now; in discussion mode when it is handed over, or called (`@agent`).
    talk = bool(with_agent) and access.read(*room.split("/", 1))["talk"]
    handed = bool(with_agent) and room_agent.may_use(db, room, user) and (not talk or bool(AGENT_RE.search(body))) and room_agent.start(db, room, m, held=talk)
    db.commit()
    if handed:
        room_agent.kick(room)
    if b.room == SYSTEM_ROOM and not via and CODEX_RE.match(body):
        codex_events.notify(user.id)
    return _out(m, {}, {}, {user.id: user})


@router.delete("/api/chat/messages/{mid}")
def delete(mid: int, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    m = db.get(models.ChatMessage, mid)
    if not m or (m.user_id != user.id and not _room_admin(db, user, m.room)):
        raise HTTPException(404, "그런 메시지가 없습니다.")
    m.deleted = True
    db.commit()
    room_sync.take_back(m)
    return {"ok": True}


@router.post("/api/chat/upload")
async def upload(file: UploadFile = File(...), user: models.User = Depends(require_portal_user)):
    from . import auth
    key = f"upload:{user.id}"                  # 20 files a quarter hour: the disk is shared
    if auth._too_many(key, 20):
        auth._slow_down()
    auth._failed(key)
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "파일이 너무 큽니다 (20MB까지).")
    ext = Path(file.filename or "").suffix.lower()
    ext = ext if re.fullmatch(r"\.\w{1,8}", ext or "") else ""
    fid = uuid.uuid4().hex + ext
    (_uploads() / fid).write_bytes(data)
    return {"id": fid, "name": (file.filename or fid)[:200], "type": (file.content_type or "")[:100], "size": len(data)}


@router.get("/api/chat/files/{fid}")
def file(fid: str, room: str, db: Session = Depends(get_db), user: models.User = Depends(require_portal_user)):
    """A file, to someone who can read a room it was posted in."""
    if not re.fullmatch(r"[0-9a-f]{32}(\.\w{1,8})?", fid):
        raise HTTPException(404, "없음")
    room = _check_room(db, user, room)
    hit = db.query(models.ChatMessage).filter(models.ChatMessage.room == room, models.ChatMessage.deleted == False,  # noqa: E712
                                              models.ChatMessage.attachments_json.contains(fid)).first()
    p = _uploads() / fid
    if not hit or not p.is_file():
        raise HTTPException(404, "없음")
    name = next((a.get("name") for a in json.loads(hit.attachments_json) if a.get("id") == fid), fid)
    return FileResponse(p, filename=name)
