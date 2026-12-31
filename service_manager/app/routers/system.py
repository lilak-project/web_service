"""System settings (manager-only) — currently the managed-service port window.

The port pool is where each launched service claims a loopback port; when it's
exhausted, launches fail with "No free service port". Admins can widen it here
without a redeploy (the value is read live by `adapters.base.reserve_port`).
"""
from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, datasize, idle, models, permissions, ports, project_runtime, registry, settings_store
from ..adapters import base as adapter_base, get_adapter
from ..db import get_db
from ..deps import require_portal_admin, require_portal_user

router = APIRouter(tags=["portal-system"], prefix="/api/admin/system")


def _port_status() -> dict:
    start, end = settings_store.port_range()
    total = end - start + 1
    taken = adapter_base.reserved_ports()          # ports claimed via port files
    in_use = sum(1 for p in range(start, end + 1)
                 if p in taken or adapter_base.port_alive(p))
    return {
        "start": start,
        "end": end,
        "total": total,
        "in_use": in_use,
        "free": max(0, total - in_use),
        "default_start": config.SERVICE_PORT_START,
        "default_end": config.SERVICE_PORT_END,
        "portal_port": config.PORTAL_PORT,
        "min": settings_store.PORT_MIN,
        "max": settings_store.PORT_MAX,
        "max_slots": settings_store.MAX_SLOTS,
    }


@router.get("/data")
def data_usage(refresh: bool = False, _: models.User = Depends(require_portal_admin)):
    """The admin menu's Data (#47): sizes of web_service and each service's data."""
    return datasize.usage(refresh)


class CleanBody(BaseModel):
    service: str
    project: str = ""
    count: int


class CountBody(BaseModel):
    expect: int = 0
    batch: str = ""


class OutsideBody(BaseModel):
    service: str
    path: str


def _clean_err(e: Exception):
    if isinstance(e, LookupError):
        raise HTTPException(status_code=409, detail="그사이 바뀌었습니다. 다시 보고 해 주세요.")
    raise HTTPException(status_code=400, detail=str(e))


@router.get("/data/clean")
def data_clean_preview(service: str, project: str = "", _: models.User = Depends(require_portal_admin)):
    """What cleaning one service (or one of its projects) would move to the trash."""
    try:
        return datasize.clean_preview(service, project)
    except ValueError as e:
        _clean_err(e)


@router.post("/data/clean")
def data_clean(b: CleanBody, _: models.User = Depends(require_portal_admin)):
    try:
        return datasize.clean(b.service, b.project, b.count)
    except (ValueError, LookupError) as e:
        _clean_err(e)


@router.get("/data/trash")
def data_trash(_: models.User = Depends(require_portal_admin)):
    return datasize.trash()


@router.post("/data/trash/restore")
def data_trash_restore(b: CountBody, _: models.User = Depends(require_portal_admin)):
    try:
        return datasize.restore(b.batch)
    except ValueError as e:
        _clean_err(e)


@router.post("/data/trash/empty")
def data_trash_empty(b: CountBody, _: models.User = Depends(require_portal_admin)):
    try:
        return datasize.empty_trash(b.expect)
    except LookupError as e:
        _clean_err(e)


@router.get("/data/outside")
def data_outside(_: models.User = Depends(require_portal_admin)):
    """The outside paths a manager approved (Outside paths page), with any size measured so far."""
    return datasize.outside()


@router.post("/data/outside/size")
def data_outside_size(b: OutsideBody, _: models.User = Depends(require_portal_admin)):
    try:
        return datasize.outside_size(b.service, b.path)
    except PermissionError:
        raise HTTPException(status_code=403, detail="승인된 바깥 경로가 아닙니다.")


@router.get("/ports")
def get_ports(_: models.User = Depends(require_portal_admin)):
    return _port_status()


