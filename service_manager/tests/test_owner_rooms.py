"""A project with an owner (`.owner` in its folder: chat's private rooms) is that account's alone, by every way in;
one without is judged as before. And a new chat room is filed in the service's own sidebar group.

    cd service_manager && .venv/bin/python tests/test_owner_rooms.py
"""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret", "EMAIL_VERIFY_REQUIRED": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException                              # noqa: E402
from fastapi.testclient import TestClient                      # noqa: E402

from app import main, mcp_tokens, models, permissions, project_runtime, registry, security, sync   # noqa: E402
from app.db import SessionLocal                                # noqa: E402
from app.deps import portal_token                              # noqa: E402
from app.routers import home, project_mgmt, service_groups, sync as sync_routes     # noqa: E402

c = TestClient(main.app)
SEED = Path(__file__).resolve().parents[2] / "lilak_rack" / "seed" / "chat" / "service.json"
CAPS = json.loads(SEED.read_text())["capabilities"] if SEED.exists() else \
    {"multi_project": True, "sync": False, "owner_rooms": True, "own_group": {"ko": "대화방", "en": "Chat rooms"}}


def service(name, kind, caps):
    d = registry.service_dir(name)
    (d / "projects").mkdir(parents=True)
    (d / "service.json").write_text(json.dumps({"kind": kind, "mode": "managed", "capabilities": caps}))


