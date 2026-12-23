"""Screen captures: the portal's command-mode `s` takes a picture of the browser window the portal is
in, and the inbox's Screen captures panel shows them.

A capture can show anything that was on the screen, secrets included, so each is its owner's alone:
kept under DATA_ROOT/_captures/<account id>/ (not _portal), listed, shown and deleted only for the
account that took it. Only a signed-in portal page may send, read or delete one (no MCP token).

POST /api/captures/shot takes the shot on the server itself: the browser window nearest the front
(`screencapture -x -o -l<window id>`, app/front_window.js) — only for a page on the machine the portal
runs on (auth.is_local), so nobody elsewhere can photograph that machine's screen. Anywhere else it
answers 501 and the page asks the browser for one frame (getDisplayMedia, this tab offered first),
then POSTs it to /api/captures.

Each capture is also a line in its taker's own System chat room (only that account reads it): the
picture as an attachment (hard-linked, not copied), written `via="capture"` so it starts no agent run.
Deleting the capture here leaves that line; it is cleared in the chat like any other.
"""
import json
import os
import re
import shutil
import uuid
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import config, models
from .auth import is_local
from ..deps import get_db, require_portal_user

router = APIRouter()

MAX_BYTES = 20 * 1024 * 1024
KINDS = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg"}
NAME = re.compile(r"^[A-Za-z0-9가-힣][A-Za-z0-9가-힣._ -]{0,99}\.(png|jpg|jpeg)$", re.IGNORECASE)


def _dir(user: models.User) -> Path:
    return config.DATA_ROOT / "_captures" / str(user.id)


def _path(user: models.User, name: str) -> Path:
    """A capture of this account by its name; any other name (a path, ../, a hidden file) is refused."""
    if not NAME.match(name or "") or ".." in name:
        raise HTTPException(400, "캡처 이름이 올바르지 않습니다.")
    p = _dir(user) / name
    if not p.is_file():
        raise HTTPException(404, "그 캡처가 없습니다.")
    return p


def _row(p: Path) -> dict:
    st = p.stat()
    return {"name": p.name, "size": st.st_size, "at": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            "path": str(p.resolve())}


def listing(user: models.User) -> list[dict]:
    d = _dir(user)
    files = [p for p in d.iterdir() if p.is_file() and NAME.match(p.name)] if d.is_dir() else []
    return [_row(p) for p in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)]


@router.post("/api/captures")
async def upload(request: Request, name: str = "", note: int = 1, db: Session = Depends(get_db),
                 user: models.User = Depends(require_portal_user)) -> dict:
    """The body is the picture itself (PNG or JPEG, at most 20 MB). `name` is optional; a taken one gets -2, -3…"""
    if int(request.headers.get("content-length") or 0) > MAX_BYTES:
        raise HTTPException(413, "캡처는 20 MB까지입니다.")
    raw = await request.body()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "캡처는 20 MB까지입니다.")
    ext = next((e for magic, e in KINDS.items() if raw.startswith(magic)), None)
    if not ext:
        raise HTTPException(415, "PNG나 JPEG만 받습니다.")
    return _save(user, raw, name, ext, db, note)


def _save(user: models.User, raw: bytes, name: str, ext: str, db: Session, note: int = 1) -> dict:
    """`note=0`: taken to be attached to a chat message (which is its record), so no System line too."""
    name = (name or "").strip() or f"capture-{datetime.now():%Y%m%d-%H%M%S}{ext}"
    if not NAME.match(name) or ".." in name:
        raise HTTPException(400, "캡처 이름이 올바르지 않습니다.")
    d = _dir(user)
    d.mkdir(parents=True, exist_ok=True)
    stem, suf = name.rsplit(".", 1)
    p, n = d / name, 1
    while p.exists():
        n += 1
        p = d / f"{stem}-{n}.{suf}"
    p.write_bytes(raw)
    if note:
        _to_chat(db, user, p)
    return _row(p)


