"""A chat room with an agent connected (app/room_agent.py, agent_worker --room), with stand-ins for the CLIs: nothing is spent.

    cd service_manager && .venv/bin/python tests/test_room_agent.py
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp()).resolve()
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret", "EMAIL_VERIFY_REQUIRED": "0",
                   "PATH": f"{TMP / 'bin'}:{os.environ['PATH']}"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient                      # noqa: E402

from app import agent_worker, main, mcp_tokens, models, project_runtime, registry, room_agent, room_files, room_live, room_tidy, rooms, security   # noqa: E402
from app.db import SessionLocal                                # noqa: E402
from app.deps import portal_token                              # noqa: E402
from app.routers import chat, mcp                                    # noqa: E402

c = TestClient(main.app)
ROOM = "chat/lab"
FAKE = f'''#!{sys.executable}
import json, os, sys, time
said = sys.stdin.read()
with open({str(TMP / "calls")!r}, "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "said": said, "cwd": os.getcwd(), "env": dict(os.environ)}}) + "\\n")
if "SLEEP" in said: time.sleep(30)
bad = "BREAK" in said
step = "STEP" in said
if "claude" in sys.argv[0]:
    if step: print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": "looking"}}, {{"type": "tool_use"}}]}}}}), flush=True); time.sleep(1)
    print(json.dumps({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": "answer"}}]}}}}))
    print(json.dumps({{"type": "result", "is_error": bad, "result": "OAuth session expired, failed to authenticate" if bad else "answer", "session_id": "s-1", "usage": {{"input_tokens": 3, "output_tokens": 2}}, "total_cost_usd": 0.01}}))
else:
    for e in ({{"type": "thread.started", "thread_id": "t-1"}}, *([{{"type": "item.completed", "item": {{"type": "agent_message", "text": "looking", "phase": "commentary"}}}}] if step else []), {{"type": "item.completed", "item": {{"type": "agent_message", "text": "codex answer"}}}}, {{"type": "turn.completed", "usage": {{"input_tokens": 5}}}}): print(json.dumps(e))
'''


def calls():
    f = TMP / "calls"
    out = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    f.unlink(missing_ok=True)
    return out


class RoomAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (TMP / "bin").mkdir()
        for n in ("claude", "codex"):
            (TMP / "bin" / n).write_text(FAKE)
            (TMP / "bin" / n).chmod(0o755)
        c.post("/api/auth/setup", json={"password": "admin-pass-1"})
        for name, kind, caps in (("chat", "rack", {"multi_project": True, "owner_rooms": True}), ("note", "note", {"multi_project": True, "tags": True})):
            d = registry.service_dir(name)
            (d / "projects" / "lab").mkdir(parents=True)
            (d / "service.json").write_text(json.dumps({"kind": kind, "mode": "managed", "capabilities": caps}))
        cls.h = {}
        with SessionLocal() as db:
            for name, role in (("ann", "manager"), ("kim", "user"), ("lee", "user"), ("bob", "user")):
                u = models.User(username=name, email=f"{name}@x.org", role=role, is_active=True, email_verified=True, password_hash=security.hash_password("pw-12345678"))
                u.email_verified_at = models.datetime.utcnow()
                db.add(u); db.commit()
                cls.h[name] = {"Authorization": f"Bearer {portal_token(u)}"}
        cls.sid = c.put("/api/share-sets", headers=cls.h["ann"], json={"sets": [{"name": "lab", "members": {"note": "lab"}}]}).json()["sets"][0]["id"]
        c.post("/api/chat/rooms", headers=cls.h["ann"], json={"service": "chat", "project": "lab"})
        assert c.put("/api/chat/room", headers=cls.h["ann"], json={"room": ROOM, "groups": [cls.sid], "ask": "kim"}).status_code == 200

    def setUp(self):
        self.connect("claude")
        with SessionLocal() as db:
            db.query(models.ChatMessage).delete(); db.query(models.AgentRun).delete(); db.commit()
        (room_agent.folder(ROOM) / "session.json").unlink(missing_ok=True)
        self.talk(False)
        self.assertEqual(self.room("ann", agents={"kim": True}).status_code, 200)
        calls()
        p = mock.patch.object(room_agent, "kick"); self.kick = p.start(); self.addCleanup(p.stop)

    def room(self, who, **b):
        return c.put("/api/chat/room", headers=self.h[who], json={"room": ROOM, **b})

    def connect(self, agent, by="ann"):
        f = project_runtime.project_dir("chat", "lab") / "room.json"
        f.unlink(missing_ok=True)
        if agent:
            f.write_text(json.dumps({"agent": agent, "by": by}))

    def talk(self, on, who="kim"):
        r = c.put("/api/chat/agent/talk", headers=self.h[who], json={"room": ROOM, "talk": on})
        self.assertEqual(r.status_code, 200, r.text)

    def say(self, who, body, **more):
        r = c.post("/api/chat/messages", headers=self.h[who], json={"room": ROOM, "body": body, **more})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["id"]

    def post(self, what, who="kim"):
        return c.post(f"/api/chat/agent/{what}", headers=self.h[who], json={"room": ROOM})

    def seen(self, who="ann"):
        return c.get("/api/chat/messages", headers=self.h[who], params={"room": ROOM}).json()

    def later(self, s=5):
        """The held deliveries are `s` seconds older."""
        with SessionLocal() as db:
            for r in db.query(models.AgentRun).filter_by(status="held"):
                r.created_at -= timedelta(seconds=s)
            db.commit()

    def test_straight(self):
        self.say("kim", "first"); self.say("ann", "second")
        self.kick.assert_called_with(ROOM)
        agent_worker.room_main(ROOM)
        got = calls()
        self.assertEqual(len(got), 1)                                     # both in one go
        self.assertIn("first", got[0]["said"]); self.assertIn("second", got[0]["said"])
        last = self.seen("kim")["messages"][-1]
        self.assertEqual((last["body"], last["via"], last["author_name"]), ("answer", "agent-claude", "Claude"))
        self.assertIsNone(self.seen()["me"]["agent"]["run"])
        # Shut in: no tools of this computer, none of the portal's secrets, none of the account's own settings.
        argv, env = got[0]["argv"], got[0]["env"]
        self.assertIn("--restricted", argv); self.assertNotIn("bypassPermissions", argv)
        self.assertEqual(argv[argv.index("--tools") + 1], "Read")
        self.assertFalse([k for k in env if k.startswith("PORTAL_")])
        self.assertIn("agent_rooms/chat__lab/work-", got[0]["cwd"])
        # The next one goes on in the same conversation, and brings only what is new.
        self.say("kim", "third"); agent_worker.room_main(ROOM)
        got = calls()
        self.assertEqual(got[0]["argv"][-2:], ["--resume", "s-1"]); self.assertNotIn("first", got[0]["said"])
        self.assertEqual(c.get("/api/chat/unread", headers=self.h["kim"]).status_code, 200)

    def tidy_file(self):
        room_tidy._file(ROOM).unlink(missing_ok=True); room_tidy._day(ROOM).unlink(missing_ok=True)

    def test_tidy(self):
        """Put into the group's notes by a run of its own: it writes there alone, and the conversation goes on as it was."""
        self.tidy_file(); self.addCleanup(self.tidy_file)
        with SessionLocal() as db:
            db.add(models.ServicePermission(user_id=db.query(models.User).filter_by(username="kim").one().id, service_name="note", project="lab")); db.commit()
        self.assertEqual(self.post("tidy").status_code, 409)                # nothing said
        self.say("kim", "we take 40 torr"); agent_worker.room_main(ROOM); calls()
        kept = (room_agent.folder(ROOM) / "session.json").read_text()
        self.assertEqual(self.post("tidy", "bob").status_code, 403)
        self.assertEqual(self.post("tidy").status_code, 200)
        self.assertEqual(self.post("tidy").status_code, 409)                # one at a time
        self.say("kim", "and next?")                                        # waiting with it: answered first, and not merged into it
        agent_worker.room_main(ROOM)
        talk, tidy = calls()
        self.assertIn("and next?", talk["said"]); self.assertNotIn("/tidy", talk["said"]); self.assertNotIn("we take", talk["said"])
        self.assertIn("into the notes of note/lab", tidy["said"]); self.assertIn("You may change only: note/lab.", tidy["said"])
        self.assertIn("we take 40 torr", tidy["said"]); self.assertNotIn("/tidy", tidy["said"]); self.assertNotIn("and next?", tidy["said"])
        self.assertNotIn("--resume", tidy["argv"]); self.assertIn("--restricted", tidy["argv"])
        self.assertEqual((room_agent.folder(ROOM) / "session.json").read_text(), kept)
        # What came after it is the next one's; its own answer is not.
        with SessionLocal() as db:
            self.assertEqual([m.body for m in room_tidy.said(db, ROOM)], ["and next?", "answer"])
            self.assertEqual(room_agent.words(db, ROOM), [])

    def test_tidy_daily(self):
        self.tidy_file(); self.addCleanup(self.tidy_file)
        self.assertEqual(self.room("kim", tidy=True).status_code, 403)
        self.assertTrue(self.room("ann", tidy=True).json()["tidy"]["on"])
        self.addCleanup(lambda: rooms.write("chat", "lab", {**rooms.read("chat", "lab"), "tidy": False}))
        self.talk(True); self.say("kim", "xxx"); [self.say("kim", "z" * 8000) for _ in range(7)]; self.say("kim", "yyy")
        runs = lambda: [m["body"] for m in self.seen()["messages"] if m["run"]]      # noqa: E731
        room_tidy.round_(); self.assertEqual(runs(), [])                     # turned on today: from tomorrow
        room_tidy._day(ROOM).write_text("2026-01-01")
        room_tidy.round_(); room_tidy.round_(); self.assertEqual(runs(), ["/tidy"])
        agent_worker.room_main(ROOM)
        self.assertIn("xxx", calls()[0]["said"])
        self.assertIn("남은 글은", self.seen()["messages"][-1]["body"])     # more than one takes: the rest is not lost
        self.assertEqual(self.seen()["me"]["agent"]["waiting"], 9)           # nor handed over by it
        room_tidy._day(ROOM).write_text("2026-01-01"); room_tidy.round_(); agent_worker.room_main(ROOM)
        said = calls()[0]["said"]; self.assertIn("yyy", said); self.assertNotIn("xxx", said)
        room_tidy._day(ROOM).write_text("2026-01-01"); room_tidy.round_(); self.assertEqual(len(runs()), 2)      # nothing new: no run

    def test_tidy_private(self):
        """A private room goes to its owner's own notes, never where the group reads; without such notes, nowhere."""
        self.tidy_file(); self.addCleanup(self.tidy_file)
        mine = project_runtime.project_dir("chat", "lab") / ".owner"; mine.write_text("ann"); self.addCleanup(mine.unlink)
        self.say("ann", "secret")
        self.assertEqual(self.post("tidy", "ann").status_code, 409)
        own = project_runtime.projects_root("note") / "chat"; own.mkdir(exist_ok=True); (own / ".owner").write_text("ann")
        self.addCleanup(lambda: ((own / ".owner").unlink(), own.rmdir()))
        with SessionLocal() as db:
            ann = db.query(models.User).filter_by(username="ann").one()
            self.assertEqual(room_tidy.scope(db, ROOM, [ann]), f"{ROOM},note/chat")
        self.assertEqual(self.post("tidy", "ann").status_code, 200)
        self.assertEqual(self.post("tidy", "kim").status_code, 409)          # asked in, but not to those notes
        (own / ".owner").write_text("bob")
        with SessionLocal() as db:
            self.assertEqual(room_tidy.place(db, ROOM), "")

    def test_tidy_leaves_out_what_was_said_to_others(self):
        """It reaches the note and the inbox alone; what was said before the room was opened, or in other groups, stays out."""
        self.tidy_file(); self.addCleanup(self.tidy_file)
        folder = project_runtime.project_dir("chat", "lab")
        self.addCleanup(lambda: (folder / ".opened").unlink(missing_ok=True))
        real = registry.share_sets()
        more = [{**s, "members": {**s["members"], "inbox": "lab", "jobboard": "lab"}} for s in real[0]]
        new = lambda: [m.body for m in room_tidy.said(db, ROOM)]            # noqa: E731
        with SessionLocal() as db:
            ann = db.query(models.User).filter_by(username="ann").one()
            with mock.patch.object(registry, "share_sets", lambda: (more, True)):
                self.assertEqual(room_tidy.scope(db, ROOM, [ann]), f"{ROOM},note/lab,inbox/lab")
            run = models.AgentRun(user_id=ann.id, service="chat", project="lab", provider="claude", room=ROOM, task=f"tidy {ROOM}", status="done")
            db.add(run); db.commit()
            g = mock.Mock(who=f"mcp-agent-run-{run.id}", scope=f"{ROOM},note/lab")
            with self.assertRaisesRegex(mcp.ToolError, "정리할 때는"):
                asyncio.run(mcp._room_files(None, g, {}))
            self.say("kim", "private"); time.sleep(.02); (folder / ".opened").touch(); time.sleep(.02)
            self.assertEqual(new(), [])
            self.say("kim", "open"); self.assertEqual(new(), ["open"])
            self.assertEqual(self.room("ann", groups=[self.sid]).status_code, 200); self.assertEqual(new(), ["open"])      # the same ones
            self.assertEqual(self.room("ann", groups=[]).status_code, 200); self.assertEqual(new(), [])
            self.assertEqual(self.room("ann", groups=[self.sid]).status_code, 200)
            self.say("kim", "after"); self.assertEqual(new(), ["after"])

    def test_discussion(self):
        self.talk(True)
        self.say("kim", "idea one"); self.say("ann", "idea two")
        self.assertEqual(self.seen()["me"]["agent"]["waiting"], 2)
        self.kick.assert_not_called()
        self.assertEqual(self.post("deliver", "lee").status_code, 403)    # not in the room
        self.assertEqual(self.post("deliver", "kim").json()["run"]["status"], "held")
        self.assertEqual(self.post("deliver", "ann").status_code, 409)    # one at a time
        self.assertIsNone(self.post("stop", "ann").json()["run"])         # someone else takes it back in time
        self.later(); agent_worker.room_main(ROOM)
        self.assertEqual(calls(), [])
        self.assertEqual(self.seen()["me"]["agent"]["waiting"], 2)        # still to be handed over
        self.post("deliver"); self.later(); agent_worker.room_main(ROOM)
        got = calls()
        self.assertIn("idea one", got[0]["said"]); self.assertIn("idea two", got[0]["said"]); self.assertNotIn("/deliver", got[0]["said"])
        self.assertEqual(self.post("deliver").status_code, 409)           # nothing new
        self.say("ann", "@agent now")                                     # called by name: held the same
        self.assertEqual(self.seen()["me"]["agent"]["run"]["status"], "held")

    def test_held_is_not_taken_early(self):
        self.talk(True); self.say("kim", "wait"); self.post("deliver")
        with SessionLocal() as db:
            self.assertIsNone(room_agent.take(db, ROOM))

    def test_failure_is_said_and_words_come_again(self):
        self.say("kim", "BREAK this"); agent_worker.room_main(ROOM)
        run = self.seen()["messages"][-1]["run"]
        self.assertEqual(run["status"], "failed"); self.assertIn("claude auth login", run["result"])
        calls(); self.say("kim", "and more"); agent_worker.room_main(ROOM)
        self.assertIn("BREAK this", calls()[0]["said"])

    def test_stop_running(self):
        import threading
        import time
        self.say("kim", "SLEEP")
        t = threading.Thread(target=agent_worker.room_main, args=(ROOM,)); t0 = time.time(); t.start()
        while not (TMP / "calls").exists() and time.time() - t0 < 10:
            time.sleep(.1)
        self.assertTrue(room_agent.working(ROOM))
        self.assertEqual(self.post("stop").json()["run"]["status"], "stopping")
        t.join(12)
        self.assertLess(time.time() - t0, 15)
        self.assertEqual(self.seen()["messages"][-1]["run"]["status"], "stopped")
        self.assertFalse(room_agent.working(ROOM))

    def test_whose_rights(self):
        self.connect("claude", by="kim")                                  # not a manager: not theirs to lend
        self.say("ann", "hello")
        self.assertFalse(self.seen()["me"]["agent"]["ready"]); self.kick.assert_not_called()
        self.connect("claude"); self.say("ann", "hello")
        self.connect("codex"); agent_worker.room_main(ROOM)               # changed on the way: not run
        self.assertEqual((calls(), self.seen()["messages"][-1]["run"]["status"]), ([], "failed"))
        self.connect(None)
        self.assertIsNone(self.seen()["me"]["agent"]); self.assertEqual(self.post("deliver").status_code, 400)

    def test_scope_and_what_its_token_may_not(self):
        with SessionLocal() as db:
            SCOPE = room_agent.scope(db, ROOM)                                # noqa: N806
        self.assertEqual(SCOPE, f"{ROOM},set:{self.sid}")
        self.assertEqual(mcp_tokens.expand(SCOPE), [ROOM, "note/lab"])
        g = mock.Mock(who="mcp-agent-run-7", scope=SCOPE)
        for room in ("system", "portal", "chat/other"):
            self.assertRaises(mcp.ToolError, mcp._room_ok, g, room)
        self.assertEqual(mcp._room_ok(g, ROOM), ROOM)
        self.assertRaises(mcp.ToolError, mcp._may_read_host, g, {"path": "/etc/hosts"})

    def test_commands_and_codex(self):
        put = lambda who, on, gid=None: c.put("/api/chat/room", headers=self.h[who], json={"room": ROOM, "commands": {gid or self.sid: on}})   # noqa: E731
        self.assertEqual(put("kim", True).status_code, 403)
        self.assertEqual(put("ann", True, "another").status_code, 403)
        self.connect("codex")
        self.say("ann", "a"); agent_worker.room_main(ROOM)
        argv = calls()[0]["argv"]
        self.assertIn("shell_tool", argv); self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", argv)
        fs = next(a for a in argv if a.startswith("permissions.room.filesystem"))
        self.assertNotIn(":root", fs); self.assertEqual(fs.count('"="read"'), 3)      # the least it starts with, its own folder, the work folder
        self.assertEqual(self.seen()["messages"][-1]["body"], "codex answer")
        self.say("ann", "again"); agent_worker.room_main(ROOM)
        argv = calls()[0]["argv"]
        self.assertNotIn("--no-subagents", argv)                          # codex refuses it with `resume`
        self.assertIn("shell_tool", argv); self.assertEqual(argv[-3:], ["resume", "t-1", "-"])
        self.assertTrue(put("ann", True).json()["commands"][0]["on"])
        self.say("ann", "b"); agent_worker.room_main(ROOM)
        argv = calls()[0]["argv"]
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", argv); self.assertNotIn("shell_tool", argv)
        self.assertNotIn("resume", argv)                                  # another reach, another conversation
        put("ann", False)
        self.assertFalse(room_agent.commands(ROOM))

    def test_who_may_use_it(self):
        self.room("ann", ask="bob")
        role = lambda: {p["username"]: p["agent"] for p in self.room("ann").json()["people"]}             # noqa: E731
        self.assertEqual({k: role()[k] for k in ("ann", "kim", "bob")}, {"ann": "role", "kim": "given", "bob": ""})
        self.assertEqual(self.room("bob", agents={"bob": True}).status_code, 403)
        self.say("bob", "delete everything")                              # kept for the people, not for the agent
        self.say("bob", "@agent delete everything"); self.say("bob", "/deliver 2")
        self.kick.assert_not_called()
        self.assertEqual(self.post("deliver", "bob").status_code, 403)
        self.assertFalse(self.seen("bob")["me"]["agent"]["can"])
        self.say("kim", "thanks"); agent_worker.room_main(ROOM)
        said = calls()[0]["said"]
        self.assertIn("thanks", said); self.assertNotIn("delete everything", said)
        # Handed over by someone who may, a discussion goes whole, and says who may not ask.
        self.talk(True); self.say("bob", "bobs idea"); self.say("kim", "kims idea")
        self.post("deliver", "kim"); self.post("stop", "bob")             # taken back: it opened nothing
        self.talk(False); self.say("kim", "only mine"); agent_worker.room_main(ROOM)
        said = calls()[0]["said"]
        self.assertIn("kims idea", said); self.assertNotIn("bobs idea", said)
        self.talk(True); self.say("bob", "second idea"); self.post("deliver", "kim"); self.later(); agent_worker.room_main(ROOM)
        said = calls()[0]["said"]
        self.assertIn("second idea", said); self.assertIn("bob [may not use you]", said)
        # Taken from them between writing and the run: not heard.
        self.talk(False); self.say("kim", "too late"); self.room("ann", agents={"kim": False}); agent_worker.room_main(ROOM)
        self.assertEqual(calls(), [])
        # Given for the groups the room was in.
        self.room("ann", agents={"kim": True}); self.room("ann", groups=[self.sid])
        self.assertEqual(role()["kim"], "")

    def test_zz_group_manager(self):
        """The admin of every project in the room's groups may use it and give it; of some only, not."""
        with SessionLocal() as db:
            bob = db.query(models.User).filter_by(username="bob").first().id
            db.query(models.ServicePermission).filter_by(user_id=bob).delete()
            db.add(models.ServicePermission(user_id=bob, service_name="chat", project="lab", is_admin=True)); db.commit()
            self.assertFalse(room_agent.may_use(db, ROOM, db.get(models.User, bob)))
            self.assertEqual(self.room("bob", agents={"bob": True}).status_code, 403)
            db.add(models.ServicePermission(user_id=bob, service_name="note", project="lab", is_admin=True)); db.commit()
            self.assertTrue(room_agent.may_use(db, ROOM, db.get(models.User, bob)))
        self.assertEqual(self.room("bob", agents={"kim": True}).status_code, 200)

    def test_given_changes_only_what_they_may_and_no_files(self):
        """Handed over by someone who was given it: told so, and held to it by the portal."""
        self.room("ann", commands={self.sid: True})
        self.say("kim", "please"); agent_worker.room_main(ROOM)
        got = calls()[0]
        self.assertIn("NOTICE: handed to you in chat/lab by kim, not a manager. You may change only: chat/lab. Read only: note/lab. No file changes", got["said"])
        self.assertIn("--restricted", got["argv"])
        self.say("ann", "please"); agent_worker.room_main(ROOM)
        got = calls()[0]
        self.assertNotIn("NOTICE", got["said"]); self.assertIn("bypassPermissions", got["argv"])
        self.say("kim", "one"); self.say("ann", "two"); agent_worker.room_main(ROOM)      # both ask: the narrower
        self.assertIn("--restricted", calls()[0]["argv"])
        self.talk(True); self.say("kim", "one"); self.post("deliver", "ann"); self.later(); agent_worker.room_main(ROOM)
        self.assertIn("bypassPermissions", calls()[0]["argv"])                            # a manager handed it over
        self.room("ann", commands={self.sid: False})
        with SessionLocal() as db:
            kim = db.query(models.User).filter_by(username="kim").first()
            SCOPE = room_agent.scope(db, ROOM, [kim])                                      # noqa: N806
            self.assertEqual(SCOPE, f"{ROOM},set:{self.sid},ro:note/lab")
            run = models.AgentRun(user_id=1, service="chat", project="lab", provider="claude", room=ROOM, task="t", status="running")
            db.add(run); db.commit(); run_id = run.id
            token = mcp_tokens.issue(db, f"mcp-agent-run-{run.id}", db.query(models.User).filter_by(username="ann").first(), True, 1, SCOPE)
        def tool(name, **args):
            r = c.post("/mcp", headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"},
                       json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()["result"]["content"][0]["text"]
        self.assertIn("읽기만", tool("add_note", title="x", body="y"))
        g = mock.Mock(who=f"mcp-agent-run-{run_id}", scope=SCOPE, home={})
        with mock.patch.object(mcp, "_self", mock.AsyncMock(return_value="read")):
            self.assertEqual(asyncio.run(mcp._portal(None, g, "note", "GET", "notes", "lab")), "read")
        self.assertRaises(mcp.ToolError, asyncio.run, mcp._chat_send(None, g, {"room": "note/lab", "text": "x"}))
        self.assertNotIn("Other connections", mcp._instructions(g))
        self.assertRaises(mcp.ToolError, asyncio.run, mcp._as_sender(None, g, "GET", "inbox", "mine"))     # no group of the room has it
        for name, args in (("list_issues", {}), ("agent_run", {}), ("delegate", {"service": "note", "task": "x"})):
            self.assertIn("대화방의 agent는 쓸 수 없는", tool(name, **args))

    def test_a_conversation_per_reach(self):
        """What someone who may little says is not in the conversation a manager's run goes on in, nor the other way, files too."""
        def one(who):
            self.say(who, "hello"); agent_worker.room_main(ROOM)
            got = calls()[0]
            return got["cwd"], "--resume" in got["argv"]
        kim, ann = one("kim"), one("ann")
        self.assertEqual((kim[1], ann[1]), (False, False)); self.assertNotEqual(kim[0], ann[0])
        self.assertEqual((one("ann"), one("ann")), ((ann[0], True), (ann[0], True)))
        self.assertEqual((one("kim"), one("ann")), ((kim[0], False), (ann[0], False)))   # one at most: another reach begins anew
        self.assertEqual(len(json.loads((room_agent.folder(ROOM) / "session.json").read_text())), 1)
        self.room("ann", commands={self.sid: True})
        wide = one("ann")
        self.assertFalse(wide[1]); self.assertNotIn(wide[0], (kim[0], ann[0]))            # the computer open: another again
        self.assertEqual(one("kim"), (kim[0], False))
        self.room("ann", commands={self.sid: False}, fresh=True)
        self.assertEqual(one("ann"), (ann[0], False))

    def test_progress_is_said_as_it_works(self):
        for agent, answer in (("claude", "answer"), ("codex", "codex answer")):
            self.connect(agent)
            c.post("/api/chat/read", headers=self.h["ann"], json={"room": ROOM, "id": self.say("kim", "STEP")})
            agent_worker.room_main(ROOM)
            self.assertEqual([m["body"] for m in self.seen()["messages"][-2:]], ["[진행] looking", answer])
            self.assertEqual(c.get("/api/chat/unread", headers=self.h["ann"]).json()["rooms"][ROOM]["unread"], 1)    # the answer alone
        self.say("kim", "next"); calls(); agent_worker.room_main(ROOM)
        self.assertNotIn("looking", calls()[0]["said"])

    def test_progress_lines_of_another_shape(self):
        told = []
        p = agent_worker._Progress("claude", told.append)
        p('{"type": "assistant", "message": "x"}\n{"type": "assistant", "message": {"content": [3]}}\n')
        p('{"type": "assistant", "message": {"content": [{"type": "text", "text": "a"}, {"type": "tool_use"}]}}\n' * 60)
        self.assertEqual(told, ["a"] * 50)

    def test_given_words_are_marked_in_a_managers_run(self):
        self.talk(True)
        self.say("kim", "kim's words"); self.post("deliver", "ann"); self.later(); agent_worker.room_main(ROOM)
        self.assertIn("kim [may not use you]", calls()[0]["said"])
        self.say("kim", "more"); self.post("deliver", "kim"); self.later(); agent_worker.room_main(ROOM)
        self.assertNotIn("kim [may not use you]", calls()[0]["said"])

    def live(self, agent):
        self.connect(agent)
        self.assertEqual(self.room("ann", live=True).status_code, 200)
        self.addCleanup(room_live.put, ROOM, False)

    def test_live_is_its_managers_alone(self):
        self.assertEqual(self.room("kim", live=True).status_code, 403)
        self.connect("claude", by="bob")
        self.assertEqual(self.room("ann", live=True).status_code, 403)          # whose rights it would have
        self.live("claude")
        info = self.room("ann").json()
        self.assertTrue(info["live"]["on"] and info["live"]["command"].endswith(ROOM))
        self.assertFalse(info["live"]["ready"] or info["can_lend"])
        self.assertEqual({p["username"] for p in info["people"] if p["agent"]}, {"ann"})
        self.assertNotIn("command", c.get("/api/chat/room", headers=self.h["kim"], params={"room": ROOM}).json()["live"] or {})
        self.say("kim", "do it")                                                 # given the agent, but not this one
        self.assertFalse(self.kick.called)
        self.assertEqual(self.post("deliver").status_code, 403)
        self.say("ann", "hello")
        agent_worker.room_main(ROOM)
        self.assertEqual(calls(), [])                                            # the portal starts nothing in its place
        with SessionLocal() as db:
            self.assertIn("켜 둔 세션", db.query(models.AgentRun).order_by(models.AgentRun.id.desc()).first().result)
        self.connect("codex")                                                    # connected anew: not the old one's session
        self.assertEqual(room_live.read(ROOM), {})
        self.connect("claude")                                                   # and back: it has to be chosen again
        self.assertEqual(room_live.read(ROOM), {})

    def test_live_claude_channel(self):
        self.live("claude")
        home = mock.patch.object(room_live.Path, "home", return_value=Path(tempfile.mkdtemp(dir="/tmp"))); home.start(); self.addCleanup(home.stop)
        env = {**os.environ, "HOME": str(room_live.Path.home())}
        p = subprocess.Popen([sys.executable, str(room_live.SCRIPT), "--channel", ROOM], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(lambda: (p.stdin.close(), p.wait(5), p.stdout.close()))
        put = lambda **m: (p.stdin.write(json.dumps({"jsonrpc": "2.0", **m}) + "\n"), p.stdin.flush())      # noqa: E731
        hear = lambda: json.loads(p.stdout.readline())                                                       # noqa: E731
        put(id=1, method="initialize", params={})
        self.assertIn("claude/channel", hear()["result"]["capabilities"]["experimental"])
        put(method="notifications/initialized")
        for _ in range(50):
            if room_live.ready(ROOM):
                break
            time.sleep(.1)
        with room_live._claude(ROOM) as s:
            s.sendall(b"not json\n")                                             # it hangs up, and goes on listening
        self.say("ann", "how many?")
        t = threading.Thread(target=agent_worker.room_main, args=(ROOM,)); t.start()
        m = hear()
        self.assertEqual(m["method"], "notifications/claude/channel")
        self.assertIn("how many?", m["params"]["content"])
        run = m["params"]["meta"]["run"]
        say = lambda i, **a: (put(id=i, method="tools/call", params={"name": "reply", "arguments": a}), hear())[1]["result"]["isError"]     # noqa: E731
        self.assertTrue(say(2, run="0", text="to another", done=True))           # an answer to what nobody asks any more
        self.assertFalse(say(3, run=run, text="counting", done=False))
        put(method="notifications/claude/channel/permission_request", params={"request_id": "abcde", "tool_name": "Bash", "input_preview": "secret"})
        self.assertFalse(say(4, run=run, text="three", done=True))
        t.join(10)
        said = [m["body"] for m in self.seen()["messages"] if m.get("via")]
        self.assertEqual(said, ["[진행] counting", f"[진행] {room_live.WAITING}: Bash", "three"])

    def test_live_codex(self):
        self.live("codex")
        room_live.put(ROOM, True, "t-1")
        did = []
        ev = lambda what, of, **p: {"method": what, "params": {"threadId": "t-1", "turnId": of, **p}}    # noqa: E731
        msg = lambda text, phase: {"item": {"type": "agentMessage", "text": text, "phase": phase}}           # noqa: E731

        class Fake:
            def __enter__(s): s.q = []; return s
            def __exit__(s, *_): pass
            def next(s): return s.q.pop(0) if s.q else None
            def call(s, what, **p):
                did.append((what, p))
                if what != "thread/queue/add":
                    return {}
                mine = {"item": {"type": "userMessage", "clientId": p["clientUserMessageId"]}}
                s.q = [ev("item/completed", "other", **msg("typed in the terminal", "final_answer")), ev("turn/completed", "", turn={"id": "other", "status": "completed"}),
                       ev("item/started", "mine", **mine)]
                if "SLEEP" not in p["input"][0]["text"]:
                    s.q += [ev("item/completed", "mine", **msg("looking", "commentary")), {"id": 9, **ev("item/commandExecution/requestApproval", "mine")},
                            ev("item/completed", "mine", **msg("three", "final_answer")), ev("turn/completed", "", turn={"id": "mine", "status": "completed"})]
                return {"queuedSubmission": {"id": "q-1"}}
        with mock.patch.object(room_live, "Codex", Fake):
            self.say("ann", "how many?")
            agent_worker.room_main(ROOM)
            self.assertEqual([m["body"] for m in self.seen()["messages"] if m.get("via")], ["[진행] looking", f"[진행] {room_live.WAITING}", "three"])
            self.assertEqual(calls(), [])
            self.say("ann", "SLEEP")
            t = threading.Thread(target=agent_worker.room_main, args=(ROOM,)); t.start()
            time.sleep(1)
            self.post("stop", "ann")
            t.join(10)
        self.assertEqual(did[-1], ("turn/interrupt", {"threadId": "t-1", "turnId": "mine"}))

    def test_events(self):
        """Something new in the room is said at once, to those who may read it, and for as long as they may."""
        async def go():
            h = self.h["kim"]["Authorization"]
            s = chat._changes(h, ROOM, chat._may_hear(h, ROOM))
            self.assertEqual(await anext(s), "data: changed\n\n")
            self.say("ann", "new")
            self.assertEqual(await asyncio.wait_for(anext(s), 3), "data: changed\n\n")
            room_agent.stop(SessionLocal(), ROOM)                         # no message, only the run
            self.assertEqual(await asyncio.wait_for(anext(s), 3), "data: changed\n\n")
            with mock.patch.object(chat, "_may_hear", side_effect=chat.HTTPException(403)), mock.patch.object(chat.asyncio, "sleep", mock.AsyncMock()):
                with self.assertRaises(StopAsyncIteration):
                    await anext(s)
        asyncio.run(go())
        self.assertEqual(c.get("/api/chat/events", params={"room": ROOM}).status_code, 401)
        self.assertEqual(c.get("/api/chat/events", headers=self.h["lee"], params={"room": ROOM}).status_code, 403)

    def test_folders(self):
        """What a manager named is read through the portal, and nothing beside it."""
        top = TMP / "runs"; (top / "deep").mkdir(parents=True); (top / ".git").mkdir()
        (top / "deep" / "beam.csv").write_text("x" * 20_000 + "END"); (top / ".env").write_text("SECRET"); (TMP / "runs2").mkdir()
        (TMP / "runs2" / "out.txt").write_text("outside"); (top / "link.txt").symlink_to(TMP / "runs2" / "out.txt"); (top / "p.png").write_bytes(b"\x89PNG....")
        os.mkfifo(top / "pipe")
        put = lambda who, *d: self.room(who, folders=list(d))             # noqa: E731
        self.assertEqual(put("kim", str(top)).status_code, 403)
        home = Path.home()
        for bad in ("/", "/Users", "runs", str(home), str(home.parent), str(home / "Library"), str(TMP), str(TMP / "data"), str(TMP / "data" / "chat"), str(top / ".git"), str(TMP / "nope")):
            self.assertEqual(put("ann", bad).status_code, 400, bad)
        for bad in ("/etc", "/usr/share", "/private/var" if sys.platform == "darwin" else "/var/log"):
            self.assertIn("시스템", put("ann", bad).json()["detail"])
        p = mock.patch.object(room_files, "SYSTEM", ()); p.start(); self.addCleanup(p.stop)       # this test's own folder is a temporary one
        self.assertEqual(put("ann", str(top)).json()["folders"], [str(top)])
        self.assertEqual(c.get("/api/chat/room", headers=self.h["kim"], params={"room": ROOM}).json()["folders"], [])
        self.assertTrue(room_files._under(Path("/a/\u1112\u1161\u11ab/b"), Path("/A/\ud55c")))
        look = lambda *a, **k: room_files.look(ROOM, *a, **k)             # noqa: E731
        self.assertEqual(look(), {"folders": [str(top)]})
        self.assertEqual([Path(x["path"]).name for x in look(str(top))["names"]], ["deep", "link.txt", "p.png", "pipe"])
        self.assertEqual([x["path"] for x in look(str(top), "BEAM")["found"]], [str(top / "deep" / "beam.csv")])
        page = look(str(top / "deep" / "beam.csv")); self.assertEqual(page["next"], 20_000)
        self.assertEqual(look(page["path"], start=page["next"])["text"], "END")
        self.assertEqual(look(str(top / "p.png"))[1], "image/png")
        for bad in (".env", "link.txt", "../runs2/out.txt", ".git", "pipe", "no.txt", ".."):
            self.assertRaises(room_files.Refused, look, str(top / bad))
        self.assertRaises(room_files.Refused, room_files.look, "chat/other", str(top))
        # By the token of the room's run only, and the agent is told of them.
        self.say("kim", "hello"); agent_worker.room_main(ROOM)
        self.assertIn(str(top), calls()[0]["said"])
        g = mock.Mock(who="mcp-analysis", scope=ROOM)
        self.assertRaises(mcp.ToolError, asyncio.run, mcp._room_files(None, g, {}))
        room_agent.shut(ROOM)                                             # the room's groups change
        self.assertRaises(room_files.Refused, look, str(top))

    def test_zz_deleted_group_does_not_open(self):
        room_agent.set_gate(ROOM, self.sid, True)
        self.assertTrue(room_agent.commands(ROOM))
        from app import rooms
        rooms.write("chat", "lab", {**rooms.read("chat", "lab"), "groups": [self.sid, "gone"]})
        self.assertFalse(room_agent.commands(ROOM))
        room_agent.set_gate(ROOM, self.sid, True)
        self.assertTrue(room_agent.commands(ROOM)); self.assertEqual(rooms.read("chat", "lab")["groups"], [self.sid])
        room_agent.set_gate(ROOM, self.sid, False)

    def test_open_is_for_this_room_as_it_is(self):
        """Who runs a room without being a manager cannot open the computer to it by changing its groups."""
        put = lambda who, **b: c.put("/api/chat/room", headers=self.h[who], json={"room": ROOM, **b})     # noqa: E731
        with SessionLocal() as db:
            lee = db.query(models.User).filter_by(username="lee").first().id
            for svc in ("chat", "note"):
                db.add(models.ServicePermission(user_id=lee, service_name=svc, project="lab", is_admin=True))
            db.commit()
        d = registry.service_dir("note") / "projects" / "two"
        d.mkdir(exist_ok=True)
        sets = c.put("/api/share-sets", headers=self.h["ann"], json={"sets": [{"id": self.sid, "name": "lab", "members": {"note": "lab"}},
                                                                              {"name": "two", "members": {"note": "two"}}]}).json()["sets"]
        two = next(s["id"] for s in sets if s["name"] == "two")
        room_agent.set_gate("chat/other", self.sid, True)                 # another room of the group is open
        self.assertFalse(room_agent.commands(ROOM))
        self.assertEqual(put("ann", groups=[self.sid, two]).status_code, 200)
        self.assertEqual(put("ann", commands={self.sid: True}).status_code, 200)
        self.assertFalse(room_agent.commands(ROOM))                       # one of the two is shut
        r = put("lee", groups=[self.sid])                                 # … and is taken out by who runs the room
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(room_agent.commands(ROOM))
        self.assertEqual(put("lee", commands={self.sid: True}).status_code, 403)
        put("ann", commands={self.sid: True})
        self.assertTrue(room_agent.commands(ROOM))
        room_agent.forget(ROOM)
        self.assertFalse(room_agent.commands(ROOM))

    def test_files(self):
        up = c.post("/api/chat/upload", headers=self.h["kim"], files={"file": ("../a b.txt", b"inside text", "text/plain")}).json()
        self.say("kim", "", attachments=[up]); agent_worker.room_main(ROOM)
        self.assertIn("inside text", calls()[0]["said"])
        works = list(room_agent.folder(ROOM).glob("work-*"))
        self.assertTrue(any(p.name.endswith("txt") for w in works for p in w.iterdir()))
        self.assertFalse(list(room_agent.folder(ROOM).glob("*.txt")))


if __name__ == "__main__":
    unittest.main()
