"""A card opens straight into the project marked main (registry.link_project) when the manifest names
no entry_project, and an account's own "open directly" choice of a project that is gone falls back to
that default (atomx 2026-12-12: data_viewer/note/scope showed a list; scope kept "viewer", deleted).

    cd service_manager && .venv/bin/python tests/test_entry_default.py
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

from app import main, models, security        # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402

c = TestClient(main.app)
D = TMP / "data"
RACK = {"kind": "rack", "capabilities": {"multi_project": True, "tags": True}}


class EntryDefault(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for svc, projs in (("scope", ["atomx"]), ("note", ["atomx", "lab"]), ("named", ["a", "b"])):
            for p in projs:
                (D / svc / "projects" / p).mkdir(parents=True, exist_ok=True)
            m = dict(RACK, **({"entry_project": "b"} if svc == "named" else {}))
            (D / svc / "service.json").write_text(json.dumps(m))
        with SessionLocal() as db:
            boss = models.User(username="boss", email="b@x.org", password_hash=security.hash_password("pw-12345678"),
                               role="manager", is_active=True, email_verified=True,
                               preferences_json=json.dumps({"entry": {"scope": "viewer", "note": ""}}))
            db.add(boss)
            db.commit()
            cls.h = {"Authorization": f"Bearer {portal_token(boss)}"}

    def entries(self):
        return {s["name"]: s["entry_project"] for s in c.get("/api/projects", headers=self.h).json()}

    def test_default_is_the_main_project(self):
        e = self.entries()
        self.assertEqual(e["named"], "b")                  # the manifest's entry_project
        self.assertEqual(e["scope"], "atomx")              # a gone choice ("viewer") falls back to main

    def test_an_explicit_list_stays(self):
        self.assertEqual(self.entries()["note"], "")       # "" = the account chose the list: kept

    def test_sidebar_cards_agree(self):
        cards = {s["name"]: s.get("entry_project") for s in c.get("/api/services", headers=self.h).json()
                 if not s.get("project_card")}
        self.assertEqual((cards["scope"], cards["named"]), ("atomx", "b"))


if __name__ == "__main__":
    unittest.main()
