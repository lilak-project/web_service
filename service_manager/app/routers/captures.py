"""Screen captures: a picture of the whole screen sent from this account's computer (the /capture
command: `screencapture -x`, then curl with an MCP token) and read in the inbox's Captures panel.

A capture can show anything that was on the screen, secrets included, so each is its owner's alone:
kept under DATA_ROOT/_captures/<account id>/ (not _portal), listed, shown and deleted only for the
account that sent it. Signed-in portal sessions and this account's write MCP tokens may send.

POST /api/captures/shot (the portal's command-mode `s`) takes the shot on the server itself with
`screencapture -x` — only for a signed-in page on the machine the portal runs on (auth.is_local), so
nobody elsewhere can photograph that machine's screen. Anywhere else it answers 501 and the page
asks the browser for one frame of a screen the person picks (getDisplayMedia), then POSTs that.
"""
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import config, mcp_tokens, models, security
from .auth import is_local
from ..db import get_db
from ..deps import _portal_user

router = APIRouter()

MAX_BYTES = 20 * 1024 * 1024
KINDS = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg"}
NAME = re.compile(r"^[A-Za-z0-9가-힣][A-Za-z0-9가-힣._ -]{0,99}\.(png|jpg|jpeg)$", re.IGNORECASE)


def _who(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> models.User:
    """The signed-in account, or the owner of a write MCP token (the /capture command's curl)."""
    token = security.bearer(authorization)
    if token and not (security.decode_access_token(token) or {}).get("portal"):
        found = mcp_tokens.owner_of(db, token)
        if not found or not found[0].can_write:
            raise HTTPException(401, "로그인이 필요합니다.")
        return found[1]
    return _portal_user(authorization, db, delegated=False)


def _portal_user_dep(authorization: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> models.User:
    """A signed-in page only (no MCP token): the shot is taken where the portal runs."""
    return _portal_user(authorization, db, delegated=False)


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
async def upload(request: Request, name: str = "", user: models.User = Depends(_who)) -> dict:
    """The body is the picture itself (PNG or JPEG, at most 20 MB). `name` is optional; a taken one gets -2, -3…"""
    if int(request.headers.get("content-length") or 0) > MAX_BYTES:
        raise HTTPException(413, "캡처는 20 MB까지입니다.")
    raw = await request.body()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "캡처는 20 MB까지입니다.")
    ext = next((e for magic, e in KINDS.items() if raw.startswith(magic)), None)
    if not ext:
        raise HTTPException(415, "PNG나 JPEG만 받습니다.")
    return _save(user, raw, name, ext)


def _save(user: models.User, raw: bytes, name: str, ext: str) -> dict:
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
    return _row(p)


@router.post("/api/captures/shot")
def shot(request: Request, user: models.User = Depends(_portal_user_dep)) -> dict:
    """The whole screen of the machine the portal runs on, for a page open on that machine."""
    tool = shutil.which("screencapture")
    if not tool or not is_local(request):
        raise HTTPException(501, "이 포털은 화면을 직접 찍지 않습니다.")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "shot.png"
        r = subprocess.run([tool, "-x", "-t", "png", str(f)], capture_output=True, text=True, timeout=20)
        raw = f.read_bytes() if r.returncode == 0 and f.is_file() else b""
    if not raw.startswith(b"\x89PNG"):
        # The portal's process lacks macOS Screen Recording ("could not create image from display").
        raise HTTPException(503, "screen-recording")
    return _save(user, raw, "", ".png")


@router.get("/api/captures")
def captures(user: models.User = Depends(_who)) -> list[dict]:
    """This account's captures, newest first: {name, size, at, path}."""
    return listing(user)


@router.get("/api/captures/{name}")
def one(name: str, user: models.User = Depends(_who)):
    return FileResponse(_path(user, name), headers={"Cache-Control": "private, no-store"})


@router.delete("/api/captures/{name}")
def remove(name: str, user: models.User = Depends(_who)) -> dict:
    _path(user, name).unlink()
    return {"ok": True}
