"""A project unused for the set hours is stopped — only if its backend says it may be, never one the portal
keeps up, and what the portal asks for itself neither counts as use nor wakes it.

    cd service_manager && .venv/bin/python tests/test_idle.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
(TMP / "data" / "_portal").mkdir(parents=True)

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import idle, models, project_runtime as pr  # noqa: E402
from app.main import app  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.routers import inbox as portal, project_mgmt  # noqa: E402

Base.metadata.create_all(engine)
H = 3600
DB = SessionLocal()
ADMIN, PLAIN = (models.User(username=n, role=r, password_hash="x") for n, r in (("a", "manager"), ("b", "user")))
DB.add_all([ADMIN, PLAIN])
DB.commit()


def service(name, projects, **more):
    d = TMP / "data" / name
    for p in projects:
        (d / "projects" / p).mkdir(parents=True, exist_ok=True)
    (d / "service.json").write_text(json.dumps({"kind": "rack", "mode": "managed",
                                                "capabilities": {"multi_project": True}, **more}))


class Idle(unittest.TestCase):
    def setUp(self):
        service("note", ["main", "side"], autostart=["main"])
        service("inbox", ["inbox"])
        service("mail", ["mail"], autostart=True)
        self.up = {"note/main": 1, "note/side": 2, "inbox/inbox": 3, "mail/mail": 4}
        self.says = {1, 2, 4}                       # inbox does not say it may be stopped
        self.kept = (pr.read_port, pr.stop_project, pr.target_base, idle._says_idle, project_mgmt._proxy_guard)
        pr.read_port = lambda s, p: self.up.get(f"{s}/{p}")
        pr.stop_project = lambda s, p: self.up.pop(f"{s}/{p}")
        idle._says_idle = lambda port: port in self.says
        idle.last.clear(), idle.resting.clear()
        idle.set_hours(24)

    def tearDown(self):
        pr.read_port, pr.stop_project, pr.target_base, idle._says_idle, project_mgmt._proxy_guard = self.kept

    def test_only_what_may_rest_is_stopped(self):
        self.assertEqual(idle.check_once(1000), [])                 # first seen now
        self.assertEqual(idle.check_once(1000 + 23 * H), [])
        self.assertEqual(idle.check_once(1000 + 25 * H), ["note/side"])
        self.assertEqual(sorted(self.up), ["inbox/inbox", "mail/mail", "note/main"])
        self.assertIn("note/side", idle.resting)

    def ask(self):
        """Nobody has answered, and there is something it would stop: the card, and how to answer it."""
        idle.settings_store.set(idle.KEY, "")
        idle.could.clear()
        idle.check_once(1000)
        self.assertEqual(idle.check_once(1000 + 9999 * H), [])      # however long: nothing before a yes
        card, = self.cards()
        self.assertEqual({k: card["sections"][0][k] for k in ("hours", "may", "auto", "no")},
                         {"hours": 168, "may": ["note/side"], "auto": ["note/main"], "no": ["inbox/inbox"]})
        return lambda **b: portal.portal_decide(card["id"], b, ADMIN, DB)

    def cards(self):
        return [x for x in portal._waiting(ADMIN, DB) if x["kind"] == "idle"]

    def test_yes(self):
        answer = self.ask()
        for bad in (-1, "24", True, idle.MAX_HOURS + 1):
            self.assertRaises(HTTPException, answer, action="approve", hours=bad)
        answer(action="approve", hours=24)
        self.assertEqual((idle.hours(), self.cards()), (24, []))
        self.assertEqual(idle.check_once(1000 + 25 * H), ["note/side"])

    def test_yes_as_it_is_means_a_week(self):
        self.ask()(action="approve")
        self.assertEqual(idle.check_once(1000 + 167 * H), [])
        self.assertEqual(idle.check_once(1000 + 169 * H), ["note/side"])

    def test_no_stays_off_and_settings_turn_it_on(self):
        self.ask()(action="discard")
        self.assertEqual((idle.check_once(1000 + 9999 * H), self.cards()), ([], []))
        idle.set_hours(24)                                          # a manager's own doing: not asked again
        self.assertEqual((idle.check_once(1000 + 9999 * H), self.cards()), (["note/side"], []))

    def test_only_a_manager_is_asked(self):
        self.ask()
        self.assertEqual([x for x in portal._waiting(PLAIN, DB) if x["kind"] == "idle"], [])

    def test_off_is_off(self):
        idle.set_hours(0)
        idle.check_once(1000)
        self.assertEqual(idle.check_once(1000 + 9999 * H), [])
        self.assertRaises(ValueError, idle.set_hours, -1)

    def test_used_while_asked_stays(self):
        idle.check_once(1000)
        idle._says_idle = lambda port: port == 2 and (idle.used("note", "side") or True)
        self.assertEqual(idle.check_once(1000 + 25 * H), [])

    def test_what_counts_as_use(self):
        woke = []
        def base(s, p):
            woke.append(p)
            raise HTTPException(502, "test")
        pr.target_base, project_mgmt._proxy_guard = base, lambda *a: None
        c = TestClient(app)                          # not entered: no startup, no threads
        idle.resting["note/side"] = 1.0
        self.assertEqual(c.get("/pp/note/side/api/badge").json(), {})
        self.assertEqual((woke, idle.last), ([], {}))               # a badge neither wakes nor counts
        c.get("/pp/note/side/api/notes", headers={idle.SWEEP: "1"})
        self.assertEqual((woke, idle.last), (["side"], {}))         # the sweep wakes, and does not count
        c.get("/pp/note/side/api/notes")
        self.assertIn("note/side", idle.last)
        self.assertNotIn("note/side", idle.resting)


if __name__ == "__main__":
    unittest.main()
