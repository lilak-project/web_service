"""webpages: a static page is shown sandboxed, under a ticket, to whoever may enter it — and nothing
else (2026-12-22).    cd service_manager && .venv/bin/python tests/test_webpages.py
"""
import io
import os
import stat
import sys
import tempfile
import time
import unittest
import unittest.mock
import zipfile
from datetime import datetime
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret",
                   "EMAIL_VERIFY_REQUIRED": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient     # noqa: E402

from app import config, main, models, project_runtime as pr, registry, security  # noqa: E402
from app.db import SessionLocal                # noqa: E402
from app.deps import portal_token              # noqa: E402
from app.routers import store, webpages        # noqa: E402

c = TestClient(main.app)
SVC = "webpages"


def zipped(files: dict, links: dict | None = None) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, data in files.items():
            z.writestr(n, data)
        for n, target in (links or {}).items():
            i = zipfile.ZipInfo(n)
            i.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(i, target)
    return b.getvalue()


def up(page, files, headers, replace=False):
    return c.post(f"/api/webpages/{SVC}/{page}/upload", headers=headers, data={"replace": str(replace).lower()},
                  files=[("files", (n, d)) for n, d in files])


def open_page(page, headers):
    """The card's frame: /pp/… answers a redirect to the ticket address."""
    r = c.get(f"/pp/{SVC}/{page}/", headers=headers, follow_redirects=False)
    return r, (r.headers.get("location") if r.status_code == 302 else None)


