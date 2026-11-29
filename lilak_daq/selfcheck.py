"""Two services on loopback, a temp portal root: attach, push, catch up, detach.

    python selfcheck.py      (from the portal venv)
"""

import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI

root = Path(tempfile.mkdtemp())
os.environ["PORTAL_DATA_ROOT"] = str(root)

from lilak_daq import RunLink, _call, _key as lilak_daq_key  # noqa: E402


def service(name):
    run = {"state": "idle", "run": None, "started": None, "stopped": None}
    seen = []

    def on_event(event, payload):
        seen.append((event, payload))
        if event == "start":
            run.update(state="running", run=str(payload["run"]), started=time.time(), linked=payload["key"])
        else:
            run.update(state="idle", stopped=time.time())
        return run["run"]

    linked = []
    link = RunLink(root / name / "store", lambda: run, on_event, lambda f, r: linked.append((f, r)), me=name)
    app = FastAPI()
    app.include_router(link.router())
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    (root / name).mkdir(exist_ok=True)
    (root / name / ".port").write_text(str(port))
    (root / name / ".pid").write_text(str(os.getpid()))
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return run, link, seen, linked, server


def wait(cond, what):
    for _ in range(100):
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(what)


lead_run, lead, _, lead_linked, _ = service("leader")
fol_run, fol, seen, _, fol_server = service("follower")

# Attach offers the running services that have a run link, not itself, not a plain service.
(root / "plain").mkdir()
(root / "plain" / ".port").write_text("1")
assert _call("portal://follower/api/run/peers") == ["leader"], _call("portal://follower/api/run/peers")

# A run already going when the follower attaches is caught up.
lead_run.update(state="running", run="7", started=1.0)
fol.attach("leader")
assert fol_run["state"] == "running" and fol_run["run"] == "7", fol_run
assert "follower" in lead.view()["followers"] and "token" not in str(lead.view())

# Subscribe cannot be forged: a new token for a known follower, or a name that
# never asked, is checked with that service's /verify and refused.
token_before = lead._read()["followers"]["follower"]["token"]
for forged in ({"service": "follower", "token": "f" * 24}, {"service": "nobody", "token": "n" * 24}):
    try:
        _call("portal://leader/api/run/subscribe", forged)
        raise AssertionError(f"forged subscribe accepted: {forged}")
    except Exception as err:
        assert "403" in str(err), err
assert lead._read()["followers"]["follower"]["token"] == token_before and "nobody" not in lead._read()["followers"]
# The follower re-subscribing with its own token (catch-up) passes untouched.
_call("portal://leader/api/run/subscribe", {"service": "follower", "token": fol._read()["leader"]["token"]})
# A leader that lost its file takes the follower back on catch-up (verified).
lead.file.unlink()
fol.catch_up()
assert "follower" in lead._read()["followers"], "catch-up did not re-subscribe"
# The tokens' file is the owner's alone.
assert (lead.file.stat().st_mode & 0o777) == 0o600 and (fol.file.stat().st_mode & 0o777) == 0o600

# Push: stop, then a new start.
lead_run.update(state="idle", stopped=2.0)
lead.announce("stop", "7")
wait(lambda: fol_run["state"] == "idle", "stop not pushed")
lead_run.update(state="running", run="8", started=3.0)
lead.announce("start", "8")
wait(lambda: fol_run["run"] == "8", "start not pushed")
wait(lambda: ("follower", {"run": "8"}) in lead_linked, "leader did not get the follower's run")

# Catch-up does not restart a run already followed.
n = len(seen)
fol.catch_up()
assert len(seen) == n, "followed run was restarted"

# A late retry of a start already caught up does not open a second run.
lead_follower = lead._read()["followers"]["follower"]
_call("portal://follower/api/run/event", {"event": "start", "run": "8", "from": "leader",
      "key": lilak_daq_key("leader", lead_run), "token": lead_follower["token"]})
assert len(seen) == n, "duplicate start opened a run"

# A forged event (wrong token) is refused.
try:
    _call("portal://follower/api/run/event", {"event": "start", "run": "9", "from": "leader", "token": "x" * 24})
    raise AssertionError("forged event accepted")
except Exception as err:
    assert "403" in str(err), err

# A follower that is down: the push fails and is shown.
import lilak_daq  # noqa: E402
lilak_daq.RETRIES = (0.1,)
(root / "follower" / ".port").write_text("1")
lead.announce("stop", "8")
wait(lambda: lead.view()["followers"]["follower"]["error"], "failed push not shown")

# Detach leaves the leader's list.
(root / "follower" / ".port").write_text(str(fol_server.config.port))
fol.detach()
assert lead.view()["followers"] == {} and fol.view()["leader"] is None
print("ok")