@router.get("/ports/room")
def port_room(user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    """How many ports are left, for a page about to make something — whoever may make a group reads it."""
    if not (permissions.is_admin(user) or permissions.has_any_admin(db, user.id)):
        raise HTTPException(403, "관리자 권한이 필요합니다.")
    return ports.room()


class PortBody(BaseModel):
    start: int
    end: int


@router.put("/ports")
def set_ports(body: PortBody, _: models.User = Depends(require_portal_admin)):
    try:
        settings_store.set_port_range(body.start, body.end)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _port_status()


def _idle() -> dict:
    return {"hours": idle.hours(), "decided": idle.decided(), "default": idle.DEFAULT, "max": idle.MAX_HOURS,
            "resting": [{"key": k, "at": t, "last": idle.last.get(k)} for k, t in sorted(idle.resting.items())]}


@router.get("/idle")
def get_idle(_: models.User = Depends(require_portal_admin)):
    """After how many hours unused a project is stopped (0 = never), and those stopped so."""
    return _idle()


class IdleBody(BaseModel):
    hours: int


@router.put("/idle")
def set_idle(body: IdleBody, _: models.User = Depends(require_portal_admin)):
    try:
        idle.set_hours(body.hours)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _idle()


def _signup() -> dict:
    return {"domains": settings_store.signup_domains(), "admin_codes": settings_store.admin_codes_open_signup(),
            "env_default": list(config.SIGNUP_ALLOWED_DOMAINS)}


@router.get("/signup")
def get_signup(_: models.User = Depends(require_portal_admin)):
    """Who may sign up: the email domains that need no invite code."""
    return _signup()


class SignupBody(BaseModel):
    domains: list[str] = []
    admin_codes: bool = False


@router.put("/signup")
def set_signup(body: SignupBody, _: models.User = Depends(require_portal_admin)):
    try:
        settings_store.set_signup(body.domains, body.admin_codes)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _signup()


def _running() -> list[tuple[str, str]]:
    """(service, project) for every process the portal runs now; project "" = the service itself."""
    out = []
    for name in registry.list_service_names():
        try:
            manifest = registry.read_manifest(name)
        except Exception:
            continue
        if manifest.get("mode") != "managed":
            continue
        if get_adapter(manifest).status(name, manifest).get("running"):
            out.append((name, ""))
        out += [(name, p["name"]) for p in project_runtime.list_projects(name) if p["running"]]
    return out


def _start(name: str, proj: str) -> None:
    try:
        if proj:
            project_runtime.start_project(name, proj)
        else:
            manifest = registry.read_manifest(name)
            get_adapter(manifest).start(name, manifest)
    except Exception as e:                      # the service's log says why
        print(f"[restart] {name}/{proj}: {e}")


@router.post("/restart")
def restart_running(_: models.User = Depends(require_portal_admin)):
    """Restart everything that is running, so new code (e.g. lilak_portal_auth) takes effect.
    Stops now; starts again in the background, one by one (a rack start may build first)."""
    targets = _running()
    for name, proj in targets:
        if proj:
            project_runtime.stop_project(name, proj)
        else:
            manifest = registry.read_manifest(name)
            get_adapter(manifest).stop(name, manifest)
    threading.Thread(target=lambda: [_start(n, p) for n, p in targets], daemon=True).start()
    return {"restarting": [f"{n}/{p}" if p else n for n, p in targets]}


# ── SSH tunnels (Mac portal only) ────────────────────────────────────────────
# The list is ~/.ssh/config itself: every concrete Host with a LocalForward.
# ponytail: Include/Match files are not followed; add when a tunnel lives in one.
import os, re, signal, subprocess, sys
from pathlib import Path


def _ssh_hosts() -> list[dict]:
    """Each Host of this Mac's ~/.ssh/config: its name, address and forwards."""
    if sys.platform != "darwin":                # a tunnel opens where the browser is
        return []
    cfg = Path.home() / ".ssh" / "config"
    if not cfg.exists():
        return []
    out, cur = [], None
    for line in cfg.read_text(errors="replace").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2 or parts[0].startswith("#"):
            continue
        key, val = parts[0].lower(), parts[1].strip()
        if key in ("host", "match"):
            name = val.split()[0]
            cur = {"name": name, "hostname": "", "forwards": []} if key == "host" and not re.search(r"[*?!]", name) else None
            if cur:
                out.append(cur)
        elif cur and key == "hostname":
            cur["hostname"] = val
        elif cur and key == "localforward":
            m = re.match(r"(?:\S*:)?(\d+)\s+(\S+)", val)
            if m:
                cur["forwards"].append({"port": int(m.group(1)), "to": m.group(2)})
    return out


def _tunnels() -> list[dict]:
    return [dict(t, port=t["forwards"][0]["port"], to=t["forwards"][0]["to"],
                 up=adapter_base.port_alive(t["forwards"][0]["port"]))
            for t in _ssh_hosts() if t["forwards"]]


def _tunnel(name: str) -> dict:
    t = next((t for t in _tunnels() if t["name"] == name), None)
    if not t:
        raise HTTPException(404, "no such tunnel in ~/.ssh/config")
    return t


@router.get("/tunnels")
def list_tunnels(_: models.User = Depends(require_portal_admin)):
    return _tunnels()


@router.post("/tunnels/{name}/up")
def tunnel_up(name: str, _: models.User = Depends(require_portal_admin)):
    t = _tunnel(name)
    if not t["up"]:
        try:
            r = subprocess.run(["ssh", "-fN", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                                "-o", "ExitOnForwardFailure=yes", name],
                               capture_output=True, text=True, timeout=25, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise HTTPException(504, "ssh timed out")
        if r.returncode != 0:
            err = [l for l in r.stderr.splitlines() if re.search(r"ssh:|denied|refused|timed out|bind|error", l, re.I)]
            raise HTTPException(502, (err[-1] if err else f"ssh exited {r.returncode}")[:300])
    return _tunnel(name)


@router.post("/tunnels/{name}/down")
def tunnel_down(name: str, _: models.User = Depends(require_portal_admin)):
    t = _tunnel(name)
    pids = subprocess.run(["lsof", "-nP", "-t", f"-iTCP:{t['port']}", "-sTCP:LISTEN"],
                          capture_output=True, text=True).stdout.split()
    for pid in pids:                            # only the ssh holding the port, never anything else
        comm = subprocess.run(["ps", "-p", pid, "-o", "comm="], capture_output=True, text=True).stdout.strip()
        if comm.endswith("ssh"):
            os.kill(int(pid), signal.SIGTERM)
    return _tunnel(name)


# ── start at login (Mac portal only) ─────────────────────────────────────────
# A LaunchAgent that runs run.sh when the user logs in, and again whenever it dies
# (KeepAlive). Written or removed only: it takes effect at the next login (loading
# it now would start a second portal beside this one). stop.sh unloads it.
import plistlib

AGENT = Path.home() / "Library" / "LaunchAgents" / "com.lilak.portal.plist"


def _agent_plist() -> bytes:
    log = str(config.ROOT / "logs" / "portal.log")
    # No reloader under launchd. Auto-admin carries over only from a portal already
    # running with it — the setting stays this machine's, never the repo's.
    env = {"PORTAL_RELOAD": "0"}
    if config.AUTO_ADMIN:
        env["PORTAL_AUTO_ADMIN"] = "1"
    return plistlib.dumps({
        "Label": "com.lilak.portal",
        # a login + interactive zsh: the same PATH, ROOT, Geant4 and LILAK env as a
        # terminal (launchd alone gives /usr/bin:/bin and nothing else)
        "ProgramArguments": ["/bin/zsh", "-lic", f"exec /bin/bash '{config.ROOT / 'run.sh'}'"],
        "WorkingDirectory": str(config.ROOT),
        "EnvironmentVariables": env,
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        # services and jobs the portal started share its process group: keep them
        # when the portal itself restarts
        "AbandonProcessGroup": True,
        "StandardInPath": "/dev/null",
        "StandardOutPath": log,
        "StandardErrorPath": log,
    })


class AutostartBody(BaseModel):
    on: bool


# ── Linux: a systemd unit ────────────────────────────────────────────────────
# Three ways a Linux portal runs, told apart by what is on disk:
#   docker  — /.dockerenv; the compose restart policy brings it back. Status only.
#   system  — /etc/systemd/system/lilak-portal.service (installed with sudo,
#             stark/atomx). Status only: changing it needs root.
#   user    — no sudo (grgroup): ~/.config/systemd/user/lilak-portal.service +
#             `loginctl enable-linger`, so it starts at boot without a login.
# Turning it off only disables the unit. Linger stays: switching it off would
# stop this very portal when its owner logs out.
SYSTEM_UNIT = Path("/etc/systemd/system/lilak-portal.service")
USER_UNIT = Path.home() / ".config" / "systemd" / "user" / "lilak-portal.service"
DOCKERENV = Path("/.dockerenv")


def _run(*cmd: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")   # systemctl --user needs it
    return subprocess.run(list(cmd), capture_output=True, text=True, timeout=20, env=env)


def _enabled(*scope: str) -> bool:
    try:
        return _run("systemctl", *scope, "is-enabled", "lilak-portal").stdout.strip() == "enabled"
    except (OSError, subprocess.SubprocessError):
        return False


def _user_unit() -> str:
    repo = config.ROOT.parent
    return (
        "[Unit]\nDescription=LILAK Web Portal (user unit, no sudo)\n"
        "After=network-online.target\n\n"
        "[Service]\nType=exec\n"
        f"WorkingDirectory={repo}\nExecStart=/bin/bash {repo / 'run-native.sh'}\n"
        "Restart=on-failure\nRestartSec=5\n"
        # the same ceiling as the system unit; ignored where user cgroups are not delegated
        "MemoryMax=3G\n\n"
        "[Install]\nWantedBy=default.target\n"
    )


def _linux_status() -> dict:
    if DOCKERENV.exists():
        return {"available": True, "mode": "docker", "on": True, "managed": False}
    if SYSTEM_UNIT.exists():
        return {"available": True, "mode": "system", "on": _enabled(), "managed": False, "path": str(SYSTEM_UNIT)}
    if not (config.ROOT.parent / "run-native.sh").exists():
        return {"available": False, "on": False}
    return {"available": True, "mode": "user", "managed": True, "path": str(USER_UNIT),
            "on": USER_UNIT.exists() and _enabled("--user")}


@router.get("/autostart")
def get_autostart(_: models.User = Depends(require_portal_admin)):
    if sys.platform == "darwin":
        return {"available": True, "mode": "mac", "managed": True, "on": AGENT.exists(), "path": str(AGENT)}
    if sys.platform.startswith("linux"):
        return _linux_status()
    # ponytail: Windows later — first decide whether the portal installs there at all
    return {"available": False, "on": False}


def _set_linux(on: bool) -> None:
    st = _linux_status()
    if not st.get("managed"):
        raise HTTPException(400, "이 서버의 자동 시작은 포털에서 바꾸지 않습니다(시스템 유닛·Docker).")
    if on:
        USER_UNIT.parent.mkdir(parents=True, exist_ok=True)
        USER_UNIT.write_text(_user_unit())
        steps = [("systemctl", "--user", "daemon-reload"), ("systemctl", "--user", "enable", "lilak-portal"),
                 ("loginctl", "enable-linger", os.environ.get("USER") or Path.home().name)]
    else:
        steps = [("systemctl", "--user", "disable", "lilak-portal")]
    for cmd in steps:
        r = _run(*cmd)
        if r.returncode != 0:
            raise HTTPException(500, f"{' '.join(cmd)}: {(r.stderr or r.stdout).strip()[:300]}")


@router.put("/autostart")
def set_autostart(body: AutostartBody, _: models.User = Depends(require_portal_admin)):
    if sys.platform.startswith("linux"):
        _set_linux(body.on)
        return get_autostart(_)
    if sys.platform != "darwin":
        raise HTTPException(400, "이 운영체제에서는 아직 자동 시작을 켤 수 없습니다.")
    if body.on:
        (config.ROOT / "logs").mkdir(exist_ok=True)
        AGENT.parent.mkdir(parents=True, exist_ok=True)
        AGENT.write_bytes(_agent_plist())
    else:
        AGENT.unlink(missing_ok=True)
    return get_autostart(_)


# ── Watchdog status ──────────────────────────────────────────────────────────
@router.get("/watch")
def get_watch(_: models.User = Depends(require_portal_admin)):
    """The autostart services the portal keeps up, and any it gave up on."""
    from .. import autostart
    rows = []
    for key, proj, manifest in autostart._targets():
        st = autostart.state.get(key, {})
        rows.append({"key": key.split(":", 1)[1], "running": autostart._running(key, proj, manifest),
                     "stopped_by_hand": adapter_base.stopped_by_hand(key),
                     "revived": st.get("revived", 0), "gave_up": bool(st.get("gave_up")),
                     "last_error": st.get("last_error")})
    return {"every": autostart.WATCH_SEC, "paused": autostart.paused(), "services": rows}
