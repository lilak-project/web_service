"""What every NEON control service shares (NEON.md, "Control services").

The run signal
    Every service that runs (or follows runs) answers `GET /api/run` with
    `{state: "idle"|"running", run, started, stopped}` -- the service's own
    `state()` callable, unchanged.

Attach, by push
    A service FOLLOWS another (minicom follows the GANIL DAQ). It subscribes
    with its name and a token it made up:

        follower -> POST portal://<leader>/api/run/subscribe {service, token}

    and from then on, whenever the leader's run starts, stops or is reset:

        leader   -> POST portal://<follower>/api/run/event
                    {event: start|stop|init, run, at, from, token}

    The follower acts only on an event carrying the token it gave and coming
    from the service it attached to, so nobody else can start its runs through
    the portal. Nobody else can sign it up either: a subscribe with a new name
    or a new token is confirmed first by calling the named service back,

        leader   -> POST portal://<follower>/api/run/verify {leader, token}

    which says yes only if it asked that leader with that token. So these three
    paths need no portal login and are listed in `OPEN_PATHS`. A follower's answer (`{run}`, its own run) comes
    back to the leader, so both histories can link to each other.

    Nothing is lost to a restart: the leader keeps its subscribers in a file,
    and a follower re-subscribes and reads `GET /api/run` once when it starts
    or attaches, so a run that began while it was down is still followed.
    A push that fails is tried again a few times, then shown as unreachable.

portal:// peers
    `resolve("portal://ganil_daq_monitoring/api/run")` -> loopback URL, found
    from the portal's `.port` file at call time (see `resolve`).
"""

import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

log = logging.getLogger("lilak_daq")

#: Paths a service lists beside /api/elog in its access gate: no portal login,
#: they are service-to-service and guarded by the token (see above).
OPEN_PATHS = {"/api/run/subscribe", "/api/run/event", "/api/run/verify"}

EVENTS = ("start", "stop", "init")
TIMEOUT = 5.0
RETRIES = (1.0, 3.0, 10.0)  # seconds between tries of one push
#: How many services may follow one leader. A bound, so a stream of made-up
#: names cannot grow the leader's file and its pushes without end.
MAX_FOLLOWERS = 16


# ── portal:// ────────────────────────────────────────────────────────────────

SCHEME = "portal://"
_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class PeerError(Exception):
    """A portal:// address that names no running service."""


def resolve(url: str) -> str:
    """`portal://<service>[:<project>]/<path>` -> `http://127.0.0.1:<port>/<path>`.

    The port is read from the portal's `<PORTAL_DATA_ROOT>/<service>/.port` per
    call, so a restart on either side needs nothing re-registered. Any other
    URL comes back as it is.
    """
    if not url.lower().startswith(SCHEME):
        return url
    address, sep, path = url[len(SCHEME):].partition("/")
    name, _, project = address.partition(":")
    if not _NAME.match(name) or (project and not _NAME.match(project)):
        raise PeerError(f"'{address}' is not a portal service name")
    root = os.environ.get("PORTAL_DATA_ROOT")
    if not root:
        raise PeerError("portal:// needs PORTAL_DATA_ROOT (set when the portal starts a service)")
    where = Path(root) / name / ("projects/" + project if project else "")
    try:
        port = int((where / ".port").read_text().strip())
    except (OSError, ValueError):
        raise PeerError(f"'{address}' is not running") from None
    try:
        pid = int((where / ".pid").read_text().strip())
        if not 1 < pid < 2 ** 31:          # 0 / -1 / an overflow would signal a group or everyone
            raise ValueError(pid)
        os.kill(pid, 0)
    except (OSError, ValueError) as err:
        if not isinstance(err, PermissionError) and (where / ".pid").exists():
            raise PeerError(f"'{address}' is not running (its process is gone)") from None
    return f"http://127.0.0.1:{port}/{path}" if sep else f"http://127.0.0.1:{port}"


def peers(me: str = "") -> list[str]:
    """Running portal services, other than `me`, that answer `GET /api/run/link`:
    the names Attach can follow. Read from the `.port` files, probed side by side."""
    root = os.environ.get("PORTAL_DATA_ROOT")
    if not root:
        return []
    names = sorted(d.name for d in Path(root).iterdir()
                   if d.name != me and _NAME.match(d.name) and (d / ".port").is_file())

    def answers(name: str) -> bool:
        try:
            urllib.request.urlopen(resolve(f"portal://{name}/api/run/link"), timeout=1.0).close()
            return True
        except Exception:
            return False

    with ThreadPoolExecutor(8) as pool:
        return [n for n, ok in zip(names, pool.map(answers, names)) if ok]


