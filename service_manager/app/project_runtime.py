"""
Projects under a multi-project service (model A: the portal manages projects).

A service registered with `capabilities.multi_project` acts as a *template*: its
`start` recipe is reused to run each project as its own instance, with its own
data dir and port. Projects live at `data/<service>/projects/<project>/`, so a
project is exportable/portable as one zip (capability `import_export`).

The portal hands each project process: `PORT`, `PORTAL_PROJECT`,
`PORTAL_PROJECT_DATA` (its data dir), plus the usual `PORTAL_SERVICE`/… . The
service's `start.cmd` consumes the port via `{port}`/`$PORT` and may reference the
project via `{project}`/`$PORTAL_PROJECT`. cwd defaults to the project dir (so a
self-contained server serves the project), or the recipe's own cwd.
"""
from __future__ import annotations

import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Optional

from . import config, content, registry, security
from .adapters.base import (clear_cooldown, clear_stopped, cooldown_active, mark_stopped, health_ok, port_alive,
                            read_running_port, reserve_port, set_cooldown, start_lock,
                            write_pid)


def projects_root(svc: str) -> Path:
    content.link(svc)
    return registry.service_dir(svc) / "projects"


def run_dir(svc: str, proj: str) -> Path:
    """What running a project leaves (.port, .pid, service.log): data/<svc>/.run/<proj>/, not in its content.
    elog reads its neighbours' .port in the project folder, and stays there with its data."""
    d = project_dir(svc, proj)
    return registry.service_dir(svc) / ".run" / proj if content.moves(svc) else d


RUN_FILES = (".port", ".pid", "service.log", "service.log.1")


def move_run_files() -> None:
    """Once per project: the files an older portal wrote in the project folder. A service still running
    is found by them, so they are moved (their dates with them), not dropped. Not out of a folder a
    person chose: what lies there may be another portal's."""
    if content.folder():
        return
    for svc in registry.list_service_names():
        root = registry.service_dir(svc) / "projects"
        if not root.is_dir() or not content.moves(svc) or registry.read_manifest(svc).get("mode") == "static":
            continue
        for d in root.iterdir():
            for n in RUN_FILES if d.is_dir() and registry.valid_name(d.name) else ():
                to = run_dir(svc, d.name) / n
                if not (d / n).is_file():
                    continue
                if to.exists():
                    (d / n).unlink()
                else:
                    to.parent.mkdir(parents=True, exist_ok=True)
                    (d / n).rename(to)


def project_dir(svc: str, proj: str) -> Path:
    if not registry.valid_name(str(proj)):
        from fastapi import HTTPException
        raise HTTPException(404, f"project '{proj}' not found")
    return projects_root(svc) / proj


def tail_text(path: Path, lines: int = 400) -> str:
    """The last `lines` lines of a captured log, or "" when there is none yet.
    Shared by the service log and the project log, which are the same file in
    two places: data/<svc>/service.log and data/<svc>/.run/<p>/service.log."""
    import collections
    if not path.is_file():
        return ""
    n = max(1, min(int(lines or 400), 5000))
    with open(path, "r", errors="replace") as f:
        return "".join(collections.deque(f, maxlen=n))


def _port_file(svc: str, proj: str) -> Path:
    return run_dir(svc, proj) / ".port"


def read_port(svc: str, proj: str) -> Optional[int]:
    # PID-verified (see adapters.base.read_running_port): a project whose process
    # died but whose port got reused is treated as stale → no cross-wiring.
    return read_running_port(_port_file(svc, proj))


def label_file(svc: str, proj: str) -> Path:
    return project_dir(svc, proj) / ".name"


def get_label(svc: str, proj: str) -> str | None:
    """Optional pretty display name (the folder name stays the stable id/URL). A
    service like asset_manager pushes its in-app rename here so the portal shows
    the same name."""
    f = label_file(svc, proj)
    try:
        return (f.read_text(encoding="utf-8").strip() or None) if f.is_file() else None
    except Exception:
        return None