class OwnerRooms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c.post("/api/auth/setup", json={"password": "admin-pass-1"})
        service("chat", "rack", CAPS)
        service("note", "note", {"multi_project": True})
        cls.h, cls.u = {}, {}
        with SessionLocal() as db:
            for name, role in (("ann", "manager"), ("bob", "manager"), ("kim", "user"), ("lee", "user")):
                u = models.User(username=name, email=f"{name}@x.org", role=role, is_active=True, email_verified=True,
                                password_hash=security.hash_password("pw-12345678"))
                u.email_verified_at = models.datetime.utcnow()
                db.add(u); db.commit()
                cls.h[name], cls.u[name] = {"Authorization": f"Bearer {portal_token(u)}"}, u.id
            db.add(models.ServicePermission(user_id=cls.u["kim"], service_name="chat", project="", is_admin=True))
            db.commit()
        for p in ("open", "mine"):
            assert c.post("/api/services/chat/projects", headers=cls.h["ann"], json={"name": p}).status_code == 201
            assert c.post("/api/chat/rooms", headers=cls.h["ann"], json={"service": "chat", "project": p}).status_code == 200
        cls.owner = project_runtime.project_dir("chat", "mine") / ".owner"
        cls.owner.write_text("ann")
        cls.mid = c.post("/api/chat/messages", headers=cls.h["ann"], json={"room": "chat/mine", "body": "secret @bob"}).json()["id"]

    def enters(self, who, svc, proj):
        with SessionLocal() as db:
            return permissions.can_enter_project(db, db.get(models.User, self.u[who]), svc, proj)

    def test_no_owner_is_judged_as_before(self):
        for who, may in (("ann", True), ("bob", True), ("kim", True), ("lee", False)):
            self.assertEqual(self.enters(who, "chat", "open"), may, who)
        self.assertTrue(self.enters("bob", "note", "not-there"))        # a manager, a project that is not: as before
        self.assertTrue(self.enters("bob", "chat", ""))                 # the service itself
        rows = {p["name"]: p for p in c.get("/api/services/chat/projects", headers=self.h["lee"]).json()}
        self.assertTrue(rows["open"]["can_request"])
        self.assertFalse(rows["open"]["can_enter"])

    def test_only_the_owner_enters(self):
        for who, may in (("ann", True), ("bob", False), ("kim", False), ("lee", False)):
            self.assertEqual(self.enters(who, "chat", "mine"), may, who)
            row = {p["name"]: p for p in c.get("/api/services/chat/projects", headers=self.h[who]).json()}["mine"]
            self.assertEqual((row["can_enter"], row["can_request"], row["view_only"]), (may, False, False), who)

    def test_chat(self):
        for who in ("bob", "kim"):
            h, room = self.h[who], {"room": "chat/mine"}
            self.assertEqual(c.get("/api/chat/messages", headers=h, params=room).status_code, 403)
            self.assertEqual(c.get("/api/chat/members", headers=h, params=room).status_code, 403)
            self.assertEqual(c.post("/api/chat/messages", headers=h, json={**room, "body": "x"}).status_code, 403)
            self.assertEqual(c.delete(f"/api/chat/messages/{self.mid}", headers=h).status_code, 404)
            self.assertNotIn("chat/mine", [r["key"] for r in c.get("/api/chat/rooms", headers=h).json()])
            self.assertNotIn("chat/mine", c.get("/api/chat/unread", headers=h).json()["rooms"])
        # What _room_admin decides (deleting another's message, @all, `me.admin`): the owner's here, a manager's elsewhere.
        from app.routers import chat
        with SessionLocal() as db:
            for who, room, may in (("ann", "chat/mine", True), ("bob", "chat/mine", False), ("kim", "chat/mine", False),
                                   ("bob", "chat/open", True), ("kim", "chat/open", True), ("lee", "chat/open", False),
                                   ("bob", "portal", True), ("lee", "portal", False)):
                u = db.get(models.User, self.u[who])
                self.assertEqual(chat._room_admin(db, u, room), may, (who, room))
                self.assertEqual(0 in chat._mentions(db, u, room, "@all"), may, (who, room))
        self.assertEqual([m["username"] for m in c.get("/api/chat/members", headers=self.h["ann"], params={"room": "chat/mine"}).json()], ["ann"])

    def test_proxy(self):
        class Req:
            method = "GET"
            cookies: dict = {}
            def __init__(self, h, path): self.headers = {"authorization": h["Authorization"]}; self.url = type("U", (), {"path": path})()
        guard = lambda who, p: project_mgmt._proxy_guard(Req(self.h[who], f"/pp/chat/{p}/"), "chat", p)   # noqa: E731
        self.assertEqual(guard("ann", "mine").username, "ann")
        self.assertEqual(guard("bob", "open").username, "bob")
        with self.assertRaises(HTTPException) as e:
            guard("bob", "mine")
        self.assertEqual(e.exception.status_code, 403)

    def test_mcp_token_of_another_manager(self):
        def read(who, room):
            with SessionLocal() as db:
                tok = mcp_tokens.issue(db, "t", db.get(models.User, self.u[who]), False, 1)
            r = c.post("/mcp", headers={"Authorization": f"Bearer {tok}"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "chat_read", "arguments": {"room": room}}})
            return r.text
        self.assertIn("secret", read("ann", "chat/mine"))
        self.assertNotIn("secret", read("bob", "chat/mine"))

    def test_rooms_do_not_sync(self):
        """Not all at once, and a private one not even by a link of its own (one without an owner may: test_room_sync.py)."""
        from app import sync
        self.assertIs(CAPS["sync"], False)
        self.assertEqual(c.put("/api/admin/services/chat/sync", headers=self.h["ann"], json={"role": "main"}).status_code, 400)
        sync.write("chat", {"role": "main", "token": "t" * 30}, "mine")
        self.addCleanup(sync.write, "chat", {"role": ""}, "mine")
        for path in ("manifest", "export", "file?path=.owner"):
            for token, want in (("t" * 30, 404), ("x" * 30, 401)):
                self.assertEqual(c.get(f"/api/sync/chat/projects/mine/{path}", headers={"Authorization": "Bearer " + token}).status_code, want, path)

    def test_owned_project_does_not_leave(self):
        """note syncs and exports, chat does not: one with an owner is in neither, for anyone but the owner's export."""
        for p in ("shared", "own"):
            d = project_runtime.project_dir("note", p)
            d.mkdir(parents=True)
            (d / "n.md").write_text("text")
        (project_runtime.project_dir("note", "own") / ".owner").write_text("ann")
        m = registry.read_manifest("note")
        registry.write_manifest("note", {**m, "capabilities": {**m["capabilities"], "import_export": True}})

        def zipped(who, url):
            r = c.get(url, headers=self.h[who])
            return {n.split("/")[1] for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist() if n.startswith("projects/")}
        self.assertEqual([c.get(f"/api/services/note/projects/{p}/{w}", headers=self.h[u]).status_code
                          for u, p, w in (("bob", "own", "export"), ("ann", "own", "export"), ("bob", "shared", "export"),
                                          ("bob", "own", "log"))], [403, 200, 200, 403])
        self.assertIn("own", zipped("ann", "/api/projects/note/export"))
        self.assertNotIn("own", zipped("bob", "/api/projects/note/export"))
        self.assertIn("shared", zipped("bob", "/api/projects/note/export"))

        # main, the whole service: neither named nor opened, nor started by a sub
        sync.write("note", {"role": "main", "token": "tok-1", "accept_push": True})
        t = {"Authorization": "Bearer tok-1"}
        self.assertNotIn("own", c.get("/api/sync/note/projects", headers=t).json()["projects"])
        self.assertIn("shared", c.get("/api/sync/note/projects", headers=t).json()["projects"])
        self.assertNotIn("own", c.get("/api/sync/note/stamps", headers=t).json()["stamps"])
        for w in ("manifest", "export", "file?path=n.md"):
            self.assertEqual([c.get(f"/api/sync/note/projects/{p}/{w}", headers=t).status_code for p in ("own", "shared")], [404, 200])
        self.assertEqual(c.put("/api/sync/note/projects/own/file?path=x.md", headers=t, content=b"x").status_code, 404)
        self.assertEqual(c.put("/api/sync/note/projects/own/seed", headers=t, content=b"x").status_code, 404)
        # …nor linked on its own
        self.assertEqual(c.put("/api/admin/services/note/projects/own/sync", headers=self.h["ann"], json={"role": "main"}).status_code, 400)
        self.assertEqual(c.post("/api/sync/note/requests", json={"project": "own"}).status_code, 404)

        # sub, two-way: ours is not sent, main's of the same name does not come in, even over an older link of its own
        moved = []
        with mock.patch.object(sync_routes, "_get", lambda *a, **k: json.dumps({"projects": ["shared", "own"]}).encode()), \
                mock.patch.object(sync_routes, "_two_way_project", lambda j, b, t, s, p, f=False: moved.append(p) or 0), \
                mock.patch.object(sync_routes, "_log", lambda *a: None), mock.patch.object(sync_routes, "_set", lambda *a, **k: None):
            link = {"role": "sub", "main_url": "http://main.test", "token": "t", "two_way": True}
            sync.write("note", link)
            sync_routes._run_pull("j", "note")
            sync.write("note", link, "own")
            sync_routes._run_pull("j", "note", key="own")
        self.assertIn("shared", moved)
        self.assertNotIn("own", moved)
        sync.write("note", {"role": ""}, "own")
        sync.write("note", {"role": ""})

    def test_shut_when_unreadable_or_gone(self):
        self.owner.write_bytes(b"\xff\xfe\xff")
        self.assertFalse(self.enters("ann", "chat", "mine"))
        self.owner.write_text("")
        self.assertFalse(self.enters("ann", "chat", "mine"))
        self.owner.write_text("ann")
        self.assertTrue(self.enters("ann", "chat", "mine"))
        os.utime(self.owner, (1e9, 1e9))                                # written before this ann's account was made
        self.assertFalse(self.enters("ann", "chat", "mine"))
        self.owner.write_text("ann")
        self.assertFalse(permissions.owner_allows(models.User(username="ann", created_at=None), "chat", "mine"))
        self.assertFalse(self.enters("bob", "chat", "gone"))            # its messages would outlive it
        with SessionLocal() as db:
            db.add(models.ChatMessage(room="chat/gone", user_id=self.u["ann"], author_name="ann", body="old")); db.commit()
        self.assertEqual(c.post("/api/services/chat/projects", headers=self.h["bob"], json={"name": "gone"}).status_code, 409)

    def test_asked_in(self):
        """Someone the owner asks in reads and writes the room and changes nothing of it; not asked any more, is out."""
        put = lambda who, **b: c.put("/api/chat/room", headers=self.h[who], json={"room": "chat/mine", **b})   # noqa: E731
        self.assertEqual(put("bob", ask="bob").status_code, 403)
        self.assertEqual(put("ann", ask="nobody").status_code, 400)
        r = put("ann", ask="lee").json()                                 # lee has no grant for chat at all
        self.assertEqual({p["username"]: p["asked"] for p in r["people"]}, {"ann": False, "lee": True})
        self.assertEqual(put("ann", ask="bob").status_code, 200)
        self.assertTrue(self.enters("lee", "chat", "mine"))
        self.assertFalse(self.enters("lee", "chat", "open"))             # that room only
        self.assertEqual(c.post("/api/chat/messages", headers=self.h["lee"], json={"room": "chat/mine", "body": "hi"}).status_code, 200)
        self.assertIn("chat/mine", [x["key"] for x in c.get("/api/chat/rooms", headers=self.h["lee"]).json()])
        for who in ("lee", "bob"):                                       # bob: a manager, still a guest here
            self.assertFalse(c.get("/api/chat/room", headers=self.h[who], params={"room": "chat/mine"}).json()["can_change"])
            self.assertEqual(put(who, ask="kim").status_code, 403)
            self.assertEqual(c.delete(f"/api/chat/messages/{self.mid}", headers=self.h[who]).status_code, 404)
        self.assertEqual(c.get("/api/services/chat/projects/mine/log", headers=self.h["bob"]).status_code, 403)
        f = project_runtime.project_dir("chat", "mine") / ".access.json"
        kept = f.read_text()
        f.write_text(json.dumps({"people": {"lee": "2001-01-01T00:00:00"}}))    # asked before this lee's account was made
        self.assertFalse(self.enters("lee", "chat", "mine"))
        f.write_text("[broken")
        self.assertFalse(self.enters("lee", "chat", "mine"))
        self.assertTrue(self.enters("ann", "chat", "mine"))
        f.write_text(kept)
        put("ann", drop="lee"); put("ann", drop="bob")
        self.assertFalse(self.enters("lee", "chat", "mine"))
        self.assertFalse(self.enters("bob", "chat", "mine"))
        d = project_runtime.project_dir("note", "n1"); d.mkdir(parents=True)     # a service without such rooms: the file is nothing
        (d / ".access.json").write_text(kept)
        self.assertFalse(self.enters("lee", "note", "n1"))

    def test_groups(self):
        for p in ("g1", "g2"):
            project_runtime.project_dir("note", p).mkdir(parents=True)
        sets = c.put("/api/share-sets", headers=self.h["ann"], json={"sets": [{"name": n, "members": {"note": n}} for n in ("g1", "g2")]}).json()["sets"]
        g1, g2 = (s["id"] for s in sets)
        put = lambda who, g: c.put("/api/chat/room", headers=self.h[who], json={"room": "chat/open", "groups": g})   # noqa: E731
        cards = lambda: {g["name"]: [m for m in g["members"] if m.startswith("chat/")] for g in service_groups.all_groups()}   # noqa: E731
        self.assertEqual(put("kim", [g1]).status_code, 403)              # runs the room, may enter nothing of that group
        r = put("ann", [g1, g2, "gone"]).json()
        self.assertEqual([(g["name"], g["reach"]) for g in r["groups"]], [("g1", ["note/g1"]), ("g2", ["note/g2"])])
        self.assertEqual([cards()[n].count("chat/open") for n in ("g1", "g2", "Chat rooms")], [1, 1, 0])   # a card in each
        hd = home._read(); was = list(hd["hidden_services"]); hd["hidden_services"] = ["chat"]; home._write(hd)
        seen = lambda: {s["project_card"]: s["hidden"] for s in c.get("/api/services", headers=self.h["ann"]).json() if s["name"] == "chat"}   # noqa: E731
        self.assertFalse(seen()["open"])                             # in a group: shown there though the service is hidden
        put("ann", [g2]); self.assertEqual([cards()[n].count("chat/open") for n in ("g1", "g2")], [0, 1])
        put("ann", []); self.assertTrue(seen()["open"]); put("ann", [g1, g2])
        hd = home._read(); hd["hidden_services"] = was; home._write(hd)
        made = c.post("/api/chat/rooms/new", headers=self.h["ann"], json={"label": "회의", "here": "note/g1"})
        self.assertEqual(made.status_code, 201, made.text)
        self.assertEqual((made.json()["label"], [g["name"] for g in made.json()["groups"]]), ("회의", ["g1"]))
        self.assertEqual(len(cards()["g1"]), 2)                          # more than one room in a group
        self.assertEqual(c.post("/api/chat/rooms/new", headers=self.h["kim"], json={"label": "x"}).status_code, 403)
        mine = {x["key"]: x for x in c.get("/api/chat/rooms", headers=self.h["kim"]).json()}
        self.assertEqual(mine["chat/open"]["groups"], [])                # a group gives no right, and is not named to who has none
        self.assertFalse(self.enters("kim", "note", "g1"))
        self.assertEqual(c.put("/api/share-sets", headers=self.h["ann"], json={"sets": [{"name": "g1", "members": {"chat": "open"}}]}).status_code, 400)
        put("ann", [])
        self.assertIn("chat/open", cards()["Chat rooms"]); self.assertNotIn("chat/open", cards()["g1"])
        # leave it as the other tests expect it
        import shutil
        key = made.json()["key"]
        shutil.rmtree(project_runtime.project_dir("chat", key.split("/")[1]))
        d = service_groups._read()
        for g in d["groups"]:
            g["members"] = [m for m in g["members"] if m != key]
        service_groups._write(d)

    def test_attachments(self):
        for i in range(41):
            c.post("/api/chat/messages", headers=self.h["ann"], json={"room": "chat/open", "body": "", "attachments": [{"id": f"{i:032x}.png", "name": f"{i}.png", "type": "image/png"}]})
            with SessionLocal() as db:                                   # past the 30-a-minute limit
                db.query(models.ChatMessage).update({"created_at": models.datetime(2026, 1, 1)}); db.commit()
        get = lambda who, **q: c.get("/api/chat/attachments", headers=self.h[who], params={"room": "chat/open", **q})   # noqa: E731
        r = get("ann").json()
        self.assertEqual((len(r["items"]), r["items"][0]["name"]), (40, "40.png"))
        r = get("ann", before=r["more"]).json()
        self.assertEqual(([x["name"] for x in r["items"]], r["more"]), (["0.png"], 0))
        self.assertEqual(get("lee").status_code, 403)

    def test_own_group(self):
        mine = lambda: [g for g in service_groups.all_groups() if g.get("own_of") == "chat"]   # noqa: E731
        self.assertEqual(len(mine()), 1)
        g = mine()[0]
        self.assertEqual(g["labels"]["ko"], "대화방")
        self.assertEqual(set(g["members"]), {"chat/open", "chat/mine", "note/chat"})
        self.assertTrue(project_runtime.project_dir("note", "chat").is_dir())
        self.assertTrue(self.enters("ann", "note", "chat"))              # who made the first room
        self.assertFalse(self.enters("bob", "note", "chat"))
        self.assertLessEqual({"chat", "note"}, set(home._read()["split_cards"]))
        self.assertEqual(home._read()["order"].count(f"#g:{g['id']}"), 1)
        self.assertIn("chat", home._read()["hidden_services"])           # off the cover, once: shown by hand it stays
        hd = home._read(); hd["hidden_services"].remove("chat"); home._write(hd)
        service_groups.file_in_own_group("chat", "open", "ann")
        self.assertNotIn("chat", home._read()["hidden_services"])
        # Taken out, the note card stays out; a service with no group of its own files nothing.
        d = service_groups._read(); service_groups._find(d, g["id"])["members"].remove("note/chat"); service_groups._write(d)
        service_groups.file_in_own_group("chat", "open", "bob")
        self.assertEqual(set(mine()[0]["members"]), {"chat/open", "chat/mine"})
        before = service_groups._read()
        service_groups.file_in_own_group("note", "chat", "bob")
        self.assertEqual(service_groups._read(), before)


if __name__ == "__main__":
    unittest.main()
