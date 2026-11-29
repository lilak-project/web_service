"""The LILAK elog endpoint: one POST that answers both of elog's questions.

elog talks to a service through a single URL. Two different bodies arrive on it:

    {"event": "elog_handshake", "elog_url": …}
        -> who we are and what fields we can fill (Discover, once, at registration)

    {"format_id", "format_name", "task_log_id", "run_number", "requested_at", "mode"}
        -> the values themselves (every fill, on a task or on a schedule)

Two rules shape everything below.

**Five seconds.** elog gives up after that (`WEBHOOK_TIMEOUT_SEC`) and turns the
task into a manual one with the error as a comment. `mode` may also be
"realtime", which repeats as often as twice a second. So a reader must be
cheap and must never block on hardware it does not already hold.

**The field list is fixed.** elog builds a log format from `log_fields` at
registration and matches it later by name *and* field signature: declare a
different set and a second format appears rather than the first one changing.
So `log_fields` must come from configuration, never from what is currently
plugged in, connected or selected -- otherwise unplugging a cable forks the
format and last week's entries stop lining up with this week's.

This is the plain-service endpoint (a service elog asks; it never pushes runs).
It used to be copied into each service's `app/elog.py`; each of those now keeps
only its own answer -- the field list and `read()` -- and imports this.
"""

import logging
import socket
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

log = logging.getLogger("elog")

HANDSHAKE = "elog_handshake"

#: A field elog can put on a log format.
#: `type` is one of number_entry | number | text | body | title | tags | level.
#: `metric` (number types only) makes it an Infography variable.
Field = dict[str, Any]


def number(key: str, label: str, unit: str = "", metric: bool = True) -> Field:
    """A numeric field. number_entry is the shape elog normalises to {value,error}."""
    return {"key": key, "label": label, "type": "number_entry", "unit": unit, "metric": metric}


def text(key: str, label: str) -> Field:
    return {"key": key, "label": label, "type": "text"}


def body(label: str = "Summary") -> Field:
    return {"key": "body", "label": label, "type": "body"}


def value(number_value: float | None, error: float = 0.0) -> dict:
    """One number_entry value. None stays None -- a channel that reported
    nothing is not the same as one that reported zero."""
    return {"value": None if number_value is None else float(number_value), "error": error}


def make_router(
    *,
    service_name: str,
    description: str,
    log_fields: list[Field] | Callable[[], Awaitable[list[Field]]],
    read: Callable[[dict], Awaitable[dict]],
    directory: str = "",
    path: str = "/api/elog",
) -> APIRouter:
    """The endpoint. `read(envelope)` returns the `fields` dict for one request.

    `log_fields` is normally a plain list -- a constant, which is what the
    "fixed field list" rule above asks for. It may instead be an async callable
    for a service whose fields come from its own saved configuration (which
    actuators are set up, say). That is still configuration and still stable;
    it just cannot be written down at import time. Such a callable should RAISE
    rather than return a short list when it cannot read that configuration, so
    Discover fails loudly instead of quietly registering half a format.

    Mount this BEFORE any catch-all `/api/{path}` route: FastAPI matches in
    registration order, and the read-only mirrors answer 405 to every POST they
    do not recognise -- including this one.
    """
    router = APIRouter(tags=["elog"])

    @router.post(path, summary="LILAK elog handshake and data request")
    async def elog_endpoint(request: Request):
        try:
            envelope = await request.json()
        except Exception:
            return JSONResponse(status_code=400, content={"detail": "body must be JSON"})
        if not isinstance(envelope, dict):
            return JSONResponse(status_code=400, content={"detail": "body must be a JSON object"})

        event = envelope.get("event")
        if event == HANDSHAKE:
            log.info("elog handshake from %s", envelope.get("elog_url") or "?")
            try:
                fields = log_fields if isinstance(log_fields, list) else await log_fields()
            except Exception as err:
                log.warning("handshake refused: %s", err)
                return JSONResponse(status_code=503, content={"detail": str(err)})
            return {
                "name": service_name,
                "description": description,
                "hostname": socket.gethostname(),
                "directory": directory,
                # A service, not a system: elog asks us, we never push runs at it.
                "is_system": False,
                "log_fields": fields,
            }
        if event:
            # Only the handshake is an event. Anything else is a system-only
            # message (elog_credentials) or a typo, and answering it with
            # readings would be worse than saying so.
            return JSONResponse(
                status_code=400,
                content={"detail": f"unknown event {event!r}; this is a plain service, not a system"},
            )

        fields = await read(envelope)
        return {"fields": fields}

    return router




