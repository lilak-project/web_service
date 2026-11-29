"""Start the portal on its own: a LaunchAgent on a Mac, a systemd user unit on Linux
(system unit and Docker are shown, not changed).

    cd service_manager && .venv/bin/python tests/test_autostart.py
"""
import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402

from app.routers import system  # noqa: E402


class Autostart(unittest.TestCase):
    def setUp(self):
        system.AGENT = TMP / "LaunchAgents" / "com.lilak.portal.plist"
        self.platform = sys.platform

    def tearDown(self):
        sys.platform = self.platform

    def test_on_writes_a_plist_that_runs_run_sh_and_off_removes_it(self):
        sys.platform = "darwin"
        self.assertTrue(system.set_autostart(system.AutostartBody(on=True), None)["on"])
        p = plistlib.loads(system.AGENT.read_bytes())
        self.assertIn(str(system.config.ROOT / "run.sh"), p["ProgramArguments"][-1])
        self.assertTrue(p["RunAtLoad"] and p["KeepAlive"] and p["AbandonProcessGroup"])
        self.assertEqual(p["EnvironmentVariables"]["PORTAL_RELOAD"], "0")
        self.assertFalse(system.set_autostart(system.AutostartBody(on=False), None)["on"])
        self.assertFalse(system.AGENT.exists())

    def test_windows_not_yet(self):
        sys.platform = "win32"
        self.assertFalse(system.get_autostart(None)["available"])
        with self.assertRaises(HTTPException):
            system.set_autostart(system.AutostartBody(on=True), None)


class LinuxAutostart(unittest.TestCase):
    """systemctl/loginctl are recorded, not run."""
    def setUp(self):
        self.platform, self.run = sys.platform, system._run
        sys.platform = "linux"
        self.calls, self.enabled = [], False
        system.USER_UNIT = TMP / "systemd" / "user" / "lilak-portal.service"
        system.SYSTEM_UNIT = TMP / "nope" / "lilak-portal.service"
        system.DOCKERENV = TMP / "nope" / ".dockerenv"

        def fake(*cmd):
            self.calls.append(cmd)
            if cmd[-2:] == ("is-enabled", "lilak-portal"):
                out = "enabled" if self.enabled else "disabled"
            else:
                if "enable" in cmd: self.enabled = True
                if "disable" in cmd: self.enabled = False
                out = ""
            return subprocess.CompletedProcess(cmd, 0, out, "")
        system._run = fake

    def tearDown(self):
        sys.platform, system._run = self.platform, self.run

    def test_user_unit_on_writes_enables_and_lingers_off_only_disables(self):
        st = system.get_autostart(None)
        self.assertEqual((st["mode"], st["managed"], st["on"]), ("user", True, False))
        self.assertTrue(system.set_autostart(system.AutostartBody(on=True), None)["on"])
        unit = system.USER_UNIT.read_text()
        self.assertIn(f"ExecStart=/bin/bash {system.config.ROOT.parent / 'run-native.sh'}", unit)
        self.assertIn("WantedBy=default.target", unit)
        self.assertIn(("systemctl", "--user", "enable", "lilak-portal"), self.calls)
        self.assertTrue(any(c[:2] == ("loginctl", "enable-linger") for c in self.calls))
        self.calls.clear()
        self.assertFalse(system.set_autostart(system.AutostartBody(on=False), None)["on"])
        self.assertIn(("systemctl", "--user", "disable", "lilak-portal"), self.calls)
        self.assertFalse(any(c[0] == "loginctl" for c in self.calls))   # linger stays
        self.assertTrue(system.USER_UNIT.exists())                      # the unit may be running this portal

    def test_system_unit_and_docker_are_shown_not_changed(self):
        system.SYSTEM_UNIT.parent.mkdir(parents=True, exist_ok=True)
        system.SYSTEM_UNIT.write_text("[Unit]\n")
        self.enabled = True
        st = system.get_autostart(None)
        self.assertEqual((st["mode"], st["managed"], st["on"]), ("system", False, True))
        with self.assertRaises(HTTPException):
            system.set_autostart(system.AutostartBody(on=False), None)
        system.DOCKERENV.write_text("")
        self.assertEqual(system.get_autostart(None)["mode"], "docker")
        with self.assertRaises(HTTPException):
            system.set_autostart(system.AutostartBody(on=True), None)
        system.DOCKERENV.unlink(); system.SYSTEM_UNIT.unlink()


if __name__ == "__main__":
    unittest.main()
