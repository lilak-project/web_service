"""#47 phase 2: per-project sizes, cleaning backups into the portal trash (preview → move,
restore, empty), approved outside paths only, managers only. Throwaway data root.

    cd service_manager && .venv/bin/python tests/test_data_clean.py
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

from app import datasize, main, models, security  # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402

c = TestClient(main.app)
D = TMP / "data"
OUT = TMP / "outside"


def put(rel, n):
    f = D / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x" * n)


class Clean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        put("note/projects/a/notes/x.md", 10)
        put("note/projects/a/.trash/old.md", 7)           # cleanable
        put("note/projects/b/notes/y.md", 4)
        put("note/.sync-base/projects/a/x.md", 10)        # kept: two-way sync merges against it
        put("note/store.json.bak-1", 3)                   # cleanable
        put("_deleted/gone/marker", 1)                    # kept: stops a deleted service coming back
        put("_archive/old/service.json", 2)               # kept: archived service
        put("_backups/sync-x.zip", 5)                     # cleanable
        (OUT / "d").mkdir(parents=True)
        (OUT / "d" / "f.root").write_text("x" * 9)
        (D / "_portal").mkdir(parents=True, exist_ok=True)
        (D / "_portal" / "reach.json").write_text(json.dumps({"all": "list", "services": {"flow": {"mode": "list", "paths": [
            {"path": str(OUT), "status": "approved"}, {"path": "/", "status": "blocked"}]}}}))
        with SessionLocal() as db:
            boss = models.User(username="boss", email="b@x.org", password_hash=security.hash_password("pw-12345678"),
                               role="manager", is_active=True, email_verified=True)
            joe = models.User(username="joe", email="j@x.org", password_hash=security.hash_password("pw-12345678"),
                              role="user", is_active=True, email_verified=True)
            db.add_all([boss, joe])
            db.commit()
            cls.h = {"Authorization": f"Bearer {portal_token(boss)}"}
            cls.u = {"Authorization": f"Bearer {portal_token(joe)}"}

    def test_1_projects_and_cleanable(self):
        svc = {s["name"]: s for s in datasize.services(D)}
        projs = {p["name"]: p for p in svc["note"]["projects"]}
        self.assertEqual((projs["a"]["total"], projs["a"]["clean"], projs["b"]["total"]), (17, 7, 4))
        self.assertEqual(svc["note"]["clean"], 10)              # .trash + .bak, not .sync-base
        self.assertEqual((svc["_deleted"]["clean"], svc["_archive"]["clean"], svc["_backups"]["clean"]), (0, 0, 5))

    def test_2_managers_only_and_names(self):
        self.assertEqual(c.get("/api/admin/system/data/clean", params={"service": "note"}, headers=self.u).status_code, 403)
        self.assertEqual(c.get("/api/admin/system/data/trash", headers=self.u).status_code, 403)
        for bad in ("..", "../x", "_deleted", "_archive", "note/x"):
            r = c.get("/api/admin/system/data/clean", params={"service": bad}, headers=self.h)
            self.assertEqual(r.status_code, 400, (bad, r.text))

    def test_3_preview_move_restore_empty(self):
        pv = c.get("/api/admin/system/data/clean", params={"service": "note"}, headers=self.h).json()
        self.assertEqual((pv["count"], pv["total"]), (2, 10))
        r = c.post("/api/admin/system/data/clean", json={"service": "note", "count": 5}, headers=self.h)
        self.assertEqual(r.status_code, 409)                    # not what was shown: nothing moves
        self.assertTrue((D / "note/projects/a/.trash/old.md").exists())
        r = c.post("/api/admin/system/data/clean", json={"service": "note", "count": 2}, headers=self.h).json()
        self.assertEqual((r["moved"], r["total"]), (2, 10))
        self.assertFalse((D / "note/projects/a/.trash/old.md").exists())
        self.assertTrue((D / "note/.sync-base/projects/a/x.md").exists())
        self.assertTrue((D / "note/projects/a/notes/x.md").exists())
        t = c.get("/api/admin/system/data/trash", headers=self.h).json()
        self.assertEqual((len(t["batches"]), t["total"]), (1, 10))
        # back where it came from
        r = c.post("/api/admin/system/data/trash/restore", json={"batch": t["batches"][0]["batch"]}, headers=self.h).json()
        self.assertEqual((r["restored"], r["kept"]), (2, 0))
        self.assertTrue((D / "note/projects/a/.trash/old.md").exists())
        # a project only, then empty the trash (wrong size first)
        c.post("/api/admin/system/data/clean", json={"service": "note", "project": "a", "count": 1}, headers=self.h)
        self.assertTrue((D / "note/store.json.bak-1").exists())  # outside project a: untouched
        self.assertEqual(c.post("/api/admin/system/data/trash/empty", json={"expect": 1}, headers=self.h).status_code, 409)
        r = c.post("/api/admin/system/data/trash/empty", json={"expect": 7}, headers=self.h).json()
        self.assertEqual(r["deleted"], 7)
        self.assertEqual(c.get("/api/admin/system/data/trash", headers=self.h).json()["total"], 0)
        self.assertEqual(c.post("/api/admin/system/data/trash/restore", json={"batch": "../x"}, headers=self.h).status_code, 400)

    def test_4_outside_approved_only(self):
        o = c.get("/api/admin/system/data/outside", headers=self.h).json()
        self.assertEqual([(x["service"], x["path"]) for x in o], [("flow", str(OUT))])   # the blocked one is not listed
        r = c.post("/api/admin/system/data/outside/size", json={"service": "flow", "path": str(OUT)}, headers=self.h).json()
        self.assertEqual((r["total"], r["count"], r["partial"]), (9, 1, False))
        for svc, p in (("flow", "/"), ("flow", str(OUT / "d")), ("other", str(OUT))):
            r = c.post("/api/admin/system/data/outside/size", json={"service": svc, "path": p}, headers=self.h)
            self.assertEqual(r.status_code, 403, (svc, p))
        self.assertEqual(c.get("/api/admin/system/data/outside", headers=self.u).status_code, 403)


if __name__ == "__main__":
    unittest.main(verbosity=1)
