"""The watchdog starts a dead autostart service again — not one stopped by hand,
not while paused, and not forever.

    cd service_manager && .venv/bin/python tests/test_watch.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import autostart  # noqa: E402
from app.adapters import base  # noqa: E402


class Fake:
    """One autostart service whose liveness and start the test controls."""
    def __init__(self):
        self.up, self.starts, self.fail = False, 0, False

    def start(self, name, manifest):
        self.starts += 1
        if self.fail:
            raise RuntimeError("boom")
        self.up = True
        return {"running": True}

    def status(self, name, manifest):
        return {"running": self.up}


class Watch(unittest.TestCase):
    def setUp(self):
        self.f = Fake()
        self.orig = (autostart._targets, autostart.get_adapter)
        autostart._targets = lambda: [("managed:svc", "", {"autostart": True})]
        autostart.get_adapter = lambda m: self.f
        autostart.state.clear()
        base.clear_stopped("managed:svc")
        autostart._pause_file().unlink(missing_ok=True)

    def tearDown(self):
        autostart._targets, autostart.get_adapter = self.orig

    def test_dead_service_is_started_again(self):
        autostart.check_once(now=1000)
        self.assertEqual((self.f.starts, self.f.up), (1, True))
        autostart.check_once(now=1020)                 # up: nothing to do
        self.assertEqual(self.f.starts, 1)

    def test_stopped_by_hand_stays_down(self):
        base.mark_stopped("managed:svc")
        autostart.check_once(now=1000)
        self.assertEqual(self.f.starts, 0)

    def test_paused_for_a_deploy(self):
        autostart._pause_file().parent.mkdir(parents=True, exist_ok=True)
        autostart._pause_file().touch()
        autostart.check_once()
        self.assertEqual(self.f.starts, 0)
        autostart._pause_file().unlink()

    def test_backs_off_then_gives_up(self):
        self.f.fail = True
        t = 1000
        autostart.check_once(now=t)
        autostart.check_once(now=t + 10)               # inside the 30 s backoff
        self.assertEqual(self.f.starts, 1)
        for _ in range(10):
            t += 700                                    # past any backoff
            autostart.check_once(now=t)
        self.assertEqual(self.f.starts, autostart.GIVE_UP)
        self.assertTrue(autostart.state["managed:svc"]["gave_up"])

    def test_crash_loop_counts_even_when_start_succeeds(self):
        t = 1000
        for _ in range(autostart.GIVE_UP + 2):
            self.f.up = False                           # dies again right away
            t += 700
            autostart.check_once(now=t)
        self.assertEqual(self.f.starts, autostart.GIVE_UP)

    def test_stable_again_clears_the_count(self):
        self.f.up = False
        autostart.check_once(now=1000)                  # revived, fails=1
        autostart.check_once(now=1010)                  # up since 1010
        autostart.check_once(now=1010 + autostart.STABLE)
        self.assertEqual(autostart.state["managed:svc"]["fails"], 0)


if __name__ == "__main__":
    unittest.main()
