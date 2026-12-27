"""
The content folder: where the projects of the content services (notes, activities, runs …) are kept.

Accounts, tokens and what runs a service stay in the data root. Content is `data/<svc>/projects/`,
or, once a folder is chosen, `<folder>/<svc>/`, with `data/<svc>/projects` a link to it: every reader
of the old path (services, scripts) goes on working, and a path kept in a record stays true.

  data/_portal/content.json   {"path", "id", "home"}; absent = the data root's own (`home` = whose
                              connections the data root's plain files are, see links())
  <folder>/.lilak-content.json {"id", "format"}: which folder it is, wherever it is mounted
  data/<svc>/.projects.link    where the link the portal made goes; a link without it is a person's own, left alone
  data/<svc>/projects.here/    the data root's own content while another folder is open

Connections (sync, Google) belong to the folder they were made in: links() gives each folder its own
place for them, so another folder's content never meets them.
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import threading
import uuid
from pathlib import Path
from typing import Optional

from . import config, registry

MARK = ".lilak-content.json"
LOCK = ".lilak-content.lock"
FORMAT = 1
# elog.db holds elog's own accounts (moves once elog uses the portal's); scope is an instrument.
STAYS = {"elog", "scope"}
_guard = threading.RLock()
_locks: dict[str, object] = {}        # folder → its open lock file, held while this portal runs


def _file() -> Path:
    return config.DATA_ROOT / "_portal" / "content.json"


def _load(p: Path) -> dict:
    try:
        d = json.loads(p.read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def chosen() -> dict:
    """What content.json says; {} = the data root's own content. A file that is there but cannot be
    read is a fault, not "the data root's own": the wrong content would be opened."""
    if not _file().exists():
        return {}
    return _load(_file()) or {"path": "", "id": "?"}


def folder() -> Optional[Path]:
    """The folder that is open, or None for the data root's own content."""
    d = chosen()
    return Path(d.get("path") or "/nonexistent") if d and d.get("id") else None


def moves(svc: str) -> bool:
    """Is this service's project data content? (An instrument, elog and a service without projects stay.)"""
    return svc not in STAYS and bool((registry.read_manifest(svc).get("capabilities") or {}).get("multi_project"))


def _claim(path: Path) -> bool:
    """Hold the folder for this portal: False when another one has it open."""
    with _guard:
        if str(path) in _locks:
            return True
        try:
            f = open(path / LOCK, "a")
        except OSError:
            return True                      # read-only disk: the services will say so themselves
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.close()
            return False
        except OSError:
            pass                             # ponytail: no locks on this disk (some network mounts), so none held
        _locks[str(path)] = f
        return True


def fault(svc: str = "") -> str:
    """Why the content cannot be used now, or "". Nothing is created in its place."""
    p = folder()
    if p is None or (svc and not moves(svc)):
        return ""
    m = _load(p / MARK)
    if not m:
        return f"내용 폴더를 찾을 수 없습니다: {p}"
    if m.get("id") != chosen().get("id"):
        return f"그 자리에 다른 내용 폴더가 있습니다: {p}"
    if int(m.get("format") or 0) > FORMAT:
        return f"더 새 포털이 만든 내용 폴더입니다: {p}"
    if not _claim(p):
        return f"다른 포털이 이 내용 폴더를 열고 있습니다: {p}"
    return ""


class Gone(RuntimeError):
    """The content folder cannot be used now. Its text is what the person is shown (main.py answers 503)."""


def check(svc: str) -> None:
    if (why := fault(svc)):
        raise Gone(why)


def _ours(svc: str) -> bool:
    """Is data/<svc>/projects a link this portal made? One a person made (projects kept on another disk by
    hand) is theirs: never taken away, followed on delete, or replaced."""
    at = registry.service_dir(svc) / "projects"
    try:
        return at.is_symlink() and os.readlink(at) == at.with_name(".projects.link").read_text("utf-8")
    except OSError:
        return False


def link(svc: str) -> None:
    """Make data/<svc>/projects be what is chosen: the folder's (a link), or the data root's own.
    A portal where no folder was ever chosen changes nothing here."""
    if not _file().exists():
        return
    at = registry.service_dir(svc) / "projects"
    if at.is_symlink() and not _ours(svc):
        return                               # link_all says so at every start
    here = at.with_name("projects.here")
    p = folder()
    if p is None or not moves(svc):
        if at.is_symlink() or (here.is_dir() and not at.exists()):
            with _guard:
                if at.is_symlink():
                    at.unlink()
                    at.with_name(".projects.link").unlink(missing_ok=True)
                if here.is_dir() and not at.exists():
                    here.rename(at)
        return
    want = p / svc
    if (at.is_symlink() and os.readlink(at) == str(want) and want.is_dir()) or fault():
        return
    if not at.parent.is_dir():
        return
    with _guard:
        want.mkdir(exist_ok=True)
        if at.is_dir() and not at.is_symlink():
            if here.exists():
                raise RuntimeError(f"{here} 가 이미 있어 {at} 를 비켜 둘 수 없습니다")
            at.rename(here)
        tmp = at.with_name(".projects.new")
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(want)
        at.with_name(".projects.link").write_text(str(want), "utf-8")
        os.replace(tmp, at)


