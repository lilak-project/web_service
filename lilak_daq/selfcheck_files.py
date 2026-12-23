"""The file router's own check: roots, `..`, symlinks out, name and run search, marks per person.

    python selfcheck_files.py      (from the portal venv, in this folder)
"""

import os
import sys
import tempfile
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

base = Path(tempfile.mkdtemp())
root, other, outside = base / "data", base / "data2", base / "secret"
for d in (root / "run_0007", root / "deep" / "a", other, outside):
    d.mkdir(parents=True)
(root / "run_0007" / "run_0007.mfm").write_text("x")
(root / "run_0007" / "run_0007.1.mfm").write_text("x")
(root / "run_0008.mfm").write_text("x")
(root / "deep" / "a" / "notes.txt").write_text("hello")
(other / "run_0007.mfm").write_text("x")
(outside / "secret.txt").write_text("no")
(outside / "run_0007.mfm").write_text("no")
os.symlink(outside, root / "out")                       # a folder link leading out
os.symlink(outside / "secret.txt", root / "leak.txt")   # a file link leading out
os.symlink(root / "deep", root / "in")                  # a link that stays inside: kept
(base / "data2x").mkdir()                               # a sibling sharing the prefix of a root
(root / ".ssh").mkdir()                                 # hidden: never listed or found
(root / ".ssh" / "id_key").write_text("secret")
(root / ".env").write_text("TOKEN=x")

from lilak_daq.files import make_router  # noqa: E402

patterns = [{"name": "mfm", "label": "MFM", "rule": "run_{run:04d}*.mfm"}]
bad = []


def check(what, ok):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        bad.append(what)


def app_for(env):
    os.environ.pop("PORTAL_DATA_ROOT", None)
    os.environ.pop("PORTAL_SERVICE", None)
    os.environ.update(env)
    app = FastAPI()
    app.include_router(make_router(roots=[root, other], patterns=patterns, store=base / "marks"))
    return TestClient(app)


c = app_for({})
real = os.path.realpath
got = c.get("/api/files").json()
names = sorted(e["name"] for e in got["entries"])
check("first root listed by default", got["path"] == real(root) and got["parent"] is None)
check("links leading out are left out, inside link kept", names == ["deep", "in", "run_0007", "run_0008.mfm"])
check("roots are real paths", got["roots"] == [real(root), real(other)])
check("hidden names are not listed", not any(n.startswith(".") for n in names))
app = FastAPI()
app.include_router(make_router(roots=[root], store=base / "marks3", dots=[".ssh"]))
check("dots: a hidden name the service names is shown", ".ssh" in [e["name"] for e in TestClient(app).get("/api/files").json()["entries"]])
check("hidden names are not found", c.get("/api/files", params={"q": "id_key"}).json()["entries"] == []
      and c.get("/api/files", params={"q": "env"}).json()["entries"] == [])
check("sub folder has its parent", c.get("/api/files", params={"path": str(root / "deep")}).json()["parent"] == real(root))
check("`..` out of a root refused", c.get("/api/files", params={"path": str(root / ".." / "secret")}).status_code == 403)
check("relative `..` refused", c.get("/api/files", params={"path": "../secret"}).status_code == 403)
check("symlink to outside refused", c.get("/api/files", params={"path": str(root / "out")}).status_code == 403)
check("prefix sibling is not inside", c.get("/api/files", params={"path": str(base / "data2x")}).status_code == 403)
check("absolute outside refused", c.get("/api/files", params={"path": "/etc"}).status_code == 403)
check("second root readable", c.get("/api/files", params={"path": str(other)}).status_code == 200)
check("a file is not a folder", c.get("/api/files", params={"path": str(root / "run_0008.mfm")}).status_code == 400)

hits = [e["path"] for e in c.get("/api/files", params={"q": "NOTES"}).json()["entries"]]
check("name search goes down, any case", hits == [real(root / "deep" / "a" / "notes.txt")])
hits = sorted(e["path"] for e in c.get("/api/files", params={"q": "secret"}).json()["entries"])
check("name search does not follow links out", hits == [])
hits = sorted(e["path"] for e in c.get("/api/files", params={"run": 7, "pattern": "mfm"}).json()["entries"])
check("run search over every root, none outside", hits == sorted([real(root / "run_0007" / "run_0007.mfm"),
                                                               real(root / "run_0007" / "run_0007.1.mfm"),
                                                               real(other / "run_0007.mfm")]))
check("unknown kind is 404", c.get("/api/files", params={"run": 7, "pattern": "nope"}).status_code == 404)
here = sorted(e["path"] for e in c.get("/api/files", params={"run": 7, "pattern": "mfm", "path": str(root / "run_0007")}).json()["entries"])
check("run search in one folder: only what is under it", here == sorted([real(root / "run_0007" / "run_0007.mfm"), real(root / "run_0007" / "run_0007.1.mfm")]))
check("run search in a folder outside the roots refused", c.get("/api/files", params={"run": 7, "pattern": "mfm", "path": str(outside)}).status_code == 403)
check("patterns listed", c.get("/api/files/patterns").json() == patterns)

