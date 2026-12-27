"""How much the portal keeps on disk (Settings → Services → Data, issue #47).

Two parts, sizes in bytes:
  web_service  -- the code tree itself, without the data folder: code, deps
                  (node_modules, venvs), build output, git.
  services     -- one entry per folder of the data root (one per service; `_portal`
                  is the portal's own, `_backups` the backups), each split by kind:
                    records  -- the items themselves (json, md, tex, sqlite, csv …)
                    files    -- what is not an item: uploads, attachments, figures,
                                ROOT files, models
                    backup   -- backups, trash, pre-merge copies
                    runtime  -- .port/.pid files and logs
Each service also lists its projects (`projects/<name>/…`) with the same split.

Cleaning (phase 2): what is `backup` may be moved to the portal's trash
(`_backups/_trash/<stamp>/<service>/<path>`), shown first and moved only when the count
still matches; a batch can be put back, and emptying the trash is the one real delete.
Kept out of cleaning: `.sync-base` (two-way sync merges against it), `_archive`
(archived services, restored from Settings), `_deleted` (markers that stop a deleted
service from being seeded again) and the trash itself.

Outside the data root only the paths a manager APPROVED on the Outside paths page
(reach.json) are measured, one at a time on request, within a time budget. Nothing
outside is ever moved or deleted here.
"""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
from pathlib import Path

from . import config, content

KINDS = ("records", "files", "backup", "runtime")
RECORD_EXT = {"json", "md", "tex", "bib", "db", "db-wal", "db-shm", "sqlite", "csv",
              "yaml", "yml", "toml", "txt", "par", "mac", "config", "name"}
RUNTIME_EXT = {"port", "pid", "log", "lock"}
FILE_DIRS = {"uploads", "files", "attachments", "figures", "models", "chat_uploads"}
BACKUP_DIRS = {"_backups", ".trash", "_deleted", "_archive", ".sync-base"}
DEPS_DIRS = {"node_modules", ".venv", "venv", "site-packages"}
BUILD_DIRS = {"dist", "build", "__pycache__", ".vite"}


def kind_of(parts: tuple[str, ...]) -> str:
    """parts: the path below the data root, the file name last."""
    name = parts[-1]
    if any(p in BACKUP_DIRS or p.startswith("_premerge") for p in parts[:-1]) or ".bak" in name or name.endswith(".pre-split"):
        return "backup"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in RUNTIME_EXT:
        return "runtime"
    if ext in RECORD_EXT and not any(p in FILE_DIRS for p in parts[:-1]):
        return "records"
    return "files"


def _walk(top: Path):
    """(parts below top, size) for every file; symlinks are not followed, but a service's `projects`
    that is the content folder (content.py)."""
    stack = [(top, ())]
    if (top / "projects").is_symlink() and top.parent == config.DATA_ROOT:
        stack.append((top / "projects", ("projects",)))
    while stack:
        here, parts = stack.pop()
        try:
            with os.scandir(here) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append((Path(e.path), parts + (e.name,)))
                        elif e.is_file(follow_symlinks=False):
                            yield parts + (e.name,), e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass


TRASH = "_trash"
KEEP_DIRS = {".sync-base", "_archive", "_deleted", TRASH}


def _kparts(svc: str, parts: tuple[str, ...]) -> tuple[str, ...]:
    """What kind_of sees: a top folder that is itself a backup folder counts as one."""
    return (svc,) + parts if svc in BACKUP_DIRS or svc in KEEP_DIRS else parts


def cleanable(kparts: tuple[str, ...]) -> bool:
    return kind_of(kparts) == "backup" and not any(p in KEEP_DIRS for p in kparts[:-1])


def _blank() -> dict:
    return {"count": 0, "clean": 0, **dict.fromkeys(KINDS, 0)}


def services(root: Path) -> list[dict]:
    out = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        by = _blank()
        projs: dict = {}
        for parts, size in _walk(d):
            kp = _kparts(d.name, parts)
            k = kind_of(kp)
            c = size if cleanable(kp) else 0
            by[k] += size; by["count"] += 1; by["clean"] += c
            if len(parts) > 2 and parts[0] == "projects":
                p = projs.setdefault(parts[1], _blank())
                p[k] += size; p["count"] += 1; p["clean"] += c
        projects = [{"name": n, "total": sum(p[k] for k in KINDS), **p} for n, p in projs.items()]
        projects.sort(key=lambda p: -p["total"])
        out.append({"name": d.name, "total": sum(by[k] for k in KINDS), **by, "projects": projects})
    return out


def code(top: Path, data: Path) -> dict:
    by = {"code": 0, "deps": 0, "build": 0, "git": 0}
    skip = data.resolve()
    for e in top.iterdir() if top.is_dir() else []:
        if e.resolve() == skip:
            continue
        if e.is_file():
            by["code"] += e.stat().st_size
            continue
        for parts, size in _walk(e):
            dirs = (e.name,) + parts[:-1]
            k = ("git" if ".git" in dirs else "deps" if any(p in DEPS_DIRS for p in dirs)
                 else "build" if any(p in BUILD_DIRS for p in dirs) else "code")
            by[k] += size
    return {**by, "total": sum(by.values())}