class Webpages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        job = "t"
        store._jobs[job] = {"status": "queued", "log": []}
        store._run_install(job, store._entry(SVC))                      # installed as the catalog does it
        assert store._jobs[job]["status"] == "done", store._jobs[job]
        with SessionLocal() as db:
            mk = lambda n, role="user": models.User(username=n, email=f"{n}@x.org", password_hash=security.hash_password("pw-12345678"),
                                                    role=role, is_active=True, email_verified=True, email_verified_at=datetime.utcnow())
            boss, ann, bob, eve = mk("boss", "manager"), mk("ann"), mk("bob"), mk("eve")
            db.add_all([boss, ann, bob, eve])
            db.commit()
            db.add_all([models.ServicePermission(user_id=ann.id, service_name=SVC, project="viewer", is_admin=True),
                        models.ServicePermission(user_id=bob.id, service_name=SVC, project="viewer")])
            db.commit()
            cls.ids = {u.username: u.id for u in (boss, ann, bob, eve)}
            cls.h = {u.username: {"Authorization": f"Bearer {portal_token(u)}"} for u in (boss, ann, bob, eve)}
        html = b"<!doctype html><html><head><title>AToM-X viewer</title></head><body><script src='js/app.js'></script></body></html>"
        r = up("viewer", [("v.zip", zipped({"atomx_viewer/index.html": html, "atomx_viewer/js/app.js": b"1",
                                            "atomx_viewer/data/run.js": b"x" * 1000, "__MACOSX/._x": b""}))], cls.h["boss"])
        assert r.status_code == 201, r.text

    def test_installed_as_one_card_per_page(self):
        m = registry.read_manifest(SVC)
        self.assertEqual((m["mode"], m["kind"]), ("static", "webpages"))
        from app.routers.home import split_cards
        self.assertIn(SVC, split_cards())
        self.assertEqual(pr.get_label(SVC, "viewer"), "AToM-X viewer")            # its <title>
        self.assertEqual([p["running"] for p in pr.list_projects(SVC)], [True])     # nothing to start
        self.assertTrue(pr.start_project(SVC, "viewer")["static"])
        self.assertEqual(webpages.page_number(SVC, "viewer"), 1)                  # numbered in the order made
        cards = c.get("/api/services", headers=self.h["boss"]).json()
        self.assertEqual(next(x["icon"] for x in cards if x.get("project_card") == "viewer"), "box:1")
        self.assertEqual(next(x["look"] for x in cards if x.get("project_card") == "viewer"), "")    # plain

    def test_an_unknown_mode_leaves_out_only_that_service(self):
        registry.write_manifest("odd", {"kind": "generic", "mode": "from-the-future"})
        try:
            r = c.get("/api/services", headers=self.h["boss"])
            self.assertEqual(r.status_code, 200, r.text)
            names = {x["name"] for x in r.json()}
            self.assertIn(SVC, names)
            self.assertNotIn("odd", names)
        finally:
            (registry.service_dir("odd") / "service.json").unlink()
            registry.service_dir("odd").rmdir()

    def test_a_page_opens_sandboxed_under_a_ticket(self):
        r, to = open_page("viewer", self.h["bob"])
        self.assertTrue(to and to.startswith("/pg/") and to.endswith("/"), r.text)
        page = c.get(to)                                                            # no cookie, no header: the ticket
        self.assertEqual(page.status_code, 200, page.text)
        self.assertIn(b"AToM-X viewer", page.content)
        csp = page.headers["content-security-policy"]
        self.assertTrue(csp.startswith("sandbox ") and "allow-scripts" in csp)
        self.assertNotIn("allow-same-origin", csp)                                  # an opaque origin
        self.assertNotIn("allow-top-navigation", csp)
        self.assertNotIn(b"<base", page.content)                                    # nothing injected
        self.assertEqual(c.get(to + "js/app.js").content, b"1")
        self.assertEqual(len(c.get(to + "data/run.js").content), 1000)
        self.assertIn("sandbox", c.get(to + "js/app.js").headers["content-security-policy"])
        self.assertEqual(open_page("viewer", self.h["bob"])[1], to)                 # the same address for a while (cached)

    def test_who_may_open(self):
        self.assertEqual(open_page("viewer", self.h["eve"])[0].status_code, 403)    # no grant
        r, to = open_page("viewer", {})                                             # signed out: no ticket
        self.assertNotIn("/pg/", to or "")
        self.assertNotEqual(r.status_code, 200)
        # A ticket made for eve (as if leaked or forged with the right key) still needs her grant.
        t = webpages.make_ticket(self.ids["eve"], SVC, "viewer")
        self.assertEqual(c.get(f"/pg/{t}/").status_code, 404)
        self.assertEqual(c.get(f"/pg/{webpages.make_ticket(self.ids['bob'], SVC, 'viewer')}/").status_code, 200)

    def test_bad_tickets(self):
        good = webpages.make_ticket(self.ids["bob"], SVC, "viewer")
        body, sig = good.split(".")
        old = webpages.make_ticket(self.ids["bob"], SVC, "viewer", now=time.time() - 3 * webpages.WINDOW)
        forged = webpages._b64(b'[%d,"webpages","viewer",9999999999]' % self.ids["eve"]) + "." + sig
        other = webpages.make_ticket(self.ids["bob"], SVC, "other")
        for t in (old, forged, body + "." + sig[:-2] + "AA", body, "x.y", other):
            self.assertEqual(c.get(f"/pg/{t}/").status_code, 404, t)

    def test_paths_stay_inside(self):
        _, to = open_page("viewer", self.h["bob"])
        d = pr.project_dir(SVC, "viewer")
        (d.parent / "secret.txt").write_text("no")
        (d / "link.txt").symlink_to(d.parent / "secret.txt")
        (d / "linkdir").symlink_to(d.parent)
        for p in ("../secret.txt", "%2e%2e/secret.txt", "js/../../secret.txt", "link.txt", "linkdir/secret.txt",
                  ".name", "js/..%2f..%2fsecret.txt", "..%5csecret.txt"):
            r = c.get(to + p)
            self.assertNotEqual(r.content, b"no", p)        # (a plain ../ is folded by the client, off /pg/ altogether)
        self.assertIsNone(webpages.page_file(d, "../secret.txt"))
        self.assertIsNone(webpages.page_file(d, "link.txt"))

    def test_zip_slip_and_links_are_dropped(self):
        evil = zipped({"index.html": b"<title>e</title>", "../../escape.txt": b"out", "/abs.txt": b"out",
                       "ok/../../../escape2.txt": b"out", "ok.txt": b"in"}, links={"ln": "/etc/passwd"})
        self.assertEqual(up("evil", [("e.zip", evil)], self.h["boss"]).status_code, 201)
        d = pr.project_dir(SVC, "evil")
        self.assertEqual(sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.name not in (".name", ".num")), ["index.html", "ok.txt"])
        for f in config.DATA_ROOT.rglob("escape*"):
            self.fail(f"escaped: {f}")
        self.assertFalse(Path("/abs.txt").exists() and Path("/abs.txt").read_bytes() == b"out")
        # Hidden files are left out (a .port would name a process to stop), and Stop on a page touches no process.
        self.assertEqual(up("dots", [("d.zip", zipped({"index.html": b"x", ".port": b"1", ".pid": b"1", "a/.git/x": b"1"}))], self.h["boss"]).status_code, 201)
        d = pr.project_dir(SVC, "dots")
        self.assertFalse([p for p in d.rglob("*") if p.name in (".port", ".pid", ".git")])
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); s.listen()
            (d / ".port").write_text(str(s.getsockname()[1])); (d / ".pid").write_text(str(__import__("os").getpid()))
            with unittest.mock.patch("os.kill") as kill:
                self.assertFalse(pr.stop_project(SVC, "dots")["stopped"])
            kill.assert_not_called()
        # A dropped folder (its files named by their paths) works the same way.
        r = up("folder", [("f/index.html", b"<title>F</title>"), ("f/../../x.txt", b"out"), ("f/a/b.css", b"b")], self.h["boss"])
        self.assertEqual(r.status_code, 201, r.text)
        self.assertTrue((pr.project_dir(SVC, "folder") / "a" / "b.css").is_file())
        self.assertGreater(webpages.page_number(SVC, "folder"), webpages.page_number(SVC, "evil"))
        self.assertEqual(up("noindex", [("z.zip", zipped({"a.html": b"x"}))], self.h["boss"]).status_code, 400)

    def test_who_may_upload(self):
        self.assertEqual(up("new", [("index.html", b"x")], self.h["ann"]).status_code, 403)       # a new page: managers
        self.assertEqual(up("viewer", [("index.html", b"x")], self.h["bob"], replace=True).status_code, 403)  # a viewer: no
        self.assertEqual(up("viewer", [("index.html", b"<title>v2</title>")], self.h["ann"]).status_code, 409)  # asks first
        self.assertEqual(up("viewer", [("index.html", b"<title>v2</title>")], self.h["ann"], replace=True).status_code, 201)
        self.assertEqual(pr.get_label(SVC, "viewer"), "AToM-X viewer")                # its name stays
        self.assertEqual(webpages.page_number(SVC, "viewer"), 1)                      # … and its number
        backs = list((config.DATA_ROOT / "_backups").glob(f"{SVC}-viewer-*.zip"))
        self.assertTrue(backs and "data/run.js" in zipfile.ZipFile(backs[-1]).namelist())   # the old one kept
        self.assertEqual(c.post(f"/api/webpages/{SVC}/x/upload", files=[("files", ("index.html", b"x"))]).status_code, 401)
        self.assertEqual(c.post(f"/api/webpages/note/x/upload", headers=self.h["boss"], files=[("files", ("index.html", b"x"))]).status_code, 404)

    def test_a_sandboxed_page_does_not_get_the_cookie(self):
        """Its own requests (Origin: null, or cross-site and not a navigation) are not the person's."""
        tok = portal_token(SessionLocal().query(models.User).get(self.ids["bob"]))
        c.cookies.set("lilak_portal_token", tok)
        try:
            self.assertEqual(open_page("viewer", {})[0].status_code, 302)            # the portal's own frame: yes
            for h in ({"Origin": "null"}, {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors"},
                      {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"}):
                r = c.get(f"/pp/{SVC}/viewer/", headers=h, follow_redirects=False)
                self.assertNotEqual(r.status_code, 302, h)
            r = c.get(f"/pp/{SVC}/viewer/", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}, follow_redirects=False)
            self.assertEqual(r.status_code, 302)                                     # a link from an email: still yes
            self.assertEqual(c.get("/api/auth/me", headers={"Origin": "null"}).status_code, 401)   # the API wants the header
        finally:
            c.cookies.clear()


if __name__ == "__main__":
    unittest.main(verbosity=1)
