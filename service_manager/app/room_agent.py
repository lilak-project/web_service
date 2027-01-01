"""A chat room with an agent connected (lilak_rack/chat: room.json {"agent", "by"}): what is handed to it, and when.

What people write goes to the agent as they write it; with discussion mode on it waits until someone hands over all that
was said since the last time (`deliver`), and for HOLD seconds anyone in the room may take that back. A delivery is an
AgentRun whose `room` is the room; the message that made it carries the run. app/agent_worker.py `--room` works a room's
runs one after another in one conversation of the CLI, with the rights of who connected the agent, inside the room's
groups only. Who may use it: portal managers, the managers of the room's groups, and those given it (`may_use`); what
others write reaches it only when one of those hands the discussion over. The computer's files and commands are shut to it unless a manager opened them, in this room, for every group it is in.
"""
import fcntl
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import config, mcp_tokens, models, permissions, project_runtime, registry, rooms

log = logging.getLogger("room_agent")
PROVIDER = {"claude": "claude", "codex": "openai"}        # the room's word for it → AgentRun.provider
NAMES = {"claude": "Claude", "codex": "Codex"}
WORKING = "[진행] "                                      # begins what the agent says while it works, as atomx's Codex relay does
HOLD = 4                                                  # seconds: the 3 shown, and one for the page to have heard of it
ACTIVE = ("held", "queued", "running", "stopping")
UNHEARD = ("cancelled", "failed", "merged")               # runs whose words the agent has not had: the next one brings them
CALLED = re.compile(r"(^|\s)@agent\b", re.I)
HANDED = re.compile(r"/deliver \d+")                      # the body of a delivery's own line: how many messages it took


def folder(key: str) -> Path:
    """The room's own place on this computer. What is said with one reach is not carried into another (a word planted by
    someone who may little would be acted on in a manager's next run; a file a manager had read would be told to them):
    each reach has a folder `work-<reach>` the CLI works in. The room has one conversation, its id in session.json
    under the reach it was begun with; asked with another, the agent begins a new one in its place (agent_worker)."""
    d = config.DATA_ROOT / "_portal" / "agent_rooms" / key.replace("/", "__")
    d.mkdir(parents=True, exist_ok=True)
    return d


def connected(key: str) -> dict:
    """{"agent", "by"} of a room with an agent, else {}."""
    svc, _, proj = key.partition("/")
    if not proj or not rooms.has_rooms(svc):
        return {}
    try:
        d = json.loads((project_runtime.projects_root(svc) / proj / "room.json").read_text("utf-8"))
        return {"agent": d["agent"], "by": str(d.get("by") or "")} if d.get("agent") in PROVIDER else {}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}


# ── this computer's files and commands: {room: [the groups a manager opened it for]}, the room's own key for one in no group ──
def _open_file() -> Path:
    return config.DATA_ROOT / "_portal" / "agent_commands.json"


def _folders_file() -> Path:
    return config.DATA_ROOT / "_portal" / "agent_folders.json"


