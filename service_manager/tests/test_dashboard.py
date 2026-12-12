"""Home's dashboard (#56): three columns (host → service → MCP), lines between them, amber/red cards
and the to-do list they make; an ordinary account sees only its own tokens and the sets it may enter.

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
            db.add(models.Report(user_id=ann.id, subject="x", body="y"))
            db.commit()
            cls.hb = {"Authorization": f"Bearer {portal_token(boss)}"}
            cls.ha = {"Authorization": f"Bearer {portal_token(ann)}"}

    def test_a_manager_sees_four_columns_and_what_to_do(self):
        d = c.get("/api/dashboard/links", headers=self.hb).json()
        col = {x["id"]: x["col"] for x in d["cards"]}
        self.assertEqual((col["host:here"], col["host:main.example"], col["svc:notes"], col["mcp:1"]), ("host", "host", "service", "mcp"))
        self.assertEqual(set(col.values()), {"host", "service", "mcp"})          # three columns, no sessions
        ln = {(x["from"], x["to"]): x for x in d["links"]}
        self.assertIn(("host:main.example", "svc:notes"), ln)                     # main → the synced service
        self.assertIn(("svc:notes", "mcp:1"), ln)                                 # a set's service → its token
        self.assertEqual(ln[("svc:board", "mcp:2")]["tone"], "warn")              # an expiring token's lines: amber
        self.assertFalse(ln[("svc:board", "mcp:2")]["dashed"])                    # host → service → MCP: solid
        tone = {x["id"]: x["tone"] for x in d["cards"]}
        self.assertEqual(tone["mcp:2"], "warn")
        keys = [t["key"] for t in d["todos"]]
        self.assertIn("tok_expiring", keys)
        self.assertIn("issues", keys)                                             # an open issue waits on the portal
        here = next(x for x in d["cards"] if x["id"] == "host:here")
        self.assertEqual((here["vkey"], len(here["vargs"])), ("here", 3))         # version · running / all

    def test_quiet_services_fold_into_one_card(self):
        from app.routers import dashboard as dash
        m = dash._Map()
        m.card(dash.HERE, "host", "mac")
        for i in range(9):
            m.link(m.svc(f"s{i}"), m.card(f"mcp:{i % 2}", "mcp", "t"))
        m.svc("note")
        m.card("svc:s0", "service", "s0", tone="bad")
        m.fold()
        ids = {c["id"] for c in m.cards.values() if c["col"] == "service"}
        self.assertEqual(ids, {"svc:s0", "svc:note", dash.REST})                  # the problem and a main one stay
        self.assertEqual(m.cards[dash.REST]["vargs"], ["8"])
        self.assertIn((dash.REST, "mcp:1"), {(x["from"], x["to"]) for x in m.links})
        self.assertEqual(len([x for x in m.links if x["from"] == dash.HERE and x["to"] == dash.REST]), 1)

    def test_an_account_sees_its_own(self):
        d = c.get("/api/dashboard/links", headers=self.ha).json()
        ids = {n["id"] for n in d["cards"]}
        self.assertIn("mcp:1", ids)
        self.assertNotIn("mcp:2", ids)                                            # someone else's token
        self.assertNotIn("svc:board", ids)                                        # a set it may not enter
        self.assertNotIn("host:main.example", ids)                                # server links are a manager's
        self.assertEqual(next(n for n in d["cards"] if n["id"] == "mcp:1")["href"], "sets")  # the MCP tab is a manager's
        hb = {n["id"]: n["href"] for n in c.get("/api/dashboard/links", headers=self.hb).json()["cards"]}
        self.assertEqual(hb["mcp:2"], "mcp:2")
        self.assertEqual(c.get("/api/dashboard/links").status_code, 401)


if __name__ == "__main__":
    unittest.main()
