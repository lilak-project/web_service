"""Bring up the services that asked to be running, from the portal's own process.

Services normally start lazily, on the first request that needs one. That is the
right default — a portal with twenty services should not run twenty processes for
a visitor who opens one — but it leaves a gap for anything that must be reachable
before a person shows up:

  • a DAQ pushes a run boundary to elog with nobody watching, and elog has to be
    up to receive it;
  • the same is true of a service elog fetches from on a schedule.

And it leaves a subtler one. A service ends up wherever it was first started
from: spawned by the portal it lands in the portal's cgroup and under its memory
ceiling, spawned by hand from a shell it does not — so whether a service is
inside the limit depended on who happened to open it first, and a portal restart
would kill only half of them while the rest kept holding their ports.

Starting them HERE settles both: after `systemctl restart lilak-portal`
everything that matters is up, in one cgroup, under one ceiling.

Opt-in per service, in its manifest:

    "autostart": true                     # a single service
    "autostart": ["KO2520_live"]          # a multi-project service: these projects
    "autostart": true                     # …or every project it already has

Anything without the key behaves exactly as before.
"""
from __future__ import annotations

import threading
import time

from . import project_runtime as pr
from . import registry
from .adapters import get_adapter


def _wanted(manifest: dict) -> object:
    return manifest.get("autostart") or False


def _projects_for(name: str, flag: object) -> list[str]:
    if isinstance(flag, list):
        return [str(p) for p in flag]
    return [p["name"] for p in pr.list_projects(name)]


def _start_all() -> None:
    for name in registry.list_service_names():
        try:
            manifest = registry.read_manifest(name)
        except Exception as exc:                     # noqa: BLE001 — a bad manifest
            print(f"[autostart] {name}: manifest unreadable: {exc}", flush=True)
            continue
        flag = _wanted(manifest)
        if not flag:
            continue

        multi = bool((manifest.get("capabilities") or {}).get("multi_project"))
        try:
            if multi:
                for proj in _projects_for(name, flag):
                    st = pr.start_project(name, proj)
                    print(f"[autostart] {name}/{proj} -> port {st.get('port')}", flush=True)
            else:
                st = get_adapter(manifest).start(name, manifest)
                print(f"[autostart] {name} -> port {st.get('port')}", flush=True)
        except Exception as exc:                     # noqa: BLE001
            # One service that will not come up must never stop the rest, and must
            # never stop the portal: the whole point is that the portal is still
            # there to say so.
            print(f"[autostart] {name}: {type(exc).__name__}: {exc}", flush=True)


def run(delay: float = 2.0) -> threading.Thread:
    """Start the opted-in services on a background thread.

    Off the event loop because a start waits for a health check (~8 s worst case)
    and doing that inline would leave the portal unable to answer anything —
    including the page that shows what is happening — until the last one finished.
    The short delay lets the portal finish binding first, so a service that calls
    home on boot finds it.
    """
    def worker() -> None:
        time.sleep(delay)
        _start_all()
        if WATCH_SEC > 0:                    # PORTAL_WATCH_SEC=0 turns the watchdog off
            _watch_forever()

    thread = threading.Thread(target=worker, name="autostart", daemon=True)
    thread.start()
    return thread


# ── Watchdog ──────────────────────────────────────────────────────────────────
# Starting once at boot leaves a hole: a service that dies later stays down until
# somebody opens its page (the proxy boots it on demand). For a DAQ monitor that
# nobody is looking at, that is exactly when it matters. So, after the boot pass,
# every WATCH_SEC the autostart services that are not running are started again —
# unless they were stopped by hand (adapters.base.stopped_by_hand), or the
# portal is paused for a deploy (a `watch.pause` file in the portal data dir,
# honoured for PAUSE_MAX seconds so a forgotten one cannot switch it off for good).
#
# Liveness is the PID-verified port (read_port). A service that keeps failing
# backs off 30 s → 60 → … and after GIVE_UP failures in a row is left down and
# reported in `state` (GET /api/admin/system/watch). It counts as recovered once
# it has stayed up for STABLE seconds.
# ponytail: a hung-but-alive process (port held, health failing) is not restarted
# — killing a DAQ service on a slow health check is worse than a stale screen.
import os
from pathlib import Path