_cache: dict = {}
_lock = threading.Lock()


def usage(refresh: bool = False) -> dict:
    """Walks ~400k files on a dev machine (a few seconds), so the answer is kept
    until asked again with refresh."""
    with _lock:
        if refresh or not _cache:
            root = config.DATA_ROOT
            svcs = services(root)
            _cache.clear()
            _cache.update({
                "at": time.time(),
                "root": str(root),
                "web_service": code(config.ROOT.parent, root),
                "services": svcs,
                "data": {k: sum(s[k] for s in svcs) for k in (*KINDS, "total")},
            })
        return dict(_cache)


# ── cleaning: to the trash, back again, or emptied (managers only, see routers/system.py) ──

_NAME = re.compile(r"[A-Za-z0-9_][\w.\-]*")


def _base(svc: str, proj: str = "") -> tuple[Path, tuple[str, ...]]:
    """The folder to clean and its parts below the service folder. Plain names only."""
    for x in (svc, proj):
        if x and not _NAME.fullmatch(x):
            raise ValueError("bad name")
    if not svc or svc in KEEP_DIRS:
        raise ValueError("bad name")
    root = config.DATA_ROOT.resolve()
    pre = ("projects", proj) if proj else ()
    base = config.DATA_ROOT.joinpath(svc, *pre)
    if base.is_symlink() or not base.is_dir() or not {root, content.folder()} & set(base.resolve().parents):
        raise ValueError("no such folder")
    return base, pre


def clean_items(svc: str, proj: str = "") -> list[tuple[str, int]]:
    """(path below the service folder, size) of every file cleaning would move."""
    base, pre = _base(svc, proj)
    return [("/".join(pre + parts), size) for parts, size in _walk(base) if cleanable(_kparts(svc, pre + parts))]


def clean_preview(svc: str, proj: str = "") -> dict:
    items = clean_items(svc, proj)
    big = sorted(items, key=lambda x: -x[1])[:20]
    return {"count": len(items), "total": sum(s for _, s in items), "sample": [{"path": p, "size": s} for p, s in big]}


def _trash() -> Path:
    return config.DATA_ROOT / "_backups" / TRASH


def clean(svc: str, proj: str, expect: int) -> dict:
    """Move what the preview showed into the trash. `expect` is the count the person saw;
    if it changed meanwhile nothing moves (they look again)."""
    with _lock:
        items = clean_items(svc, proj)
        if len(items) != expect:
            raise LookupError("changed")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = _trash() / stamp / svc
        n = 0
        for rel, size in items:
            src = config.DATA_ROOT / svc / rel
            to = dest / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(to))
            n += size
        _cache.clear()
        return {"moved": len(items), "total": n, "batch": stamp}


def trash() -> dict:
    t = _trash()
    batches = []
    for b in sorted((p for p in t.iterdir() if p.is_dir()), reverse=True) if t.is_dir() else []:
        files = list(_walk(b))
        batches.append({"batch": b.name, "count": len(files), "total": sum(s for _, s in files),
                        "services": sorted(p.name for p in b.iterdir() if p.is_dir())})
    return {"path": str(t), "batches": batches, "total": sum(b["total"] for b in batches)}


def restore(batch: str) -> dict:
    """Put a batch back where it came from; a file whose place is taken again stays in the trash."""
    if not _NAME.fullmatch(batch or ""):
        raise ValueError("bad name")
    b = _trash() / batch
    if not b.is_dir() or b.is_symlink():
        raise ValueError("no such batch")
    with _lock:
        back = kept = 0
        for parts, _ in list(_walk(b)):
            to = config.DATA_ROOT.joinpath(*parts)
            if to.exists():
                kept += 1
                continue
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(b.joinpath(*parts)), str(to))
            back += 1
        if not kept:
            shutil.rmtree(b, ignore_errors=True)
        _cache.clear()
        return {"restored": back, "kept": kept}


def empty_trash(expect: int) -> dict:
    """The one real delete. `expect` = the total size the person saw."""
    with _lock:
        t = trash()
        if t["total"] != expect:
            raise LookupError("changed")
        shutil.rmtree(_trash(), ignore_errors=True)
        _cache.clear()
        return {"deleted": t["total"]}


# ── outside the data root: approved paths only, measured on request ──

_outside: dict = {}


def outside() -> list[dict]:
    from .routers import reach
    d = reach._read()
    out = []
    for svc, v in sorted(d.get("services", {}).items()):
        for e in v.get("paths") or []:
            if e.get("status") == "approved":
                out.append({"service": svc, "path": e["path"], **_outside.get((svc, e["path"]), {})})
    return out


def outside_size(svc: str, path: str, budget: float = 20.0) -> dict:
    """Size of ONE approved outside path. Refused unless it is exactly an approved entry.
    Stops after `budget` seconds and says it is partial."""
    if not any(e["service"] == svc and e["path"] == path for e in outside()):
        raise PermissionError("not approved")
    end = time.time() + budget
    total = n = 0
    partial = False
    for _, size in _walk(Path(path)):
        total += size; n += 1
        if not n % 2000 and time.time() > end:
            partial = True
            break
    r = {"total": total, "count": n, "partial": partial, "at": time.time()}
    _outside[(svc, path)] = r
    return r
