"""No service port left: said, asked for in the inbox once, and widened only by a manager's yes (app/ports.py).

    cd service_manager && .venv/bin/python tests/test_ports.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret", "EMAIL_VERIFY_REQUIRED": "0",
                   "SERVICE_PORT_START": "8160", "SERVICE_PORT_END": "8161", "PORTAL_PORT": "8025"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient   # noqa: E402

from app import autostart, config, main, ports, registry, settings_store   # noqa: E402
from app.adapters import base   # noqa: E402

c = TestClient(main.app)
base.port_alive = lambda p: False          # what else listens on this machine is not the test's


class Ports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mgr = {"Authorization": "Bearer " + c.post("/api/auth/setup", json={"password": "admin-pass-1"}).json()["access_token"]}
        r = c.post("/api/auth/register", json={"username": "plain", "password": "user-pass-1", "email": "plain@x.org"})
        cls.user = {"Authorization": "Bearer " + r.json()["access_token"]}
        d = config.DATA_ROOT / "svc"
        (d / "projects" / "p1").mkdir(parents=True)
        registry._atomic_write_text(d / "service.json", '{"kind":"svc","mode":"managed","start":{"cmd":"true"},"capabilities":{"multi_project":true}}')

    def setUp(self):
        for i in range(2):                  # both ports of the window held
            f = config.DATA_ROOT / f"held{i}" / ".port"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(str(8160 + i))
        settings_store.set_port_range(8160, 8161)
        settings_store.set(ports.KEY, "")

    def cards(self, who=None):
        return [x for x in c.get("/api/inbox/portal/pending", headers=who or self.mgr).json()["items"] if x["kind"] == "ports"]

    def decide(self, card, act, who=None):
        return c.post(f"/api/inbox/portal/inbox/{card['id']}/decide", headers=who or self.mgr, json={"action": act}).status_code

    def test_said_asked_once_and_widened_by_a_yes(self):
        for _ in range(2):
            r = c.post("/api/services/svc/projects/p1/start", headers=self.mgr)
            self.assertEqual(r.status_code, 503)
            self.assertIn("8199", r.json()["detail"])          # stops short of the test portals' 8200
        r = c.get("/pp/svc/p1/", headers={**self.mgr, "Accept": "text/html"})
        self.assertEqual((r.status_code, "편지함" in r.text), (503, True))
        card, = self.cards()
        self.assertEqual((card["title"], card["from"]), ("8160–8161 → 8160–8199", "svc/p1"))
        self.assertEqual(settings_store.port_range(), (8160, 8161))            # nothing yet
        self.assertEqual((self.cards(self.user), self.decide(card, "approve", self.user)), ([], 409))
        self.assertEqual(self.decide(card, "approve"), 200)
        self.assertEqual((settings_store.port_range(), self.cards()), ((8160, 8199), []))
        self.assertEqual(base.reserve_port(config.DATA_ROOT / "svc/projects/p1/.port"), 8162)
        (config.DATA_ROOT / "svc/projects/p1/.port").unlink()
        self.assertEqual(self.decide(card, "approve"), 409)                    # answered already

    def test_a_no_is_not_asked_again(self):
        ports.ask(1, "x")
        self.assertEqual(self.decide(self.cards()[0], "discard"), 200)
        self.assertEqual((ports.ask(1)["state"], self.cards(), settings_store.port_range()), ("refused", [], (8160, 8161)))

    def test_the_last_few_are_asked_for_before_a_start_fails(self):
        (config.DATA_ROOT / "held1/.port").unlink()
        self.assertEqual(base.reserve_port(config.DATA_ROOT / "held1/.port"), 8161)
        self.assertEqual(len(self.cards()), 1)

    def test_a_request_goes_with_the_window_it_was_for(self):
        ports.ask(1)
        settings_store.set_port_range(8100, 8170)
        self.assertEqual(self.cards(), [])

    def test_how_far(self):
        self.assertEqual(ports._wider(8026, 8075, 1), 8125)
        self.assertEqual(ports._wider(8026, 8075, 60), 8175)
        self.assertEqual(ports._wider(8200, 8229, 1), 8279)
        self.assertEqual((ports._wider(8000, 8020, 1), ports._wider(8100, 8199, 1)), (8024, None))

    def test_another_window_in_the_environment_wins(self):
        settings_store.set_port_range(8100, 8170)
        was = config.SERVICE_PORT_START
        config.SERVICE_PORT_START = 8150             # a test portal started on a copied DB
        try:
            self.assertEqual(settings_store.port_range(), (8150, 8161))
        finally:
            config.SERVICE_PORT_START = was
        self.assertEqual(settings_store.port_range(), (8100, 8170))

    def test_making_a_project_says_it(self):
        r = c.post("/api/services/svc/projects", headers=self.mgr, json={"name": "p2"}).json()
        self.assertEqual((r["name"], r["ports"]["short"], r["ports"]["state"]), ("p2", True, "asked"))
        self.assertEqual(c.get("/api/admin/system/ports/room", headers=self.mgr).json()["free"], 0)
        self.assertEqual(c.get("/api/admin/system/ports/room", headers=self.user).status_code, 403)

    def test_the_watch_does_not_give_up_for_want_of_a_port(self):
        autostart._targets, was = (lambda: [("project:svc/p1", "p1", {"autostart": True})]), autostart._targets
        try:
            for k in range(8):
                autostart.check_once(1000.0 + 100 * k)
        finally:
            autostart._targets = was
        self.assertEqual((autostart.state["project:svc/p1"]["gave_up"], autostart.state["project:svc/p1"]["fails"]), (False, 0))


if __name__ == "__main__":
    unittest.main()