from . import config
from .adapters import base as adapter_base

WATCH_SEC = float(os.environ.get("PORTAL_WATCH_SEC", "20"))
PAUSE_MAX = 900
GIVE_UP = 5
STABLE = 300
state: dict[str, dict] = {}        # key → {fails, next, gave_up, last_error, revived, up_since}


def _pause_file() -> Path:
    return Path(config.DATA_ROOT) / "_portal" / "watch.pause"


def paused() -> bool:
    try:
        return time.time() - _pause_file().stat().st_mtime < PAUSE_MAX
    except OSError:
        return False


def _targets() -> list[tuple[str, str, dict]]:
    """(key, project-or-'', manifest) for every autostart service/project."""
    out = []
    for name in registry.list_service_names():
        try:
            manifest = registry.read_manifest(name)
        except Exception:                            # noqa: BLE001 — reported at boot
            continue
        flag = _wanted(manifest)
        if not flag:
            continue
        if (manifest.get("capabilities") or {}).get("multi_project"):
            out += [(f"project:{name}/{p}", p, manifest) for p in _projects_for(name, flag)]
        elif manifest.get("mode", "managed") == "managed":
            out.append((f"managed:{name}", "", manifest))
    return out


def _running(key: str, proj: str, manifest: dict) -> bool:
    name = key.split(":", 1)[1].split("/", 1)[0]
    if proj:
        return pr.read_port(name, proj) is not None
    return bool(get_adapter(manifest).status(name, manifest).get("running"))


def check_once(now: float | None = None) -> None:
    now = time.time() if now is None else now
    if paused():
        return
    for key, proj, manifest in _targets():
        st = state.setdefault(key, {"fails": 0, "next": 0.0, "gave_up": False,
                                    "last_error": None, "revived": 0, "up_since": None})
        if _running(key, proj, manifest):
            st["up_since"] = st["up_since"] or now
            if st["fails"] and now - st["up_since"] >= STABLE:
                st.update(fails=0, gave_up=False, last_error=None)
            continue
        st["up_since"] = None
        if adapter_base.stopped_by_hand(key) or st["gave_up"] or now < st["next"]:
            continue
        name = key.split(":", 1)[1].split("/", 1)[0]
        try:
            if proj:
                pr.start_project(name, proj)
            else:
                get_adapter(manifest).start(name, manifest)
            st["revived"] += 1
            st["fails"] += 1          # cleared only after STABLE seconds up: a crash loop still backs off
            print(f"[watch] {key}: was down, started again", flush=True)
        except adapter_base.NoFreePort as exc:       # not its fault: tried again until a port is free
            st.update(last_error=str(exc)[:300], next=now + 60)
            continue
        except Exception as exc:                     # noqa: BLE001
            st["fails"] += 1
            st["last_error"] = f"{type(exc).__name__}: {exc}"[:300]
            print(f"[watch] {key}: start failed ({st['fails']}/{GIVE_UP}): {st['last_error']}", flush=True)
        if st["fails"] >= GIVE_UP:
            st["gave_up"] = True
            print(f"[watch] {key}: down {GIVE_UP} times in a row — left down until restarted by hand", flush=True)
        st["next"] = now + min(30 * 2 ** max(st["fails"] - 1, 0), 600)


def _watch_forever() -> None:
    while True:
        time.sleep(WATCH_SEC)
        try:
            check_once()
        except Exception as exc:                     # noqa: BLE001 — never let the watch die
            print(f"[watch] {type(exc).__name__}: {exc}", flush=True)
