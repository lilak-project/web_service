"""A chat room talked in on two servers (app/room_sync.py): a real main portal, this process the sub.

    cd service_manager && .venv/bin/python tests/test_room_sync.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import socket
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp())
MAIN, SUB = TMP / "main", TMP / "sub"
TOKEN = "room-test-token-" + "x" * 20


def free_port() -> int:
    for p in range(8230, 8250):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit("no free port in 8230–8249")


def make(root: Path) -> None:
    for room in ("r", "other"):
        (root / "chat" / "projects" / room).mkdir(parents=True)
    (root / "chat" / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True, "sync": False, "owner_rooms": True}}))
    (root / "chat" / "projects" / "r" / "room.json").write_text(json.dumps({"agent": "claude", "by": root.name}))
    (root / "chat" / "projects" / "r" / ".access.json").write_text(json.dumps({"people": {root.name: "2027-01-01"}}))
    (root / "_portal").mkdir()
    (root / "_portal" / "service_groups.json").write_text("{}")


make(MAIN), make(SUB)
(MAIN / "chat" / "sync").mkdir()
(MAIN / "chat" / "sync" / "r.json").write_text(json.dumps({"role": "main", "token": TOKEN, "accept_push": True}))
PORT = free_port()
URL = f"http://127.0.0.1:{PORT}"
env = {**os.environ, "PORTAL_DATA_ROOT": str(MAIN), "PORTAL_SECRET_KEY": "test-secret", "SERVICE_PORT_START": "8200", "SERVICE_PORT_END": "8229", "GCAL_TIMER": "0"}
log = open(TMP / "main.log", "w")
proc = subprocess.Popen([str(HERE / ".venv/bin/python"), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
                        cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT)


def ask(path: str, method: str = "GET", data: bytes | None = None) -> tuple:
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + path, data, {"Authorization": "Bearer " + TOKEN}, method=method), timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{URL}/api/sync/chat/projects", timeout=1)
        except urllib.error.HTTPError:
            break
        except Exception:                          # noqa: BLE001
            time.sleep(0.5)
    else:
        raise SystemExit("main did not start: " + (TMP / "main.log").read_text()[-2000:])

    os.environ.update({"PORTAL_DATA_ROOT": str(SUB), "PORTAL_SECRET_KEY": "test-secret", "GCAL_TIMER": "0"})
    sys.path.insert(0, str(HERE))
    from app import db as database, models, room_agent, room_sync, sync
    from app.routers import sync as rs
    sync.write("chat", {"role": "sub", "main_url": URL, "token": TOKEN, "two_way": True, "live": False}, "r")
    main = sqlite3.connect(next(MAIN.rglob("portal.db")), timeout=10)
    KEY, M = "chat/r", models.ChatMessage

    def here(body, at, **kw):
        with database.SessionLocal() as s:
            m = M(room=KEY, **{"user_id": 1, "author_name": "kim", **kw}, body=body, created_at=rs_time(at))
            s.add(m)
            s.commit()
            return m.id

    def rs_time(at):
        from datetime import datetime
        return datetime.fromisoformat("2027-01-01T" + at)

    def there(body, at, reply=None, files="[]", via="", who=1):
        c = main.execute("INSERT INTO portal_chat_messages (room,user_id,author_name,body,reply_to_id,attachments_json,mentions_json,via,deleted,created_at,uid) "
                         "VALUES (?,?,?,?,?,?,'[]',?,0,?,'')", (KEY, who, "lee", body, reply, files, via, f"2027-01-01 {at}.000000"))
        main.commit()
        return c.lastrowid

    def round_():
        job = rs._start_pull("chat", key="r")
        for _ in range(200):
            if rs._jobs[job]["status"] in ("done", "error"):
                break
            time.sleep(.05)
        assert rs._jobs[job]["status"] == "done", rs._jobs[job]
        assert ask("/api/sync/chat/stamps")[0] == 200            # a live sub's next look: main takes in what it was sent
        return rs._jobs[job]["log"]

    def all_here():
        with database.SessionLocal() as s:
            return {m.body: m for m in s.query(M).filter(M.room == KEY, M.deleted == False)}      # noqa: E712

    def all_there():
        return {r[0]: r for r in main.execute("SELECT body,user_id,author_name,via,reply_to_id,attachments_json,created_at,id FROM portal_chat_messages WHERE room=? AND deleted=0", (KEY,))}

    # what was said on both before they were linked; a file; an answer to a message; an agent's words; lines of this server alone
    fid = "a" * 32 + ".txt"
    (MAIN / "_portal" / "chat_uploads").mkdir(exist_ok=True)
    (MAIN / "_portal" / "chat_uploads" / fid).write_text("data")
    t1 = there("main says", "10:00:00", files=json.dumps([{"id": fid, "name": "x.txt", "type": "text/plain", "size": 4}]))
    there("main answers", "10:02:00", reply=t1)
    base = "e" * 32 + ".db"                       # a database sent as a file is only carried: it does not stop the room
    (MAIN / "_portal" / "chat_uploads" / base).write_bytes(b"SQLite format 3\0 not really")
    there("a database", "10:02:10", files=json.dumps([{"id": base, "name": "runs.db", "type": "", "size": 29}]))
    there("agent's answer", "10:03:00", via="agent-claude", who=0)
    there(room_agent.WORKING + "looking", "10:02:30", via="agent-claude", who=0)
    there("/tidy", "10:04:00")
    gone = here("sub says", "10:01:00")
    here("/deliver 2", "10:01:30")
    round_()
    h, t = all_here(), all_there()
    assert (SUB / "_portal" / "chat_uploads" / base).read_bytes() == (MAIN / "_portal" / "chat_uploads" / base).read_bytes()
    assert json.loads(h["a database"].attachments_json)[0]["name"] == "runs.db"
    assert set(h) == {"main says", "main answers", "a database", "agent's answer", "sub says", "/deliver 2"}, set(h)
    assert {"sub says"} <= set(t) and "/deliver 2" not in t, set(t)
    assert h["main says"].user_id == room_sync.THERE and h["main says"].author_name.startswith("lee"), h["main says"].author_name
    assert h["main answers"].reply_to_id == h["main says"].id and h["agent's answer"].via == "agent-claude"
    assert str(h["main says"].created_at) == "2027-01-01 10:00:00" and t["sub says"][1] == room_sync.THERE
    assert json.loads(h["main says"].attachments_json)[0]["size"] == 4 and (SUB / "_portal" / "chat_uploads" / fid).read_text() == "data"

    # the rooms' settings stayed, and main gives nothing but the words
    for root in (MAIN, SUB):
        assert json.loads((root / "chat/projects/r/room.json").read_text())["by"] == root.name
        assert json.loads((root / "chat/projects/r/.access.json").read_text())["people"] == {root.name: "2027-01-01"}
    files = json.loads(ask("/api/sync/chat/projects/r/manifest")[1])["files"]
    assert files and all(f.startswith("talk/") for f in files), files
    for bad in ("room.json", ".access.json", "talk/../room.json", "talk/x.json"):
        assert ask(f"/api/sync/chat/projects/r/file?path={bad}")[0] == 404, bad
        assert ask(f"/api/sync/chat/projects/r/file?path={bad}&if_sha=", "PUT", b"{}")[0] == 400, bad
    assert ask("/api/sync/chat/projects/r/export")[0] == 404 and ask("/api/sync/chat/projects/other/manifest")[0] == 404

    # nothing new: nothing moves, and nothing comes twice
    assert any("변경 없음" in x for x in round_()) and len(all_here()) == 6 and "chat" not in rs._services()

    # both write at once
    here("same time, sub", "11:00:00")
    there("same time, main", "11:00:00")
    round_()
    assert {"same time, sub", "same time, main"} <= set(all_here()) & set(all_there())

    # taken back on either side: gone on both, and what it said is in no file
    with database.SessionLocal() as s:
        s.get(M, gone).deleted = True
        s.commit()
    main.execute("UPDATE portal_chat_messages SET deleted=1 WHERE id=?", (t1,))
    main.commit()
    round_(), round_()
    assert "sub says" not in all_there() and "main says" not in all_here()
    for root in (MAIN, SUB):
        said = "".join(f.read_text() for f in (root / "chat/projects/r/talk").glob("*.json"))
        assert "main says" not in said and "sub says" not in said and [f.name for f in (root / "chat/projects/r/talk/files").glob("*")] == ["e" * 32], root
    assert any("변경 없음" in x for x in round_())

    # the other server cannot rewrite a word, nor show a file of this one
    talk = SUB / "chat/projects/r/talk"
    f = next(f for f in talk.glob("*.json") if "same time, sub" in f.read_text())
    f.write_text(f.read_text().replace("same time, sub", "never said"))
    secret = "b" * 32 + ".txt"
    (SUB / "_portal" / "chat_uploads" / secret).write_text("private")
    (talk / "files").mkdir(exist_ok=True)
    (talk / "files" / ("b" * 32)).write_text("guess")
    (talk / ("c" * 32 + ".json")).write_text(json.dumps({"body": "look", "at": "2099-01-01", "name": "x", "via": "a b", "files": [{"id": secret}, {"id": "../../x"}]}))
    (talk / ("d" * 32 + ".json")).write_text('["not a word"]')
    room_sync.swap("chat", "r")
    h = all_here()
    assert "same time, sub" in h and "never said" not in h
    assert h["look"].author_name == "x (?)" and h["look"].attachments_json == "[]" and h["look"].via == "" and h["look"].created_at.year < 2099
    assert (SUB / "_portal" / "chat_uploads" / secret).read_text() == "private"

    # it asks nothing of the agent here
    with database.SessionLocal() as s:
        heard, asking = room_agent.to_hear(s, KEY, 10 ** 9)
        assert not asking and not any(m.user_id == room_sync.THERE for m in heard)

    # one taken back after the link was cut leaves its file too; an export and the map
    with database.SessionLocal() as s:
        s.add(m := M(room=KEY, user_id=1, author_name="kim", body="cut", uid="f" * 32))
        s.commit()
        (talk / f"{m.uid}.json").write_text(json.dumps({"uid": m.uid, "at": "2027-01-01", "body": "cut"}))
        room_sync.take_back(m)
        assert "cut" not in (talk / f"{m.uid}.json").read_text()
        m.deleted = True
        s.commit()
    import io
    import zipfile
    from app import project_runtime
    from app.routers import syncmap
    names = zipfile.ZipFile(io.BytesIO(project_runtime.export_project("chat", "r"))).namelist()
    assert "room.json" in names and not any(n.startswith("talk/") for n in names), names
    assert [x["project"] for x in syncmap.my_links()] == ["r"]

    # the room became private on main: the round stops there, and nothing is deleted
    before = set(all_here()), sorted(f.name for f in talk.glob("*.json"))
    (MAIN / "chat/projects/r/.owner").write_text("lee")
    job = rs._start_pull("chat", key="r")
    while rs._jobs[job]["status"] not in ("done", "error"):
        time.sleep(.05)
    assert rs._jobs[job]["status"] == "error" and (set(all_here()), sorted(f.name for f in talk.glob("*.json"))) == before, rs._jobs[job]

    # no link for all rooms at once; a room that became private stops
    from fastapi import HTTPException
    for proj in ("", "r"):
        try:
            rs._put("chat", rs.SyncCfg(role="main"), proj)
            assert proj
        except HTTPException:
            assert not proj
    (SUB / "chat/projects/r/.owner").write_text("kim")
    n = len(list(talk.glob("*.json")))
    here("private now", "12:00:00")
    room_sync.swap("chat", "r")
    assert len(list(talk.glob("*.json"))) == n
    print("ok")
finally:
    proc.terminate()
    proc.wait(10)