def set_label(svc: str, proj: str, name: str) -> str:
    if not project_dir(svc, proj).is_dir():
        raise FileNotFoundError(proj)
    name = (name or "").strip()[:128]
    f = label_file(svc, proj)
    if name and name != proj:
        f.write_text(name, encoding="utf-8")
    elif f.exists():
        f.unlink()                       # cleared / same as id → drop the override
    return name


def list_projects(svc: str) -> list[dict]:
    root = projects_root(svc)
    if not root.is_dir():
        return []
    out = []
    static = registry.read_manifest(svc).get("mode") == "static"     # a webpages page: nothing to run, always there
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name.startswith("_") or d.name.startswith("."):
            continue
        port = None if static else read_port(svc, d.name)
        out.append({
            "name": d.name,
            "label": get_label(svc, d.name),
            "running": static or port is not None,
            "port": port,
            "url": f"http://localhost:{port}" if port else None,
        })
    return out


def owned(svc: str, proj: str) -> bool:
    """It has an owner (permissions.owner_allows): no sync takes it anywhere, as another server's managers,
    or its account of the same name, would read it there."""
    return os.path.lexists(projects_root(svc) / proj / ".owner")


def the_one(svc: str) -> str:
    """The project by which a service joins a share set, where no set makes another of it
    (`capabilities.single_project`, or `set_whole`: mail, whose further projects are people's own
    mailboxes); '' for any other."""
    m = registry.read_manifest(svc)
    caps = m.get("capabilities") or {}
    # Both: a portal start adds `single_project` to a manifest still registered without projects.
    if not ((caps.get("single_project") or caps.get("set_whole")) and caps.get("multi_project")):
        return ""
    root = registry.service_dir(svc) / "projects"
    have = sorted(d.name for d in root.iterdir() if d.is_dir()) if root.is_dir() else []
    main = m.get("entry_project") or svc
    return main if main in have or not have else have[0]


def check_room(svc: str, proj: str) -> None:
    """ValueError when `proj` would be a second project of a one-project service."""
    if (registry.read_manifest(svc).get("capabilities") or {}).get("set_whole"):
        return                    # its code keeps each project apart (it says so itself, beside single_project)
    one = the_one(svc)
    if one and one != proj and project_dir(svc, one).is_dir():
        raise ValueError(f"'{svc}' 는 프로젝트를 하나만 둡니다 (지금: {one}).")


def create_project(svc: str, proj: str) -> dict:
    if not registry.valid_name(proj):
        raise ValueError("이름은 영문자·숫자·_·- 만 가능합니다 (1~64자)")
    d = project_dir(svc, proj)
    if d.exists():
        raise FileExistsError(proj)
    check_room(svc, proj)
    content.check(svc)
    d.mkdir(parents=True)
    (d / "uploads").mkdir(exist_ok=True)
    return {"name": proj}


