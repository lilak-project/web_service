"""What runs by itself: a task asks before it runs, a manager pauses it or takes it off.

    cd service_manager && .venv/bin/python tests/test_autotasks.py
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret", "EMAIL_VERIFY_REQUIRED": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient       # noqa: E402

from app import autotasks, main, mcp_tokens, models, security, senders     # noqa: E402
from app.db import SessionLocal                  # noqa: E402

c = TestClient(main.app)


class AutoTasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = TMP / "data" / "mail"
        d.mkdir(parents=True)
        (d / "service.json").write_text(json.dumps({"kind": "generic", "capabilities": {"auto": [
            {"id": "fetch", "name": {"ko": "메일 가져오기", "en": "Fetch mail"}, "when": {"ko": "2분마다", "en": "every 2 min"}, "to": ["mail"]}]}}))
        cls.mgr = {"Authorization": "Bearer " + c.post("/api/auth/setup", json={"password": "admin-pass-1"}).json()["access_token"]}
        r = c.post("/api/auth/register", json={"username": "plain", "password": "user-pass-1", "email": "plain@x.org"})
        cls.user = {"Authorization": "Bearer " + r.json()["access_token"]}
        with SessionLocal() as db:
            boss = db.query(models.User).filter_by(role="manager").first()
            for n in ("mcp-a", "mcp-b"):
                db.add(models.McpToken(name=n, token_hash=mcp_tokens.digest(n), user_id=boss.id, can_write=False,
                                       expires_at=datetime(2099, 1, 1), scope=""))
            db.commit()

    def task(self, key):
        return next((t for t in c.get("/api/admin/auto", headers=self.mgr).json()["tasks"] if t["key"] == key), None)

    def put(self, key, state, h=None):
        return c.put("/api/admin/auto", headers=h or self.mgr, json={"key": key, "state": state}).status_code

    def ask(self, i="fetch", key=None):
        return c.post("/api/auto/check", json={"id": i}, headers={"X-Portal-Service": "mail", "X-Portal-Service-Key": key or security.service_key("mail")})

    def rpc(self, token, method, **params):
        return c.post("/mcp", headers={"Authorization": f"Bearer {token}"}, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).json()["result"]

    def call(self, token, tool="list_services"):
        r = self.rpc(token, "tools/call", name=tool, arguments={})
        return "" if not r["isError"] else r["content"][0]["text"]

    def make(self, h=None, **b):
        return c.post("/api/admin/auto/task", headers=h or self.mgr, json={"name": "요약", "when": "매일 22시", "client": "mcp-task-x",
                      "tools": ["list_services"], **b})

    def test_a_manager_only(self):
        self.assertEqual(c.get("/api/admin/auto", headers=self.user).status_code, 403)
        self.assertEqual(self.put("portal/tidy", "paused", self.user), 403)
        self.assertEqual(c.get("/api/admin/auto").status_code, 401)

    def test_the_portals_own(self):
        self.assertTrue(autotasks.go("portal/tidy"))
        self.assertEqual(self.put("portal/tidy", "paused"), 200)
        self.assertFalse(autotasks.go("portal/tidy"))
        self.assertEqual(self.put("portal/tidy", "on"), 200)
        self.assertTrue(autotasks.go("portal/tidy"))
        self.assertEqual(self.put("portal/watch", "paused"), 400)            # what keeps services up
        self.assertEqual(self.put("portal/nope", "paused"), 404)
        self.assertEqual(self.put("portal/tidy", "maybe"), 400)
        self.assertFalse(self.task("portal/issues")["set"])                  # nothing linked here

    def test_a_service(self):
        self.assertEqual(self.put("mail/fetch", "paused"), 400)              # it has never asked: a pause would be a lie
        self.assertEqual(self.ask(key="wrong").status_code, 403)
        self.assertEqual(self.ask("other").status_code, 404)
        self.assertEqual(self.ask().json(), {"run": True})
        self.assertEqual(self.put("mail/fetch", "paused"), 200)
        self.assertEqual(self.ask().json(), {"run": False})

    def test_a_task_of_its_own_token(self):
        self.assertEqual(self.make(self.user).status_code, 403)
        self.assertEqual(self.make(tools=[]).status_code, 400)
        self.assertEqual(self.make(tools=["add_note"]).status_code, 400)     # writes, without the right to
        self.assertEqual(self.make(client="mcp-a").status_code, 409)         # an everyday connection is not taken over by name
        r = self.make(kinds=["tags"]).json()
        tok = r["token"]
        key = next(t["key"] for t in r["tasks"] if t["via"] == "mcp-task-x")
        self.assertEqual([t["name"] for t in self.rpc(tok, "tools/list")["tools"]], ["list_services"])
        self.assertEqual(self.call(tok), "")
        self.assertIn("전용", self.call(tok, "search"))
        self.assertTrue(self.task(key)["last"])
        self.assertTrue(senders.allowed(int(key[4:])))
        self.assertEqual(self.put(key, "paused"), 200)
        self.assertIn("끝내세요", self.call(tok))
        self.assertEqual(self.put(key, "off"), 200)
        self.assertIn("끝내세요", self.call(tok))
        self.assertEqual(self.put(key, "on"), 200)
        self.assertEqual(self.call(tok), "")
        self.assertEqual(self.call("mcp-a"), "")                             # a session's own connection is as before
        self.assertNotIn("mcp-task-x", self.rpc("mcp-a", "initialize")["instructions"])
        new = self.make(key=key).json()["token"]                             # a new token: the old one is over
        self.assertEqual(c.post("/mcp", headers={"Authorization": f"Bearer {tok}"}, json={}).status_code, 401)
        self.assertEqual(self.call(new), "")
        self.assertIsNone(self.task(key))
        with SessionLocal() as db:
            t = db.query(models.McpToken).filter_by(token_hash=mcp_tokens.digest(new)).one()
            t.scope = "mail"                                                 # the list says the token's own reach, as it is now
            db.commit()
            self.assertEqual(self.task(f"mcp:{t.id}")["scope"], "mail")
            t.revoked_at = datetime(2020, 1, 1)
            db.commit()
            self.assertTrue(self.task(f"mcp:{t.id}")["gone"])

    def test_b_written_down_first(self):
        f = TMP / "data" / "_portal" / "autotasks.json"
        d = json.loads(f.read_text()) if f.exists() else {}
        row = {"name": "태그", "when": "매일", "to": ["inbox"], "client": "mcp-b", "tools": ["tags"], "existing": True}
        f.write_text(json.dumps({**d, "new:tag": row, "new:no": row}))
        self.assertTrue(self.task("new:tag")["new"])
        self.assertEqual(self.put("new:tag", "paused"), 400)
        self.assertEqual(self.put("new:no", "off"), 200)
        self.assertIsNone(self.task("new:no"))
        self.assertEqual(self.make(key="mcp:abc", client="mcp-c", tools=["tags"]).status_code, 404)
        r = self.make(key="new:tag", client="mcp-b", tools=["tags"]).json()  # the connection it names becomes the task's
        self.assertEqual(r["token"], "")
        self.assertEqual([t["name"] for t in self.rpc("mcp-b", "tools/list")["tools"]], ["tags"])
        self.assertIsNone(self.task("new:tag"))

    def test_c_unreadable_stops(self):
        f = TMP / "data" / "_portal" / "autotasks.json"
        was = f.read_text() if f.exists() else None
        self.assertTrue(autotasks.go("portal/idle"))
        try:
            for bad in ("{broken", "[]", '{"portal/idle": "on"}'):
                f.write_text(bad)
                self.assertFalse(autotasks.go("portal/idle"))
                self.assertFalse(self.ask().json()["run"])
                self.assertEqual(self.call("mcp-a"), autotasks.UNREADABLE)       # a task's token or not: it cannot be told
                self.assertEqual(self.rpc("mcp-a", "initialize")["serverInfo"]["name"] != "", True)
                self.assertEqual(c.get("/api/admin/auto", headers=self.mgr).status_code, 503)
                self.assertEqual(self.put("portal/tidy", "paused"), 503)
                self.assertEqual(f.read_text(), bad)                              # and it is not written over
        finally:
            f.unlink() if was is None else f.write_text(was)
        self.assertTrue(autotasks.go("portal/idle"))


if __name__ == "__main__":
    unittest.main()
