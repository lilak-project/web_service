"""A project with an owner (`.owner` in its folder: chat's agent rooms) is that account's alone, by every way in;
one without is judged as before. And a new chat room is filed in the service's own sidebar group.

    cd service_manager && .venv/bin/python tests/test_owner_rooms.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret", "EMAIL_VERIFY_REQUIRED": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException                              # noqa: E402
from fastapi.testclient import TestClient                      # noqa: E402

from app import main, mcp_tokens, models, permissions, project_runtime, registry, security   # noqa: E402
from app.db import SessionLocal                                # noqa: E402
from app.deps import portal_token                              # noqa: E402
from app.routers import home, project_mgmt, service_groups     # noqa: E402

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
        self.assertIs(CAPS["sync"], False)
        for path in ("manifest", "export", "file?path=.owner"):
            self.assertEqual(c.get(f"/api/sync/chat/projects/mine/{path}", headers=self.h["ann"]).status_code, 404, path)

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
        # Taken out, the note card stays out; a service with no group of its own files nothing.
        d = service_groups._read(); service_groups._find(d, g["id"])["members"].remove("note/chat"); service_groups._write(d)
        service_groups.file_in_own_group("chat", "open", "bob")
        self.assertEqual(set(mine()[0]["members"]), {"chat/open", "chat/mine"})
        before = service_groups._read()
        service_groups.file_in_own_group("note", "chat", "bob")
        self.assertEqual(service_groups._read(), before)


if __name__ == "__main__":
    unittest.main()
