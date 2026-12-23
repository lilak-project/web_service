"""webpages — static HTML pages dropped in a folder, each one a card (2026-12-22).

A page is a project of a `mode: static` service: `data/<svc>/projects/<page>/` holding an
index.html. No process runs for it; the portal hands out the files itself.

Someone else's HTML must not run as the portal: the portal's token sits in localStorage and in a
script-readable cookie. So every file goes out with `Content-Security-Policy: sandbox …` (no
allow-same-origin), which makes the page an opaque origin — it cannot read the portal's storage or
cookie, and its own requests carry no credentials. Because of that its css/js/data requests carry no
cookie either, so they are let in by a signed ticket in the path instead:

    /pp/<svc>/<page>/<path>   (the card's frame; cookie-checked like any project)
      → 302  /pg/<ticket>/<path>   ticket = signed {user, svc, page, expiry}

Relative paths in the page keep the ticket, so nothing is injected into its HTML. The ticket stays
the same for a 12-hour window (the browser cache keeps a 26 MB data file between openings) and is
good for 12–24 h; each file request still checks that the person may enter the page.

Uploads: a .zip, or the files of a dropped folder (each named by its path). Who: a portal manager
for a new page; a manager or that page's admin to replace one. The page replaced is zipped to
`_backups/<svc>-<page>-<stamp>.zip` first (the last two kept).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import shutil
import stat
import time
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse

from .. import config, models, permissions, project_runtime as pr, registry
from ..db import SessionLocal
from ..deps import require_portal_user

router = APIRouter()

# Scripts, popups (inheriting the sandbox), forms, alert(), downloads; never allow-same-origin
# and never allow-top-navigation. Requests to outside sites are not restricted (asked, 2026-12-22).
CSP = "sandbox allow-scripts allow-popups allow-forms allow-modals allow-downloads"
WINDOW = 12 * 3600
MAX_BYTES = 1024 * 1024 * 1024        # unpacked, per page
KEEP_BACKUPS = 2


def is_static(svc: str) -> bool:
    try:
        return registry.read_manifest(svc).get("mode") == "static"
    except Exception:                    # noqa: BLE001 — an unknown name is simply not static
        return False


# ── tickets ──────────────────────────────────────────────────────────────────
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sig(body: str) -> str:
    return _b64(hmac.new(config.SECRET_KEY.encode(), b"webpages:" + body.encode(), hashlib.sha256).digest())


def make_ticket(user_id: int, svc: str, page: str, now: float | None = None) -> str:
    exp = (int(now if now is not None else time.time()) // WINDOW + 2) * WINDOW
    body = _b64(json.dumps([user_id, svc, page, exp], separators=(",", ":")).encode())
    return f"{body}.{_sig(body)}"


def read_ticket(ticket: str, now: float | None = None) -> tuple[int, str, str]:
    """(user id, service, page) of a good ticket; 404 for anything else (no hint which part failed)."""
    try:
        body, sig = ticket.split(".", 1)
        if not hmac.compare_digest(sig, _sig(body)):
            raise ValueError
        uid, svc, page, exp = json.loads(_unb64(body))
        if exp < (now if now is not None else time.time()):
            raise ValueError
        return int(uid), str(svc), str(page)
    except Exception:                    # noqa: BLE001
        raise HTTPException(404, "not found")


# ── serving ──────────────────────────────────────────────────────────────────
def page_file(root: Path, path: str) -> Path | None:
    """The file `path` names inside the page `root`: no `..`, no hidden names (.name, .port), no
    symbolic link anywhere on the way, never outside. A folder means its index.html."""
    parts = [p for p in PurePosixPath(path).parts if p not in ("", "/")]
    if any(p in (".", "..") or p.startswith(".") or "\\" in p for p in parts):
        return None
    cur = root
    for p in parts:
        cur = cur / p
        if cur.is_symlink():
            return None
    if cur.is_dir():
        cur = cur / "index.html"
        if cur.is_symlink():
            return None
    try:
        if not cur.resolve().is_relative_to(root.resolve()):
            return None
    except OSError:
        return None
    return cur if cur.is_file() else None


def _headers(f: Path) -> dict:
    h = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
         "Referrer-Policy": "no-referrer"}   # no CORP: the sandboxed page is another origin to its own files
    # The page itself is asked again each time (a replaced page shows); its files are cached for
    # the ticket's window, which is what keeps 54 MB from travelling on every opening.
    h["Cache-Control"] = "private, no-cache" if f.suffix.lower() in (".html", ".htm") else "private, max-age=3600"
    return h


def redirect_to_ticket(svc: str, page: str, path: str, query: str, user: models.User | None):
    """What `/pp/<svc>/<page>/…` answers for a static service (after its usual permission check)."""
    if user is None:
        raise HTTPException(401, "로그인이 필요합니다")
    if not pr.project_dir(svc, page).is_dir():
        raise HTTPException(404, f"'{svc}/{page}' 페이지가 없습니다")
    to = f"/pg/{make_ticket(user.id, svc, page)}/{path}" + (f"?{query}" if query else "")
    return RedirectResponse(to, status_code=302, headers={"Cache-Control": "no-store"})


@router.get("/pg/{ticket}/{path:path}")
def serve(ticket: str, path: str, request: Request):
    uid, svc, page = read_ticket(ticket)
    if not registry.valid_name(svc) or not registry.valid_name(page) or not is_static(svc):
        raise HTTPException(404, "not found")
    db = SessionLocal()
    try:
        user = db.query(models.User).filter(models.User.id == uid).first()
        if not user or not user.is_active or not permissions.can_enter_project(db, user, svc, page):
            raise HTTPException(404, "not found")
    finally:
        db.close()
    root = pr.project_dir(svc, page)
    if path == "" and not request.url.path.endswith("/"):
        return RedirectResponse(f"/pg/{ticket}/", status_code=301)
    f = page_file(root, path)
    if f is None:
        raise HTTPException(404, "not found")
    if f.name == "index.html" and path and not path.endswith("/") and not path.endswith("index.html"):
        return RedirectResponse(f"/pg/{ticket}/{path}/", status_code=301)   # a folder: relative paths need its /
    return FileResponse(f, headers=_headers(f))


def page_number(svc: str, page: str) -> int:
    """A page's number, which its card shows as its icon: 1, 2, 3 … in the order the pages were made
    (`<page>/.num`, kept when the page is replaced). A page without one gets the next free number."""
    f = pr.project_dir(svc, page) / ".num"
    try:
        return int(f.read_text())
    except (OSError, ValueError):
        pass
    taken = []
    for d in pr.projects_root(svc).iterdir():
        try:
            taken.append(int((d / ".num").read_text()))
        except (OSError, ValueError):
            pass
    n = max(taken, default=0) + 1
    if f.parent.is_dir():
        f.write_text(str(n))
    return n


# ── uploads ──────────────────────────────────────────────────────────────────
def _unpack(files: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """(path, bytes) of every file to write: a single .zip is opened (its symbolic links, absolute
    paths and `..` dropped); hidden files (.port, .pid, .git, .DS_Store …) are left out; one folder wrapped around everything is taken off."""
    if len(files) == 1 and files[0][0].lower().endswith(".zip"):
        try:
            zf = zipfile.ZipFile(io.BytesIO(files[0][1]))
        except zipfile.BadZipFile:
            raise HTTPException(400, "올바른 .zip 파일이 아닙니다")
        if sum(i.file_size for i in zf.infolist()) > MAX_BYTES:
            raise HTTPException(413, "압축을 풀면 너무 큽니다 (1 GB까지)")
        files = [(i.filename, zf.read(i)) for i in zf.infolist()
                 if not i.is_dir() and not stat.S_ISLNK(i.external_attr >> 16)]
    out = []
    for name, raw in files:
        parts = [p for p in PurePosixPath(name.replace("\\", "/")).parts if p not in ("", "/")]
        if not parts or name.startswith("/") or any(p.startswith(".") for p in parts) or ":" in parts[0]:
            continue
        if parts[0] == "__MACOSX":
            continue
        out.append(("/".join(parts), raw))
    tops = {p.split("/", 1)[0] for p, _ in out}
    if len(tops) == 1 and all("/" in p for p, _ in out):
        out = [(p.split("/", 1)[1], raw) for p, raw in out]
    if not any(p == "index.html" for p, _ in out):
        raise HTTPException(400, "맨 위에 index.html이 있어야 합니다")
    if sum(len(raw) for _, raw in out) > MAX_BYTES:
        raise HTTPException(413, "너무 큽니다 (1 GB까지)")
    return out


def _backup(svc: str, page: str, d: Path) -> None:
    root = config.DATA_ROOT / "_backups"
    root.mkdir(parents=True, exist_ok=True)
    dest = root / f"{svc}-{page}-{datetime.now():%Y%m%d-%H%M%S}.zip"
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob("*")):
            if f.is_file() and not f.is_symlink():
                z.write(f, f.relative_to(d).as_posix())
    for old in sorted(root.glob(f"{svc}-{page}-*.zip"))[:-KEEP_BACKUPS]:
        old.unlink(missing_ok=True)


def _title(html: bytes) -> str:
    low = html[:20000].decode("utf-8", "replace")
    i, j = low.lower().find("<title>"), low.lower().find("</title>")
    return low[i + 7:j].strip()[:128] if 0 <= i < j else ""


@router.post("/api/webpages/{svc}/{page}/upload", status_code=201)
async def upload(svc: str, page: str, files: list[UploadFile] = File(...), replace: bool = Form(False),
                 user: models.User = Depends(require_portal_user)):
    if not registry.valid_name(page):
        raise HTTPException(400, "이름은 영문자·숫자·_·- 만 가능합니다 (1~64자)")
    if not is_static(svc):
        raise HTTPException(404, "not found")
    d = pr.project_dir(svc, page)
    exists = d.is_dir()
    db = SessionLocal()
    try:
        ok = permissions.is_admin(user) or (exists and permissions.is_project_admin(db, user, svc, page))
    finally:
        db.close()
    if not ok:
        raise HTTPException(403, "관리자나 이 페이지의 관리자만 올릴 수 있습니다")
    if exists and not replace:
        raise HTTPException(409, f"'{page}' 페이지가 이미 있습니다")
    out = _unpack([(f.filename or "", await f.read()) for f in files])
    tmp = d.with_name(f"_{page}.new")      # "_": list_projects passes it by
    shutil.rmtree(tmp, ignore_errors=True)
    for rel, raw in out:
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    keep = {n: (d / n).read_bytes() for n in (".name", ".num") if exists and (d / n).is_file()}
    if exists:
        _backup(svc, page, d)
        shutil.rmtree(d)
    tmp.rename(d)
    for n, raw in keep.items():
        (d / n).write_bytes(raw)
    if not exists:
        page_number(svc, page)                       # its card's number: the next one
        t = _title(next(raw for rel, raw in out if rel == "index.html"))
        if t:
            pr.set_label(svc, page, t)
    return {"name": page, "files": len(out), "replaced": exists}