def _attachment(p: Path) -> dict:
    """The capture as a chat file (hard-linked into the chat's uploads, a copy across disks): the
    attachment a message carries, as /api/chat/upload returns one."""
    from .chat import _uploads
    fid = uuid.uuid4().hex + p.suffix.lower()
    try:
        os.link(p, _uploads() / fid)
    except OSError:                                  # another disk: a copy
        shutil.copyfile(p, _uploads() / fid)
    return {"id": fid, "name": p.name, "type": "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "image/png",
            "size": p.stat().st_size}


def _to_chat(db: Session, user: models.User, p: Path) -> None:
    """The capture as a line in the taker's System room (see the module note)."""
    from .chat import SYSTEM_ROOM
    att = _attachment(p)
    db.add(models.ChatMessage(room=f"{SYSTEM_ROOM}:{user.id}", user_id=user.id, author_name=user.display_name or user.username,
                              body=p.name, attachments_json=json.dumps([att], ensure_ascii=False), mentions_json="[]",
                              via="capture"))
    db.commit()


@router.post("/api/captures/shot")
def shot(request: Request, top: int = 0, note: int = 1, db: Session = Depends(get_db),
         user: models.User = Depends(require_portal_user)) -> dict:
    """The browser window the portal is open in (the one nearest the front, app/front_window.js), on the
    machine the portal runs on, for a page open on that machine. Not the whole screen. `top`: the page's
    own toolbar height (outerHeight - innerHeight, points); given, only the page below it is taken."""
    tool = shutil.which("screencapture")
    if not tool or not shutil.which("osascript") or not is_local(request):
        raise HTTPException(501, "이 포털은 화면을 직접 찍지 않습니다.")
    win, box = front_browser_window(bounds=True)
    if not win:
        raise HTTPException(409, "no-browser")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "shot.png"
        # ponytail: the page is assumed to fill the window below its toolbar (a docked devtools panel is taken too).
        x, y, w, h = box or (0, 0, 0, 0)
        where = [f"-R{x},{y + top},{w},{h - top}"] if box and 0 < top < h - 50 else ["-o", f"-l{win}"]
        r = subprocess.run([tool, "-x", "-t", "png", *where, str(f)], capture_output=True, text=True, timeout=20)
        raw = f.read_bytes() if r.returncode == 0 and f.is_file() else b""
    if not raw.startswith(b"\x89PNG"):
        # The portal's process lacks macOS Screen Recording ("could not create image from display").
        raise HTTPException(503, "screen-recording")
    return _save(user, raw, "", ".png", db, note)


FRONT = Path(__file__).resolve().parent.parent / "front_window.js"


def front_browser_window(bounds: bool = False):
    """The id of the browser window nearest the front, "" when no browser window is on screen.
    bounds=True: (id, (x, y, w, h) in points or None)."""
    try:
        out = subprocess.run(["osascript", "-l", "JavaScript", str(FRONT)], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    parts = out.split()
    wid = parts[0] if parts and parts[0].isdigit() else ""
    if not bounds:
        return wid
    try:
        box = tuple(int(float(v)) for v in parts[1].split(","))
    except (IndexError, ValueError):
        box = None
    return wid, (box if box and len(box) == 4 else None)


@router.get("/api/captures")
def captures(user: models.User = Depends(require_portal_user)) -> list[dict]:
    """This account's captures, newest first: {name, size, at, path}."""
    return listing(user)


@router.get("/api/captures/{name}")
def one(name: str, user: models.User = Depends(require_portal_user)):
    return FileResponse(_path(user, name), headers={"Cache-Control": "private, no-store"})


@router.post("/api/captures/{name}/attach")
def attach(name: str, user: models.User = Depends(require_portal_user)) -> dict:
    """One of this account's captures as a file for its next chat message (the chat's + menu)."""
    return _attachment(_path(user, name))


@router.delete("/api/captures/{name}")
def remove(name: str, user: models.User = Depends(require_portal_user)) -> dict:
    _path(user, name).unlink()
    return {"ok": True}
