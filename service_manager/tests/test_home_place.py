"""Where an account's own writes land (prefs `home`, /api/account/home): `/todo`,
the Daily note, an MCP proposal from a token bound to no set.

    cd service_manager && .venv/bin/python tests/test_home_place.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret",
                   "EMAIL_VERIFY_REQUIRED": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient     # noqa: E402

from app import main, models, security         # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402

c = TestClient(main.app)
D = TMP / "data"


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


class HomePlace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # note with three projects, its main one "note"; two sets.
        for p in ("note", "notes-job", "lm"):
            (D / "note" / "projects" / p).mkdir(parents=True, exist_ok=True)
        (D / "note" / "service.json").write_text(json.dumps({"name": "note", "kind": "rack", "entry_project": "note",
                                                             "capabilities": {"multi_project": True, "tags": True}}))
        (D / "_portal").mkdir(parents=True, exist_ok=True)
        (D / "_portal" / "share_sets.json").write_text(json.dumps({"sets": [
            {"id": "aa11", "name": "man", "members": {"note": "note"}},
            {"id": "bb22", "name": "job", "members": {"note": "notes-job"}},
            {"id": "cc33", "name": "flow", "members": {}}]}))
        with SessionLocal() as db:
            u = models.User(username="kim", email="kim@x.org", password_hash=security.hash_password("pw-12345678"),
                            role="user", is_active=True, email_verified=True)
            db.add(u)
            db.commit()
            cls.user = bearer(portal_token(u))

    def home(self, **q):
        return c.get("/api/account/home", headers=self.user, params=q)

    def put(self, home):
        return c.put("/api/account/prefs", headers=self.user, json={"home": home})

    def test_order(self):
        self.assertEqual(self.put(None).status_code, 200)
        # Nothing chosen: the service's main project.
        r = self.home().json()
        self.assertEqual((r["project"], r["set"]), ("note", None))
        self.assertEqual([s["name"] for s in r["sets"]], ["man", "job", "flow"])
        # A set chosen (by name, stored by id): its project.
        self.assertEqual(self.put({"set": "job"}).json()["prefs"]["home"], {"set": "bb22"})
        self.assertEqual(self.home().json()["project"], "notes-job")
        # An override beats the set.
        self.assertEqual(self.put({"set": "bb22", "over": {"note": "lm"}}).status_code, 200)
        self.assertEqual(self.home().json()["project"], "lm")
        # `@set` names a set and nothing else: no override, any case.
        r = self.home(set="MAN").json()
        self.assertEqual((r["project"], r["set"]["name"]), ("note", "man"))
        # A set without that service: no place.
        self.assertEqual(self.home(set="flow").json()["project"], "")
        self.assertEqual(self.home(set="nope").status_code, 404)
        # A set without that service as home: the main project.
        self.put({"set": "flow"})
        self.assertEqual(self.home().json()["project"], "note")

    def test_refuses(self):
        self.assertEqual(self.put({"set": "nope"}).status_code, 400)
        self.assertEqual(self.put({"over": {"note": "ghost"}}).status_code, 400)
        self.assertEqual(self.put({"over": {"note": "../x"}}).status_code, 400)
        self.assertEqual(self.put({"over": {"../note": "note"}}).status_code, 400)
        self.assertEqual(self.home(service="../x").status_code, 400)
        # Empty = no home.
        self.assertNotIn("home", self.put({"set": "", "over": {"note": ""}}).json()["prefs"])

    def test_needs_sign_in(self):
        self.assertEqual(c.get("/api/account/home").status_code, 401)


if __name__ == "__main__":
    unittest.main()
