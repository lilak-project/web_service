"""The content folder (app/content.py): opened, gone, taken by another portal, and back; connections stay
with the folder they were made in; run files are kept out of the content.
    cd service_manager && .venv/bin/python tests/test_content.py
"""
import fcntl, json, os, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(tempfile.mkdtemp()).resolve()
os.environ["PORTAL_DATA_ROOT"] = str(ROOT / "data")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, content, datasize, project_runtime as pr, registry, sync  # noqa: E402

D = config.DATA_ROOT


def service(name, multi=True):
    (D / name).mkdir(parents=True, exist_ok=True)
    (D / name / "service.json").write_text(json.dumps({"kind": "rack", "mode": "managed", "capabilities": {"multi_project": multi}}))


class Content(unittest.TestCase):
    def setUp(self):
        for f in content._locks.values():
            f.close()
        content._locks.clear()
        for d in (D, ROOT / "f1", ROOT / "f2"):
            shutil.rmtree(d, ignore_errors=True)
        for s in ("note", "elog"):
            service(s)
            pr.create_project(s, "mine")
            (pr.project_dir(s, "mine") / "a.md").write_text("mine")
        (D / "_portal").mkdir()
        self.f1 = ROOT / "f1"; self.f1.mkdir()

    def test_nothing_chosen(self):
        self.assertFalse((D / "note/projects").is_symlink())
        self.assertEqual((content.fault("note"), content.links("note")), ("", D / "note"))
        self.assertEqual(sync.path("note", "mine"), D / "note/sync/mine.json")

    def test_open_and_back(self):
        sync.write("note", {"role": "main", "token": "t"})
        content.use(self.f1)
        self.assertEqual(pr.list_projects("note"), [])                       # another folder's content
        self.assertEqual([p["name"] for p in pr.list_projects("elog")], ["mine"])   # elog stays
        self.assertEqual(sync.read("note"), {})                              # the connection does not follow
        self.assertIsNone(sync.scope("note", "t"))                           # nor does the partner's token open it
        pr.create_project("note", "mine")
        (pr.project_dir("note", "mine") / "a.md").write_text("theirs")
        self.assertEqual((self.f1 / "note/mine/a.md").read_text(), "theirs")
        self.assertGreater(next(s for s in datasize.services(D) if s["name"] == "note")["projects"][0]["total"], 0)
        datasize._base("note", "mine")
        service("paperwork"); pr.create_project("paperwork", "p")            # installed later: there too
        self.assertTrue((self.f1 / "paperwork/p").is_dir())
        sync.write("note", {"role": "sub"})
        content.use(None)
        self.assertEqual((pr.project_dir("note", "mine") / "a.md").read_text(), "mine")
        self.assertEqual(sync.read("note")["role"], "main")
        content.use(self.f1)
        self.assertEqual((pr.project_dir("note", "mine") / "a.md").read_text(), "theirs")
        self.assertEqual(sync.read("note")["role"], "sub")

    def test_gone_disk(self):
        content.use(self.f1)
        pr.create_project("note", "x"); sync.write("note", {"role": "sub"})
        self.f1.rename(ROOT / "f2")
        self.assertTrue(content.fault("note"))
        self.assertEqual((pr.list_projects("note"), sync.read("note"), content.fault("elog")), ([], {}, ""))
        for f in (lambda: pr.create_project("note", "y"), lambda: pr.start_project("note", "x"),
                  lambda: sync.write("note", {}), lambda: content.remove("note")):
            self.assertRaises(RuntimeError, f)
        self.f1.mkdir()                                                      # an empty mount point: still not it
        self.assertTrue(content.fault("note")); pr.list_projects("note")
        self.assertEqual(list(self.f1.iterdir()), [])
        self.f1.rmdir(); (ROOT / "f2").rename(self.f1)
        self.assertEqual((content.fault("note"), sync.read("note")["role"]), ("", "sub"))

    def test_unreadable_choice_is_a_fault(self):
        (D / "_portal/content.json").write_text("{")
        self.assertTrue(content.fault("note"))

    def test_refused(self):
        for bad in (D, D / "note", ROOT, Path("rel"), ROOT / "none"):
            self.assertRaises(ValueError, content.use, bad)
        with open(self.f1 / content.LOCK, "a") as f:                          # another portal has it
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assertRaises(ValueError, content.use, self.f1)
        self.assertEqual(content.chosen(), {})

    def test_remove_and_import(self):
        content.use(self.f1)
        pr.create_project("note", "x")
        content.remove("note")
        self.assertFalse((self.f1 / "note").exists() or (D / "note").exists())
        service("note"); (D / "note/projects/z").mkdir(parents=True)
        content.take("note")
        self.assertTrue((self.f1 / "note/z").is_dir() and (D / "note/projects").is_symlink())

    def test_a_link_made_by_hand_is_left_alone(self):
        at = D / "note/projects"
        at.rename(self.f1 / "kept"); at.symlink_to(self.f1 / "kept")
        content.link_all()
        self.assertEqual([p["name"] for p in pr.list_projects("note")], ["mine"])     # no folder chosen: nothing changes
        self.assertEqual(os.readlink(at), str(self.f1 / "kept"))
        f2 = ROOT / "f2"; f2.mkdir()
        self.assertRaises(ValueError, content.use, f2)
        self.assertEqual(content.chosen(), {})
        (D / "_portal/content.json").write_text('{"home": ""}')                       # back from a folder once chosen
        content.link_all()
        self.assertEqual(os.readlink(at), str(self.f1 / "kept"))
        content.remove("note")                                                        # as rmtree always did: the link only
        self.assertTrue((self.f1 / "kept/mine/a.md").exists())

    def test_run_files(self):
        old = pr.project_dir("note", "mine")
        for s in ("note", "elog"):
            (pr.project_dir(s, "mine") / ".port").write_text("1")
        os.utime(old / ".port", (5, 5))
        pr.move_run_files(); pr.move_run_files()
        self.assertEqual((D / "note/.run/mine/.port").stat().st_mtime, 5)
        self.assertFalse((old / ".port").exists())
        self.assertTrue((D / "elog/projects/mine/.port").exists())           # elog reads its neighbours' there
        aid = pr.archive_project("note", "mine", {})
        self.assertFalse((D / "note/.run/mine").exists())
        pr.restore_archived_project("note", aid)
        self.assertEqual((old / "a.md").read_text(), "mine")


unittest.main()
