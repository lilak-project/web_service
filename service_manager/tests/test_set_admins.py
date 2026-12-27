"""A share set's admins: a manager, or whoever administers every project of the
set, makes someone admin of all its projects at once (or takes them off).

    cd service_manager && .venv/bin/python tests/test_set_admins.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret",
                   "EMAIL_VERIFY_REQUIRED": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient   # noqa: E402

from app import main, models, registry, security  # noqa: E402
from app.db import SessionLocal               # noqa: E402

c = TestClient(main.app)


def h(tok):
    return {"Authorization": f"Bearer {tok}"}


class SetAdmins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mgr = h(c.post("/api/auth/setup", json={"password": "admin-pass-1"}).json()["access_token"])
        db = SessionLocal()
        ids = {}
        for n in ("pa", "other", "new"):
            u = models.User(username=n, email=f"{n}@x.org", password_hash=security.hash_password(f"pw-{n}-1234"),
                            role="user", is_active=True, email_verified=True)
            db.add(u)
            db.commit()
            ids[n] = u.id
        # pa administers both projects of set "s"; other only one
        for sv in ("note", "authors"):
            db.add(models.ServicePermission(user_id=ids["pa"], service_name=sv, project="p1", is_admin=True))
        db.add(models.ServicePermission(user_id=ids["other"], service_name="note", project="p1", is_admin=True))
        db.commit()
        db.close()
        cls.ids = ids
        registry.write_share_sets([{"id": "s1", "name": "s", "members": {"note": "p1", "authors": "p1"}}])
        login = lambda n: h(c.post("/api/auth/login", json={"username": n, "password": f"pw-{n}-1234"}).json()["access_token"])  # noqa: E731
        cls.pa, cls.other = login("pa"), login("other")

    def test_who_may(self):
        self.assertEqual(c.get("/api/share-sets/admins", params={"set": "s1"}, headers=self.pa).status_code, 200)
        self.assertEqual(c.get("/api/share-sets/admins", params={"set": "s1"}, headers=self.other).status_code, 403)
        self.assertEqual(c.post("/api/share-sets/admins", json={"set": "s1", "user_id": self.ids["new"], "admin": True},
                                headers=self.other).status_code, 403)
        self.assertEqual(c.get("/api/share-sets/admins", params={"set": "nope"}, headers=self.mgr).status_code, 404)

    def test_all_projects_at_once(self):
        r = c.post("/api/share-sets/admins", json={"set": "s", "user_id": self.ids["new"], "admin": True}, headers=self.pa)
        self.assertEqual(r.status_code, 200, r.text)
        row = next(u for u in c.get("/api/share-sets/admins", params={"set": "s1"}, headers=self.mgr).json() if u["username"] == "new")
        self.assertEqual(len(row["admin_scopes"]), 2)
        c.post("/api/share-sets/admins", json={"set": "s1", "user_id": self.ids["new"], "admin": False}, headers=self.mgr)
        db = SessionLocal()
        rows = db.query(models.ServicePermission).filter_by(user_id=self.ids["new"]).all()
        db.close()
        self.assertEqual((len(rows), any(r.is_admin for r in rows)), (2, False))   # off as admin, way in kept


    def test_mcp_tokens_for_a_set_admin(self):
        u = "/api/share-sets/mcp-tokens"
        self.assertEqual(c.get(u, params={"set": "s1"}, headers=self.other).status_code, 403)
        self.assertEqual(c.post(u, json={"set": "s1", "can_write": True}, headers=self.other).status_code, 403)
        r = c.post(u, json={"set": "s1", "can_write": True}, headers=self.pa)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertTrue(r.json()["token"].startswith("lpm_"))
        self.assertEqual(r.json()["client"], "mcp-s")                       # named at once, as the connect line says
        r2 = c.post(u, json={"set": "s1", "can_write": False}, headers=self.pa)
        self.assertEqual(r2.json()["client"], "mcp-s-2")                    # taken: numbered
        from app.routers import mcp
        db = SessionLocal()
        self.assertEqual(mcp.set_client(db, "My Set!/x"), "mcp-my-set-x")
        self.assertEqual(mcp.set_client(db, "!!!"), "mcp-set")
        db.close()
        rows = c.get(u, params={"set": "s"}, headers=self.pa).json()
        self.assertEqual([(t["scope"], t["owner"], t["client"]) for t in rows],
                         [("set:s1", "pa", "mcp-s-2"), ("set:s1", "pa", "mcp-s")])   # bound by id, the issuer's own
        self.assertEqual(c.get("/api/admin/mcp-tokens", headers=self.pa).status_code, 403)  # the whole list stays a manager's
        self.assertEqual(c.delete(f"{u}/{rows[0]['id']}", params={"set": "s1"}, headers=self.other).status_code, 403)
        self.assertEqual(c.delete(f"{u}/{rows[0]['id']}", params={"set": "s1"}, headers=self.pa).status_code, 200)
        self.assertTrue(c.get(u, params={"set": "s1"}, headers=self.mgr).json()[0]["revoked"])
        self.assertEqual(c.post(u, json={"set": "s1"}, headers=self.pa).json()["client"], "mcp-s-2")   # free again

    def test_z_a_sets_group_holds_only_its_own_project_cards(self):
        import json
        from app import config
        from app.routers import service_groups
        for p in ("p1", "p2"):
            (config.DATA_ROOT / "note" / "projects" / p).mkdir(parents=True, exist_ok=True)
        (config.DATA_ROOT / "note" / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True}}))
        registry.write_share_sets([{"id": "s1", "name": "s", "members": {"note": "p1", "authors": "p1"}}])
        service_groups.sync_set_groups()
        grp = lambda: next(g for g in service_groups._read()["groups"] if g.get("share_set_id") == "s1")  # noqa: E731
        # split into one card per project: the set's group takes note/p1, not note/p2 (not the set's)
        r = c.put("/api/admin/home-service", json={"name": "note", "split": True}, headers=self.mgr)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("note/p1", grp()["members"])
        self.assertNotIn("note/p2", grp()["members"])
        # one that slipped in before is let go by the next sync
        d = service_groups._read()
        next(g for g in d["groups"] if g.get("share_set_id") == "s1")["members"].append("note/p2")
        service_groups._write(d)
        service_groups.sync_set_groups()
        self.assertNotIn("note/p2", grp()["members"])
        c.put("/api/admin/home-service", json={"name": "note", "split": False}, headers=self.mgr)

    def test_z_a_one_project_service_joins_a_set_by_empty_project(self):
        import json
        from app import config, mcp_tokens
        from app.routers import home, service_groups
        d = config.DATA_ROOT / "hvx"
        d.mkdir(parents=True, exist_ok=True)
        (d / "service.json").write_text(json.dumps({"kind": "monitor", "capabilities": {}}))
        for p in ("p1",):
            (config.DATA_ROOT / "note" / "projects" / p).mkdir(parents=True, exist_ok=True)
        (config.DATA_ROOT / "note" / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True}}))
        put = lambda m, hidden=None: c.put("/api/share-sets", headers=self.mgr, json={"sets": [  # noqa: E731
            {"id": "s9", "name": "daq", "members": m, **({"hidden": hidden} if hidden is not None else {})}]})
        self.assertEqual(put({"note": "p1", "hvx": "x"}).status_code, 400)          # one project: named by ""
        self.assertEqual(put({"note": "p1", "nope": ""}).status_code, 400)          # not installed
        r = put({"note": "p1", "hvx": ""}, hidden=[])
        self.assertEqual(r.status_code, 200, r.text)
        g = next(x for x in service_groups._read()["groups"] if x.get("share_set_id") == "s9")
        self.assertIn("hvx", g["members"])                                           # its card sits in the set's group
        self.assertEqual(registry.share_for("note", "p1"), {"note": "p1"})          # no tags or links
        self.assertEqual(mcp_tokens.expand("set:s9"), ["note/p1"])                  # nor MCP reach
        put({"note": "p1", "hvx": ""}, hidden=["hvx"])
        self.assertIn("hvx", home.hidden_services())                                # hidden by the set like any member
        put({"note": "p1", "hvx": ""}, hidden=[])
        self.assertNotIn("hvx", home.hidden_services())

    def test_z_a_member_may_take_links_without_tags(self):
        import json
        from unittest import mock
        import fastapi
        import httpx
        from app import config, proxy_util
        caps = {"tnote": {"tags": True}, "tmail": {"links": True}, "tplain": {}}
        for n, cap in caps.items():
            (config.DATA_ROOT / n).mkdir(parents=True, exist_ok=True)
            (config.DATA_ROOT / n / "service.json").write_text(json.dumps({"kind": "app", "capabilities": {"multi_project": True, **cap}}))
        sets = [{"id": "s7", "name": "l", "members": {n: "p" for n in caps}}]
        page = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, html="<head></head>")))
        app = fastapi.FastAPI()

        @app.get("/{name}")
        async def _page(name: str, request: fastapi.Request):
            return await proxy_util.stream_proxy(request, "http://x/", {}, html_base=f"/pp/{name}/p",
                                                  service={"name": name, "project": "p"})
        with mock.patch.object(registry, "share_sets", lambda: (sets, True)), \
                mock.patch.object(proxy_util, "get_client", lambda: page), TestClient(app) as t:
            got = {n: json.loads(t.get(f"/{n}").text.split("__PORTAL_SERVICE__=")[1].split(";")[0]) for n in caps}
        for n in caps:                                                          # every page, mail's own too
            self.assertEqual(got[n]["linkset"], {"tnote": "p", "tmail": "p"}, n)
        self.assertEqual(got["tnote"]["share"], {"tnote": "p"})                 # tags do not pass to it
        self.assertNotIn("share", got["tmail"])
        self.assertEqual(registry.linkset_for("tmail", "elsewhere"), {})

    def test_zz_the_last_admin_stays_unless_a_manager_says(self):
        off = lambda who, uid: c.post("/api/share-sets/admins", json={"set": "s1", "user_id": uid, "admin": False}, headers=who).status_code  # noqa: E731
        self.assertEqual(off(self.pa, self.ids["pa"]), 409)                     # pa is the only one: not even themselves
        c.post("/api/share-sets/admins", json={"set": "s1", "user_id": self.ids["new"], "admin": True}, headers=self.pa)
        self.assertEqual(off(self.pa, self.ids["new"]), 200)                    # another admin remains (pa)
        self.assertEqual(off(self.mgr, self.ids["pa"]), 200)                    # a manager may empty it

    def test_zzz_a_service_a_set_hid_comes_back_when_it_leaves_every_set(self):
        from app.routers import home, project_mgmt
        project_mgmt._hide_joined(["project_manager"])
        d = home._read(); d["hidden_services"].append("byhand"); home._write(d)
        registry.write_share_sets([{"id": "s2", "name": "t", "members": {"project_manager": "p1", "note": "p1"}}])
        project_mgmt._show_left()
        self.assertIn("project_manager", home.hidden_services())                # still in a set
        registry.write_share_sets([{"id": "s2", "name": "t", "members": {"note": "p1"}}])
        project_mgmt._show_left()
        self.assertEqual(home.hidden_services(), {"byhand"})                    # a manager's own hide is not undone

    def test_zzzz_only_the_sets_project_card_is_hidden(self):
        from app import config
        from app.routers import home, project_mgmt, projects
        for p in ("inset", "free"):
            (config.DATA_ROOT / "project_manager" / "projects" / p).mkdir(parents=True, exist_ok=True)
        registry.write_share_sets([{"id": "s3", "name": "u", "members": {"project_manager": "inset"}}])
        project_mgmt._hide_joined(["project_manager"])
        d = home._read(); d["split_cards"] = ["project_manager"]; home._write(d)
        db = SessionLocal()
        mgr = db.query(models.User).filter_by(role="manager").first()
        cards = projects.split_cards([{"name": "project_manager", "multi_project": True, "hidden": True, "label": "p", "labels": None}], mgr, db)
        db.close()
        self.assertEqual({c["project_card"]: c["hidden"] for c in cards}, {"inset": True, "free": False})


if __name__ == "__main__":
    unittest.main(verbosity=2)