def start_project(svc: str, proj: str) -> dict:
    content.check(svc)
    d = project_dir(svc, proj)
    if not d.exists():
        raise FileNotFoundError(proj)
    if registry.read_manifest(svc).get("mode") == "static":
        return {"running": True, "port": None, "url": None, "static": True}   # nothing to start
    key = f"project:{svc}/{proj}"
    clear_stopped(key)                          # any start lifts a Stop
    port = read_port(svc, proj)
    if port:
        return {"running": True, "port": port, "url": f"http://localhost:{port}", "already_running": True}

    # Serialize starts for this project — a burst of proxied requests to an idle
    # project must spawn ONE instance, not N (the rest re-check read_port below).
    with start_lock(key):
        port = read_port(svc, proj)
        if port:
            return {"running": True, "port": port, "url": f"http://localhost:{port}", "already_running": True}
        recent = cooldown_active(key)
        if recent:                            # a very recent start failed — fail fast
            raise RuntimeError(f"project '{proj}' failed to start recently: {recent}")

        manifest = registry.read_manifest(svc)        # parent template
        start = manifest.get("start") or {}
        cmd = start.get("cmd") or "uvicorn main:app"
        health = (manifest.get("health") or "").strip()

        port = reserve_port(_port_file(svc, proj))    # cross-allocator-safe claim

        uses_port_ph = "{port}" in cmd
        cmd = cmd.replace("{port}", str(port)).replace("{project}", proj)
        argv = shlex.split(cmd)
        if not uses_port_ph and argv and argv[0] == "uvicorn":
            argv = [sys.executable, "-m"] + argv
            # Bind loopback only — the proxy targets 127.0.0.1, so a LAN-exposed
            # project port would bypass the portal's per-project permission guard.
            argv += ["--host", "127.0.0.1", "--port", str(port), "--workers", "1"]

        cwd = start.get("cwd") or str(d)

        # Generic env mapping: a service declares how to translate the portal's
        # project concepts into ITS env via placeholders in `start.env` values — so a
        # service (e.g. elog) connects WITHOUT code changes. Supported placeholders:
        #   {project} {service} {port} {project_data} {projects_root} {data_root}
        def _sub(val: str) -> str:
            return (str(val)
                    .replace("{project}", proj)
                    .replace("{service}", svc)
                    .replace("{port}", str(port))
                    .replace("{project_data}", str(d))
                    .replace("{projects_root}", str(projects_root(svc)))
                    .replace("{data_root}", str(config.DATA_ROOT)))

        env = {
            **os.environ,
            "PORT": str(port),
            "PORTAL_SERVICE_PORT": str(port),
            "PORTAL_SERVICE": svc,
            "PORTAL_PYTHON": os.environ.get("PORTAL_PYTHON") or sys.executable,   # portal-serve.sh runs its backend on this
            "PORTAL_PROJECT": proj,
            "PORTAL_PROJECT_DATA": str(d),
            # Connections to the outside (Google) are not content: they stay when another folder is opened.
            "PORTAL_PROJECT_LINKS": str(content.links(svc) / "links" / proj),
            "PORTAL_CONTENT_ROOT": str(content.folder() or ""),
            "PORTAL_DATA_ROOT": str(config.DATA_ROOT),
            "PORTAL_PORT": str(config.PORTAL_PORT),
            "PORTAL_SERVICE_KEY": security.service_key(svc),   # asks /api/delegate as itself
            **{k: _sub(v) for k, v in (start.get("env") or {}).items()},
        }
        # Child output → the run dir's service.log (kept across starts) instead
        # of DEVNULL, so a start failure/crash is diagnosable.
        logf = registry.open_service_log(run_dir(svc, proj) / "service.log")
        try:
            proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                    stdout=logf, stderr=subprocess.STDOUT)
        finally:
            logf.close()
        write_pid(_port_file(svc, proj), proc.pid)    # verify ownership on read

        for _ in range(16):
            time.sleep(0.5)
            if proc.poll() is not None:               # died on its own → stop waiting
                break
            if health_ok(port, health):
                clear_cooldown(key)
                return {"running": True, "port": port, "url": f"http://localhost:{port}", "started": True}
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        _port_file(svc, proj).unlink(missing_ok=True)
        (_port_file(svc, proj).parent / ".pid").unlink(missing_ok=True)
        msg = f"failed to start (port {port}); see {run_dir(svc, proj) / 'service.log'}"
        set_cooldown(key, msg)
        raise RuntimeError(f"project '{proj}' {msg}")