f = str(root / "run_0008.mfm")
check("favorite on", c.put("/api/files/marks/favorite", json={"path": f, "on": True}).json()["favorites"] == [real(f)])
check("favorite outside refused", c.put("/api/files/marks/favorite", json={"path": str(outside / "secret.txt"), "on": True}).status_code == 403)
c.post("/api/files/marks/recent", json={"paths": [f]})
m = c.post("/api/files/marks/recent", json={"paths": [str(root / "deep" / "a" / "notes.txt")]}).json()
check("recent newest first, no repeats", m["recent"] == [real(root / "deep" / "a" / "notes.txt"), real(f)])
check("recent outside refused", c.post("/api/files/marks/recent", json={"paths": [str(root / "leak.txt")]}).status_code == 403)

# Per request (compass): a router at /api/sources/{sid}/files, each sid its own roots and lister.
from lilak_daq.files import LocalLister  # noqa: E402

calls = []


class Remote(LocalLister):
    """Stands in for an ssh lister: counts round trips, batches realpaths, sends `real`."""

    def realpaths(self, ps):
        calls.append("realpaths")
        return [os.path.realpath(p) for p in ps]

    def realpath(self, p):
        calls.append("realpath")
        return os.path.realpath(p)

    def scandir(self, p):
        calls.append("scandir")
        return [{**e, "real": os.path.realpath(e["path"])} for e in super().scandir(p)]


app = FastAPI()
app.include_router(make_router(prefix="/api/sources/{sid}/files", store=lambda rq: base / "m" / rq.path_params["sid"],
                               context=lambda rq: ([root] if rq.path_params["sid"] == "a" else [other], Remote())))
c2 = TestClient(app)
got = c2.get("/api/sources/a/files").json()
check("per-request roots: source a", got["roots"] == [real(root)])
check("per-request roots: source b", c2.get("/api/sources/b/files").json()["roots"] == [real(other)])
calls.clear()
c2.get("/api/sources/a/files", params={"path": str(root)})
check("a remote listing is three round trips (roots, the path, the folder)", calls == ["realpaths", "realpath", "scandir"])
check("per-source: b cannot read a's root", c2.get("/api/sources/b/files", params={"path": str(root)}).status_code == 403)
c2.put("/api/sources/a/files/marks/favorite", json={"path": f, "on": True})
check("marks kept per source", c2.get("/api/sources/b/files/marks").json()["favorites"] == []
      and c2.get("/api/sources/a/files/marks").json()["favorites"] == [real(f)])
from lilak_daq.files import is_mark_path  # noqa: E402
check("mark paths under any prefix", is_mark_path("/api/sources/a/files/marks/recent") and not is_mark_path("/api/sources/a/files"))

# Under the portal: no token, a forged one, a plain account, a manager, the service's own check,
# outside-path approval of each root, and two people each with their own marks.
from jose import jwt  # noqa: E402

os.environ["PORTAL_SECRET_KEY"] = "selfcheck-secret"
import importlib  # noqa: E402

import lilak_portal_auth  # noqa: E402

importlib.reload(lilak_portal_auth)
c = app_for({"PORTAL_DATA_ROOT": str(base / "portal"), "PORTAL_SERVICE": "scope"})
token = lambda email, role="user", key="selfcheck-secret": "Bearer " + jwt.encode(  # noqa: E731
    {"sub": email, "email": email, "name": email, "role": role}, key, algorithm="HS256")
check("under the portal, no token is 401", c.get("/api/files").status_code == 401)
check("a forged token is 401", c.get("/api/files", headers={"authorization": token("a@x", "manager", "wrong")}).status_code == 401)
user = {"authorization": token("u@x")}
check("a signed-in plain account is 403 (default: managers only)", c.get("/api/files", headers=user).status_code == 403)
check("… for searches too", c.get("/api/files", params={"q": "run"}, headers=user).status_code == 403)
check("… and for marks", c.get("/api/files/marks", headers=user).status_code == 403)
a, b = {"authorization": token("a@x", "manager")}, {"authorization": token("b@x", "admin")}
check("a portal manager reads", c.get("/api/files", headers=a).status_code == 200)
c.put("/api/files/marks/favorite", json={"path": f, "on": True}, headers=a)
check("marks are per person", c.get("/api/files/marks", headers=b).json()["favorites"] == []
      and c.get("/api/files/marks", headers=a).json()["favorites"] == [real(f)])

app = FastAPI()
app.include_router(make_router(roots=[root], store=base / "marks2", allow=lambda rq: rq.headers.get("x-control") == "yes"))
c3 = TestClient(app)
check("allow(): the service's own check lets a plain account in", c3.get("/api/files", headers={**user, "x-control": "yes"}).status_code == 200)
check("allow(): … and keeps out who it refuses, managers included", c3.get("/api/files", headers=a).status_code == 403)

denied = real(other)
lilak_portal_auth.reach = lambda p, why="": real(p) != denied        # the portal's manager approved only `root`
got = c.get("/api/files", headers=a).json()
check("a root not approved as an outside path is left out", got["roots"] == [real(root)])
check("… and cannot be opened", c.get("/api/files", params={"path": str(other)}, headers=a).status_code == 403)
check("… nor searched for runs", all(within_root for within_root in
      [e["path"].startswith(real(root)) for e in c.get("/api/files", params={"run": 7, "pattern": "mfm"}, headers=a).json()["entries"]]))

print("files selfcheck ok" if not bad else f"files selfcheck: {len(bad)} failed")
sys.exit(1 if bad else 0)
