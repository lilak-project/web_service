"""A set that follows main's: its name and members, against a real main portal.

Two throwaway portals, as in test_sync_split.py: main on a port in 8230-8249, this process the sub. Checks:
  - main tells nothing of a set until sharing is on, and a wrong token gets nothing;
  - pairing takes main's name, and the "notes (old)" project names follow; other names stay;
  - a member main has joins here only when it already travels from that main; nothing is made or removed;
  - a name another set here holds is refused and said; sharing turned off leaves the set as it is;
  - bench (sync: false) and mail (one project) are "only here": neither counted nor asked for.

    cd service_manager && .venv/bin/python tests/test_sync_group.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp())
MAIN, SUB = TMP / "main", TMP / "sub"
MULTI = {"multi_project": True}


def svc(root: Path, name: str, projects=(), caps=MULTI, sync=None) -> None:
    d = root / name
    d.mkdir(parents=True)
    (d / "service.json").write_text(json.dumps({"kind": "rack" if caps.get("multi_project") else "generic", "capabilities": caps}))
    for p in projects:
        (d / "projects" / p).mkdir(parents=True)
        (d / "projects" / p / "n.txt").write_text(p)
    if sync:
        (d / "sync.json").write_text(json.dumps(sync))


def sets(root: Path, rows: list) -> None:
    (root / "_portal").mkdir(parents=True, exist_ok=True)
    (root / "_portal" / "share_sets.json").write_text(json.dumps({"sets": rows}))


def main_set(**kw) -> None:
    sets(MAIN, [{"id": "aaaa1111", "name": "managers", "share": True,
                 "members": {"note": "note", "authors": "authors", "inbox": "inbox", "elsewhere": "e"}, **kw}])


tok = lambda n: f"group-test-{n}-" + "x" * 20                    # noqa: E731
for n in ("note", "authors", "inbox"):
    svc(MAIN, n, [n], sync={"role": "main", "token": tok(n), "accept_push": True})
svc(MAIN, "elsewhere", ["e"])
main_set(share=False)

port = next(p for p in range(8230, 8250) if socket.socket().connect_ex(("127.0.0.1", p)) != 0)
URL = f"http://127.0.0.1:{port}"
log = open(TMP / "main.log", "w")
proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                        cwd=HERE, stdout=log, stderr=subprocess.STDOUT,
                        env={**os.environ, "PORTAL_DATA_ROOT": str(MAIN), "PORTAL_SECRET_KEY": "test-secret",
                             "SERVICE_PORT_START": "8200", "SERVICE_PORT_END": "8229", "GCAL_TIMER": "0"})
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{URL}/api/sync/note/projects", timeout=1)
        except urllib.error.HTTPError:
            break
        except Exception:                                        # noqa: BLE001
            time.sleep(0.5)
    else:
        raise SystemExit("main did not start: " + (TMP / "main.log").read_text()[-2000:])

    os.environ.update({"PORTAL_DATA_ROOT": str(SUB), "PORTAL_SECRET_KEY": "test-secret"})
    sys.path.insert(0, str(HERE))
    for n in ("note", "authors", "inbox"):
        svc(SUB, n, [n], sync={"role": "sub", "main_url": URL, "token": tok(n), "two_way": True, "live": False})
    svc(SUB, "elsewhere", ["e"])                                 # here too, but not linked
    svc(SUB, "bench", ["bench"], caps={**MULTI, "sync": False})
    svc(SUB, "mail", caps={"multi_project": False})
    mine = {"note": "note", "authors": "authors", "bench": "bench", "mail": ""}
    sets(SUB, [{"id": "bbbb2222", "name": "jungwoo", "members": mine, "hidden": ["authors"]}])

    from app import project_runtime as pr, registry              # noqa: E402
    from app.routers import project_mgmt as pm, sync as rs       # noqa: E402
    pr.set_label("note", "note", "notes (jungwoo)")
    pr.set_label("authors", "authors", "my people")
    pm._sync_groups()

    group = lambda: next(g for g in rs.all_groups(None) if g["set"])          # noqa: E731
    mset = lambda: registry.share_sets()[0][0]                                # noqa: E731

    def refused(code, fn):
        try:
            fn()
        except rs.HTTPException as e:
            assert e.status_code == code, e.detail
            return e.detail
        raise AssertionError("allowed")

    g = group()
    row = {m["svc"]: m for m in g["members"]}
    assert row["bench"]["only_here"] and row["mail"]["only_here"] and row["note"]["via"] == "service", row
    assert rs.group_request(g["id"], rs.GroupAsk(url=URL), type("U", (), {"username": "t"})())["results"] == []

    # nothing is told before sharing is on
    assert rs.group_pairs(g["id"], None) == {"sets": [], "error": ""}
    main_set()
    req = urllib.request.Request(f"{URL}/api/sync/note/projects/note/set", headers={"Authorization": "Bearer nope"})
    try:
        urllib.request.urlopen(req)
        raise AssertionError("a wrong token was answered")
    except urllib.error.HTTPError as e:
        assert e.code == 401
    found = rs.group_pairs(g["id"], None)["sets"]
    assert [(s["id"], s["name"], s["linked"]) for s in found] == [("aaaa1111", "managers", 2)], found

    # paired: main's name; inbox joins (it travels from main), elsewhere does not (it does not); mine stay
    rs.group_pair(g["id"], rs.GroupPair(url=URL, id="aaaa1111"), None)
    st = mset()
    assert (st["name"], st["id"], st["hidden"]) == ("managers", "bbbb2222", ["authors"]), st
    assert st["members"] == {**mine, "inbox": "inbox"}, st
    assert pr.get_label("note", "note") == "notes (managers)" and pr.get_label("authors", "authors") == "my people"
    g2 = group()
    assert (g2["id"], g2["name"]) == (g["id"], "managers") and g2["missing"] == [{"svc": "elsewhere", "project": "e"}], g2
    assert not any(m.get("not_there") for m in g2["members"]), g2

    # the set screen can neither rename it nor drop or forge how it is shared
    body = pm.ShareSets(sets=[pm.ShareSet(id="bbbb2222", name="mine again", members=st["members"], hidden=["authors"])])
    pm.put_share_sets(body, None)
    assert mset()["name"] == "managers" and mset()["main"]["id"] == "aaaa1111"

    # renamed on main, a member gone there: the name follows, the member stays and is said
    main_set(name="jungwoo", members={"note": "note", "inbox": "inbox"})
    rs.follow_sets()
    assert mset()["name"] == "jungwoo" and "authors" in mset()["members"]
    assert pr.get_label("note", "note") == "notes (jungwoo)"
    assert [m["svc"] for m in group()["members"] if m.get("not_there")] == ["authors"]
    stamp = registry._share_file().stat().st_mtime_ns
    rs.follow_sets()
    assert registry._share_file().stat().st_mtime_ns == stamp, "written with nothing changed"

    # a name taken here is refused and said; a bad name is no answer
    sets(SUB, [*registry.share_sets()[0], {"id": "cccc3333", "name": "taken", "members": {}}])
    main_set(name="taken")
    rs.follow_sets()
    assert mset()["name"] == "jungwoo" and "taken" in group()["main"]["error"]
    main_set(name="a,b")
    rs.follow_sets()
    assert mset()["name"] == "jungwoo" and group()["main"]["error"]
    main_set(name="jungwoo")
    rs.follow_sets()
    assert group()["main"]["error"] is None

    # sharing off: said, nothing changes; no longer following: the name may be changed again
    main_set(name="other", share=False)
    rs.follow_sets()
    assert mset()["name"] == "jungwoo" and group()["main"]["error"]
    rs.group_unpair(g["id"], None)
    assert group()["main"] is None and "inbox" in mset()["members"]
    refused(409, lambda: rs.group_pair(g["id"], rs.GroupPair(url=URL, id="aaaa1111"), None))

    # main away: said, nothing changes
    main_set(name="jungwoo")
    rs.group_pair(g["id"], rs.GroupPair(url=URL, id="aaaa1111"), None)
    proc.terminate()
    proc.wait(timeout=10)
    rs.follow_sets()
    assert mset()["name"] == "jungwoo" and group()["main"]["error"]

    # sharing is a switch on the set
    assert rs.group_share(g["id"], rs.GroupShare(on=True), None) == {"share": True} and mset()["share"]
    assert rs.group_share(g["id"], rs.GroupShare(on=False), None) == {"share": False} and "share" not in mset()
    print("ok")
finally:
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=10)