def stop_project(svc: str, proj: str) -> dict:
    if registry.read_manifest(svc).get("mode") == "static":
        return {"stopped": False, "reason": "static"}    # nothing runs: a .port in its folder is not ours to act on
    mark_stopped(f"project:{svc}/{proj}")      # the watchdog leaves it down
    port = read_port(svc, proj)
    if not port:
        return {"stopped": False, "reason": "not running"}
    try:
        pids = subprocess.check_output(
            ["lsof", "-ti", f":{port}", "-sTCP:LISTEN"], stderr=subprocess.DEVNULL
        ).decode().split()
    except subprocess.CalledProcessError:
        pids = []
    for pid in pids:
        try:
            os.kill(int(pid), signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _ in range(10):
        if not port_alive(port):
            break
        time.sleep(0.2)
    if port_alive(port):
        for pid in pids:
            try:
                os.kill(int(pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
    _port_file(svc, proj).unlink(missing_ok=True)
    (_port_file(svc, proj).parent / ".pid").unlink(missing_ok=True)
    return {"stopped": True, "port": port}


# ── The project archive: a project deleted from the portal is moved here, not removed ──
# data/_archive/_projects/<svc>/<proj>-<stamp>/{data/, meta.json}. `_archive` starts with "_", so it is
# never listed as a service (and registry.list_archived skips "_projects").
def archived_projects_root() -> Path:
    return config.DATA_ROOT / "_archive" / "_projects"


def _archived_dir(svc: str, aid: str) -> Path:
    if not (registry.valid_name(svc) and aid and "/" not in aid and not aid.startswith(".")):
        raise FileNotFoundError(aid)
    d = archived_projects_root() / svc / aid
    if not (d / "meta.json").is_file():
        raise FileNotFoundError(aid)
    return d


def archive_project(svc: str, proj: str, meta: dict) -> str:
    """Stop the project and move its folder to the archive with `meta` (grants, sets, main).
    Returns the archive id (<proj>-<stamp>)."""
    import datetime
    d = project_dir(svc, proj)
    if not d.exists():
        raise FileNotFoundError(proj)
    try:
        stop_project(svc, proj)
    except Exception:
        pass
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    aid, n = f"{proj}-{stamp}", 2
    while (archived_projects_root() / svc / aid).exists():
        aid, n = f"{proj}-{stamp}-{n}", n + 1
    dst = archived_projects_root() / svc / aid
    dst.mkdir(parents=True)
    # meta.json first: an archive found later always says what it is, even if the move below stopped half way.
    (dst / "meta.json").write_text(json.dumps({"service": svc, "project": proj, "at": stamp, **meta},
                                              ensure_ascii=False, indent=2), "utf-8")
    _drop_run_files(svc, proj)
    shutil.move(str(d), str(dst / "data"))
    # The two-way sync's agreed copy goes along: left behind, the next round would read the project's
    # absence as "deleted here" and delete it on the other server (sync_merge.plan → del_theirs).
    base = _sync_base(svc, proj)
    if base.is_dir():
        shutil.move(str(base), str(dst / "sync-base"))
    return aid


def _sync_base(svc: str, proj: str) -> Path:
    return content.links(svc) / ".sync-base" / proj


def _drop_run_files(svc: str, proj: str) -> None:
    for f in RUN_FILES:
        (run_dir(svc, proj) / f).unlink(missing_ok=True)
    if content.moves(svc) and run_dir(svc, proj).is_dir():
        run_dir(svc, proj).rmdir()


def archived_here(svc: str, proj: str) -> bool:
    """Archived on this server and not back: no project folder with a file in it, and an archive of it.
    Sync skips such a project both ways (routers/sync.py), so archiving is never a delete elsewhere."""
    d = project_dir(svc, proj)
    if d.is_dir() and any(f.is_file() for f in d.rglob("*")):
        return False
    root = archived_projects_root() / svc
    return root.is_dir() and any(x.is_dir() and x.name.startswith(f"{proj}-") and (x / "meta.json").is_file()
                                 and _meta_project(x) == proj for x in root.iterdir())


def _meta_project(d: Path) -> str:
    try:
        return json.loads((d / "meta.json").read_text("utf-8")).get("project") or ""
    except (OSError, ValueError):
        return ""


def list_archived_projects() -> list[dict]:
    out = []
    root = archived_projects_root()
    for sd in sorted(root.iterdir()) if root.is_dir() else []:
        for d in sorted(sd.iterdir()) if sd.is_dir() else []:
            try:
                m = json.loads((d / "meta.json").read_text("utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"service": sd.name, "id": d.name, "project": m.get("project"), "at": m.get("at"),
                        "synced": _synced(sd.name),
                        "sets": m.get("sets") or [], "main": bool(m.get("main")), "grants": len(m.get("grants") or [])})
    return out


def _synced(svc: str) -> bool:
    """Does this service sync with another server (either side of a link)?"""
    from . import sync
    try:
        return bool((sync.read(svc) or {}).get("role")) or bool(sync.own_links(svc))
    except Exception:                            # noqa: BLE001
        return False


def restore_archived_project(svc: str, aid: str) -> dict:
    """Put an archived project back under its own name; refused while one of that name exists."""
    d = _archived_dir(svc, aid)
    m = json.loads((d / "meta.json").read_text("utf-8"))
    proj = m["project"]
    check_room(svc, proj)
    content.check(svc)
    t = project_dir(svc, proj)
    if t.exists():
        if any(f.is_file() for f in t.rglob("*")):
            raise FileExistsError(proj)
        shutil.rmtree(t)                         # only empty folders there (a sync made it): ours to fill
    t.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(d / "data"), str(t))
    if (d / "sync-base").is_dir() and not _sync_base(svc, proj).exists():
        _sync_base(svc, proj).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(d / "sync-base"), str(_sync_base(svc, proj)))
    shutil.rmtree(d)
    return m


def purge_archived_project(svc: str, aid: str) -> None:
    shutil.rmtree(_archived_dir(svc, aid))


def delete_project(svc: str, proj: str) -> dict:
    d = project_dir(svc, proj)
    if not d.exists():
        raise FileNotFoundError(proj)
    try:
        stop_project(svc, proj)
    except Exception:
        pass
    shutil.rmtree(d)
    if content.moves(svc):
        _drop_run_files(svc, proj)
    return {"deleted": proj}


def _sqlite_snapshot(f: Path) -> Optional[bytes]:
    """A consistent copy of a live SQLite file, or None if it isn't one.

    Copying `x.db` alongside `x.db-wal` while the service is writing can capture a
    torn state; the backup API takes a proper snapshot instead (and folds the WAL
    in, so the -wal/-shm siblings are not needed in the archive)."""
    import sqlite3
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "snap.db"
            src = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            try:
                dst = sqlite3.connect(str(out))
                try:
                    src.backup(dst)
                finally:
                    dst.close()
            finally:
                src.close()
            return out.read_bytes()
    except Exception:                            # noqa: BLE001 — not SQLite / unreadable
        return None


def _syncable_files(d: Path) -> list[Path]:
    """Files that represent a project's state. Runtime scratch (.port, .pid) and the
    WAL siblings are excluded — the latter are folded into the .db snapshot. A sensitive
    bundle that stays on this computer (sync_merge.SECURE) is not listed: so neither a
    one-way pull nor an export carries it."""
    from .sync_merge import this_computer_only
    out = []
    for f in sorted(d.rglob("*")):
        # service.log is what THIS host's run printed: carried to another server
        # (sync, export) it would overwrite the log of the run that is there.
        if not f.is_file() or f.name in RUN_FILES:
            continue
        if f.name.endswith(("-wal", "-shm")) or this_computer_only(f.relative_to(d).as_posix()):
            continue
        out.append(f)
    return out


def file_bytes(f: Path) -> bytes:
    """The bytes that represent this file for export/sync — a consistent snapshot
    for SQLite, the file itself otherwise. ONE definition, so a manifest hash and a
    later download can never disagree."""
    if f.suffix == ".db":
        snap = _sqlite_snapshot(f)
        if snap is not None:
            return snap
    return f.read_bytes()


def project_manifest(svc: str, proj: str, skip=None) -> dict:
    """{relpath: {size, sha256}} over the syncable files — lets a mirror fetch only
    what actually differs instead of the whole project. `skip(rel)` leaves files
    out unread (a two-way sync never moves a server's own bookkeeping)."""
    import hashlib
    from .room_sync import goes
    d = project_dir(svc, proj)
    if not d.exists():
        raise FileNotFoundError(proj)
    files = {}
    for f in _syncable_files(d):
        rel = f.relative_to(d).as_posix()
        if not goes(svc, rel) or (skip and skip(rel)):
            continue
        b = file_bytes(f)
        files[str(f.relative_to(d))] = {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()}
    return {"project": proj, "files": files}


def project_stamp(svc: str, proj: str) -> str:
    """A fingerprint that changes when any syncable file does — built from
    names, sizes and modification times only, so it costs a directory walk and
    never a file read. A mirror polls this every few seconds and asks for the
    full manifest only when it moved."""
    import hashlib
    d = project_dir(svc, proj)
    if not d.exists():
        raise FileNotFoundError(proj)
    h = hashlib.sha1()
    for f in _syncable_files(d):
        st = f.stat()
        h.update(f"{f.relative_to(d)}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def project_file(svc: str, proj: str, rel: str) -> bytes:
    """One file's transfer bytes. `rel` is confined to the project dir."""
    d = project_dir(svc, proj).resolve()
    p = (d / rel).resolve()
    from .sync_merge import this_computer_only
    if not p.is_relative_to(d) or not p.is_file() or this_computer_only(p.relative_to(d).as_posix()):
        raise FileNotFoundError(rel)
    return file_bytes(p)


def export_project(svc: str, proj: str) -> bytes:
    from . import rooms                          # it imports this
    d = project_dir(svc, proj)
    if not d.exists():
        raise FileNotFoundError(proj)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in _syncable_files(d):
            if rooms.has_rooms(svc) and f.relative_to(d).parts[0] == "talk":
                continue                         # what was said in a room is not its settings (room_sync.py)
            z.writestr(str(f.relative_to(d)), file_bytes(f))
    return buf.getvalue()


_IMPORT_MAX = 10 * 1024 ** 3     # ponytail: one fixed cap on the unpacked size, against zip bombs


def import_project(svc: str, raw: bytes, name: str, replace: bool = False) -> dict:
    if not registry.valid_name(name):
        raise ValueError("이름은 영문자·숫자·_·- 만 가능합니다 (1~64자)")
    d = project_dir(svc, name)
    if d.exists() and not replace:
        raise FileExistsError(name)
    check_room(svc, name)
    content.check(svc)
    # The zip is checked BEFORE anything is deleted: a bad one leaves the old copy.
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise ValueError("올바른 .zip 파일이 아닙니다")
    if sum(i.file_size for i in zf.infolist()) > _IMPORT_MAX:
        raise ValueError("압축을 풀면 너무 큽니다")
    if d.exists():
        # replace=True is the mirror path (sync): the sub's copy is authoritative
        # only until the next pull, so it is discarded wholesale. Interactive
        # imports keep refusing, so nobody clobbers a project by accident.
        shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    root = d.resolve()
    for member in zf.namelist():
        dest = (d / member).resolve()
        if not dest.is_relative_to(root):            # zip-slip guard
            continue
        if member.endswith("/"):
            dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(member))
    (d / ".port").unlink(missing_ok=True)
    return {"name": name}


def target_base(svc: str, proj: str) -> Optional[str]:
    """Base URL the proxy forwards to; boots the project on demand."""
    port = read_port(svc, proj)
    if not port:
        port = start_project(svc, proj).get("port")
    return f"http://127.0.0.1:{port}" if port else None