def by_hand() -> list[str]:
    """Content services whose projects folder is a person's own link."""
    return [s for s in registry.list_service_names() if registry.manifest_path(s).exists() and moves(s)
            and (registry.service_dir(s) / "projects").is_symlink() and not _ours(s)]


def link_all() -> None:
    if _file().exists() and (own := by_hand()):
        print(f"[content] projects is a link made by hand, left as it is: {', '.join(own)}", flush=True)
    for svc in registry.list_service_names():
        if registry.manifest_path(svc).exists():
            link(svc)


def problem(path: Path) -> str:
    """Why this folder cannot be the content folder, or ""."""
    if not path.is_absolute() or not path.is_dir():
        return "있는 폴더의 전체 경로가 필요합니다"
    p, data = path.resolve(), config.DATA_ROOT.resolve()
    if p == data or p.is_relative_to(data) or data.is_relative_to(p) or (p / "_portal").exists():
        return "포털 데이터 폴더와 겹치는 폴더입니다"
    if any(x in ("Mobile Documents", "CloudStorage") or x.startswith(("Dropbox", "iCloud")) for x in p.parts):
        return "iCloud·Dropbox 폴더는 파일이 바뀌는 중에 옮겨져 쓸 수 없습니다"
    return ""


def use(path: Optional[Path]) -> dict:
    """Open `path` (None = the data root's own content) in place of what is open. The caller has had it
    approved and has stopped the services. A folder without a mark gets one."""
    with _guard:
        was = chosen()
        if path is None:
            if was:
                # Kept with no id, so the connections of the data root's own content are known on return.
                registry._atomic_write_text(_file(), json.dumps({"home": was.get("home", "")}))
        else:
            if (why := problem(path)):
                raise ValueError(why)
            if (own := by_hand()):           # one service left behind on its own link would be neither here nor there
                raise ValueError(f"projects 를 손으로 링크해 둔 서비스가 있습니다: {', '.join(own)}")
            path = path.resolve()
            m = _load(path / MARK)
            if not m:
                if (path / MARK).exists():
                    raise ValueError(f"읽을 수 없는 표시 파일입니다: {path / MARK}")
                m = {"id": uuid.uuid4().hex, "format": FORMAT}
                registry._atomic_write_text(path / MARK, json.dumps(m))
            if int(m.get("format") or 0) > FORMAT:
                raise ValueError("더 새 포털이 만든 내용 폴더입니다")
            if not _claim(path):
                raise ValueError("다른 포털이 이 내용 폴더를 열고 있습니다")
            registry._atomic_write_text(_file(), json.dumps(
                {"path": str(path), "id": m["id"], "home": was.get("home", "")}, ensure_ascii=False))
        now = folder()
        for k in [k for k in _locks if now is None or k != str(now)]:
            _locks.pop(k).close()
        link_all()
        return chosen()


def links(svc: str) -> Path:
    """Where the open folder's connections of this service are kept (sync.json, sync/, .sync-base, links/)."""
    d, base = chosen(), registry.service_dir(svc)
    fid = d.get("id") or ""
    return base if fid == (d.get("home") or "") or not moves(svc) else base / ".folders" / (fid or "here")


def take(svc: str) -> None:
    """An imported service brought its projects as plain folders: into the open folder with them."""
    at = registry.service_dir(svc) / "projects"
    if folder() is None or not moves(svc) or at.is_symlink() or not at.is_dir():
        return
    check(svc)
    want = folder() / svc
    if want.exists():
        raise RuntimeError(f"내용 폴더에 이미 있습니다: {want}")
    shutil.move(str(at), str(want))
    link(svc)


def remove(svc: str) -> None:
    """Delete a service with its projects, wherever they are."""
    at = registry.service_dir(svc) / "projects"
    if _ours(svc):
        check(svc)                           # an absent disk would keep them, and they would come back
        shutil.rmtree(os.path.realpath(at))
    shutil.rmtree(registry.service_dir(svc))
