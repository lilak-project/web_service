"""A manager makes an account by hand (POST /api/admin/users): managers only, sign-up's
name rules, reserved names closed except `admin` while nobody has it, a password the
portal accepts, and the new account signs in. Throwaway data root.

    cd service_manager && .venv/bin/python tests/test_admin_create_user.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret",
                   "EMAIL_VERIFY_REQUIRED": "1"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient     # noqa: E402

from app import main, models, security        # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402

c = TestClient(main.app)
PW = "test-pass-123"


def make(h, **kw):
    return c.post("/api/admin/users", json={"password": PW, **kw}, headers=h)


class AdminCreate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with SessionLocal() as db:
            boss = models.User(username="boss", email="b@x.org", password_hash=security.hash_password(PW),
                               role="manager", is_active=True, email_verified=True)
            joe = models.User(username="joe", email="j@x.org", password_hash=security.hash_password(PW),
                              role="user", is_active=True, email_verified=True)
            db.add_all([boss, joe])
            db.commit()
            cls.h = {"Authorization": f"Bearer {portal_token(boss)}"}
            cls.u = {"Authorization": f"Bearer {portal_token(joe)}"}

    def test_1_managers_only(self):
        self.assertEqual(make(self.u, username="sneaky").status_code, 403)
        self.assertEqual(c.post("/api/admin/users", json={"username": "anon", "password": PW}).status_code, 401)

    def test_2_names_and_password(self):
        for bad in ("all", "everyone", "here", "portal", "system", "agent", "x", "a b", "joe", "Boss"):
            self.assertEqual(make(self.h, username=bad).status_code, 400, bad)
        self.assertEqual(make(self.h, username="shorty", password="abc").status_code, 400)
        self.assertEqual(make(self.h, username="r1", role="god").status_code, 400)
        self.assertEqual(make(self.h, username="m1", email="nope").status_code, 400)
        self.assertEqual(make(self.h, username="m2", email="j@x.org").status_code, 400)      # joe's email
        self.assertEqual(make(self.h, username="m3", display_name="joe").status_code, 400)  # reads as joe

    def test_3_made_account_signs_in(self):
        r = make(self.h, username="kim", display_name="Kim", email="kim@x.org", role="manager")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual((r.json()["role"], r.json()["email_verified"]), ("manager", True))
        r = c.post("/api/auth/login", json={"username": "kim", "password": PW})
        self.assertEqual((r.status_code, r.json()["username"]), (200, "kim"), r.text)
        self.assertEqual(make(self.h, username="kim").status_code, 400)                   # taken

    def test_4_admin_only_while_absent(self):
        r = make(self.h, username="admin", role="manager")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(c.post("/api/auth/login", json={"username": "admin", "password": PW}).status_code, 200)
        self.assertEqual(make(self.h, username="admin").status_code, 400)                 # now it exists
        self.assertEqual(make(self.h, username="ADMIN").status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=1)
