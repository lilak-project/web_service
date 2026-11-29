"""lilak_portal_auth answers in the page's language (X-Lang / ?lang=), Korean when absent.

    cd service_manager && .venv/bin/python tests/test_portal_auth_lang.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lilak_portal_auth"))

from fastapi import Depends, FastAPI      # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import lilak_portal_auth as pa            # noqa: E402

app = FastAPI()


@app.get("/x")
def x(me: dict = Depends(pa.signed_in)):
    return me


c = TestClient(app)


class Lang(unittest.TestCase):
    def test_refusal_follows_the_header_or_query(self):
        self.assertEqual(c.get("/x").json()["detail"], "로그인이 필요합니다.")
        self.assertEqual(c.get("/x", headers={"X-Lang": "en"}).json()["detail"], "Sign in first.")
        self.assertEqual(c.get("/x?lang=en").json()["detail"], "Sign in first.")

    def test_reach_text_in_both(self):
        self.assertEqual(pa.reach_text("blocked"), "포털에서 막음")
        self.assertEqual(pa.reach_text("blocked", "en"), "blocked by the portal")


if __name__ == "__main__":
    unittest.main()
