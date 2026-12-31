"""A service's `pip` packages in store_catalog.json, and its frontend's npm step: `../lilak_daq` resolves beside the
service's checkout, a missing package fails the job with a line saying which and where
(not silently), and every catalog entry whose backend imports lilak_daq lists it.

    cd service_manager && .venv/bin/python tests/test_store_pip.py
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret"})
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from app.routers import store  # noqa: E402

ran = []
store._stream = lambda job, argv, **kw: ran.append(argv) or 0


def job():
    j = f"j{len(store._jobs)}"
    store._jobs[j] = {"log": []}
    return j


# 1. `../lilak_daq` = the folder beside the service; requirements still installed after it.
ws = TMP / "web_service"
(ws / "lilak_daq").mkdir(parents=True)
(ws / "lilak_daq" / "pyproject.toml").write_text("[project]\nname='lilak_daq'\n")
(ws / "svc" / "backend").mkdir(parents=True)
(ws / "svc" / "backend" / "requirements.txt").write_text("fastapi\n")
j = job()
assert store._pip_install(j, ws / "svc", {"pip": ["../lilak_daq"]})
assert ran[0][-2:] == ["-e", str((ws / "lilak_daq").resolve())], ran
assert ran[1][-2:] == ["-r", str(ws / "svc" / "backend" / "requirements.txt")], ran

# 2. Missing folder: the job fails, the log says which package and where, pip never runs.
ran.clear()
(ws / "other").mkdir()
j = job()
assert not store._pip_install(j, ws / "other", {"pip": ["../nowhere"]})
assert ran == [], ran
assert any("../nowhere" in line and str(ws / "nowhere") in line for line in store._jobs[j]["log"]), store._jobs[j]

# 2b. A folder that is there but empty (a submodule not fetched) is no code: never registered as if baked in.
(ws / "hollow").mkdir()
assert not store._has_code(ws / "hollow") and not store._is_vendored(ws / "hollow") and store._is_vendored(ws / "svc")
# paperwork and mail are inside lilak_rack and bring their own manifests: managers only, and they sync.
for name in ("mail", "paperwork"):
    rep = store._entry(name)
    own = HERE.parent / rep["dir"]
    if store._has_code(own):
        seed = store._seed(name, rep)
        assert seed.resolve() == (own / "service.json").resolve(), seed
        m = json.loads(seed.read_text())
        assert m["visibility"] == 3 and m["capabilities"]["multi_project"] and m["capabilities"].get("sync") is not False, m
        assert name != "mail" or m["capabilities"]["single_project"], m      # one mailbox, one backend
kept, store.SERVICES_ROOT = store.SERVICES_ROOT, TMP / "bare"
j = job()
store._install_one(j, rep)
assert store._jobs[j]["status"] == "error" and "rack services" in store._jobs[j]["error"], store._jobs[j]
store.SERVICES_ROOT = kept
ran.clear()

# 3. The real catalog: every service whose backend imports lilak_daq installs it, and the
#    path resolves to this checkout's web_service/lilak_daq.
WS = HERE.parent
cat = json.loads((HERE / "app" / "store_catalog.json").read_text())["services"]
uses = re.compile(r"^\s*(from|import)\s+lilak_daq\b", re.M)


def imports_daq(d: Path) -> bool:
    return any(uses.search(p.read_text("utf-8", "ignore")) for p in (d / "backend").rglob("*.py")
               if ".venv" not in p.parts and "node_modules" not in p.parts) if (d / "backend").is_dir() else False


checked = 0
for e in cat:
    d = WS / e["dir"]
    if not d.is_dir() or e.get("bundle"):
        continue
    if imports_daq(d):
        assert "../lilak_daq" in (e.get("pip") or []), f"{e['name']} imports lilak_daq but its catalog entry does not install it"
        assert ((d / "../lilak_daq").resolve() / "pyproject.toml").exists(), e["name"]
        checked += 1
assert checked >= 1 or not (WS / "lilak_daq").is_dir(), "no DAQ service found in this checkout"

# 4. The frontend's packages are installed every time, node_modules or not (atomx issue #1: a package
# added since the last install was missing and the build failed). With a lock: npm ci.
store._tool = lambda name: name
store._ensure_neon = lambda *a: True
for lock, want in ((True, "ci"), (False, "install")):
    fe = TMP / f"fe-{want}" / "frontend"
    (fe / "node_modules").mkdir(parents=True)
    (fe / "package.json").write_text("{}")
    if lock:
        (fe / "package-lock.json").write_text("{}")
    ran.clear()
    assert store._build_frontend(job(), fe.parent, False)
    assert [a[1] for a in ran] == [want, "run"], ran

# 5. rack services bring paperwork: where only it is missing, only it is installed; where all are, nothing
# is touched (its manifest and its projects' records stay as they were).
rack, kept_install, did = store._entry("rack"), store._install_one, []
store._install_one = lambda j, e: did.append(e["name"])
assert store._entry("paperwork")["part_of"] == "rack" and "paperwork" in [e["name"] for e in store._chain(rack)]
for e in store._chain(rack):
    for n, _ in store._members(e):
        if n != "paperwork":
            store.registry.write_manifest(n, {"kind": "rack"})
store._run_install(job(), rack)
assert did == ["paperwork"], did
store.registry.write_manifest("paperwork", {"kind": "rack", "label": "edited"})
rec = store.registry.service_dir("paperwork") / "projects" / "paperwork" / "data" / "reports" / "1.json"
rec.parent.mkdir(parents=True)
rec.write_text('{"id": "1"}')
store._run_install(job(), rack)
assert did == ["paperwork"] and rec.read_text() == '{"id": "1"}', did
assert store.registry.read_manifest("paperwork")["label"] == "edited"
store._install_one = kept_install

print(f"store pip ok ({checked} DAQ services install ../lilak_daq; npm ci/install before every build)")
