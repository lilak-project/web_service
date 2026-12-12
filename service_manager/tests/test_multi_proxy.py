"""A multi-project service is never started with no project (lilak_flow, 2026-12-09: a reload framed
`/p/lilak_flow/flows/`, the portal started lilak_flow on its own and it wrote into the code folder's
data/). `/p/<svc>/…` of such a service is sent on to a project; its service-level start is refused.

    cd service_manager && .venv/bin/python tests/test_multi_proxy.py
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
from app.routers import proxy                  # noqa: E402

c = TestClient(main.app)
D = TMP / "data"


class MultiProxy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in ("flows", "lab"):
            (D / "flow" / "projects" / p).mkdir(parents=True, exist_ok=True)
        (D / "flow" / "service.json").write_text(json.dumps({"kind": "rack", "entry_project": "flows",
                                                             "capabilities": {"multi_project": True}}))
        (D / "empty" / "projects").mkdir(parents=True, exist_ok=True)
        (D / "empty" / "service.json").write_text(json.dumps({"kind": "monitor", "capabilities": {"multi_project": True}}))
        with SessionLocal() as db:
            u = models.User(username="boss", email="b@x.org", password_hash=security.hash_password("pw-12345678"),
                            role="manager", is_active=True, email_verified=True)
            db.add(u)
            db.commit()
            cls.h = {"Authorization": f"Bearer {portal_token(u)}"}
        cls.started = []
        cls.real = proxy.get_adapter
        proxy.get_adapter = lambda m: cls.started.append(m) or cls.real(m)

    @classmethod
    def tearDownClass(cls):
        proxy.get_adapter = cls.real

    def go(self, path, method="get"):
        return getattr(c, method)(path, headers=self.h, follow_redirects=False)

    def test_a_project_path_goes_to_that_project(self):
        r = self.go("/p/flow/lab/api/items?x=1")
        self.assertEqual((r.status_code, r.headers["location"]), (307, "/pp/flow/lab/api/items?x=1"))

    def test_anything_else_goes_to_the_main_project(self):
        self.assertEqual(self.go("/p/flow/").headers["location"], "/pp/flow/flows/")
        self.assertEqual(self.go("/p/flow/api/x", "post").headers["location"], "/pp/flow/flows/api/x")

    def test_no_project_no_start(self):
        self.assertEqual(self.go("/p/empty/").status_code, 404)
        self.assertEqual(self.started, [])                    # nothing asked to start the service itself
        self.assertEqual(c.post("/api/projects/flow/start", headers=self.h).status_code, 400)


if __name__ == "__main__":
    unittest.main()
