"""scripts/rename-services.py: all or nothing, sync set aside, "reports" changed only where it names the service."""
import json, socket, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/rename-services.py"


def put(p, v):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(v if isinstance(v, str) else json.dumps(v, indent=1))


class Rename(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.d = Path(self.tmp.name).resolve()
        put(d / "reports/service.json", {"label": "reports", "entry_project": "reports", "autostart": ["reports"]})
        put(d / "reports/projects/reports/data/_local.json", {"rv": {"reports": {"a": 1}}})
        put(d / "reports/projects/team/data/_local.json", {"reports": []})
        put(d / "reports/sync.json", {"role": "sub"})
        put(d / "reports/sync/team.json", {"role": "sub", "project": "reports"})
        put(d / "reports/.sync-base/team/x.json", {"reports": 1})
        put(d / "_portal/share_sets.json", {"m": {"name": "reports", "services": {"reports": "reports", "note": "note"}}})
        put(d / "_portal/service_groups.json", '[{"name":"reports","items":["reports","reports/team"]}]')
        self.other = {"kind": "reports", "reports": ["reports/2026.pdf"], "tag": "reports", "files": {"reports": 1}}
        put(d / "note/projects/note/data/a.json", self.other)
        put(d / "inbox/projects/inbox/data/b.json", {"links": [
            {"svc": "reports", "proj": "reports", "id": "1"}, {"meta": {}, "proj": "team", "svc": "reports"},
            {"svc": "note", "proj": "reports"}, "reports/team/7", "/pp/reports/reports?item=1", "/pp/reports/team/"]})
        put(d / "note/projects/note/n.md", "see /pp/reports/reports/?item=1 and the reports")
        con = sqlite3.connect(d / "_portal/portal.db")
        con.executescript("""
          create table portal_services(name text); insert into portal_services values('reports');
          create table portal_groups(name text); insert into portal_groups values('reports');
          create table portal_permissions(service_name text, project text);
          insert into portal_permissions values('reports','reports'),('reports','team'),('note','reports');
          create table portal_mcp_tokens(name text, scope text);
          insert into portal_mcp_tokens values('reports','note/note,reports/reports,reports/team,reports');
          create table users(username text, preferences_json text);
          insert into users values('reports','["reports/reports","reports"]');""")
        con.commit(); con.close()

    def run_it(self, *a):
        return subprocess.run([sys.executable, str(SCRIPT), "--data", str(self.d), "--portal-port", "0", *a], capture_output=True, text=True)

    def all_bytes(self):
        return {str(p.relative_to(self.d)): p.read_bytes() for p in self.d.rglob("*") if p.is_file()}

    def rows(self, q):
        con = sqlite3.connect(self.d / "_portal/portal.db")
        try:
            return con.execute(q).fetchall()
        finally:
            con.close()

    def test_dry_run_and_refusals_write_nothing(self):
        before = self.all_bytes()
        self.assertEqual(self.run_it().returncode, 0)
        self.assertEqual(self.all_bytes(), before)
        (self.d / "paperwork").mkdir()                                # installed anew from the catalogue
        r = self.run_it("--apply")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("paperwork already exists", r.stderr)
        self.assertEqual(self.all_bytes(), before)
        (self.d / "paperwork").rmdir()
        lock = sqlite3.connect(self.d / "_portal/portal.db", isolation_level=None)
        lock.execute("begin immediate")                               # the portal is writing
        self.assertNotEqual(self.run_it("--apply").returncode, 0)
        lock.execute("rollback"); lock.close()
        self.assertEqual(self.all_bytes(), before)
        with socket.create_server(("127.0.0.1", 0)) as s:             # its backend still runs
            put(self.d / "reports/projects/reports/.port", str(s.getsockname()[1]))
            before = self.all_bytes()
            self.assertIn("still running", self.run_it("--apply").stderr)
            (self.d / "reports/projects/reports/.port").unlink()
            before = self.all_bytes()
            self.assertIn("the portal is running", self.run_it("--apply", "--portal-port", str(s.getsockname()[1])).stderr)
        self.assertEqual(self.all_bytes(), before)

    def test_apply(self):
        r = self.run_it("--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        new = self.d / "paperwork"
        read = lambda p: json.loads((self.d / p).read_text())
        self.assertFalse((self.d / "reports").exists())
        self.assertEqual(read("paperwork/service.json"), {"label": "paperwork", "entry_project": "paperwork", "autostart": ["paperwork"]})
        self.assertEqual(read("paperwork/projects/paperwork/data/_local.json"), {"rv": {"reports": {"a": 1}}})   # the collection keeps its name
        self.assertEqual(read("paperwork/projects/team/data/_local.json"), {"reports": []})
        # every link and the copies it merged against are set aside, unchanged
        self.assertEqual(sorted(str(p.relative_to(new)) for p in new.rglob("*") if "sync" in str(p.relative_to(new)) and p.is_file()),
                         [".sync-base.paused-rename/team/x.json", "sync.json.paused-rename", "sync/team.json.paused-rename"])
        self.assertEqual(json.loads((new / "sync/team.json.paused-rename").read_text())["project"], "reports")
        self.assertEqual(read("note/projects/note/data/a.json"), self.other)
        self.assertEqual(read("inbox/projects/inbox/data/b.json")["links"], [
            {"svc": "paperwork", "proj": "paperwork", "id": "1"}, {"meta": {}, "proj": "team", "svc": "paperwork"},
            {"svc": "note", "proj": "reports"}, "paperwork/team/7", "/pp/paperwork/paperwork?item=1", "/pp/paperwork/team/"])
        self.assertEqual((self.d / "note/projects/note/n.md").read_text(), "see /pp/paperwork/paperwork/?item=1 and the reports")
        self.assertEqual(read("_portal/share_sets.json")["m"], {"name": "reports", "services": {"paperwork": "paperwork", "note": "note"}})
        self.assertEqual((self.d / "_portal/service_groups.json").read_text(), '[{"name":"reports","items":["paperwork","paperwork/team"]}]')
        self.assertEqual(self.rows("select * from portal_services"), [("paperwork",)])
        self.assertEqual(self.rows("select * from portal_groups"), [("reports",)])
        self.assertEqual(self.rows("select * from portal_permissions"), [("paperwork", "paperwork"), ("paperwork", "team"), ("note", "reports")])
        self.assertEqual(self.rows("select * from portal_mcp_tokens"), [("reports", "note/note,paperwork/paperwork,paperwork/team,paperwork")])
        self.assertEqual(self.rows("select * from users"), [("reports", '["paperwork/paperwork","paperwork"]')])
        after = self.all_bytes()
        self.assertEqual(self.run_it("--apply").returncode, 0)         # a second run changes nothing
        self.assertEqual(self.all_bytes(), after)

    def test_a_run_cut_short_is_finished(self):
        (self.d / "reports").rename(self.d / "paperwork")             # stopped before the project's own move
        r = self.run_it("--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.d / "paperwork/projects/paperwork/data/_local.json").is_file())
        self.assertFalse((self.d / "paperwork/projects/reports").exists())
        self.assertEqual(self.rows("select project from portal_permissions")[0], ("paperwork",))

    def test_without_the_project(self):
        import shutil
        shutil.rmtree(self.d / "reports/projects/reports")
        r = self.run_it("--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.d / "paperwork/projects/team").is_dir())


if __name__ == "__main__":
    unittest.main()
