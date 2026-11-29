"""#45: a main project can be deleted (the next one takes over, or none is left),
and its `svc/proj` leaves share sets, groups, home.json and every account's prefs.

    cd service_manager && .venv/bin/python tests/test_project_delete.py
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

from app import main, models, prefs, security  # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402

c = TestClient(main.app)
D = TMP / "data"
P = D / "_portal"


def j(f):
    return json.loads((P / f).read_text())


class Delete(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in ("flows", "lm"):
            (D / "flow" / "projects" / p).mkdir(parents=True, exist_ok=True)
        (D / "flow" / "service.json").write_text(json.dumps({"name": "flow", "kind": "rack", "entry_project": "lm",
                                                             "capabilities": {"multi_project": True, "tags": True}}))
        P.mkdir(parents=True, exist_ok=True)
        (P / "share_sets.json").write_text(json.dumps({"sets": [{"id": "s1", "name": "lm", "members": {"flow": "lm"}}]}))
        (P / "service_groups.json").write_text(json.dumps({"groups": [
            {"id": "g1", "name": "mine", "members": ["flow/lm", "flow/flows", "other"]}]}))
        (P / "home.json").write_text(json.dumps({"order": ["flow/lm", "#g:g1"], "split_cards": ["flow"],
                                                 "hidden_services": ["flow/lm"]}))
        with SessionLocal() as db:
            u = models.User(username="boss", email="b@x.org", password_hash=security.hash_password("pw-12345678"),
                            role="manager", is_active=True, email_verified=True)
            prefs.put(u, entry={"flow": "lm"}, home={"over": {"flow": "lm"}},
                      layout={"order": ["flow/lm", "x"], "groups": [{"id": "a", "members": ["flow/lm"]}],
                              "hidden": [], "labels": {"flow/lm": "L"}, "setOrder": {"g1": ["flow/lm", "flow/flows"]}})
            db.add(u)
            db.commit()
            cls.h = {"Authorization": f"Bearer {portal_token(u)}"}

    def test_main_then_last(self):
        info = c.get("/api/services/flow/projects/lm/delete-info", headers=self.h).json()
        self.assertEqual(info, {"main": True, "new_main": "flows"})
        r = c.delete("/api/services/flow/projects/lm", headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["main"], r.json()["new_main"]), (True, "flows"))
        self.assertEqual(json.loads((D / "flow" / "service.json").read_text())["entry_project"], "flows")
        self.assertEqual(j("share_sets.json")["sets"][0]["members"], {})
        g = next(x for x in j("service_groups.json")["groups"] if x["id"] == "g1")
        self.assertEqual(g["members"], ["flow/flows", "other"])
        h = j("home.json")
        self.assertNotIn("flow/lm", h["order"] + h["hidden_services"])
        with SessionLocal() as db:
            p = prefs.get(db.query(models.User).filter_by(username="boss").one())
        self.assertEqual((p["entry"], p["home"]["over"]), ({}, {}))
        self.assertNotIn("flow/lm", json.dumps(p["layout"]))
        self.assertEqual(p["layout"]["order"], ["x"])

        # The last one, main too: no main left, and the lists still answer.
        self.assertEqual(c.get("/api/services/flow/projects/flows/delete-info", headers=self.h).json(),
                         {"main": True, "new_main": ""})
        self.assertEqual(c.delete("/api/services/flow/projects/flows", headers=self.h).status_code, 200)
        self.assertNotIn("entry_project", json.loads((D / "flow" / "service.json").read_text()))
        self.assertEqual(c.get("/api/services/flow/projects", headers=self.h).json(), [])
        self.assertEqual(c.get("/api/services", headers=self.h).status_code, 200)
        self.assertEqual(c.get("/api/share-sets", headers=self.h).status_code, 200)
        # A new project becomes the main one by itself.
        self.assertEqual(c.post("/api/services/flow/projects", headers=self.h, json={"name": "next"}).status_code, 201)
        self.assertEqual(c.get("/api/services/flow/projects/next/delete-info", headers=self.h).json()["main"], True)


if __name__ == "__main__":
    unittest.main()
