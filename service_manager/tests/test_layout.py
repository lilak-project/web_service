"""An account's own sidebar layout (prefs.layout), on a throwaway data root.

    cd service_manager && .venv/bin/python tests/test_layout.py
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

from app import main                          # noqa: E402

c = TestClient(main.app)


class Layout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tok = c.post("/api/auth/setup", json={"password": "admin-pass-1"}).json()["access_token"]
        cls.h = {"Authorization": f"Bearer {tok}"}

    def test_saved_cleaned_and_cleared(self):
        body = {"layout": {"order": ["elog", "#g:m1", "elog"], "junk": 1,
                           "groups": [{"id": "m1", "name": "mine", "members": ["note"], "hidden": 0, "x": 2}, {"name": "no id"}],
                           "hidden": ["nptoy"], "labels": {"elog": " my elog ", "note": "  "}}}
        p = c.put("/api/account/prefs", headers=self.h, json=body).json()["prefs"]["layout"]
        self.assertEqual(p["order"], ["elog", "#g:m1"])                       # deduplicated
        self.assertEqual(p["groups"], [{"id": "m1", "name": "mine", "members": ["note"], "hidden": False}])
        self.assertEqual(p["labels"], {"elog": "my elog"})                    # blanks dropped
        self.assertNotIn("junk", p)
        # The shared groups are not touched by a personal layout.
        self.assertFalse(any(g.get("id") == "m1" for g in c.get("/api/service-groups", headers=self.h).json()))
        p = c.put("/api/account/prefs", headers=self.h, json={"layout": None}).json()["prefs"]
        self.assertNotIn("layout", p)

    def test_zone(self):
        p = c.put("/api/account/prefs", headers=self.h, json={"zone": "America/Chicago"}).json()["prefs"]
        self.assertEqual(p["zone"], "America/Chicago")
        self.assertEqual(c.put("/api/account/prefs", headers=self.h, json={"zone": "Mars/Base"}).status_code, 400)
        self.assertEqual(c.put("/api/account/prefs", headers=self.h, json={"zone": "../etc"}).status_code, 400)
        self.assertNotIn("zone", c.put("/api/account/prefs", headers=self.h, json={"zone": ""}).json()["prefs"])
        z = [{"zone": "Asia/Seoul", "name": "서울"}, {"zone": "America/Chicago", "name": "텍사스", "x": 1}]
        self.assertEqual(c.put("/api/account/prefs", headers=self.h, json={"zones": z}).json()["prefs"]["zones"],
                         [{"zone": "Asia/Seoul", "name": "서울"}, {"zone": "America/Chicago", "name": "텍사스"}])
        self.assertEqual(c.put("/api/account/prefs", headers=self.h, json={"zones": [{"zone": "Nope/X", "name": "x"}]}).status_code, 400)
        self.assertEqual(c.put("/api/account/prefs", headers=self.h, json={"zones": [{"zone": "UTC", "name": ""}]}).status_code, 400)
        self.assertNotIn("zones", c.put("/api/account/prefs", headers=self.h, json={"zones": []}).json()["prefs"])

    def test_which_author_is_me(self):
        put = lambda me: c.put("/api/account/prefs", headers=self.h, json={"me": me})  # noqa: E731
        me = {"proj": "authors", "id": "a1", "names": ["J. Kim", "김"], "emails": ["k@x.org"]}
        self.assertEqual(put({**me, "extra": 1}).json()["prefs"]["me"], me)        # these four only
        for bad in ({**me, "id": ""}, {"proj": "authors"}, {**me, "id": 3}, {**me, "id": "x" * 101}, {**me, "names": "J"},
                    {**me, "names": ["x"] * 21}, {**me, "emails": ["x" * 201]}, {**me, "emails": [1]}, {}):
            self.assertEqual(put(bad).status_code, 400, bad)
        self.assertEqual(c.get("/api/account/prefs", headers=self.h).json()["prefs"]["me"], me)
        self.assertNotIn("me", put(None).json()["prefs"])

    def test_too_big_refused(self):
        r = c.put("/api/account/prefs", headers=self.h, json={"layout": {"order": [f"k{i}" for i in range(3000)]}})
        self.assertEqual(r.status_code, 400)

    def test_cover_backed_up_before_a_big_change(self):
        """Review: "Same as my sidebar" rewrites the cover at once; it copies home.json and
        service_groups.json to data/_backups first."""
        d = TMP / "data" / "_portal"
        d.mkdir(parents=True, exist_ok=True)
        (d / "home.json").write_text('{"order": ["x"]}')
        (d / "service_groups.json").write_text('{"groups": []}')
        r = c.post("/api/admin/home-backup", headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        out = TMP / "data" / r.json()["dir"]
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["home.json", "service_groups.json"])
        self.assertEqual((out / "home.json").read_text(), '{"order": ["x"]}')
        self.assertEqual(c.post("/api/admin/home-backup").status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
