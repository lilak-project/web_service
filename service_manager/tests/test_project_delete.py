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
        self.assertEqual(info, {"main": True, "new_main": "flows", "synced": False})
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
                         {"main": True, "new_main": "", "synced": False})
        self.assertEqual(c.delete("/api/services/flow/projects/flows", headers=self.h).status_code, 200)
        self.assertNotIn("entry_project", json.loads((D / "flow" / "service.json").read_text()))
        self.assertEqual(c.get("/api/services/flow/projects", headers=self.h).json(), [])
        self.assertEqual(c.get("/api/services", headers=self.h).status_code, 200)
        self.assertEqual(c.get("/api/share-sets", headers=self.h).status_code, 200)
        # A new project becomes the main one by itself.
        self.assertEqual(c.post("/api/services/flow/projects", headers=self.h, json={"name": "next"}).status_code, 201)
        self.assertEqual(c.get("/api/services/flow/projects/next/delete-info", headers=self.h).json()["main"], True)


class Archive(unittest.TestCase):
    """A deleted project goes to the archive, comes back with its grants, and can then go for good;
    a group goes with its projects (and a set group with its set), tokens stay."""
    @classmethod
    def setUpClass(cls):
        for p in ("keep", "gone"):
            (D / "box" / "projects" / p).mkdir(parents=True, exist_ok=True)
        (D / "box" / "projects" / "keep" / "note.md").write_text("hello")
        (D / "box" / "service.json").write_text(json.dumps({"name": "box", "kind": "rack", "entry_project": "gone",
                                                            "capabilities": {"multi_project": True}}))
        with SessionLocal() as db:
            u = models.User(username="mgr", email="m@x.org", password_hash=security.hash_password("pw-12345678"),
                            role="manager", is_active=True, email_verified=True)
            v = models.User(username="ann", email="a@x.org", password_hash=security.hash_password("pw-12345678"),
                            role="user", is_active=True, email_verified=True)
            db.add_all([u, v])
            db.commit()
            db.add(models.ServicePermission(user_id=v.id, service_name="box", project="keep", is_admin=True))
            db.commit()
            cls.h = {"Authorization": f"Bearer {portal_token(u)}"}
            cls.hv = {"Authorization": f"Bearer {portal_token(v)}"}
            cls.ann = v.id

    def grants(self):
        with SessionLocal() as db:
            return [(r.user_id, r.is_admin) for r in db.query(models.ServicePermission).filter_by(service_name="box", project="keep")]

    def test_archive_restore_purge(self):
        r = c.delete("/api/services/box/projects/keep", headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        aid = r.json()["archived"]
        self.assertFalse((D / "box" / "projects" / "keep").exists())
        self.assertEqual(self.grants(), [])
        got = [x for x in c.get("/api/admin/archived-projects", headers=self.h).json() if x["id"] == aid]
        self.assertEqual((got[0]["service"], got[0]["project"], got[0]["grants"]), ("box", "keep", 1))
        self.assertNotIn("_projects", c.get("/api/admin/archived", headers=self.h).text)    # not an archived service
        self.assertEqual(c.get("/api/admin/archived-projects", headers=self.hv).status_code, 403)
        (D / "box" / "projects" / "keep").mkdir()                                             # the name is taken again
        (D / "box" / "projects" / "keep" / "new.md").write_text("new")
        self.assertEqual(c.post(f"/api/admin/archived-projects/box/{aid}/restore", headers=self.h).status_code, 409)
        (D / "box" / "projects" / "keep" / "new.md").unlink()
        (D / "box" / "projects" / "keep").rmdir()
        r = c.post(f"/api/admin/archived-projects/box/{aid}/restore", headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((D / "box" / "projects" / "keep" / "note.md").read_text(), "hello")
        self.assertEqual(self.grants(), [(self.ann, True)])
        aid = c.delete("/api/services/box/projects/keep", headers=self.h).json()["archived"]
        self.assertEqual(c.delete(f"/api/admin/archived-projects/box/{aid}", headers=self.h).status_code, 200)
        self.assertFalse(any(x["id"] == aid for x in c.get("/api/admin/archived-projects", headers=self.h).json()))
        self.assertEqual(c.delete("/api/admin/archived-projects/box/.secret", headers=self.h).status_code, 404)

    def test_archiving_is_never_a_delete_on_the_other_server(self):
        """Release review: the two-way sync's agreed copy (.sync-base/<proj>) stayed behind, so the next
        round read the archived project as deleted here and deleted it on the other server."""
        from app import project_runtime as pr
        from app.routers import sync as sync_router
        (D / "box" / "projects" / "two" / "notes").mkdir(parents=True, exist_ok=True)
        (D / "box" / "projects" / "two" / "notes" / "a.md").write_text("agreed")
        base = D / "box" / ".sync-base" / "two"
        (base / "files").mkdir(parents=True, exist_ok=True)
        (base / "manifest.json").write_text('{"notes/a.md": "x"}')
        aid = c.delete("/api/services/box/projects/two", headers=self.h).json()["archived"]
        self.assertFalse(base.exists())                                   # the base went with it
        self.assertTrue(pr.archived_here("box", "two"))
        # main side: the other server asking for it hears "archived", not "gone"
        old_tok = sync_router._require_sync_token
        sync_router._require_sync_token = lambda *a, **k: None
        try:
            with self.assertRaises(Exception) as e:
                sync_router.sync_manifest("box", "two", 1, None)
            self.assertEqual(getattr(e.exception, "status_code", None), 410)
        finally:
            sync_router._require_sync_token = old_tok
        # sub side: a round skips it — nothing fetched, nothing deleted, nothing made again here
        old_get, old_log = sync_router._get, sync_router._log
        sync_router._log = lambda *a, **k: None
        sync_router._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked the other server"))
        try:
            self.assertEqual(sync_router._two_way_project("j", "http://main", "t", "box", "two"), 0)
            self.assertEqual(sync_router._pull_project("j", "http://main", "t", "box", "two"), 0)
        finally:
            sync_router._get, sync_router._log = old_get, old_log
        self.assertFalse((D / "box" / "projects" / "two").exists())
        # an empty folder where it was (left by an older sync) does not block restoring
        (D / "box" / "projects" / "two" / "notes").mkdir(parents=True)
        self.assertEqual(c.post(f"/api/admin/archived-projects/box/{aid}/restore", headers=self.h).status_code, 200)
        self.assertEqual((D / "box" / "projects" / "two" / "notes" / "a.md").read_text(), "agreed")
        self.assertEqual((base / "manifest.json").read_text(), '{"notes/a.md": "x"}')   # the base came back
        self.assertFalse(pr.archived_here("box", "two"))

    def test_a_set_group_goes_with_its_projects_and_set(self):
        (D / "box" / "projects" / "s1").mkdir(parents=True, exist_ok=True)
        sets = json.loads((P / "share_sets.json").read_text())["sets"] if (P / "share_sets.json").exists() else []
        (P / "share_sets.json").write_text(json.dumps({"sets": sets + [{"id": "zz", "name": "zset", "members": {"box": "s1"}}]}))
        with SessionLocal() as db:
            u = db.query(models.User).filter_by(username="mgr").one()
            db.add(models.McpToken(name="zset-tok", token_hash="h-zset", user_id=u.id, can_write=True,
                                   expires_at=__import__("datetime").datetime(2099, 1, 1), scope="set:zz"))
            db.commit()
        from app.routers import service_groups
        service_groups.sync_set_groups()
        gid = next(g["id"] for g in service_groups._read()["groups"] if g.get("share_set") == "zset")
        plan = c.get(f"/api/admin/service-groups/{gid}/delete-all", headers=self.h).json()
        self.assertEqual((plan["projects"], plan["set"], plan["tokens"]), ([{"service": "box", "project": "s1", "main": False, "synced": False}], "zset", ["zset-tok"]))
        self.assertEqual(c.post(f"/api/admin/service-groups/{gid}/delete-all", headers=self.hv, json={"name": "zset"}).status_code, 403)
        self.assertEqual(c.post(f"/api/admin/service-groups/{gid}/delete-all", headers=self.h, json={"name": "nope"}).status_code, 400)
        r = c.post(f"/api/admin/service-groups/{gid}/delete-all", headers=self.h, json={"name": "zset"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse((D / "box" / "projects" / "s1").exists())
        self.assertFalse(any(s.get("id") == "zz" for s in json.loads((P / "share_sets.json").read_text())["sets"]))
        self.assertFalse(any(g["id"] == gid for g in service_groups._read()["groups"]))
        with SessionLocal() as db:
            self.assertIsNone(db.query(models.McpToken).filter_by(name="zset-tok").one().revoked_at)   # the token stays


if __name__ == "__main__":
    unittest.main()