def _open(f: Path | None = None) -> dict:
    try:
        d = json.loads((f or _open_file()).read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def gates(key: str) -> list[dict]:
    """What has to be open for this room's agent to use files and commands: each of its groups, or the room itself."""
    ids, on = rooms.read(*key.split("/", 1))["groups"], _open().get(key) or []
    sets = [s for s in registry.share_sets()[0] if s.get("id") in ids]
    if len(sets) < len(set(ids)):           # a group was deleted: the room is not as it was when opened (`set_gate`)
        on = []
    return [{"id": s["id"], "name": s["name"], "on": s["id"] in on} for s in sets] or [{"id": key, "name": "", "on": key in on}]


def commands(key: str) -> bool:
    return all(g["on"] for g in gates(key))


def set_gate(key: str, gid: str, on: bool) -> None:
    with rooms.LOCK:
        d, have = rooms.read(*key.split("/", 1)), {s.get("id") for s in registry.share_sets()[0]}
        if gone := [g for g in d["groups"] if g not in have]:      # opened anew, without the deleted groups
            rooms.write(*key.split("/", 1), {**d, "groups": [g for g in d["groups"] if g not in gone]})
            registry._atomic_write_text(_open_file(), json.dumps({k: v for k, v in _open().items() if k != key}))
        d = _open()
        d[key] = sorted({*(d.get(key) or []), gid} if on else {*(d.get(key) or [])} - {gid})
        registry._atomic_write_text(_open_file(), json.dumps(d))


def folders(key: str) -> list[str]:
    """The folders of this computer its agent may read though the rest is shut (app/room_files.py): {room: [paths]}."""
    return [str(p) for p in _open(_folders_file()).get(key) or []]


def set_folders(key: str, paths: list[str]) -> None:
    with rooms.LOCK:
        registry._atomic_write_text(_folders_file(), json.dumps({**_open(_folders_file()), key: paths}, ensure_ascii=False))


def shut(key: str) -> None:
    """The room's groups change: a manager opened it as it was, so it is asked again. (Who runs a room may change its
    groups without being a manager; taking out the one group that is shut must not open it either.)"""
    with rooms.LOCK:
        for f in (_open_file(), _folders_file()):
            d = _open(f)
            if d.pop(key, None) is not None:
                registry._atomic_write_text(f, json.dumps(d, ensure_ascii=False))


def forget(key: str) -> None:
    """A new room: nothing of an earlier one of the same name is its."""
    shut(key)
    shutil.rmtree(folder(key), ignore_errors=True)


# ── deliveries ──
def by_user(db: Session, key: str, by: str) -> models.User | None:
    """The account whose rights the agent has: who connected it, while they are still a manager who may enter the room."""
    u = db.query(models.User).filter_by(username=by, is_active=True).first()
    return u if u and permissions.is_admin(u) and permissions.can_enter_project(db, u, *key.split("/", 1)) else None


def by_role(db: Session, key: str, user: models.User) -> bool:
    """A portal manager, or a manager of the room's groups: the admin of every project in them (so the agent takes
    nobody past their own rights). For a room in no group, of the room."""
    ids = rooms.read(*key.split("/", 1))["groups"]
    inside = [m for s in registry.share_sets()[0] if s.get("id") in ids for m in (s.get("members") or {}).items()]
    return permissions.is_admin(user) or all(permissions.is_project_admin(db, user, s, p or "") for s, p in inside or [key.split("/", 1)])


def may_use(db: Session, key: str, user: models.User | None) -> bool:
    from . import room_live
    if live := room_live.read(key):         # a session of their own, with all it may do: theirs alone
        return bool(user and by_user(db, key, live["by"]) and user.username == live["by"])
    return bool(user and user.is_active) and (by_role(db, key, user) or rooms.guest(user, *key.split("/", 1), what="agent"))


def words(db: Session, key: str, upto: int | None = None) -> list[models.ChatMessage]:
    """What people wrote since the agent last heard them, oldest first (`upto`: this message and before)."""
    return [m for m in _since(db, key, upto) if not HANDED.fullmatch(m.body)]


def _since(db: Session, key: str, upto: int | None = None) -> list[models.ChatMessage]:
    M, R = models.ChatMessage, models.AgentRun
    q = db.query(M).filter(M.room == key)
    heard = q.join(R, R.id == M.run_id).filter(R.room == key, R.status.notin_(UNHEARD), R.task.notlike("tidy %"))
    q = q.filter(or_(M.run_id.is_(None), M.run_id.notin_(tidies(db, key))))       # a tidy is no word to the agent, and hears for itself alone
    if upto:
        q, heard = q.filter(M.id <= upto), heard.filter(M.id < upto)
    last = heard.order_by(M.id.desc()).first()
    if last:
        q = q.filter(M.id > last.id)
    # ponytail: the newest 200 of them; page through when a discussion outgrows that.
    return q.filter(M.deleted == False, M.via == "").order_by(M.id.desc()).limit(200).all()[::-1]      # noqa: E712


def to_hear(db: Session, key: str, upto: int) -> tuple[list[models.ChatMessage], list[models.User]]:
    """(what the agent hears in the run of message `upto`, who asks it). All up to where someone who may use it handed
    over (`전달`, @agent): they ask, for all of it. After that, the words of such people alone, each asking."""
    rows, R = _since(db, key, upto), models.AgentRun
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_({m.user_id for m in rows})) if may_use(db, key, u)}
    taken_back = {i for (i,) in db.query(R.id).filter(R.id.in_({m.run_id for m in rows if m.run_id}), R.status == "cancelled")}
    over, keep, asking = False, [], {}
    for m in reversed(rows):
        if not over and m.user_id in users:
            asking[m.user_id] = users[m.user_id]
            over = bool(m.run_id and m.run_id not in taken_back and (HANDED.fullmatch(m.body) or CALLED.search(m.body)))
        if over or m.user_id in users:
            keep.append(m)
    return [m for m in reversed(keep) if not HANDED.fullmatch(m.body)], list(asking.values())


