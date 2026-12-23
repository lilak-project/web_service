"""Splitting a service's sub link into project links, and back — against a real main.

A throwaway main portal runs on a port in 8200–8249 with an empty data root; this
process is the sub (its data root another temp dir). Checks:
  - after the split, each project travels by its own link with the same token,
    both ways, and nothing that already agreed is merged again;
  - group run / group status see the project links;
  - turning back puts the service link on again and it still syncs.

    cd service_manager && .venv/bin/python tests/test_sync_split.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp())
MAIN, SUB = TMP / "main", TMP / "sub"
TOKEN = "split-test-token-" + "x" * 20


def free_port() -> int:
    for p in range(8230, 8250):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit("no free port in 8230–8249")


def svc(root: Path, projects: dict) -> None:
    d = root / "box"
    d.mkdir(parents=True)
    (d / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True}}))
    for p, files in projects.items():
        for rel, text in files.items():
            f = d / "projects" / p / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)


svc(MAIN, {"a": {"note.txt": "a1\n"}, "b": {"note.txt": "b1\n"}})
(MAIN / "box" / "sync.json").write_text(json.dumps({"role": "main", "token": TOKEN, "accept_push": True}))
(MAIN / "_portal").mkdir(parents=True)
(MAIN / "_portal" / "service_groups.json").write_text("{}")
PORT = free_port()
env = {**os.environ, "PORTAL_DATA_ROOT": str(MAIN), "PORTAL_SECRET_KEY": "test-secret",
       "SERVICE_PORT_START": "8200", "SERVICE_PORT_END": "8229", "GCAL_TIMER": "0"}
assert str(MAIN).startswith(tempfile.gettempdir().rstrip("/")) or "/tmp" in str(MAIN) or "/T/" in str(MAIN)
log = open(TMP / "main.log", "w")
proc = subprocess.Popen([str(HERE / ".venv/bin/python"), "-m", "uvicorn", "app.main:app",
                         "--host", "127.0.0.1", "--port", str(PORT)], cwd=HERE, env=env,
                        stdout=log, stderr=subprocess.STDOUT)
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/sync/box/projects", timeout=1)
        except urllib.error.HTTPError:
            break                                  # answering (401 without a token)
        except Exception:                          # noqa: BLE001
            time.sleep(0.5)
    else:
        raise SystemExit("main did not start: " + (TMP / "main.log").read_text()[-2000:])

    # ── the sub: this process ──
    os.environ.update({"PORTAL_DATA_ROOT": str(SUB), "PORTAL_SECRET_KEY": "test-secret"})
    sys.path.insert(0, str(HERE))
    svc(SUB, {})
    (SUB / "_portal").mkdir(parents=True)
    (SUB / "_portal" / "service_groups.json").write_text(json.dumps(
        {"groups": [{"id": "g1", "name": "G", "members": ["box/a", "box/b", "box/c"]}]}))
    from app import sync                           # noqa: E402
    from app.routers import sync as rs             # noqa: E402
    URL = f"http://127.0.0.1:{PORT}"
    sync.write("box", {"role": "sub", "main_url": URL, "token": TOKEN, "two_way": True, "live": False})

    def run(key=""):
        jid = rs._start_pull("box", key=key)
        assert jid, "already running"
        while f"box/{key}" in rs._busy:
            time.sleep(0.1)
        j = rs._jobs[jid]
        assert j["status"] == "done", (j, "\n".join(j.get("log") or []))
        return j

    m = lambda p: (MAIN / "box/projects" / p / "note.txt").read_text()      # noqa: E731
    s = lambda p: (SUB / "box/projects" / p / "note.txt").read_text()       # noqa: E731
    run()
    assert s("a") == "a1\n" and s("b") == "b1\n"
    (SUB / "box/projects/a/note.txt").write_text("a2\n")
    run()
    assert m("a") == "a2\n"

    g = rs.all_groups(None)[0]
    assert [x["via"] for x in g["members"]] == ["service", "service", "service"], g   # the service link carries every project
    print("before split ok")

    # a link that never finished its first sync is not split: its project links would count as settled, and the
    # next pull would delete what is only here
    was = sync.read("box")
    sync.write("box", {**{k: v for k, v in was.items() if k not in ("settled", "last_sync")}, "last_error": "1개 실패"})
    try:
        rs.split_link("box", None)
        raise AssertionError("split before the first sync")
    except rs.HTTPException as e:
        assert e.status_code == 409 and sync.own_links("box") == [], e
    sync.write("box", was)

    out = rs.split_link("box", None)
    assert sorted(out["projects"]) == ["a", "b"], out
    assert Path(out["backup"], "sync.json").is_file()
    assert sync.role("box") == "" and sorted(sync.own_links("box")) == ["a", "b"]
    assert sync.read("box", "a")["token"] == TOKEN and sync.read("box", "a")["settled"]
    assert rs._link_row("box")["split"]
    # both ways, project by project
    (SUB / "box/projects/a/note.txt").write_text("a3\n")
    (MAIN / "box/projects/b/note.txt").write_text("b2\n")
    run("a"); run("b")
    assert m("a") == "a3\n" and s("b") == "b2\n", (m("a"), s("b"))
    # nothing merged again: a second round leaves both sides exactly as they are
    run("a"); run("b")
    assert (m("a"), s("a"), m("b"), s("b")) == ("a3\n", "a3\n", "b2\n", "b2\n")
    g = rs.all_groups(None)[0]
    assert [x["via"] for x in g["members"]] == ["project", "project", ""], g
    st = rs.group_run("g1", None)["started"]
    assert sorted(x["project"] for x in st) == ["a", "b"], st
    while any(b.startswith("box/") for b in rs._busy):
        time.sleep(0.1)
    # a live tick of one link moves that link's project alone, though the shared token opens them all
    # (a project whose link was cut kept travelling, and links doing each other's work failed)
    was = sync.read("box", "b")
    sync.write("box", {}, "b")
    sync.write("box", {**sync.read("box", "a"), "live": True, "two_way": True}, "a")
    (SUB / "box/projects/a/note.txt").write_text("a4\n")
    (MAIN / "box/projects/a/other.txt").write_text("from main\n")
    (SUB / "box/projects/b/note.txt").write_text("stays here\n")
    (MAIN / "box/projects/b/note.txt").write_text("stays there\n")
    for _ in range(3):
        rs._live_tick("box", "a")
        while any(b.startswith("box/") for b in rs._busy):
            time.sleep(0.05)
    assert m("a") == "a4\n" and (SUB / "box/projects/a/other.txt").read_text() == "from main\n"
    assert (m("b"), s("b")) == ("stays there\n", "stays here\n"), (m("b"), s("b"))
    (SUB / "box/projects/b/note.txt").write_text("b2\n"); (MAIN / "box/projects/b/note.txt").write_text("b2\n")
    (SUB / "box/projects/a/note.txt").write_text("a3\n"); (MAIN / "box/projects/a/note.txt").write_text("a3\n")
    sync.write("box", was, "b")
    print("one link, one project ok")
    # a project that is suddenly not there on one side (404: renamed, or the token no longer opens it) is an error,
    # never "every file was deleted"
    def fails(key):
        jid = rs._start_pull("box", key=key)
        while f"box/{key}" in rs._busy:
            time.sleep(0.05)
        j = rs._jobs[jid]
        assert j["status"] == "error" and "지우지 않았습니다" in "\n".join(j["log"]), j
    run("a")
    for root, kept in ((MAIN, SUB), (SUB, MAIN)):
        here, away, stay = root / "box/projects/a", root / "box/moved-a", kept / "box/projects/a/note.txt"
        here.rename(away)
        fails("a")
        here.mkdir(exist_ok=True)                  # … nor is an empty folder
        fails("a")
        assert stay.read_text() == "a3\n"
        import shutil
        shutil.rmtree(here); away.rename(here)
    run("a")
    print("a missing project deletes nothing ok")
    # the "link all services" default no longer picks a split service
    assert not any(r["svc"] == "box" and not r["role"] and not r["split"] for r in rs.all_status(None))
    print("split ok")

    out = rs.unsplit_link("box", None)
    assert sorted(out["projects"]) == ["a", "b"] and out["role"] == "sub", out
    assert sync.own_links("box") == [] and not sync.read("box").get("split")
    (SUB / "box/projects/b/note.txt").write_text("b3\n")
    run()
    assert m("b") == "b3\n" and m("a") == "a3\n" and s("a") == "a3\n"
    try:
        rs.unsplit_link("box", None)
        raise AssertionError("unsplit twice")
    except rs.HTTPException as e:
        assert e.status_code == 409
    print("unsplit ok")
finally:
    proc.terminate()
    proc.wait(timeout=10)
