"""Home's dashboard (#56): the MCP connections, what each reaches and which need a look; an ordinary
account sees only its own tokens and what it may enter.

    cd service_manager && .venv/bin/python tests/test_dashboard.py
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret",
                   "EMAIL_VERIFY_REQUIRED": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient     # noqa: E402

from app import main, models, security        # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402

c = TestClient(main.app)
D = TMP / "data"


class Dashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for svc in ("notes", "board"):
            (D / svc / "projects" / "lab").mkdir(parents=True, exist_ok=True)
            (D / svc / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True}}))
        (D / "notes" / "sync.json").write_text(json.dumps({"role": "sub", "main_url": "https://main.example", "two_way": True}))
        (D / "_portal").mkdir(parents=True, exist_ok=True)
        (D / "_portal" / "share_sets.json").write_text(json.dumps({"sets": [
            {"id": "s1", "name": "lab", "members": {"notes": "lab"}}, {"id": "s2", "name": "hidden", "members": {"board": "lab"}}]}))
        with SessionLocal() as db:
            boss = models.User(username="boss", email="b@x.org", password_hash=security.hash_password("pw-12345678"),
                               role="manager", is_active=True, email_verified=True)
            ann = models.User(username="ann", email="a@x.org", password_hash=security.hash_password("pw-12345678"),
                              role="user", is_active=True, email_verified=True)
            db.add_all([boss, ann])
            db.commit()
            db.add(models.ServicePermission(user_id=ann.id, service_name="notes", project="lab"))
            far, soon = datetime(2099, 1, 1), datetime.utcnow() + timedelta(days=3)
            db.add(models.McpToken(name="ann-lab", token_hash="h1", user_id=ann.id, can_write=True, expires_at=far, scope="set:s1"))
            db.add(models.McpToken(name="boss-read", token_hash="h2", user_id=boss.id, can_write=False, expires_at=soon, scope="set:s2"))
            db.add(models.McpToken(name="ann-hidden", token_hash="h3", user_id=ann.id, expires_at=far, scope="set:s2"))
            db.add(models.McpToken(name="gone", token_hash="h4", user_id=boss.id, expires_at=far, scope="set:nope"))
            db.add(models.McpToken(name="old", token_hash="h5", user_id=boss.id, expires_at=datetime(2020, 1, 1), scope=""))
            db.add(models.McpToken(name="revoked", token_hash="h6", user_id=boss.id, expires_at=far, scope="", revoked_at=datetime(2020, 1, 1)))
            db.commit()
            cls.hb = {"Authorization": f"Bearer {portal_token(boss)}"}
            cls.ha = {"Authorization": f"Bearer {portal_token(ann)}"}

    def get(self, h):
        d = c.get("/api/dashboard/mcp", headers=h).json()
        return d, {m["name"]: m for m in d["mcps"]}

    def test_a_manager_sees_every_connection(self):
        d, m = self.get(self.hb)
        self.assertEqual((m["ann-lab"]["group"], m["ann-lab"]["state"], m["ann-lab"]["write"]), ("lab", "ok", True))
        self.assertEqual(m["ann-lab"]["reach"], [{"svc": "notes", "project": "lab"}])
        self.assertEqual((m["boss-read"]["state"], m["boss-read"]["days"]), ("wait", 2))      # runs out within two weeks
        self.assertEqual((m["old"]["state"], m["old"]["expired"], m["old"]["all"]), ("bad", True, True))
        self.assertEqual((m["gone"]["state"], m["gone"]["expired"], m["gone"]["reach"]), ("bad", False, []))  # its set was deleted
        self.assertNotIn("revoked", m)
        self.assertEqual(m["boss-read"]["href"], f"mcp:{m['boss-read']['id']}")
        self.assertEqual((set(d["services"]), d["here"]["all"]), ({"notes", "board"}, 2))

    def test_an_account_sees_its_own(self):
        d, m = self.get(self.ha)
        self.assertEqual(set(m), {"ann-lab", "ann-hidden"})                      # nobody else's token
        self.assertEqual(m["ann-lab"]["href"], "sets")                            # the MCP tab is a manager's
        self.assertEqual((m["ann-hidden"]["reach"], m["ann-hidden"]["group"]), ([], ""))   # a set it may not enter: not even its name
        self.assertNotIn("board", d["services"])
        self.assertEqual(c.get("/api/dashboard/mcp").status_code, 401)


if __name__ == "__main__":
    unittest.main()