def tidies(db: Session, key: str):
    """The ids of the room's runs that put it into notes (app/room_tidy.py)."""
    return db.query(models.AgentRun.id).filter(models.AgentRun.room == key, models.AgentRun.task.like("tidy %"))


def start(db: Session, key: str, m: models.ChatMessage, held: bool = False, task: str = "chat") -> bool:
    """Hand the room's words up to `m` to its agent; the caller commits, then `kick`s."""
    c = connected(key)
    by = c and by_user(db, key, c["by"])
    if not by:
        return False
    svc, _, proj = key.partition("/")
    # The task is not written here: a manager's list of runs would show a private room's words.
    r = models.AgentRun(user_id=by.id, service=svc, project=proj, provider=PROVIDER[c["agent"]], room=key,
                        task=f"{task} {key}", status="held" if held else "queued")
    db.add(r)
    db.flush()
    m.run_id = r.id
    return True


def stop(db: Session, key: str) -> bool:
    """Take back what has not begun, stop what has."""
    R = models.AgentRun
    q = db.query(R).filter(R.room == key)
    n = q.filter(R.status.in_(("held", "queued"))).update({"status": "cancelled", "finished_at": datetime.utcnow()})
    n += q.filter(R.status == "running").update({"status": "stopping"})
    db.commit()
    return bool(n)


def status(db: Session, key: str, user: models.User) -> dict | None:
    """What the chat window shows of the agent: None for a room without one."""
    c = connected(key)
    if not c:
        return None
    R, M = models.AgentRun, models.ChatMessage
    r = db.query(R).filter(R.room == key, R.status.in_(ACTIVE)).order_by(R.id).first()
    talk = rooms.read(*key.split("/", 1))["talk"]
    run = None
    if r:
        age = (datetime.utcnow() - r.created_at).total_seconds()
        m = db.query(M).filter_by(run_id=r.id).first()
        run = {"id": r.id, "status": r.status, "by": m.author_name if m else "", "seconds": int(age),
               "left": max(1, min(3, round(HOLD - age))) if r.status == "held" else 0}
        if age > HOLD + 6 and not working(key):            # its worker is gone (this computer restarted): another
            kick(key)
    return {"name": NAMES[c["agent"]], "by": c["by"], "talk": talk, "ready": bool(by_user(db, key, c["by"])), "can": may_use(db, key, user),
            "commands": commands(key), "waiting": len(words(db, key)) if talk else 0, "run": run}


# ── the worker: one process per room, there while the room has runs ──
def lock(key: str):
    """The room's lock file, held, or None when a worker has it. Let go by closing it (or by dying)."""
    f = open(folder(key) / "lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def working(key: str) -> bool:
    f = lock(key)
    if f:
        f.close()
    return not f


def kick(key: str) -> None:
    """See that a worker is on the room's runs. A session of its own: a portal restart does not end it."""
    with open(folder(key) / "worker.log", "a") as out:
        subprocess.Popen([sys.executable, "-m", "app.agent_worker", "--room", key], cwd=Path(__file__).resolve().parents[1],
                         stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)


def take(db: Session, key: str) -> models.AgentRun | None:
    """The room's next run, marked running. Everything waiting is answered in one go: earlier ones are `merged` into the last.
    A tidy waits until nobody does, and is merged with tidies only."""
    R = models.AgentRun
    db.query(R).filter(R.room == key, R.status == "held", R.created_at <= datetime.utcnow() - timedelta(seconds=HOLD)).update({"status": "queued"})
    db.commit()
    rows = db.query(R).filter(R.room == key, R.status == "queued").order_by(R.id).all()
    rows = [r for r in rows if not r.task.startswith("tidy ")] or rows
    if not rows or not db.query(R).filter(R.id == rows[-1].id, R.status == "queued").update({"status": "running", "started_at": datetime.utcnow()}):
        return None
    db.query(R).filter(R.id.in_([r.id for r in rows[:-1]]), R.status == "queued").update({"status": "merged"})
    db.commit()
    return rows[-1]


def scope(db: Session, key: str, asking: list[models.User] = ()) -> str:
    """What the agent's portal token opens: this room, and the projects of its groups (as far as who connected it may
    enter). What one of those `asking` may not enter themself is read only."""
    have = {s.get("id") for s in registry.share_sets()[0]}
    parts = [key, *(f"set:{g}" for g in rooms.read(*key.split("/", 1))["groups"] if g in have)]
    inside = [p.partition("/") for p in mcp_tokens.expand(",".join(parts))]
    return ",".join(parts + [f"ro:{s}/{p}" for s, _, p in inside if not all(permissions.can_enter_project(db, u, s, p) for u in asking)])
