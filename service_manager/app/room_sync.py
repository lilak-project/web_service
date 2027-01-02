"""A chat room's words on two servers: what is said in one is read in the other (project sync, routers/sync.py).

The words are in the portal's database, which cannot be merged, so each is put in the room's project folder as a file of
its own, and the two-way sync of files carries those and nothing else of the room (`goes`):

  talk/<uid>.json      {uid, at, name, from, via, body, reply: uid, files: [{id, name, type, size}]}, or {…, deleted: true}
  talk/files/<id>      what was sent with it, without its ending: the sync merges no .db, and this one is only carried

Only a room linked on its own travels, never with its whole service, and never one with an owner. Its settings (the agent,
the groups, who was asked in) stay. A word from the other server is nobody's here (`user_id` THERE): it has a name to show
and no rights, so it asks nothing of this server's agent, which may read it as part of the talk.
Once a word is here, all its file can still do is take it back: the other server rewrites nobody's words.
"""
import filecmp
import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from . import config, gitinfo, models, project_runtime, registry, room_agent, rooms, sync
from .db import SessionLocal

THERE = -1                      # the user_id of who wrote on the other server
KEPT = "-"                      # the uid of a line that is this server's alone: handing over, tidying, an agent's progress
WAIT = 600                      # seconds a word waits for what it names (its files, what it answers) before it is shown without
MAX = 20 * 1024 * 1024          # routers/chat.py MAX_FILE
UID = re.compile(r"[0-9a-f]{32}")
FID = re.compile(r"[0-9a-f]{32}(?:\.[A-Za-z0-9_]{1,8})?")
GOES = re.compile(rf"talk/(?:{UID.pattern}\.json|files/{UID.pattern})")
LOCK = Lock()
_seen: dict = {}                # {(room, uid): its file's time when read}: memory only, read once more after a restart
_gone: set = set()              # (room, uid) whose file says deleted


def goes(svc: str, rel: str) -> bool:
    """May this file of a project travel? Of a chat room its words only; of any other service sync_merge says."""
    return bool(GOES.fullmatch(rel)) if rooms.has_rooms(svc) else True


def swap(svc: str, proj: str, out: bool = True) -> None:
    """The room's new words into files (`out`), new files into the room. Asked before each look at the files.
    # ponytail: looks through the whole room each time; keep a last id when rooms hold tens of thousands."""
    if not rooms.has_rooms(svc) or not sync.read(svc, proj).get("role") or project_runtime.owned(svc, proj):
        return
    folder = project_runtime.project_dir(svc, proj)
    if not folder.is_dir():
        return
    with LOCK, SessionLocal() as db:
        if out:
            _out(db, f"{svc}/{proj}", folder / "talk")
        _in(db, f"{svc}/{proj}", folder / "talk")


def _uploads() -> Path:
    d = config.DATA_ROOT / "_portal" / "chat_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _place(src: Path, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, to)
    except FileExistsError:
        pass
    except OSError:                                  # another disk
        shutil.copyfile(src, to)


def _file(talk: Path, aid: str) -> Path:
    return talk / "files" / aid.split(".")[0]


def _own(m) -> bool:
    return bool(room_agent.HANDED.fullmatch(m.body) or m.body == "/tidy"
                or (m.via.startswith("agent-") and m.body.startswith(room_agent.WORKING)))


def _out(db, key: str, talk: Path) -> None:
    M = models.ChatMessage
    rows = db.query(M.id, M.uid, M.deleted, M.user_id).filter(M.room == key).order_by(M.id).all()
    for m in db.query(M).filter(M.id.in_([i for i, uid, _, _ in rows if not uid])):
        m.uid = KEPT if m.deleted or _own(m) else uuid.uuid4().hex
    db.commit()                                      # named first: a file whose word has no name would come back as another's
    have = {f.stem for f in talk.glob("*.json")}
    for i, uid, deleted, who in db.query(M.id, M.uid, M.deleted, M.user_id).filter(M.room == key, M.uid != KEPT).order_by(M.id).all():
        f = talk / f"{uid}.json"
        if deleted and (key, uid) not in _gone:
            _delete(f)
            _gone.add((key, uid))
        elif not deleted and uid not in have and who != THERE:
            m = db.get(M, i)
            to = db.get(M, m.reply_to_id) if m.reply_to_id else None
            files = []
            for a in json.loads(m.attachments_json or "[]"):
                src = _uploads() / str(a.get("id"))
                if FID.fullmatch(str(a.get("id"))) and src.is_file():
                    _place(src, _file(talk, src.name))
                    files.append(a)
            talk.mkdir(exist_ok=True)
            registry._atomic_write_text(f, _dumps({
                "uid": uid, "at": m.created_at.isoformat(), "name": m.author_name, "from": gitinfo.portal_name(), "via": m.via, "body": m.body,
                "reply": to.uid if to and to.room == key and UID.fullmatch(to.uid) else "", "files": files}))


