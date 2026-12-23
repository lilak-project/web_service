"""Screen captures are their sender's alone, and a name never reaches outside the account's folder.

    cd service_manager && .venv/bin/python tests/test_captures.py
"""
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

from app import main, mcp_tokens, models, security  # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402

c = TestClient(main.app)
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


class Captures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with SessionLocal() as db:
            mk = lambda n: models.User(username=n, email=f"{n}@x.org", password_hash=security.hash_password("pw-12345678"),
                                       role="user", is_active=True, email_verified=True, email_verified_at=datetime.utcnow())
            ann, bob = mk("ann"), mk("bob")
            db.add_all([ann, bob])
            db.commit()
            far = datetime.utcnow() + timedelta(days=30)
            db.add_all([models.McpToken(name="ann-w", token_hash=mcp_tokens.digest("tok-ann-w"), user_id=ann.id, can_write=True, expires_at=far, scope=""),
                        models.McpToken(name="ann-r", token_hash=mcp_tokens.digest("tok-ann-r"), user_id=ann.id, can_write=False, expires_at=far, scope="")])
            db.commit()
            cls.ann = {"Authorization": f"Bearer {portal_token(ann)}"}
            cls.bob = {"Authorization": f"Bearer {portal_token(bob)}"}

    def test_only_the_sender_sees_a_capture(self):
        r = c.post("/api/captures", content=PNG, headers=self.ann)
        self.assertEqual(r.status_code, 200, r.text)
        name = r.json()["name"]
        self.assertEqual(c.post("/api/captures", content=PNG, params={"name": name}, headers=self.ann).json()["name"],
                         name.replace(".png", "-2.png"))                       # a taken name gets a number
        self.assertEqual(len(c.get("/api/captures", headers=self.ann).json()), 2)
        self.assertEqual(c.get(f"/api/captures/{name}", headers=self.ann).content, PNG)
        self.assertEqual(c.get("/api/captures", headers=self.bob).json(), [])  # someone else: none listed …
        self.assertEqual(c.get(f"/api/captures/{name}", headers=self.bob).status_code, 404)    # … nor shown
        self.assertEqual(c.delete(f"/api/captures/{name}", headers=self.bob).status_code, 404)  # … nor deleted
        self.assertEqual(c.get("/api/captures").status_code, 401)
        for tok in ("tok-ann-w", "tok-ann-r"):                                  # an MCP token, even a write one: no
            h = {"Authorization": f"Bearer {tok}"}
            self.assertEqual(c.post("/api/captures", content=PNG, headers=h).status_code, 401)
            self.assertEqual(c.get("/api/captures", headers=h).status_code, 401)
        self.assertEqual(c.post("/api/captures", content=b"<svg/>", headers=self.ann).status_code, 415)
        self.assertEqual(c.delete(f"/api/captures/{name}", headers=self.ann).json(), {"ok": True})

    def test_a_capture_is_a_line_in_the_takers_own_system_room(self):
        n = c.post("/api/captures", content=PNG, headers=self.ann).json()["name"]
        mine = c.get("/api/chat/messages", params={"room": "system"}, headers=self.ann).json()["messages"]
        m = next(x for x in mine if x["body"] == n)
        self.assertEqual((m["via"], m["run"], m["attachments"][0]["name"], m["attachments"][0]["type"]), ("capture", None, n, "image/png"))
        fid = m["attachments"][0]["id"]
        self.assertEqual(c.get(f"/api/chat/files/{fid}", params={"room": "system"}, headers=self.ann).content, PNG)
        self.assertFalse(any(x["body"] == n for x in c.get("/api/chat/messages", params={"room": "system"}, headers=self.bob).json()["messages"]))
        self.assertEqual(c.get(f"/api/chat/files/{fid}", params={"room": "system"}, headers=self.bob).status_code, 404)
        self.assertFalse(any(x["body"] == n for x in c.get("/api/chat/messages", params={"room": "portal"}, headers=self.ann).json()["messages"]))
        c.delete(f"/api/captures/{n}", headers=self.ann)       # the line stays (cleared in the chat), the file goes
        self.assertEqual(c.get(f"/api/chat/files/{fid}", params={"room": "system"}, headers=self.ann).content, PNG)

    def test_a_capture_for_a_message_attaches_and_leaves_no_system_line(self):
        n = c.post("/api/captures", content=PNG, params={"note": 0}, headers=self.ann).json()["name"]
        sys_lines = c.get("/api/chat/messages", params={"room": "system"}, headers=self.ann).json()["messages"]
        self.assertFalse(any(x["body"] == n for x in sys_lines))
        att = c.post(f"/api/captures/{n}/attach", headers=self.ann).json()
        self.assertEqual((att["name"], att["type"]), (n, "image/png"))
        self.assertEqual(c.post(f"/api/captures/{n}/attach", headers=self.bob).status_code, 404)     # another's: no
        self.assertIn(c.post("/api/captures/..%2Fx.png/attach", headers=self.ann).status_code, (400, 404, 405))
        m = c.post("/api/chat/messages", json={"room": "portal", "body": "look", "attachments": [att]}, headers=self.ann).json()
        self.assertEqual(c.get(f"/api/chat/files/{att['id']}", params={"room": "portal"}, headers=self.ann).content, PNG)
        c.delete(f"/api/chat/messages/{m['id']}", headers=self.ann)
        c.delete(f"/api/captures/{n}", headers=self.ann)

    def test_server_shot_only_for_a_signed_in_page_on_this_machine(self):
        # command-mode s: never without a sign-in, never with an MCP token, and never for a page elsewhere
        # (TestClient's Host "testserver" is not this machine) — there the page takes its own picture.
        self.assertEqual(c.post("/api/captures/shot").status_code, 401)
        self.assertEqual(c.post("/api/captures/shot", headers={"Authorization": "Bearer tok-ann-w"}).status_code, 401)
        self.assertEqual(c.post("/api/captures/shot", headers=self.ann).status_code, 501)

    def test_shot_takes_the_front_browser_window_only(self):
        # The browser window's id from front_window.js; anything else (no browser on screen, an error) is "".
        from unittest import mock
        from app.routers import captures as cap
        for out, want in (("129 Google Chrome\n", "129"), ("", ""), ("execution error: …", "")):
            with mock.patch.object(cap.subprocess, "run", return_value=mock.Mock(stdout=out)):
                self.assertEqual(cap.front_browser_window(), want)
        with mock.patch.object(cap.subprocess, "run", return_value=mock.Mock(stdout="129 10,25,1200,800 Google Chrome\n")):
            self.assertEqual(cap.front_browser_window(bounds=True), ("129", (10, 25, 1200, 800)))

    def test_names_outside_are_refused(self):
        for bad in ("../x.png", "..%2Fx.png", ".hidden.png", "a/b.png", "x.svg", "x..png"):
            self.assertIn(c.post("/api/captures", content=PNG, params={"name": bad}, headers=self.ann).status_code, (400, 404), bad)
        for bad in ("..%5C..%5Cportal.db", "%2Ehidden.png", "x..png"):
            self.assertEqual(c.get(f"/api/captures/{bad}", headers=self.ann).status_code, 400, bad)
        self.assertNotIn(b"SQLite", c.get("/api/captures/..%2F..%2F_portal%2Fportal.db", headers=self.ann).content)
        self.assertFalse((TMP / "data" / "_captures" / "x.png").exists())


if __name__ == "__main__":
    unittest.main()