def _call(url: str, body: dict | None = None) -> Any:
    request = urllib.request.Request(
        resolve(url),
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="GET" if body is None else "POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        return json.loads(answer.read() or b"null")


# ── the run link ─────────────────────────────────────────────────────────────

class RunLink:
    """One service's end of attach: who follows it, and whom it follows.

    state     -- the service's run, as `GET /api/run` answers it
    on_event  -- called on the leader's event: (event, payload) -> your own run
                 (or None); payload has run, at, from
    on_linked -- called on the leader side with (follower, its reply) after each
                 push, so the leader's history can link to the follower's run
    """

    def __init__(
        self,
        store: Path,
        state: Callable[[], dict],
        on_event: Callable[[str, dict], Any],
        on_linked: Callable[[str, dict], None] | None = None,
        me: str | None = None,
    ):
        self.file = Path(store) / "run_link.json"
        self.state, self.on_event, self.on_linked = state, on_event, on_linked
        self.me = me or os.environ.get("PORTAL_SERVICE", "")
        self._lock = threading.Lock()

    # The file: {"followers": {name: {token, error, at}}, "leader": {service, token, error},
    #            "pending": {service, token}}  -- pending only while an attach is being confirmed
    def _read(self) -> dict:
        try:
            data = json.loads(self.file.read_text())
        except (OSError, ValueError):
            data = {}
        data.setdefault("followers", {})
        data.setdefault("leader", None)
        return data

    def _write(self, data: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        # 0600: the tokens in it are what lets a leader start this service's runs.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(json.dumps(data, indent=2) + "\n")
        os.chmod(tmp, 0o600)
        tmp.replace(self.file)

    def view(self) -> dict:
        """For the Settings tab: whom this follows, who follows this, and what failed."""
        data = self._read()
        leader = data["leader"] and {k: v for k, v in data["leader"].items() if k != "token"}
        followers = {name: {k: v for k, v in f.items() if k != "token"} for name, f in data["followers"].items()}
        return {"me": self.me, "leader": leader, "followers": followers}

    # ── follower side ──
    def attach(self, leader: str) -> dict:
        """Follow `leader`: subscribe, then catch up with a run already going."""
        if not _NAME.match(leader) or leader == self.me:
            raise ValueError(f"cannot attach to '{leader}'")
        token = secrets.token_urlsafe(24)
        # Written before asking: the leader calls back /api/run/verify to check
        # that this service really asked, and this is what that check reads.
        self._set_pending({"service": leader, "token": token})
        try:
            _call(f"portal://{leader}/api/run/subscribe", {"service": self.me, "token": token})
        finally:
            self._set_pending(None)
        with self._lock:
            data = self._read()
            data["leader"] = {"service": leader, "token": token, "error": None}
            self._write(data)
        self.catch_up()
        return self.view()

    def _set_pending(self, pending: dict | None) -> None:
        with self._lock:
            data = self._read()
            data["pending"] = pending
            self._write(data)

    def _asked(self, leader: str, token: str) -> bool:
        """Did this service ask `leader` to push to it with `token`? (its /verify)"""
        data = self._read()
        return any(
            ask and ask.get("service") == leader and secrets.compare_digest(str(ask.get("token", "")), token)
            for ask in (data["leader"], data.get("pending"))
        )

    def detach(self) -> dict:
        with self._lock:
            data = self._read()
            leader, data["leader"] = data["leader"], None
            self._write(data)
        if leader:
            try:
                _call(f"portal://{leader['service']}/api/run/subscribe",
                      {"service": self.me, "token": leader["token"], "off": True})
            except Exception as err:  # noqa: BLE001 -- the leader being down does not stop a detach
                log.info("detach: %s did not answer (%s)", leader["service"], err)
        return self.view()

    def catch_up(self) -> None:
        """Read the leader's run once and act as if its last event had come."""
        leader = self._read()["leader"]
        if not leader:
            return
        try:
            theirs = _call(f"portal://{leader['service']}/api/run")
            # Re-subscribing is harmless and repairs a leader that lost its file.
            _call(f"portal://{leader['service']}/api/run/subscribe",
                  {"service": self.me, "token": leader["token"]})
            self._set_leader_error(None)
        except Exception as err:  # noqa: BLE001
            self._set_leader_error(str(err))
            return
        mine = self.state() or {}
        event = "start" if theirs.get("state") == "running" else "stop"
        if event == "start" and mine.get("state") == "running" and mine.get("linked") == _key(leader["service"], theirs):
            return  # already following this very run
        if event == "stop" and mine.get("state") != "running":
            return
        self.on_event(event, {"run": theirs.get("run"), "at": theirs.get("started") or theirs.get("stopped"),
                              "from": leader["service"], "key": _key(leader["service"], theirs)})

    def _set_leader_error(self, error: str | None) -> None:
        with self._lock:
            data = self._read()
            if data["leader"]:
                data["leader"]["error"] = error
                self._write(data)

    # ── leader side ──
    def announce(self, event: str, run: Any) -> None:
        """Tell every follower, in the background. Call it after your run changed."""
        if event not in EVENTS:
            raise ValueError(event)
        state = self.state() or {}
        payload = {"event": event, "run": run, "at": time.time(), "from": self.me,
                   "key": _key(self.me, state)}
        for name, follower in self._read()["followers"].items():
            threading.Thread(target=self._push, args=(name, follower["token"], payload),
                             name=f"run-push-{name}", daemon=True).start()

    def _push(self, name: str, token: str, payload: dict) -> None:
        error = None
        for wait in (0.0, *RETRIES):
            time.sleep(wait)
            try:
                reply = _call(f"portal://{name}/api/run/event", {**payload, "token": token})
                error = None
                if self.on_linked:
                    self.on_linked(name, reply or {})
                break
            except Exception as err:  # noqa: BLE001
                error = str(err)
        with self._lock:
            data = self._read()
            if name in data["followers"]:
                data["followers"][name].update(error=error, at=time.time())
                self._write(data)
        if error:
            log.warning("run %s for %s not delivered: %s", payload["event"], name, error)

    # ── HTTP ──
    def router(self) -> APIRouter:
        api = APIRouter(prefix="/api/run", tags=["run"])

        @api.get("")
        def run_state() -> dict:
            return self.state()

        @api.get("/link")
        def link() -> dict:
            return self.view()

        @api.get("/peers")
        def run_peers() -> list[str]:
            return peers(self.me)

        @api.post("/subscribe")
        async def subscribe(request: Request) -> dict:
            body = await request.json()
            name, token = str(body.get("service", "")), str(body.get("token", ""))
            if not _NAME.match(name) or len(token) < 16:
                raise HTTPException(400, "service and token are required")
            known = self._read()["followers"].get(name)
            same = bool(known) and secrets.compare_digest(known["token"], token)
            if body.get("off"):
                # Only the follower (who holds the token) can leave.
                if same:
                    with self._lock:
                        data = self._read()
                        data["followers"].pop(name, None)
                        self._write(data)
                return {"ok": True}
            if not same:
                # A new follower, or a new token for one: nobody can sign a
                # service up but that service. Ask it, at its own portal address.
                if not known and len(self._read()["followers"]) >= MAX_FOLLOWERS:
                    raise HTTPException(409, f"{MAX_FOLLOWERS} services follow this one already")
                try:
                    reply = await run_in_threadpool(
                        _call, f"portal://{name}/api/run/verify", {"leader": self.me, "token": token})
                except Exception as err:  # noqa: BLE001 -- not running, not a run service
                    raise HTTPException(403, f"'{name}' did not confirm: {err}") from None
                if not (isinstance(reply, dict) and reply.get("ok") is True):
                    raise HTTPException(403, f"'{name}' did not ask to follow this service")
            with self._lock:
                data = self._read()
                entry = data["followers"].get(name) or {"error": None}
                data["followers"][name] = {**entry, "token": token, "at": time.time()}
                self._write(data)
            return {"ok": True}

        @api.post("/verify")
        async def verify(request: Request) -> dict:
            """The leader's check that this service asked to follow it. Says yes or no, nothing else."""
            body = await request.json()
            return {"ok": self._asked(str(body.get("leader", "")), str(body.get("token", "")))}

        @api.post("/event")
        async def event(request: Request) -> dict:
            body = await request.json()
            leader = self._read()["leader"]
            if (not leader or body.get("from") != leader["service"]
                    or not secrets.compare_digest(str(body.get("token", "")), leader["token"])):
                raise HTTPException(403, "not the service this one follows")
            if body.get("event") not in EVENTS:
                raise HTTPException(400, f"event must be one of {EVENTS}")
            payload = {k: body.get(k) for k in ("run", "at", "from", "key")}
            mine = self.state() or {}
            if body["event"] == "start" and mine.get("state") == "running" and mine.get("linked") == payload["key"]:
                # A retried push that catch-up already acted on: same run, nothing to do.
                return {"run": mine.get("run")}
            return {"run": self.on_event(body["event"], payload)}

        return api


def _key(service: str, state: dict) -> str:
    """One run of one service, the same on both sides of a link."""
    return f"{service}:{state.get('run')}@{state.get('started')}"
