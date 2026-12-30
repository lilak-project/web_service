"""Stop the projects nobody has used for a while; the next request starts one again (project_runtime.target_base).

Only a backend that says so itself is stopped: `GET /api/idle` answering {"idle": true} (rackstore's
mount_spa(idle=…)). One that receives, keeps a clock, runs something or talks to a device does not
answer, so it is never touched, and neither is a project the portal keeps up (`autostart`).

"Used" is a request through the proxy, MCP and delegated calls among them. The portal's own badge poll
and nightly sweep are not, and a page out of sight asks for nothing. Syncing works on the files and
needs no backend.

Nothing is stopped until a manager says so: the first time there is something to stop, one card waits in
the portal's inbox (routers/inbox.py, kind `idle`). The saved hours are the answer: none = not answered
(stops nothing), 0 = never (a discarded card), else after that many. Settings → System changes it.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import httpx

from . import autotasks, config, project_runtime as pr, registry, settings_store

KEY = "idle_stop_hours"
EVERY = 600                       # seconds between looks
DEFAULT = 24 * 7
MAX_HOURS = 24 * 90
SWEEP = "x-lilak-sweep"           # the portal's own round (tidy.py) says it is one
last: dict[str, float] = {}       # "svc/proj" → when it was last used
resting: dict[str, float] = {}    # "svc/proj" → when it was stopped here
could: dict[str, str] = {}        # seen while nobody has answered: "svc/proj" → may (be stopped), auto (kept up), no


def decided() -> bool:
    return bool(settings_store.get(KEY))


def waiting() -> bool:
    return not decided() and "may" in could.values()


def hours() -> int:
    return settings_store._int(KEY, 0)


def set_hours(n: int) -> int:
    if not 0 <= n <= MAX_HOURS:
        raise ValueError(f"0–{MAX_HOURS}")
    settings_store.set(KEY, str(n))
    return n


def _file() -> Path:
    return Path(config.DATA_ROOT) / "_portal" / "last_used.json"


def used(svc: str, proj: str) -> None:
    last[f"{svc}/{proj}"] = time.time()
    resting.pop(f"{svc}/{proj}", None)


def _says_idle(port: int) -> bool:
    try:                          # a backend without the route answers with its page, which is no JSON
        return httpx.get(f"http://127.0.0.1:{port}/api/idle", timeout=5).json() == {"idle": True}
    except Exception:             # noqa: BLE001
        return False


def check_once(now: float | None = None) -> list[str]:
    """Stop what has rested long enough; the keys stopped."""
    now, limit, out, asking = now or time.time(), hours() * 3600, [], not decided()
    for svc in registry.list_service_names():
        try:
            manifest = registry.read_manifest(svc)
        except Exception:         # noqa: BLE001 — a bad manifest is reported at boot
            continue
        keep = manifest.get("autostart")
        if keep is True or not (manifest.get("capabilities") or {}).get("multi_project"):
            continue
        for p in pr.list_projects(svc):
            key = f"{svc}/{p['name']}"
            if not p["port"]:
                continue
            auto = p["name"] in (keep or [])
            if asking:
                could[key] = "auto" if auto else "may" if _says_idle(p["port"]) else "no"
            if auto:
                continue
            since = last.setdefault(key, now)          # first seen: counted from here
            if not limit or now - since < limit or not _says_idle(p["port"]):
                continue
            if last[key] != since:                     # used while it was being asked
                continue
            pr.stop_project(svc, p["name"])
            resting[key] = now
            out.append(key)
            print(f"[idle] {key}: not used for {(now - since) / 3600:.0f} h, stopped", flush=True)
    return out


def _loop() -> None:
    while True:
        time.sleep(EVERY)
        try:
            if autotasks.go("portal/idle"):
                check_once()
            f = _file()
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(last))
            tmp.replace(f)                             # a portal restart does not start the count over
        except Exception as exc:                       # noqa: BLE001 — never let it die
            print(f"[idle] {type(exc).__name__}: {exc}", flush=True)


def run() -> None:
    try:
        last.update({k: float(v) for k, v in json.loads(_file().read_text()).items()})
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    threading.Thread(target=_loop, name="idle", daemon=True).start()