# ── A SYSTEM: elog also hears from us ─────────────────────────────────────────
#
# A *service* only answers. A *system* owns a run and tells elog when one starts
# and ends, so elog's run number and the DAQ's are the same by construction.
# Registration adds a second event on the same endpoint:
#
#     {"event": "elog_credentials", "elog_url", "elog_token"}  -> stored here
#
# and the system then POSTs `<elog>/api/logs` with that token at each boundary.
#
# **Nothing here may disturb a run.** elog down, slow or not yet registered is
# the ordinary case: a push runs on its own thread and a failure is logged and
# dropped. A DAQ that will not start because a logbook is unreachable would be
# a worse instrument.

import json                                                          # noqa: E402
import threading                                                     # noqa: E402
import urllib.error                                                  # noqa: E402
import urllib.request                                                # noqa: E402
from pathlib import Path                                             # noqa: E402

from . import PeerError, resolve                                     # noqa: E402

CREDENTIALS = "elog_credentials"
#: elog's own log_type map (routes/logs.py): the two boundaries a system pushes.
LOG_TYPE_START = 12
LOG_TYPE_END = 13
#: Long enough for a busy elog, short enough that a stuck one cannot pile up
#: threads across a shift.
PUSH_TIMEOUT = 5.0


def system_handshake(name: str, description: str, directory: str = "") -> dict:
    """The handshake answer of a system. `log_fields` is empty on purpose: a
    system's formats are the run formats elog seeds itself (Init, Start, End,
    Monitoring); declaring more would create a second, unused format."""
    return {
        "name": name,
        "description": description,
        "hostname": socket.gethostname(),
        "directory": directory,
        "is_system": True,
        "log_fields": [],
    }


class ElogLink:
    """One system's link to elog: the address and token elog gave it, and the push.

    The token can post logs as this system, so the file is written 0600.
    """

    def __init__(self, credentials_file: Path, logger: logging.Logger | None = None):
        self.file = Path(credentials_file)
        self.log = logger or log
        self._lock = threading.Lock()

    def load(self) -> dict[str, str]:
        """elog's address and our token, or {} before registration."""
        try:
            data = json.loads(self.file.read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def save(self, elog_url: str, elog_token: str) -> None:
        with self._lock:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"elog_url": elog_url, "elog_token": elog_token}, indent=2) + "\n")
            try:
                self.file.chmod(0o600)
            except OSError:  # pragma: no cover - exotic filesystem
                self.log.warning("could not restrict permissions on %s", self.file)

    def registered(self) -> bool:
        creds = self.load()
        return bool(creds.get("elog_url") and creds.get("elog_token"))

    def take_credentials(self, envelope: dict):
        """The `elog_credentials` event: store them, or say what is missing."""
        elog_url = str(envelope.get("elog_url") or "").strip()
        token = str(envelope.get("elog_token") or "").strip()
        if not elog_url or not token:
            return JSONResponse(status_code=400, content={"detail": "elog_url and elog_token are both required"})
        self.save(elog_url, token)
        self.log.info("elog credentials stored; will push runs to %s", elog_url)
        return {"ok": True}

    def post(self, log_type: int, run_number: Any, title: str, body: str,
             fields: dict | None = None) -> bool:
        """One log into elog, now. Never raises; False when it did not land."""
        creds = self.load()
        url, token = creds.get("elog_url"), creds.get("elog_token")
        if not url or not token:
            self.log.debug("no elog credentials yet; run %s not pushed", run_number)
            return False
        try:
            # Resolved per call: elog is portal-managed too, its port assigned at start.
            target = resolve(url.rstrip("/")) + "/api/logs"
        except PeerError as err:
            self.log.warning("cannot reach elog for run %s: %s", run_number, err)
            return False
        envelope = {"title": title, "body": body, "log_type": log_type,
                    "run_number": run_number, "is_auto": True}
        if fields:
            envelope["format_fields"] = fields
        request = urllib.request.Request(
            target, data=json.dumps(envelope).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=PUSH_TIMEOUT) as answer:
                if answer.status not in (200, 201):
                    self.log.warning("elog answered %s for run %s", answer.status, run_number)
                    return False
        except (urllib.error.URLError, OSError, ValueError) as err:
            self.log.warning("could not push run %s to elog: %s", run_number, err)
            return False
        self.log.info("run %s: %s pushed to elog", run_number,
                      {LOG_TYPE_START: "start", LOG_TYPE_END: "end"}.get(log_type, f"log type {log_type}"))
        return True

    def push(self, log_type: int, run_number: Any, title: str, body: str,
             fields: dict | None = None) -> None:
        """`post`, on its own daemon thread: the caller never waits on elog."""
        threading.Thread(target=self.post, args=(log_type, run_number, title, body, fields),
                         name=f"elog-push-{run_number}", daemon=True).start()
