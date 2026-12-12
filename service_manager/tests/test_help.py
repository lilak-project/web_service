"""Help (#55, #27): guides, release notes and services' HELP.md are listed and read; nothing else is.

    cd service_manager && .venv/bin/python tests/test_help.py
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
from app.routers import help as help_router    # noqa: E402

c = TestClient(main.app)


class Help(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        docs = TMP / "docs"
        (docs / "releases").mkdir(parents=True)
        (docs / "guide.md").write_text("---\ntitle: 포털 사용법\norder: 1\n---\n\n# hi\n")
        (docs / "zeta.md").write_text("no front matter\n")
        (docs / "releases" / "2026-12-01-a.md").write_text("---\ntitle: old\n---\nold")
        (docs / "releases" / "2026-12-11-b.md").write_text("---\ntitle: new\n---\nnew")
        (TMP / "secret.md").write_text("not help")
        help_router.DOCS = docs
        code = TMP / "svc" / "backend"
        code.mkdir(parents=True)
        (TMP / "svc" / "HELP.md").write_text("---\ntitle: box help\n---\nbox")
        d = TMP / "data" / "box"
        d.mkdir(parents=True)
        (d / "service.json").write_text(json.dumps({"kind": "rack", "start": {"cwd": str(code)}}))
        with SessionLocal() as db:
            u = models.User(username="boss", email="b@x.org", password_hash=security.hash_password("pw-12345678"),
                            role="manager", is_active=True, email_verified=True)
            db.add(u)
            db.commit()
            cls.h = {"Authorization": f"Bearer {portal_token(u)}"}

    def test_list_and_read(self):
        got = c.get("/api/help", headers=self.h).json()
        self.assertEqual([(d["kind"], d["title"]) for d in got],
                         [("portal", "포털 사용법"), ("portal", "zeta"), ("release", "new"), ("release", "old"),
                          ("service", "box help")])                 # releases newest first; a service's HELP.md one up from backend/
        doc = c.get("/api/help/doc", params={"id": "portal:guide"}, headers=self.h).json()
        self.assertEqual((doc["title"], doc["body"]), ("포털 사용법", "# hi\n"))   # front matter off the body
        self.assertEqual(c.get("/api/help/doc", params={"id": "release:2026-12-11-b"}, headers=self.h).json()["date"], "2026-12-11")

    def test_only_listed_files(self):
        for bad in ("portal:../secret", "portal:secret", "service:nope", "x"):
            self.assertEqual(c.get("/api/help/doc", params={"id": bad}, headers=self.h).status_code, 404, bad)
        self.assertEqual(c.get("/api/help").status_code, 401)


if __name__ == "__main__":
    unittest.main()