def _dumps(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def _delete(f: Path) -> None:
    """The file says deleted, with no word of what was said. The same bytes on both servers."""
    d = _load(f)
    if d and not d.get("deleted"):
        for a in _files(d):
            _file(f.parent, a["id"]).unlink(missing_ok=True)
        registry._atomic_write_text(f, _dumps({"uid": f.stem, "at": d.get("at"), "deleted": True}))


def take_back(m) -> None:
    """Deleted here: out of its file at once, also in a room no longer linked."""
    svc, _, proj = m.room.partition("/")
    if proj and UID.fullmatch(m.uid or ""):
        with LOCK:
            _delete(project_runtime.project_dir(svc, proj) / "talk" / f"{m.uid}.json")


def _load(f: Path) -> dict:
    """What the other server wrote is not trusted to be anything."""
    try:
        d = json.loads(f.read_text("utf-8")) if f.stat().st_size < 1_000_000 else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _files(d: dict) -> list[dict]:
    fs = d.get("files")
    return [{"id": a["id"], "name": str(a.get("name") or a["id"])[:200], "type": str(a.get("type") or "")[:100]}
            for a in (fs if isinstance(fs, list) else [])[:10] if isinstance(a, dict) and isinstance(a.get("id"), str) and FID.fullmatch(a["id"])]


def _when(v) -> datetime:
    now = datetime.utcnow()
    try:
        at = datetime.fromisoformat(str(v))
        at = at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at
    except (ValueError, OverflowError):
        return now
    return at if at <= now + timedelta(minutes=5) else now


def _in(db, key: str, talk: Path) -> None:
    M = models.ChatMessage
    known = {uid: (i, gone) for i, uid, gone in db.query(M.id, M.uid, M.deleted).filter(M.room == key, M.uid != "")}
    new = []
    for f in talk.glob("*.json"):
        if not UID.fullmatch(f.stem):
            continue
        at = f.stat().st_mtime_ns
        if _seen.get((key, f.stem)) == at:
            continue
        d = _load(f)
        if f.stem in known or d.get("deleted"):
            i, gone = known.get(f.stem, (0, True))
            if d.get("deleted") and not gone:
                db.get(M, i).deleted = True
            _seen[(key, f.stem)] = at
        elif isinstance(d.get("body"), str):
            new.append((_when(d.get("at")), f.stem, d, at))
    ids = {uid: i for uid, (i, _) in known.items()}
    for when, uid, d, at in sorted(new, key=lambda x: x[:2]):
        late = time.time() - at / 1e9 > WAIT
        files = [(a, _file(talk, a["id"])) for a in _files(d)]
        reply = str(d.get("reply") or "")
        if not late and (not all(p.is_file() for _, p in files) or (reply and reply not in ids)):
            continue                                 # not all of it is here yet
        got = []
        for a, p in files:
            to = _uploads() / a["id"]
            if p.is_file() and p.stat().st_size <= MAX:
                _place(p, to)
                if filecmp.cmp(p, to, shallow=False):        # else a file of this server by that name: not theirs to show
                    got.append({**a, "size": p.stat().st_size})
        via = str(d.get("via") or "")
        name, there = str(d.get("name") or "?")[:80], str(d.get("from") or "").strip()[:40] or "?"       # never a bare name: it would read as someone here
        m = M(room=key, uid=uid, user_id=THERE, author_name=f"{name} ({there})", body=d["body"][:32000],
              via=via if re.fullmatch(r"[\w.\-]{1,64}", via) else "", reply_to_id=ids.get(reply), created_at=when,
              attachments_json=json.dumps(got, ensure_ascii=False))
        db.add(m)
        db.flush()
        ids[uid] = m.id
        _seen[(key, uid)] = at
    if new and not db.query(models.ChatRoom).filter_by(key=key).first():
        db.add(models.ChatRoom(key=key))
    db.commit()
