"""The gates of /mcp, on a throwaway data root, with the note service faked.

    cd service_manager && .venv/bin/python tests/test_mcp.py
"""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.update({
    "PORTAL_DATA_ROOT": str(Path(tempfile.mkdtemp()) / "data"),
    "PORTAL_SECRET_KEY": "test-secret",
    "EMAIL_VERIFY_REQUIRED": "0",
    "SERVICE_PORT_START": "8262", "SERVICE_PORT_END": "8269",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx                                         # noqa: E402
from fastapi.testclient import TestClient            # noqa: E402

from app import main, mcp_tokens, models             # noqa: E402
from app.db import SessionLocal                      # noqa: E402
from app.routers import mcp                          # noqa: E402

c = TestClient(main.app)


def rpc(token, method, params=None, rid=1):
    return c.post("/mcp", headers={"Authorization": f"Bearer {token}"},
                  json={"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})


def call(token, name, /, **args):
    return rpc(token, "tools/call", {"name": name, "arguments": args}).json()["result"]


class Gates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert c.post("/api/auth/setup", json={"password": "admin-pass-1"}).status_code == 200
        cls.db = SessionLocal()
        cls.user = cls.db.query(models.User).filter(models.User.username == "admin").one()
        cls.calls = []
        # Proposals here come from unregistered tokens: in the grace period (sender tests move it).
        mcp.GRACE_UNTIL = "9999-12-31"

        # Stands in for the service behind /pp: a write to `taken` is a conflict.
        async def fake(request, grant, method, path, **kw):
            cls.calls.append((method, path, kw.get("json")))
            if path == "notes/paper":
                return httpx.Response(200, json={"id": "paper", "fields": {"format": "tex"}, "version": "1", "body": "x"})
            if path == "notes/busy" and method == "GET":
                return httpx.Response(200, json={"id": "busy", "title": "b", "fields": {}, "version": "1", "body": "old\n\n"})
            if path == "notes/busy" and sum(c[:2] == ("PUT", "notes/busy") for c in cls.calls) == 1:
                return httpx.Response(409, json={"detail": "moved on", "current": {}})
            if path == "notes/locked" and method == "PUT":
                return httpx.Response(423, json={"detail": "읽기 전용 노트입니다"})
            if path == "notes/locked":
                return httpx.Response(200, json={"id": "locked", "title": "l", "fields": {"readonly": True}, "version": "1", "body": "x"})
            if path == "notes/gone":
                return httpx.Response(404, json={"detail": "그 노트가 없습니다."})
            if path == "notes/taken":
                return httpx.Response(409, json={"detail": "moved on", "current": {}})
            if path == "file":
                return httpx.Response(200, json={"name": kw["files"]["f"][0]})
            if method == "POST":
                return httpx.Response(201, json={"id": "new", "title": "t", "version": "1"})
            if path == "tagged":
                return httpx.Response(200, json={"items": [
                    {"key": "notes", "rec": {"id": "a", "title": "A", "date": "d"}},
                    {"key": "notes", "rec": {"id": "b", "title": "B", "date": "d"}},
                    {"key": "todos", "rec": {"id": "c", "title": "C", "line": 1, "text": "x"}}]})
            if path == "search":
                return httpx.Response(200, json={"hits": [{"id": "b", "title": "B", "line": 3, "text": "x"},
                                                          {"id": "z", "title": "Z", "line": 1, "text": "x"}]})
            return httpx.Response(200, json={"id": "new", "title": "t", "date": "d", "tags": [], "fields": {},
                                             "version": "2", "body": ""})
        cls.real, mcp._note = mcp._note, fake

        async def inbox(request, grant, record, proj=""):
            cls.proposed.append(record)
            return httpx.Response(200, json={**record, "status": "waiting"})       # the inbox answers with the card
        cls.proposed, cls.real_inbox, mcp._inbox = [], mcp._inbox, inbox
        # Which set's inbox (no inbox service installed here): the named set's, else "inbox".
        cls.real_inbox_of, mcp._inbox_of = mcp._inbox_of, lambda g, home: home.get("inbox") or "inbox"

        async def activities(request, grant):
            return httpx.Response(200, json={"activities": [{"id": "a1", "name": "TAMU"}]})
        cls.real_activities, mcp._activities = mcp._activities, activities

    @classmethod
    def tearDownClass(cls):
        mcp._note, mcp._inbox, mcp._activities = cls.real, cls.real_inbox, cls.real_activities
        mcp._inbox_of = cls.real_inbox_of
        cls.db.close()

    def setUp(self):
        self.calls.clear()
        self.proposed.clear()

    def issue(self, write=True, days=30):
        return mcp_tokens.issue(self.db, "t", self.user, write, days)

    def test_create_service_goes_to_the_scaffolder_as_the_token_owner(self):
        tok = self.issue()
        r = call(tok, "create_service", name="Bad Name")          # refused before any job starts
        self.assertTrue(r["isError"])
        self.assertIn("소문자", r["content"][0]["text"])
        r = call(tok, "service_job", job_id="nope")
        self.assertTrue(r["isError"])
        r = call(self.issue(write=False), "create_service", name="fine")
        self.assertIn("쓸 수 없는 도구", r["content"][0]["text"])

    def test_connections_name_the_client_its_token_and_its_calls(self):
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        tok = mcp_tokens.issue(self.db, "conn-test", self.user, False, 30)
        r = c.post("/mcp", headers={"Authorization": f"Bearer {tok}", "X-Forwarded-For": "6.6.6.6, 10.0.0.7"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {"clientInfo": {"name": "claude-code", "version": "9.9"}}})
        sid = r.headers["mcp-session-id"]
        c.post("/mcp", headers={"Authorization": f"Bearer {tok}", "Mcp-Session-Id": sid, "X-Forwarded-For": "6.6.6.6, 10.0.0.7"},
               json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "nope", "arguments": {}}})
        self.assertEqual(c.get("/api/admin/mcp-connections", headers={"Authorization": f"Bearer {tok}"}).status_code, 401)
        rows = [x for x in c.get("/api/admin/mcp-connections", headers={"Authorization": f"Bearer {admin}"}).json()
                if x["token"] == "conn-test"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["client"], rows[0]["calls"], rows[0]["tool"], rows[0]["owner"], rows[0]["write"]),
                         ("claude-code 9.9", 1, "nope", self.user.email or "admin", False))
        self.assertNotIn(sid, str(rows))
        self.assertEqual(rows[0]["where"], "10.0.0.7")           # the hop the front proxy wrote, not the client's claim
        # kept in the DB, so a restart (a fresh process reading the table) still lists it
        self.assertEqual(self.db.get(models.McpConnection, sid).calls, 1)

    def test_no_or_unknown_token_is_refused(self):
        self.assertEqual(c.post("/mcp", json={}).status_code, 401)
        self.assertEqual(rpc("lpm_nope", "ping").status_code, 401)

    def test_expired_and_revoked_tokens_are_refused(self):
        for change in ({"expires_at": mcp_tokens._now() - timedelta(seconds=1)}, {"revoked_at": mcp_tokens._now()}):
            tok = self.issue()
            self.assertEqual(rpc(tok, "ping").status_code, 200)
            row = self.db.query(models.McpToken).filter(models.McpToken.token_hash == mcp_tokens.digest(tok)).one()
            for k, v in change.items():
                setattr(row, k, v)
            self.db.commit()
            self.assertEqual(rpc(tok, "ping").status_code, 401)

    def test_inactive_owner_stops_the_token(self):
        tok = self.issue()
        self.user.is_active = False
        self.db.commit()
        try:
            self.assertEqual(rpc(tok, "ping").status_code, 401)
        finally:
            self.user.is_active = True
            self.db.commit()

    def test_only_the_hash_is_stored(self):
        tok = self.issue()
        hashes = [r.token_hash for r in self.db.query(models.McpToken)]
        self.assertNotIn(tok, hashes)
        self.assertIn(mcp_tokens.digest(tok), hashes)

    def test_token_opens_nothing_but_mcp(self):
        tok = self.issue()
        h = {"Authorization": f"Bearer {tok}"}
        self.assertEqual(c.get("/api/auth/me", headers=h).status_code, 401)
        self.assertEqual(c.get("/api/admin/services/note/sync", headers=h).status_code, 401)

    def test_read_token_cannot_write(self):
        tok = self.issue(write=False)
        names = {t["name"] for t in rpc(tok, "tools/list").json()["result"]["tools"]}
        self.assertEqual(names, {"tags", "find", "related", "my_tasks", "job_context", "job_recipes", "guide", "job_status", "list_services", "search",
                                 "get_record", "by_tag",
                                 "search_notes", "get_note", "note_units", "list_issues", "propose_note", "propose_tags", "propose_activity", "agent_run", "my_proposals", "register_sender",
                                 "chat_rooms", "chat_read", "service_job"})
        r = call(tok, "add_note", title="x", body="y")
        self.assertTrue(r["isError"])
        self.assertEqual(self.calls, [])

    def test_update_needs_a_version_and_a_conflict_writes_nothing(self):
        tok = self.issue()
        self.assertTrue(call(tok, "update_note", id="x", body="b")["isError"])
        self.assertEqual(self.calls, [])
        r = call(tok, "update_note", id="taken", base_version="1", body="b")
        self.assertTrue(r["isError"])
        self.assertIn("get_note", r["content"][0]["text"])

    def test_add_saves_the_body_on_the_version_it_just_got(self):
        r = call(self.issue(), "add_note", title="t", body="#agent/x hello")
        self.assertFalse(r["isError"])
        self.assertEqual(self.calls[1], ("PUT", "notes/new", {"baseVersion": "1", "body": "#agent/x hello"}))

    def test_append_reads_again_when_the_note_moved_on(self):
        r = call(self.issue(), "append_note", id="busy", text=" 새 줄 ")
        self.assertFalse(r["isError"])
        puts = [c for c in self.calls if c[0] == "PUT"]
        self.assertEqual(len(puts), 2)
        self.assertEqual(puts[1][2], {"baseVersion": "1", "body": "old\n\n새 줄\n"})

    def test_append_refuses_a_tex_note_and_empty_text(self):
        tok = self.issue()
        self.assertTrue(call(tok, "append_note", id="paper", text="x")["isError"])
        self.assertTrue(call(tok, "append_note", id="busy", text="  ")["isError"])
        self.assertEqual([c for c in self.calls if c[0] == "PUT"], [])

    def test_read_token_cannot_append(self):
        self.assertTrue(call(self.issue(write=False), "append_note", id="busy", text="x")["isError"])
        self.assertEqual(self.calls, [])

    def test_a_proposal_only_waits_and_a_read_token_may_make_one(self):
        r = call(self.issue(write=False), "propose_note", title="제목", body="본문", why="확인 부탁", tags="#a")
        self.assertFalse(r["isError"])
        self.assertEqual(self.calls, [])                 # the note service was not touched
        rec = self.proposed[0]
        self.assertEqual((rec["target"], rec.get("status"), rec["title"], rec["remark"]), ("note", None, "제목", "확인 부탁"))  # the inbox sets it
        self.assertNotIn("feedback", rec)

    def test_a_proposal_cannot_set_its_own_status_or_feedback(self):
        r = call(self.issue(), "propose_note", title="t", body="b", why="w", status="approved", feedback="ok")
        self.assertFalse(r["isError"])
        self.assertNotIn("status", self.proposed[0])
        self.assertNotIn("feedback", self.proposed[0])

    def test_a_proposal_names_a_new_note_or_a_real_one(self):
        tok = self.issue()
        self.assertTrue(call(tok, "propose_note", body="b", why="w")["isError"])
        self.assertTrue(call(tok, "propose_note", title="t", match_id="busy", body="b", why="w")["isError"])
        self.assertTrue(call(tok, "propose_note", match_id="gone", body="b", why="w")["isError"])
        self.assertEqual(self.proposed, [])
        self.assertFalse(call(tok, "propose_note", match_id="busy", body="b", why="w")["isError"])
        self.assertEqual((self.proposed[0]["mode"], self.proposed[0]["match"]), ("update", {"id": "busy"}))

    def test_a_new_activity_needs_a_name_and_a_real_start(self):
        tok = self.issue(write=False)
        why = {"why": "메일에서"}
        for bad in ({"name": "x"}, {"start": "2026-11-20"}, {"name": "x", "start": "11/20"},
                    {"name": "x", "start": "2026-13-40"}, {"name": "x", "start": "2026-11-20", "startTime": "25:00"},
                    {"name": "x", "start": "2026-11-20", "kind": "잡담"},
                    {"name": "x", "start": "2026-11-20", "tripStart": "2026-11-19"}):
            self.assertTrue(call(tok, "propose_activity", **why, **bad)["isError"], bad)
        self.assertEqual(self.proposed, [])
        r = call(tok, "propose_activity", **why, name="TAMU", start="2026-11-20", kind="연구출장", status="approved", id="x")
        self.assertFalse(r["isError"])
        rec = self.proposed[0]
        self.assertEqual((rec["target"], rec.get("status"), rec["name"], rec["start"]), ("activity", None, "TAMU", "2026-11-20"))
        self.assertTrue(rec["id"].startswith("mcp-"))

    def test_a_new_talk_carries_its_event_session_speaker(self):
        """Review: a new 발표 with parent/session/speaker/affiliation was refused (not in ACTIVITY)."""
        tok = self.issue(write=False)
        r = call(tok, "propose_activity", why="w", name="talk", start="2026-11-20", kind="발표",
                 parent="ev1", session="S1", speaker="Kim", affiliation="IBS")
        self.assertFalse(r["isError"], r)
        rec = self.proposed[0]
        self.assertEqual([rec[k] for k in ("parent", "session", "speaker", "affiliation")], ["ev1", "S1", "Kim", "IBS"])

    def test_an_activity_change_names_a_real_one_and_something_to_change(self):
        tok = self.issue()
        self.assertTrue(call(tok, "propose_activity", why="w", match_id="a1")["isError"])
        self.assertTrue(call(tok, "propose_activity", why="w", match_id="nope", place="x")["isError"])
        self.assertEqual(self.proposed, [])
        self.assertFalse(call(tok, "propose_activity", why="w", match_id="a1", tripStart="2026-11-19")["isError"])
        rec = self.proposed[0]
        self.assertEqual((rec["mode"], rec["match"], rec["tripStart"]), ("update", {"id": "a1"}, "2026-11-19"))
        self.assertNotIn("name", rec)

    def test_scope_covers_a_service_or_one_project(self):
        allowed = mcp_tokens.allowed
        self.assertTrue(allowed("", "note", "note"))
        self.assertTrue(allowed("note", "note", "note"))
        self.assertFalse(allowed("note", "authors", "authors"))
        self.assertTrue(allowed("note, authors/authors", "authors", "authors"))
        self.assertFalse(allowed("authors/authors", "authors", "other"))
        self.assertTrue(allowed("authors/authors", "authors"))
        self.assertFalse(allowed("authors/authors", "note"))

    def test_a_scoped_token_cannot_reach_past_its_scope(self):
        grant = mcp.Grant("jwt", True, "t", "note")
        with self.assertRaises(mcp.ToolError):
            asyncio.run(mcp._portal(None, grant, "authors", "GET", "data", "authors"))

    def test_a_tokens_scope_changes_in_place_and_holds_on_the_next_call(self):
        tok = self.issue()
        row = mcp_tokens.owner_of(self.db, tok)[0]
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        self.assertEqual(c.put(f"/api/admin/mcp-tokens/{row.id}", headers=h, json={"scope": " note , authors "}).status_code, 200)
        self.db.expire_all()
        self.assertEqual(self.db.get(models.McpToken, row.id).scope, "note,authors")
        self.assertTrue(mcp_tokens.allowed(self.db.get(models.McpToken, row.id).scope, "note"))
        self.assertFalse(mcp_tokens.allowed(self.db.get(models.McpToken, row.id).scope, "inventory"))
        self.assertEqual(c.put(f"/api/admin/mcp-tokens/{row.id}", headers=h, json={"scope": "set:nosuchset"}).status_code, 400)
        self.assertEqual(c.put(f"/api/admin/mcp-tokens/{row.id}", json={"scope": ""}).status_code, 401)

    def test_the_log_tools_are_gone(self):
        # 2026-12-15: logbook became runboard (a run table); add_log/append_log went with it
        names = {t["name"] for t in mcp.TOOLS}
        self.assertFalse({"add_log", "append_log"} & names)

    def test_a_parameter_set_is_registered(self):
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            sent.append((svc, path, kw))
            if path == "register":
                return httpx.Response(200, json={"existing": False, "record": {
                    "id": "P1", "title": kw["params"]["title"], "format": kw["params"]["format"], "count": 2, "value_hash": "h"}})
            raise AssertionError(path)
        real, mcp._portal = mcp._portal, fake
        try:
            tok = self.issue()
            got = json.loads(call(tok, "add_params", text="a 1\nb 2\n", title="reco")["content"][0]["text"])
            self.assertEqual((got["id"], got["format"], got["existing"]), ("P1", "lilak-par", False))
            self.assertEqual(sent[0][2]["content"], b"a 1\nb 2\n")
            self.assertTrue(call(tok, "add_params", text=" ").get("isError"))
            self.assertTrue(call(self.issue(write=False), "add_params", text="a 1").get("isError"))
        finally:
            mcp._portal = real

    def test_records_leave_out_settings_and_the_inbox(self):
        async def fake(request, grant, svc, method, path, proj="", **kw):
            self.assertEqual((svc, path), ("authors", "data"))
            return httpx.Response(200, json={
                "settings": {"secret": "x"}, "inbox": [{"id": "m", "name": "메일"}], "version": 3,
                "prefs": [{"id": "p", "name": "메일 화면"}], "pins": [{"id": "q", "name": "메일 고정"}],
                "authors": [{"id": "a", "name": "Kim Lee", "tags": ["x"]}, {"id": "b", "name": "Park"}, {"name": "no id"}]})
        real, real_rack, mcp._portal, mcp._rack = mcp._portal, mcp._rack, fake, lambda: ("authors",)
        try:
            tok = self.issue()
            r = call(tok, "search", query="kim", service="authors")
            hits = json.loads(r["content"][0]["text"])["hits"]
            self.assertEqual([h["id"] for h in hits], ["a"])
            self.assertEqual(hits[0]["tags"], ["x"])
            r = call(tok, "search", query="메일", service="authors")
            self.assertEqual(json.loads(r["content"][0]["text"])["hits"], [])
            r = json.loads(call(tok, "get_record", service="authors", id="b")["content"][0]["text"])
            self.assertEqual(r["record"]["name"], "Park")
            self.assertTrue(call(tok, "get_record", service="authors", id="m")["isError"])
            self.assertTrue(call(tok, "get_record", service="elog", id="m")["isError"])
        finally:
            mcp._portal, mcp._rack = real, real_rack

    def test_get_record_and_get_note_take_an_edit_tab_path_line(self):
        asked = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            asked.append((svc, proj, path))
            if svc == "note":
                return httpx.Response(200, json={"id": "회의 메모", "title": "t", "date": "", "tags": [], "fields": {},
                                                 "version": "1", "body": "b"})
            return httpx.Response(200, json={"authors": [{"id": "dee049b9", "name": "Park"}]})
        real, real_rack, mcp._portal, mcp._rack = mcp._portal, mcp._rack, fake, lambda: ("authors",)
        try:
            tok = self.issue()
            r = call(tok, "get_record", path="http://testserver/pp/authors/authors/authors/dee049b9")
            self.assertFalse(r["isError"], r)
            self.assertEqual(json.loads(r["content"][0]["text"])["record"]["name"], "Park")
            self.assertEqual(asked[-1][:2], ("authors", "authors"))
            # As copied from a page opened as localhost: the host's own name, and the version.
            here = f"http://{mcp.gitinfo.hostname()}:{mcp.config.PORTAL_PORT}/pp/authors/authors/authors/dee049b9?v=be78c94"
            self.assertFalse(call(tok, "get_record", path=here)["isError"])
            for tool in ("get_record", "get_note"):
                r = call(tok, tool, path="http://testserver/pp/note/notes-job/notes/회의 메모")
                self.assertFalse(r["isError"], r)
                self.assertEqual(asked[-1], ("note", "notes-job", "notes/%ED%9A%8C%EC%9D%98%20%EB%A9%94%EB%AA%A8"))
            self.assertFalse(call(tok, "get_note", address="/pp/note/notes-job/notes/회의 메모")["isError"], "address = path")
            asked.clear()
            r = call(tok, "get_record", path="https://elsewhere.example/pp/authors/authors/authors/dee049b9")
            self.assertIn("다른 포털", r["content"][0]["text"])
            for bad in ("/pp/authors/authors", "http://testserver/p/x/y/z/w", "/pp/note/n/notes/a%2Fb"):
                self.assertTrue(call(tok, "get_record", path=bad)["isError"], bad)
            self.assertTrue(call(tok, "get_note", path="/pp/authors/authors/authors/x")["isError"])
            self.assertTrue(call(tok, "get_record")["isError"])
            self.assertEqual(asked, [])
        finally:
            mcp._portal, mcp._rack = real, real_rack

    def test_get_record_reads_a_set_inbox_and_search_does_not(self):
        sets = [{"name": "manage", "members": {"note": "note", "inbox": "inbox"}},
                {"name": "jobboard", "members": {"note": "notes-job", "inbox": "research"}}]
        asked = []

        async def fake(request, grant, method, url, **kw):
            asked.append(url)
            rows = [{"id": "mcp-1", "target": "job", "status": "approved", "made": {"svc": "jobboard", "proj": "jobboard", "id": "j9"}}]
            return httpx.Response(200, json={"settings": {}, "version": 1, "inbox": rows if "research" in url else []})
        real, real_sets, mcp._self, mcp.registry.share_sets = mcp._self, mcp.registry.share_sets, fake, lambda: (sets, True)
        try:
            tok = self.issue()
            r = json.loads(call(tok, "get_record", service="inbox", id="mcp-1")["content"][0]["text"])
            self.assertEqual((r["project"], r["record"]["status"], r["record"]["made"]["id"]), ("research", "approved", "j9"))
            self.assertIn("/pp/inbox/inbox/api/data", asked)                        # every set's inbox is looked in
            self.assertTrue(call(tok, "get_record", service="inbox", id="nope")["isError"])
            self.assertTrue(call(tok, "search", query="job", service="inbox")["isError"])     # not a readable service
        finally:
            mcp._self, mcp.registry.share_sets = real, real_sets

    def test_held_proposals_are_read_back_and_sent_again_changed(self):
        sets = [{"name": "manage", "members": {"note": "note", "inbox": "inbox"}}]
        said = [{"by": "kim", "via": "", "at": "2026-11-24T10:00:00+09:00", "text": "제목을 고쳐 주세요"}]
        # what the inbox's /api/mine gives THIS token: its own cards only (the inbox picks them by sender.via)
        cards = [{"id": "mine-held", "kind": "note", "status": "held", "title": "옛 제목", "date": "2026-11-20",
                  "remark": "w", "comments": said, "round": 0},
                 {"id": "mine-done", "kind": "note", "status": "approved", "title": "x", "date": "2026-11-21", "comments": []}]
        asked = []

        async def inbox(request, grant, method, proj, path, **kw):
            asked.append((grant.who, method, proj, path, kw.get("json"), kw.get("params")))
            if path == "mine":
                want = (kw.get("params") or {}).get("status")
                return httpx.Response(200, json={"items": [c for c in cards if not want or c["status"] == want]})
            return httpx.Response(200, json={"id": path.split("/")[1], "status": "waiting"})
        real, real_sets, mcp._as_sender, mcp.registry.share_sets = mcp._as_sender, mcp.registry.share_sets, inbox, lambda: (sets, True)
        try:
            tok = self.issue()
            r = json.loads(call(tok, "my_proposals")["content"][0]["text"])
            self.assertEqual([(x["id"], x["status"]) for x in r["proposals"]], [("mine-held", "held"), ("mine-done", "approved")])
            self.assertEqual((r["held"], r["proposals"][0]["comments"]), (1, said))     # what the person said comes back
            json.loads(call(tok, "my_proposals", status="held")["content"][0]["text"])
            self.assertEqual(asked[-1][5], {"status": "held"})
            for bad in ("mine-done", "gone"):                                             # decided / not this token's
                self.assertTrue(call(tok, "propose_note", title="새 제목", body="b", why="고침", revise=bad)["isError"], bad)
            self.assertTrue(call(tok, "propose_activity", why="w", name="n", start="2026-11-30", revise="mine-held")["isError"])
            asked.clear()
            r = json.loads(call(tok, "propose_note", title="새 제목", body="b", why="고침", revise="mine-held",
                                reply="제목 바꿨습니다")["content"][0]["text"])
            self.assertEqual((r["id"], r["status"], r["revised"]), ("mine-held", "waiting", True))
            self.assertEqual(self.proposed, [])                                           # the same card, not a new one
            who, method, proj, path, body, _ = asked[-1]
            self.assertEqual((who, method, proj, path), ("t", "POST", "inbox", "inbox/mine-held/resubmit"))
            self.assertEqual((body["fields"]["title"], body["fields"]["remark"], body["text"]), ("새 제목", "고침", "제목 바꿨습니다"))
            self.assertNotIn("status", body["fields"])
        finally:
            mcp._as_sender, mcp.registry.share_sets = real, real_sets

    def test_a_proposal_goes_in_as_this_token(self):
        """The inbox stamps the sender from the token it is called with: a delegated one, that inbox only, via = this token."""
        from app import security
        got = {}

        class Client:
            def __init__(self, **kw):
                got["auth"] = kw["headers"]["Authorization"].split()[1]

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def request(self, method, url, **kw):
                got["url"] = url
                return httpx.Response(200, json={"id": "c1"})
        real = mcp.httpx.AsyncClient
        mcp.httpx.AsyncClient = Client
        try:
            tok = self.issue()
            grant = mcp._authorize(tok)
            import asyncio
            asyncio.run(mcp._as_sender(type("R", (), {"app": None})(), grant, "POST", "research", "propose", json={}))
        finally:
            mcp.httpx.AsyncClient = real
        claims = security.decode_access_token(got["auth"])
        self.assertEqual((got["url"], claims["scope"], claims["via"]), ("/pp/inbox/research/api/propose", "inbox/research", "t"))   # via = the token name

    def test_the_grace_period_runs_from_the_day_this_portal_first_ran_it(self):
        from app import config
        f = config.DATA_ROOT / "_portal" / "senders-since"
        mcp.GRACE_UNTIL = ""
        try:
            f.unlink(missing_ok=True)
            self.assertEqual(mcp._grace_until(), (date.today() + timedelta(days=mcp.GRACE_DAYS)).isoformat())
            self.assertEqual(f.read_text(), date.today().isoformat())                       # the clock is kept
            f.write_text((date.today() - timedelta(days=30)).isoformat())
            r = call(self.issue(), "propose_note", title="t", body="b", why="w")
            self.assertTrue(r["isError"])                                                   # over: refused
        finally:
            mcp.GRACE_UNTIL = "9999-12-31"
            f.unlink(missing_ok=True)

    def test_only_a_registered_sender_leaves_candidates(self):
        from app import senders
        tok = self.issue()
        tid = mcp._authorize(tok).tid
        note = dict(title="t", body="b", why="w")
        try:
            r = json.loads(call(tok, "propose_note", **note)["content"][0]["text"])   # grace: let in, told
            self.assertIn("register_sender", r["notice"])
            mcp.GRACE_UNTIL = "2000-01-01"
            r = call(tok, "propose_note", **note)
            self.assertTrue(r["isError"])
            self.assertIn("register_sender", r["content"][0]["text"])
            self.assertTrue(call(tok, "register_sender", name="정리", reads="sometimes", kinds=["note"])["isError"])
            r = json.loads(call(tok, "register_sender", name="메일 정리", reads="never", kinds=["note"])["content"][0]["text"])
            self.assertEqual((r["status"], r["row"]["token"]), ("waiting", "t"))
            self.assertTrue(call(tok, "propose_note", **note)["isError"])                       # still waits for a yes
            senders.decide(tid, True)                                                           # a manager's yes
            self.proposed.clear()
            r = json.loads(call(tok, "propose_note", **note)["content"][0]["text"])
            self.assertNotIn("notice", r)
            self.assertEqual(self.proposed[-1]["sendsAs"], {"name": "메일 정리", "kinds": ["note"], "mode": "never",
                                                            "reads": "읽지 않음", "holdable": False})
            self.assertTrue(call(tok, "propose_activity", why="w", name="n", start="2026-11-30")["isError"])   # notes only
            senders.register(tid, "t", "x", "정리", ["note", "activity"], "schedule", "매일 10시")
            self.assertFalse(call(tok, "propose_activity", why="w", name="n", start="2026-11-30")["isError"])
            self.assertEqual(self.proposed[-1]["sendsAs"]["reads"], "매일 10시")
            # an id SQLite gives again to a new token does not bring the old token's registration with it
            self.db.query(models.McpToken).filter(models.McpToken.id == tid).update({"name": "someone-else"})
            self.db.commit()
            self.assertTrue(call(tok, "propose_note", **note)["isError"])
            self.db.query(models.McpToken).filter(models.McpToken.id == tid).update({"name": "t"})
            self.db.commit()
            senders.drop(tid)
            self.assertTrue(call(tok, "propose_note", **note)["isError"])                       # dropped
            # the daily tag task's tokens: registered from the start, only on a portal that never registered anyone
            seeded = mcp_tokens.issue(self.db, "mcp-manage", self.user, True, 30)
            mcp._seed_senders()                                                                 # the file is there: no
            self.assertTrue(call(seeded, "propose_note", **note)["isError"])
            senders._file().unlink()
            mcp._seed_senders()
            self.assertFalse(call(seeded, "propose_note", **note)["isError"])
            self.assertEqual(senders.info(mcp._authorize(seeded).tid)["row"]["reads"], "session")
        finally:
            mcp.GRACE_UNTIL = "9999-12-31"

    def test_managers_issue_and_revoke_tokens_and_others_cannot(self):
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        self.assertEqual(c.get("/api/admin/mcp-tokens").status_code, 401)
        tok = self.issue()
        self.assertEqual(c.get("/api/admin/mcp-tokens", headers={"Authorization": f"Bearer {tok}"}).status_code, 401)
        self.assertEqual(c.post("/api/admin/mcp-tokens", headers=h, json={"name": " "}).status_code, 400)
        self.assertEqual(c.post("/api/admin/mcp-tokens", headers=h, json={"name": "x", "days": 0}).status_code, 400)
        r = c.post("/api/admin/mcp-tokens", headers=h, json={"name": "화면", "scope": "note, authors"})
        self.assertEqual(r.status_code, 201)
        new = r.json()["token"]
        names = {t["name"]: t for t in c.get("/api/admin/mcp-tokens", headers=h).json()}
        row = names["화면"]
        self.assertEqual((row["can_write"], row["scope"], row["owner"], row["revoked"]), (False, "note,authors", "admin", False))
        self.assertNotIn(new, str(row))
        self.assertEqual(rpc(new, "ping").status_code, 200)
        self.assertEqual(c.delete(f"/api/admin/mcp-tokens/{row['id']}", headers=h).status_code, 200)
        self.assertEqual(rpc(new, "ping").status_code, 401)

    def test_rack_services_come_from_their_manifests(self):
        for name, m in (("parameters", {"kind": "rack"}), ("authors", {"kind": "author", "capabilities": {"tags": True}}),
                        ("asset_manager", {"kind": "asset"}), ("note", {"kind": "note", "capabilities": {"tags": True}})):
            d = mcp.registry.service_dir(name)
            d.mkdir(parents=True, exist_ok=True)
            (d / "service.json").write_text(json.dumps(m))
        got = mcp._rack()           # other tests add manifests of their own to the same data root
        self.assertTrue({"authors", "parameters"} <= set(got) and not {"asset_manager", "note"} & set(got), got)

    def test_a_job_takes_what_people_write_and_keeps_what_jobrun_owns(self):
        jobs = [{"id": "jobrun-20261112-005005-915d7d", "title": "skim", "tags": ["job/915d7d", "spirit"]},
                {"id": "jobrun-20261111-000000-aaaaaa", "title": "other", "tags": ["job/aaaaaa"]}]
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            if path == "data":
                return httpx.Response(200, json={"jobs": jobs, "prefs": [{"id": "x"}]})
            sent.append(kw["json"])
            return httpx.Response(200, json={"record": {**jobs[0], **kw["json"]["fields"]}})
        real, mcp._portal = mcp._portal, fake
        try:
            tok = self.issue()
            r = call(tok, "update_job", id="915d7d", goal="g", why="w", add_tags=["#req/x"], remove_tags=["spirit"])
            self.assertFalse(r["isError"], r)
            f = sent[0]["fields"]
            self.assertEqual(sent[0]["id"], "jobrun-20261112-005005-915d7d")
            self.assertEqual((f["goal"], f["why"], f["agent"], f["tags"]), ("g", "w", "Claude", ["job/915d7d", "req/x"]))
            self.assertFalse(call(tok, "update_job", id="20261112-005005-915d7d", report="r")["isError"])
            sent.clear()
            for bad in ({"id": "915d7d", "status": "done"}, {"id": "915d7d", "title": "x"},
                        {"id": "915d7d", "remove_tags": ["job/915d7d"]}, {"id": "915d7d"},
                        {"id": "bbbbbb", "goal": "g"}, {"id": "915d7d", "logs": "L1"}):
                self.assertTrue(call(tok, "update_job", **bad)["isError"], bad)
            self.assertEqual(sent, [])
            self.assertIn("30", call(tok, "update_job", id="jobrun-nope", goal="g")["content"][0]["text"])
            self.assertTrue(call(self.issue(write=False), "update_job", id="915d7d", goal="g")["isError"])
        finally:
            mcp._portal = real

    def test_a_job_files_merge_and_comments_name_a_file(self):
        jobs = [{"id": "jobrun-20261112-005005-915d7d", "tags": ["job/915d7d"], "files": {"a.png": "old", "b.png": "keep"}}]
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            if path == "data":
                return httpx.Response(200, json={"jobs": jobs})
            sent.append(kw["json"])
            return httpx.Response(200, json={"record": {"id": "e1", **jobs[0], **kw["json"].get("fields", {})}})
        real, mcp._portal = mcp._portal, fake
        try:
            tok = self.issue()
            self.assertFalse(call(tok, "update_job", id="915d7d", files={"a.png": "", "c.png": "new"})["isError"])
            self.assertEqual(sent[0]["fields"]["files"], {"b.png": "keep", "c.png": "new"})
            sent.clear()
            self.assertFalse(call(tok, "update_job", id="915d7d", files=json.dumps({"a.png": "", "c.png": "new"}))["isError"])
            self.assertEqual(sent[0]["fields"]["files"], {"b.png": "keep", "c.png": "new"})
            self.assertTrue(call(tok, "update_job", id="915d7d", files="[1]")["isError"])
            sent.clear()
            self.assertTrue(call(tok, "update_job", id="915d7d", files={"x/a.png": "n"})["isError"])
            self.assertFalse(call(tok, "add_evaluation", id="915d7d", text="t", file="b.png")["isError"])
            self.assertEqual(sent[0]["record"]["file"], "b.png")
            self.assertTrue(call(tok, "add_evaluation", id="915d7d", text="t", file="../b.png")["isError"])
        finally:
            mcp._portal = real

    def test_file_descriptions_go_to_files_not_note(self):
        jobs = [{"id": "jobrun-20261112-005005-915d7d", "jobId": "20261112-005005-915d7d", "tags": [],
                 "files": {"a.png": "A"}}]
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            if path == "data":
                return httpx.Response(200, json={"jobs": jobs})
            if path.startswith("jobrun/"):
                return httpx.Response(200, json={"state": "done", "files": ["a.png", "b.png", "c.root", "job.log"]})
            sent.append(kw["json"])
            return httpx.Response(200, json={"record": {**jobs[0], **kw["json"]["fields"]}})
        real, mcp._portal = mcp._portal, fake
        try:
            tok = self.issue()
            r = call(tok, "update_job", id="915d7d", note="a.png: x\nb.png: y")
            self.assertTrue(r["isError"]) ; self.assertIn("files 인자", r["content"][0]["text"])
            long = "b.png 은 어떤 그림인지 길게 설명하는 문장이 여기 계속 이어지고 c.root 도 함께 이야기한다 " * 2
            self.assertTrue(call(tok, "update_job", id="915d7d", report=long, files={"b.png": "B"})["isError"])
            r = call(tok, "update_job", id="915d7d", report="## 그림\n- a.png\n- b.png")
            self.assertTrue(r["isError"]) ; self.assertIn("b.png", r["content"][0]["text"])
            self.assertEqual(sent, [])
            r = call(tok, "update_job", id="915d7d", report="## 그림\n- a.png\n- b.png", files={"b.png": "B"})
            self.assertFalse(r["isError"], r)
            self.assertEqual(json.loads(r["content"][0]["text"])["files_missing"], ["c.root"])
        finally:
            mcp._portal = real

    def test_an_argument_never_leaves_its_path(self):
        tok = self.issue()
        for bad in ("../../admin/system/ports", "../../../pp/mail/mail/api/drafts", "..", "1/../2", "1?x", "1#x", "%2e%2e/x"):
            r = call(tok, "agent_run", id=bad)
            self.assertTrue(r["isError"], bad)
            self.assertIn("실행 번호", r["content"][0]["text"])
        self.assertNotIn("실행 번호", call(tok, "agent_run", id="1")["content"][0]["text"])
        # and the door every tool goes through, whatever a tool forgot to check
        for bad in ("/api/a/../admin", "/pp/note/n/api/notes/..", "/pp/x/%2e%2e/y", "/api/a?b", "/api/a#b", "/api/a%5c..%5cb"):
            with self.assertRaises(mcp.ToolError, msg=bad):
                asyncio.run(mcp._self(None, None, "GET", bad))
            with self.assertRaises(mcp.ToolError, msg=bad):
                asyncio.run(mcp._as_sender(None, None, "GET", "inbox", bad))
        for ok in ("/api/agent/runs/1", "/pp/note/n/api/notes/a..b%20c%3F", "/pp/note/n/api/notes/v1.2"):
            self.assertEqual(mcp._straight(ok), ok)

    def test_evidence_links_set_references_once_each(self):
        jobs = [{"id": "jobrun-20261112-005005-915d7d", "tags": [],
                 "evidence": [{"svc": "reference_manager", "proj": "refs", "id": "r1", "place": "Figure 3", "state": "agent"}]}]
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            if path == "data" and svc == "reference_manager":
                return httpx.Response(200, json={"references": [{"id": "r1"}, {"id": "r2"}] if proj == "refs"
                                                 else [{"id": "p9"}, {"id": "r2"}]})
            if path == "data":
                return httpx.Response(200, json={"jobs": jobs})
            sent.append(kw["json"])
            return httpx.Response(200, json={"record": {**jobs[0], **kw["json"]["fields"]}})
        real, share, mcp._portal = mcp._portal, mcp.registry.share_for, fake
        mcp.registry.share_for = lambda svc, proj: {"jobboard": proj, "reference_manager": "refs"}
        link, mcp.registry.link_project = mcp.registry.link_project, lambda svc: "papers"
        try:
            tok = self.issue()
            r = call(tok, "update_job", id="915d7d", add_evidence=[{"id": "r1", "place": "그림 3"},
                     {"id": "r2", "place": "Fig. 3-5", "why": "w"}], remove_evidence=[])
            self.assertFalse(r["isError"], r)
            ev = sent[0]["fields"]["evidence"]
            self.assertEqual([(e["id"], e["place"]) for e in ev], [("r1", "Figure 3"), ("r2", "Figures 3-5")])
            self.assertEqual((ev[1]["proj"], ev[1]["why"]), ("refs", "w"))
            self.assertTrue(ev[1]["by"] and ev[1]["at"])
            self.assertEqual({e["state"] for e in ev[1:]}, {"agent"})
            self.assertEqual(ev[1]["states"][0]["state"], "agent")
            sent.clear()
            for bad in ([{"id": "r2", "state": "approved"}], [{"id": "r2", "strength": "hunch"}]):
                self.assertTrue(call(tok, "update_job", id="915d7d", add_evidence=bad)["isError"], bad)
            self.assertEqual(sent, [])
            self.assertFalse(call(tok, "update_job", id="915d7d", add_evidence=[{"id": "r2", "place": "p. 9", "strength": "measurement"}])["isError"])
            self.assertEqual(sent[0]["fields"]["evidence"][-1]["strength"], "measurement")
            jobs[0]["evidence"].append({"svc": "reference_manager", "proj": "refs", "id": "r2", "place": "Table 1", "state": "person"})
            sent.clear()
            self.assertTrue(call(tok, "update_job", id="915d7d", remove_evidence=[{"id": "r2", "place": "Table 1"}])["isError"])
            jobs[0]["evidence"].pop()
            jobs[0]["evidence"].append({"svc": "reference_manager", "proj": "refs", "id": "r2", "place": "Table 2", "by": "jungwoo"})
            self.assertTrue(call(tok, "update_job", id="915d7d", remove_evidence=[{"id": "r2", "place": "Table 2"}])["isError"],
                            "no state, a person's name: the board shows it as a person's")
            jobs[0]["evidence"][-1]["by"] = "플랫폼 agent"
            self.assertFalse(call(tok, "update_job", id="915d7d", remove_evidence=[{"id": "r2", "place": "Table 2"}])["isError"])
            jobs[0]["evidence"].pop()
            sent.clear()
            sent.clear()
            call(tok, "update_job", id="915d7d", remove_evidence=[{"id": "r1", "place": "Fig.3"}])
            self.assertEqual(sent[0]["fields"]["evidence"], [])
            sent.clear()
            call(tok, "update_job", id="915d7d", add_evidence=json.dumps([{"id": "r2", "place": "p. 4"}]))
            self.assertEqual([(e["id"], e["place"]) for e in sent[0]["fields"]["evidence"]], [("r1", "Figure 3"), ("r2", "Page 4")])
            sent.clear()
            for bad in ("[1, 2]", '["r2"]', "not json", '{"id": "r2"}'):
                r = call(tok, "update_job", id="915d7d", add_evidence=bad)
                self.assertTrue(r["isError"], bad)
            self.assertIn("{id, place, why} 객체", call(tok, "update_job", id="915d7d", add_evidence=["r2"])["content"][0]["text"])
            self.assertEqual(sent, [])
            self.assertIn("refs에 없는", call(tok, "update_job", id="915d7d", add_evidence=[{"id": "p9"}])["content"][0]["text"],
                          "sets stay apart: papers is not looked in")
            self.assertTrue(call(tok, "update_job", id="915d7d", add_evidence=[{"id": "p9", "proj": "papers"}])["isError"])
            self.assertEqual(sent, [])
            r = call(tok, "update_job", id="915d7d", add_evidence=[{"id": "nope"}])
            self.assertIn("refs에 없는", r["content"][0]["text"])
            self.assertIn("먼저 reference_manager에 등록", r["content"][0]["text"])
            self.assertEqual(sent, [])
        finally:
            mcp._portal, mcp.registry.share_for, mcp.registry.link_project = real, share, link

    def test_report_check_warns_only_of_unknown_keys(self):
        t = "Gain is 80 [@K1]. Width 3 [@K2] [@K1]. Peak 550 ADC. Seen 4 [@NOPE]. Job ::abc123 done."
        r = mcp.check_report(t, {"K1": "approved", "K2": "agent"})
        self.assertEqual(r, {"keys": [{"key": "K1", "state": "approved"}, {"key": "K2", "state": "agent"}],
                             "unknown_keys": ["NOPE"]})
        r = mcp.check_report("Seen 4 [@X].", {}, ["papers"])
        self.assertEqual(r, {"keys": [], "unreadable_keys": ["X"], "unread_projects": ["papers"]})

    def test_review_tools_go_through_the_note_service(self):
        asked = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            asked.append((svc, method, path, proj, kw.get("params"), kw.get("json")))
            if path.endswith("/units"):
                return httpx.Response(200, json={"units": [{"n": 1, "text": "Gain 80."}], "moved": []})
            if method == "GET":
                return httpx.Response(200, json={"id": "r", "title": "t", "date": "", "tags": [], "version": "1", "body": "b",
                                                 "fields": {"reviews": [{"id": "x"}], "mode": "note"}})
            return httpx.Response(201, json={"id": "rv1"})
        real, mcp._portal = mcp._portal, fake
        try:
            tok = self.issue()
            r = call(tok, "note_units", path="/pp/note/notes-job/notes/보고서 1", level="paragraph")
            self.assertFalse(r["isError"], r)
            self.assertEqual(asked[-1][2:5], ("notes/%EB%B3%B4%EA%B3%A0%EC%84%9C%201/units", "notes-job", {"level": "paragraph"}))
            g = json.loads(call(tok, "get_note", id="r")["content"][0]["text"])
            self.assertEqual((g["fields"], g["reviews"]), ({"mode": "note"}, 1), "reviews are read through note_units")
            self.assertFalse(call(tok, "add_review", id="r", n=2, text="근거?")["isError"])
            self.assertEqual(asked[-1][5], {"level": "sentence", "text": "근거?", "via": "t", "n": 2})
            self.assertFalse(call(tok, "add_review", id="r", level="doc", text="전체")["isError"])
            self.assertNotIn("n", asked[-1][5])
            self.assertFalse(call(tok, "reply_review", id="r", rid="rv1", text="고침: 근거 달았음")["isError"])
            self.assertEqual(asked[-1][2], "notes/r/reviews/rv1/replies")
            asked.clear()
            for bad in ({"id": "r", "text": "x"}, {"id": "r", "n": 1, "text": " "}, {"id": "r", "n": 1, "level": "word", "text": "x"}):
                self.assertTrue(call(tok, "add_review", **bad)["isError"], bad)
            self.assertTrue(call(tok, "reply_review", id="r", rid="a/b", text="x")["isError"])
            self.assertTrue(call(self.issue(write=False), "add_review", id="r", n=1, text="x")["isError"])
            self.assertNotIn("resolve_review", [t["name"] for t in mcp.TOOLS])
            self.assertEqual(asked, [])
            self.assertTrue(call(self.issue(write=False), "lock_note", id="r")["isError"])
            call(tok, "lock_note", id="r")
            self.assertEqual(asked[-1][1:3] + (asked[-1][5],), ("POST", "notes/r/lock", {"on": True, "via": "t"}))
            # unlock: only what the token's owner locked (the note itself lets a manager unlock anything)
            locked = {"readonly": True, "locked_by": "someone@x.org"}
            async def fake_locked(request, grant, svc, method, path, proj="", **kw):
                asked.append((svc, method, path, proj, kw.get("params"), kw.get("json")))
                if method == "GET":
                    return httpx.Response(200, json={"id": "r", "title": "t", "version": "1", "body": "b", "fields": dict(locked)})
                return httpx.Response(200, json={"id": "r", "fields": {}})
            mcp._portal = fake_locked
            r = call(tok, "unlock_note", id="r")
            self.assertTrue(r["isError"])
            self.assertIn("someone@x.org", r["content"][0]["text"])
            self.assertNotEqual(asked[-1][1], "POST")
            locked["locked_by"] = self.user.email or self.user.username
            r = json.loads(call(tok, "unlock_note", id="r")["content"][0]["text"])
            self.assertEqual((r["readonly"], asked[-1][1:3], asked[-1][5]), (False, ("POST", "notes/r/lock"), {"on": False, "via": "t"}))
        finally:
            mcp._portal = real

    def test_empty_notes_by_title_and_body_not_id(self):
        from app.tidy import empty_reason as e
        self.assertEqual(e("", ""), "제목도 본문도 없음")
        self.assertEqual(e("Untitled-5", "#a +B\n\n"), "제목도 본문도 없음")
        self.assertEqual((e("명령모드", "#x"), e("Untitled", "words")), ("본문 없음", "제목 없음(Untitled)"))
        self.assertEqual((e("명령모드", "# 헤딩\n본문"), e("Untitle", "x")), ("", ""))

    def test_empty_records_by_name_fields_and_one_id_per_thing(self):
        from app.tidy import cand_id, empty_records
        doc = {"authors": [{"id": "a", "korFamily": "김"}, {"id": "b", "korFamily": " ", "tags": ["x"]}],
               "inbox": [{"id": "i"}], "places": [{"id": "p", "city": "Seoul"}], "settings": {"x": 1}}
        self.assertEqual([(k, r["id"]) for k, r in empty_records(doc)], [("authors", "b")])  # places use no name field
        self.assertEqual([(k, r["id"]) for k, r in empty_records(doc, {"places": ["name"]})], [("places", "p")])
        self.assertEqual(cand_id("note", "n", "x"), cand_id("note", "n", "x"))   # both portals write the same candidate
        self.assertNotEqual(cand_id("note", "n", "x"), cand_id("note", "n", "y"))
        from app import tidy
        tidy._remember({"tidy-a", "mcp-b"})
        self.assertEqual(tidy._asked(), {"tidy-a"})                                # a no outlives the inbox's 10 days

    def test_unused_files_are_put_one_candidate_a_note(self):
        import asyncio
        from app import tidy

        class C:
            async def get(self, url):
                return httpx.Response(200, json={"files": [{"note": "n1", "name": "a.png", "bytes": 2048},
                                                           {"note": "n1", "name": "b.pdf", "bytes": 4096},
                                                           {"note": "", "name": "old.png", "bytes": 10}]})
        got = asyncio.run(tidy._files(C(), "note"))
        self.assertEqual([(x["noteId"], [f["name"] for f in x["files"]]) for x in got], [("n1", ["a.png", "b.pdf"]), ("", ["old.png"])])
        self.assertEqual({x["target"] for x in got}, {"file_delete"})
        self.assertIn(".bin", got[0]["remark"])
        self.assertNotEqual(got[0]["id"], tidy.cand_id("file", "note", "n1", "a.png"))   # a new unused file asks again
        from app import senders
        self.assertIn("file_delete", senders.KINDS)

    def test_a_locked_note_says_so(self):
        tok = self.issue()
        for name, args in (("update_note", {"id": "locked", "base_version": "1", "body": "y"}),
                           ("append_note", {"id": "locked", "text": "y"})):
            r = call(tok, name, **args)
            self.assertTrue(r["isError"])
            self.assertIn("잠긴 노트", r["content"][0]["text"])

    def test_a_connection_says_what_it_and_the_others_reach(self):
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        a = mcp_tokens.issue(self.db, "route-a", self.user, True, 30, "note/notes-job")
        b = mcp_tokens.issue(self.db, "route-b", self.user, False, 30, "note")
        ids = {t.name: t.id for t in self.db.query(models.McpToken).filter(models.McpToken.name.in_(["route-a", "route-b"]))}
        self.assertEqual(c.put(f"/api/admin/mcp-tokens/{ids['route-a']}", headers=h, json={"client": "lilak-jobx"}).status_code, 200)
        self.assertEqual(c.put(f"/api/admin/mcp-tokens/{ids['route-b']}", headers=h, json={"client": "lilak-notex"}).status_code, 200)
        self.assertEqual(c.put(f"/api/admin/mcp-tokens/{ids['route-a']}", headers=h, json={"client": "bad name"}).status_code, 400)
        self.db.expire_all()
        self.assertEqual(self.db.get(models.McpToken, ids["route-a"]).scope, "note/notes-job")      # client alone: scope kept
        text = rpc(a, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]["instructions"]
        self.assertIn("This connection: lilak-jobx (write) reaches: note/notes-job", text)
        self.assertIn("- lilak-notex (read): note", text)
        got = c.get("/api/mcp-route", headers=h, params={"svc": "note", "proj": "notes-job"}).json()
        named = [r["client"] for r in got["routes"] if r["client"] in ("lilak-jobx", "lilak-notex")]
        self.assertEqual(named, ["lilak-jobx", "lilak-notex"])                       # the exact project first
        self.assertTrue(got["url"].endswith("/mcp"))
        self.assertEqual(c.get("/api/mcp-route", params={"svc": "note"}).status_code, 401)
        # someone else: no way into note = nothing; once in, only their own connections' names
        from app import security
        u = models.User(username="routeu", email="ru@x.org", password_hash=security.hash_password("pw-routeu-1"),
                        role="user", is_active=True, email_verified=True)
        self.db.add(u)
        self.db.commit()
        uh = {"Authorization": f"Bearer {c.post('/api/auth/login', json={'username': 'routeu', 'password': 'pw-routeu-1'}).json()['access_token']}"}
        self.assertEqual(c.get("/api/mcp-route", headers=uh, params={"svc": "note"}).status_code, 403)
        self.db.add(models.ServicePermission(user_id=u.id, service_name="note", project=""))
        self.db.commit()
        theirs = mcp_tokens.issue(self.db, "route-u", u, False, 30, "note")
        tid = self.db.query(models.McpToken).filter(models.McpToken.name == "route-u").one().id
        c.put(f"/api/admin/mcp-tokens/{tid}", headers=h, json={"client": "lilak-theirs"})
        got = c.get("/api/mcp-route", headers=uh, params={"svc": "note"}).json()["routes"]
        self.assertEqual(got, [{"client": "lilak-theirs", "write": False}])
        # an agent is told about its owner's connections, not anyone else's
        text = rpc(theirs, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]["instructions"]
        self.assertNotIn("lilak-jobx", text)
        self.assertEqual(c.put(f"/api/admin/mcp-tokens/{tid}", headers=h, json={"client": "-x"}).status_code, 400)
        c.delete(f"/api/admin/mcp-tokens/{tid}", headers=h)
        for t in ids.values():
            c.delete(f"/api/admin/mcp-tokens/{t}", headers=h)
        del b

    def test_reports_as_on_the_issues_screen(self):
        from app import security
        u = models.User(username="rep", email="rep@x.org", password_hash=security.hash_password("pw-rep-1234"),
                        role="user", is_active=True, email_verified=True)
        self.db.add(u)
        self.db.commit()
        mine = models.Report(user_id=u.id, kind="bug", subject="깨짐", body="b",
                             attachments_json=json.dumps([{"id": "f" * 32, "name": "s.png", "size": 9}]))
        other = models.Report(user_id=self.user.id, kind="inquiry", subject="관리자 것", body="c")
        self.db.add_all([mine, other])
        self.db.commit()
        mgr, plain = self.issue(), mcp_tokens.issue(self.db, "p", u, True, 30)
        got = json.loads(call(mgr, "list_issues")["content"][0]["text"])
        self.assertEqual({r["subject"] for r in got["reports"]} >= {"깨짐", "관리자 것"}, True)
        att = next(r for r in got["reports"] if r["id"] == mine.id)["attachments"][0]
        self.assertEqual(att, {"name": "s.png", "size": 9, "type": None, "path": f"/api/reports/{mine.id}/files/{'f' * 32}"})
        got = json.loads(call(plain, "list_issues", status="all")["content"][0]["text"])
        self.assertEqual([r["id"] for r in got["reports"]], [mine.id])                 # their own only
        self.assertTrue(call(plain, "reply_issue", id=mine.id, reply="x")["isError"])  # answering is a manager's
        self.assertTrue(call(self.issue(write=False), "reply_issue", id=mine.id, resolved=True)["isError"])
        r = json.loads(call(mgr, "reply_issue", id=mine.id, reply="고침: abc123", resolved=True)["content"][0]["text"])
        self.assertEqual((r["status"], r["comments"]), ("resolved", 1))
        got = json.loads(call(mgr, "list_issues")["content"][0]["text"])
        self.assertNotIn(mine.id, [x["id"] for x in got["reports"]])                    # open only, by default
        self.assertTrue(call(mgr, "reply_issue", id=mine.id)["isError"])
        self.assertFalse(call(mgr, "list_reports")["isError"])                          # the old name still answers
        r = json.loads(call(mgr, "add_issue", subject="MCP로 올린 이슈", body="본문", kind="bug")["content"][0]["text"])
        made = self.db.get(models.Report, r["id"])
        self.assertEqual((made.subject, made.body, made.kind, made.user_id), ("MCP로 올린 이슈", "본문", "bug", self.user.id))
        self.assertTrue(call(plain, "add_issue", subject="x")["isError"])                  # a manager's, as reply_issue
        self.assertTrue(call(self.issue(write=False), "add_issue", subject="x")["isError"])
        self.assertTrue(call(mgr, "add_issue", subject=" ")["isError"])

    def test_propose_tags_leaves_one_candidate(self):
        left = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            if svc == "note":
                return httpx.Response(200, json={"title": "회의"})
            if path == "data":
                return httpx.Response(200, json={"authors": [{"id": "a1", "name": "Kim"}]})
            return httpx.Response(404)

        async def inbox(request, grant, record, proj):
            left.append((proj, record))
            return httpx.Response(200, json=record)
        real, real_rack, real_inbox = mcp._portal, mcp._rack, mcp._inbox
        mcp._portal, mcp._rack, mcp._inbox, real_of = fake, lambda: ("authors",), inbox, mcp._inbox_of
        mcp._inbox_of = lambda grant, home: home.get("inbox", "")
        mcp.registry.write_share_sets([{"id": "m1", "name": "m", "members": {"note": "n1", "authors": "authors", "inbox": "ib"}}])
        try:
            tok = self.issue(write=False)
            r = call(tok, "propose_tags", why="오늘 정리", set="m",
                     items=[{"service": "note", "id": "x", "add": ["#STARK"]}, {"service": "authors", "id": "a1", "add": ["gain"]}])
            self.assertFalse(r["isError"], r)
            self.assertEqual(len(left), 1)
            rec = left[0][1]
            self.assertEqual((rec["target"], [(i["project"], i["title"], i["add"]) for i in rec["items"]]),
                             ("tags", [("n1", "회의", ["STARK"]), ("authors", "Kim", ["gain"])]))
            for bad in ([], [{"service": "note", "id": "x", "add": ["two words"]}], [{"service": "note", "id": "x", "add": []}]):
                self.assertTrue(call(tok, "propose_tags", why="w", set="m", items=bad)["isError"], bad)
        finally:
            mcp._portal, mcp._rack, mcp._inbox, mcp._inbox_of = real, real_rack, real_inbox, real_of
            mcp.registry.write_share_sets([])

    def test_what_was_corrected_on_proposed_tags_comes_back_to_the_sender(self):
        t = [{"service": "note", "id": "x", "proposed": ["STARK"], "added": ["gain"], "left_out": False}]
        self.assertEqual(mcp._proposal("ib", {"id": "a", "kind": "tags", "status": "approved", "tagged": t})["tagged"], t)
        self.assertNotIn("tagged", mcp._proposal("ib", {"id": "a", "kind": "tags"}))
        self.assertIn("`tagged`", next(x for x in mcp.TOOLS if x["name"] == "propose_tags")["description"])

    def test_guide_reads_the_jobboard_guide(self):
        d = mcp.registry.service_dir("jobboard")
        d.mkdir(parents=True, exist_ok=True)
        (d / "GUIDE.md").write_text("# rules")
        (d / "service.json").write_text(json.dumps({"kind": "rack", "start": {"cwd": str(d)}}))
        r = call(self.issue(write=False), "guide")
        self.assertFalse(r["isError"], r)
        self.assertIn("# rules", r["content"][0]["text"])

    def test_an_aim_is_passed_on_and_read_back(self):
        aim = {"id": "a1", "title": "띠 맞춤", "state": "진행"}
        job = {"id": "jobrun-20261112-000000-aaaaaa", "tags": ["job/aaaaaa"]}
        sent = []
        d = mcp.registry.service_dir("jobboard")
        d.mkdir(parents=True, exist_ok=True)
        (d / "service.json").write_text(json.dumps({"kind": "rack"}))

        def scoped(scope, write=True):
            return mcp_tokens.issue(self.db, "t", self.user, write, 30, scope)

        async def fake(request, grant, method, url, **kw):   # under _portal, so its scope check is the real one
            if method == "GET":
                return httpx.Response(200, json={"jobs": [job], "aims": [aim]})
            sent.append((url, kw["json"]))
            if kw["json"].get("jobs") == ["cccccc"]:
                return httpx.Response(400, json={"detail": "잡을 찾지 못했습니다: cccccc"})
            return httpx.Response(200, json={"aim": aim, "record": job})
        real, mcp._self = mcp._self, fake
        try:
            tok = scoped("jobboard/spirit")
            body = {"title": "띠 맞춤", "done": "", "jobs": ["aaaaaa"], "changes": {"aaaaaa": "2σ"}}
            r = call(tok, "set_aim", **body)
            self.assertFalse(r["isError"], r)
            self.assertEqual(sent, [("/pp/jobboard/spirit/api/aims", body)], "as given, an emptied field too")
            self.assertIn("a1", r["content"][0]["text"])
            r = call(tok, "set_aim", title="x", jobs=["cccccc"])
            self.assertTrue(r["isError"])
            self.assertIn("cccccc", r["content"][0]["text"], "jobboard's own words")
            n = len(sent)
            self.assertTrue(call(scoped("jobboard/spirit", False), "set_aim", **body)["isError"], "a reading token")
            self.assertTrue(call(scoped("note"), "set_aim", **body)["isError"], "another service's token")
            self.assertEqual(len(sent), n)
            r = call(tok, "get_record", service="jobboard", project="spirit", id="a1")
            self.assertIn('aims', r["content"][0]["text"])
            self.assertFalse(call(tok, "update_job", id="aaaaaa", change="cut 2σ")["isError"])
            self.assertEqual(sent[-1][1]["fields"]["change"], "cut 2σ")
        finally:
            mcp._self = real

    def test_a_job_takes_its_parents_where_jobrun_named_none(self):
        jobs = [{"id": "jobrun-20261112-000000-aaaaaa", "tags": ["job/aaaaaa"]},
                {"id": "jobrun-20261112-000001-bbbbbb", "tags": ["job/bbbbbb"], "inputs": [{"id": "jobrun-20261112-000000-aaaaaa"}]},
                {"id": "jobrun-20261112-000002-cccccc", "tags": ["job/cccccc"],
                 "paramValues": {"scan": "20261112-000000-aaaaaa"}}]
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            if path == "data":
                return httpx.Response(200, json={"jobs": jobs})
            sent.append(kw["json"])
            return httpx.Response(200, json={"record": {**jobs[0], **kw["json"]["fields"]}})
        real, mcp._portal = mcp._portal, fake
        try:
            tok = self.issue()
            r = call(tok, "update_job", id="cccccc", goal="g")
            self.assertFalse(r["isError"], r)
            sent.clear()
            r = call(tok, "update_job", id="bbbbbb", inputs=["aaaaaa", "jobrun-20261112-000000-aaaaaa"])
            self.assertFalse(r["isError"], r)
            self.assertEqual(sent[-1]["fields"]["inputs"], [{"id": "jobrun-20261112-000000-aaaaaa"}], "short ids, once each")
            self.assertFalse(call(tok, "update_job", id="bbbbbb", inputs=[])["isError"], "[] clears")
            n = len(sent)
            for bad in ({"id": "cccccc", "inputs": ["aaaaaa"]},          # jobrun's parameter names its parent
                        {"id": "aaaaaa", "inputs": ["aaaaaa"]},          # itself
                        {"id": "aaaaaa", "inputs": ["bbbbbb"]},          # bbbbbb is built on aaaaaa: a loop
                        {"id": "bbbbbb", "inputs": ["dddddd"]},          # no such job
                        {"id": "bbbbbb", "inputs": "aaaaaa"}):           # not a list
                self.assertTrue(call(tok, "update_job", **bad)["isError"], bad)
            self.assertEqual(len(sent), n)
            call(tok, "update_job", id="aaaaaa", briefing="next: widen the scan")
            self.assertEqual(sent[-1]["fields"]["briefingBy"], "", "an agent's proposal is shown with its agent fields")
        finally:
            mcp._portal = real

    def test_a_platform_agent_approves_as_itself_only(self):
        jobs = [{"id": "jobrun-20261112-005005-915d7d", "title": "skim", "tags": ["job/915d7d"]}]
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            if path == "data":
                return httpx.Response(200, json={"jobs": jobs})
            sent.append((path, kw["json"]))
            if path.startswith("approve/"):
                return httpx.Response(200, json={"allowed": False, "mode": "human", "entry": {"action": "request"},
                                                 "state": {"approved": False, "confirmed": False}})
            return httpx.Response(200, json={"record": {"id": "e1", **kw["json"].get("record", {}),
                                                        **jobs[0], **kw["json"].get("fields", {})}})
        real, mcp._portal = mcp._portal, fake
        try:
            run = models.AgentRun(user_id=self.user.id, service="jobboard", project="", provider="claude",
                                  approval="similar", task="t")
            self.db.add(run)
            self.db.commit()
            agent = mcp_tokens.issue(self.db, f"agent-run-{run.id}", self.user, True, 1)
            r = call(agent, "approve_job", id="915d7d", by="사람", reason="done")
            self.assertFalse(r["isError"], r)
            path, body = sent[-1]
            self.assertEqual(path, "approve/jobrun-20261112-005005-915d7d")
            self.assertEqual((body["by"], body["run"], body["requester"], body["run_mode"]),
                             ("플랫폼 agent", str(run.id), "admin", "similar"), "the token decides, not by=")
            self.assertEqual(json.loads(r["content"][0]["text"])["done"], "request")
            call(agent, "add_evaluation", id="915d7d", text="looks fine", verdict="good", by="person")
            ev = sent[-1][1]["record"]
            self.assertEqual((ev["by"], ev["agent"], ev["requester"], ev["verdict"]), ("agent", "플랫폼 agent", "admin", "good"))
            call(agent, "update_job", id="915d7d", goal="g", agent="사람")
            f = sent[-1][1]["fields"]
            self.assertEqual((f["agent"], f["agentRun"], f["agentRequester"]), ("플랫폼 agent", str(run.id), "admin"))
            # Anyone else: by as given (default Claude), and no run.
            call(self.issue(), "approve_job", id="915d7d")
            self.assertEqual(sent[-1][1]["by"], "Claude")
            self.assertNotIn("run", sent[-1][1])
            self.assertTrue(call(self.issue(), "approve_job", id="915d7d", action="confirm")["isError"])
        finally:
            mcp._portal = real

    def _world(self):
        """A share set of references, authors, notes and jobs, behind a fake proxy."""
        jobs = [{"id": "jobrun-1-aaaaaa", "title": "skim", "status": "성공", "agent": "Claude", "tags": ["job/aaaaaa", "SpiRIT"],
                 "params": ["P1"], "approvals": [{"at": "1", "action": "request", "by": "플랫폼 agent"}]},
                {"id": "jobrun-2-bbbbbb", "title": "plot", "status": "성공", "report": "done", "tags": ["job/bbbbbb"],
                 "approvals": [{"at": "1", "action": "approve", "by": "사람"}]},
                {"id": "jobrun-3-cccccc", "title": "wait", "status": "대기", "agent": "Codex", "tags": ["job/cccccc"]}]
        data = {
            "reference_manager": {"references": [
                {"id": "r-0001-pion", "title": "Pion production in HIC", "date": "2024-03-01", "tags": ["SpiRIT", "pion"],
                 "authors": [{"name": "K. Pion", "ref": "a-0001-kimp"}]},
                {"id": "r-0002-kaon", "title": "Kaon flow", "date": "2019-05-01", "tags": ["kaon"]}],
                "settings": {"x": 1}},
            "authors": {"authors": [{"id": "a-0001-kimp", "name": "Kim Pion", "tags": ["SpiRIT"]}]},
            "jobboard": {"jobs": jobs, "evaluations": [{"id": "E1", "task": "jobrun-1-aaaaaa", "text": "ok"}],
                         "approval": [{"id": "rule"}]},
            "parameters": {"sets": [{"id": "P1", "title": "skim pars"}]},
        }
        notes = [{"id": "n1", "title": "pion plan", "date": "2026-11-01", "tags": ["SpiRIT", "agent/x"], "excerpt": "first"}]
        calls = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            calls.append((svc, path, (kw.get("params") or {}).get("q")))
            if svc == "note":
                if path == "notes":
                    return httpx.Response(200, json={"notes": notes})
                if path == "tags":
                    return httpx.Response(200, json={"tags": {"SpiRIT": 1, "agent/x": 1}})
                if path == "search":
                    q = kw["params"]["q"]
                    hit = q in ("pion", "::aaaaaa", "r-0001-pion")
                    return httpx.Response(200, json={"hits": [{"id": "n1", "title": "pion plan", "line": 2,
                                                               "text": f"line with {q}"}] if hit else []})
                if path == "notes/n1":
                    return httpx.Response(200, json={"id": "n1", "title": "pion plan", "tags": ["SpiRIT"],
                                                     "body": "see r-0001-pion and ::aaaaaa", "version": "1", "fields": {}})
            if path == "data":
                return httpx.Response(200, json=data[svc])
            if path == "tags":
                n = {}
                for k, rows in data[svc].items():
                    for r in rows if isinstance(rows, list) else []:
                        for t in r.get("tags") or []:
                            n[t] = n.get(t, 0) + 1
                return httpx.Response(200, json={"tags": n})
            return httpx.Response(404, json={"detail": "no"})
        world = {"jobboard": "jobboard", "parameters": "sets", "reference_manager": "papers",
                 "authors": "authors", "note": "note"}
        real = (mcp._portal, mcp._rack, mcp.registry.link_project, mcp.registry.share_for, mcp.registry.share_sets, mcp._note)
        mcp._portal, mcp._rack = fake, (lambda: ("authors", "jobboard", "parameters", "reference_manager"))
        mcp._note = lambda request, grant, method, path, **kw: fake(request, grant, "note", method, path, **kw)
        mcp.registry.link_project = lambda s, m=None: world.get(s, "")
        mcp.registry.share_for = lambda s, p: dict(world)
        mcp.registry.share_sets = lambda: ([{"name": "jobboard", "members": {"jobboard": "jobboard", "parameters": "sets"}}], True)
        self.addCleanup(lambda: setattr(mcp, "_portal", real[0]) or setattr(mcp, "_rack", real[1])
                        or setattr(mcp.registry, "link_project", real[2]) or setattr(mcp.registry, "share_for", real[3])
                        or setattr(mcp.registry, "share_sets", real[4]) or setattr(mcp, "_note", real[5]))
        return calls

    def out(self, tok, name, **args):
        r = call(tok, name, **args)
        self.assertFalse(r["isError"], r)
        return json.loads(r["content"][0]["text"])

    def test_tags_are_counted_per_service_and_narrowed_by_prefix(self):
        self._world()
        tok = self.issue(write=False)
        got = {s["service"]: s["tags"] for s in self.out(tok, "tags")["services"]}
        self.assertEqual(got["reference_manager"], {"SpiRIT": 1, "kaon": 1, "pion": 1})
        self.assertEqual(got["note"]["agent/x"], 1)
        got = {s["service"]: s["tags"] for s in self.out(tok, "tags", prefix="agent")["services"]}
        self.assertEqual(got, {"note": {"agent/x": 1}})
        got = {s["service"] for s in self.out(tok, "tags", set="jobboard")["services"]}
        self.assertEqual(got, {"jobboard"})

    def test_find_mixes_words_and_tags_across_services(self):
        self._world()
        tok = self.issue(write=False)
        hits = self.out(tok, "find", query="pion")["hits"]
        self.assertEqual({(h["service"], h["id"]) for h in hits},
                         {("reference_manager", "r-0001-pion"), ("authors", "a-0001-kimp"), ("note", "n1")})
        self.assertEqual(hits[0]["id"], "r-0001-pion")          # in the title, and in a tag
        self.assertIn("Pion", next(h for h in hits if h["id"] == "r-0001-pion")["snippet"])
        ids = lambda **a: {h["id"] for h in self.out(tok, "find", **a)["hits"]}  # noqa: E731
        self.assertEqual(ids(tags=["SpiRIT", "pion"]), {"r-0001-pion"})
        self.assertEqual(ids(tags=["kaon", "pion"], match="any"), {"r-0001-pion", "r-0002-kaon"})
        self.assertEqual(ids(tags=["agent"]), {"n1"})        # a tag finds the tags inside it
        self.assertEqual(ids(query="pion", kind="authors"), {"a-0001-kimp"})
        self.assertEqual(ids(tags=["kaon", "pion"], match="any", since="2020-01-01"), {"r-0001-pion"})
        self.assertNotIn("rule", ids(query="rule"))         # the approval policy is not a record
        self.assertTrue(call(tok, "find")["isError"])

    def test_related_follows_links_both_ways_and_shared_tags(self):
        self._world()
        tok = self.issue(write=False)
        r = self.out(tok, "related", service="reference_manager", id="r-0001-pion")
        self.assertEqual([x["id"] for x in r["links"]], ["a-0001-kimp"])
        self.assertEqual([x["id"] for x in r["backlinks"]], ["n1"])      # the note names R1
        self.assertIn("jobrun-1-aaaaaa", [x["id"] for x in r["same_tags"]])
        r = self.out(tok, "related", service="note", id="n1")
        self.assertEqual({x["id"] for x in r["links"]}, {"r-0001-pion", "jobrun-1-aaaaaa"})   # an id and a ::short id
        self.assertTrue(call(tok, "related", service="reference_manager", id="nope")["isError"])

    def test_my_tasks_and_a_jobs_context(self):
        self._world()
        tok = self.issue(write=False)
        t = self.out(tok, "my_tasks")
        self.assertEqual((t["agent"], [j["id"] for j in t["awaiting_approval"]]), ("Claude", ["jobrun-1-aaaaaa"]))
        self.assertTrue(t["awaiting_approval"][0]["requested"])
        self.assertEqual([j["id"] for j in t["no_report"]], ["jobrun-1-aaaaaa"])
        self.assertEqual([j["id"] for j in t["mine"]], ["jobrun-1-aaaaaa"])
        self.assertEqual([j["id"] for j in self.out(tok, "my_tasks", agent="Codex")["mine"]], ["jobrun-3-cccccc"])
        c = self.out(tok, "job_context", id="aaaaaa")
        self.assertEqual((c["job"]["id"], c["approval"]["requested"]), ("jobrun-1-aaaaaa", True))
        self.assertEqual([p["id"] for p in c["params"]], ["P1"])
        self.assertEqual([e["id"] for e in c["evaluations"]], ["E1"])
        self.assertEqual([n["id"] for n in c["notes"]], ["n1"])
        self.assertNotIn("approvals", c["job"])

    def test_jobs_are_submitted_and_watched_through_jobboard(self):
        calls = self._world()
        tok = self.issue()

        async def fake(request, grant, svc, method, path, proj="", **kw):
            calls.append((svc, method, path, kw.get("json")))
            if path == "recipes":
                return httpx.Response(200, json={"local": {"skim": {"params": ["run"]}}, "stark-zt": {"error": "down"}})
            if path == "submit":
                if kw["json"]["project"] == "nope":
                    return httpx.Response(400, json={"detail": "no such project: nope"})
                return httpx.Response(200, json={"id": "jobrun-9-dddddd", "jobId": "9-dddddd", "server": "local"})
            if path == "data":
                return httpx.Response(200, json={"jobs": [{"id": "jobrun-9-dddddd", "jobId": "9-dddddd", "status": "실행",
                                                           "recipe": "skim", "tags": ["job/dddddd"]}]})
            if path == "jobrun/9-dddddd":
                return httpx.Response(200, json={"state": "running", "error": None, "log_tail": "x" * 3000,
                                                 "files": ["out.root"], "recipe": "skim"})
            return httpx.Response(404, json={"detail": "no"})
        mcp._portal = fake
        self.assertEqual(self.out(tok, "job_recipes", server="stark-zt"), {"stark-zt": {"error": "down"}})
        self.assertIn("local", self.out(tok, "job_recipes"))
        got = self.out(tok, "submit_job", recipe="skim", project="SpiRIT", params={"run": 1241}, why="needed")
        self.assertEqual((got["status"], got["server"], got["project"]), ("waiting", "local", "SpiRIT"))
        self.assertFalse(any(c[2] == "submit" for c in calls))      # nothing ran: a person approves first
        cand = self.proposed[-1]
        self.assertEqual((cand["target"], cand["recipe"], cand["jobProject"], json.loads(cand["params"]), cand["remark"]),
                         ("job", "skim", "SpiRIT", {"run": 1241}, "needed"))
        self.assertEqual(cand["name"], "skim run=1241")   # a recipe with no label: its name and values
        spec = {"label": "B. filter, runs {runs}", "params": {"runs": {"default": "all"}}}
        self.assertEqual(mcp._job_name(spec, "flow", {}), "B. filter, runs all")
        self.assertEqual(mcp._job_name({"label": "x {gone}"}, "flow", {"a": 1}), "flow a=1")
        self.assertEqual(cand["server"], "local")         # the one server that has it, written down for the person
        self.assertTrue(call(tok, "submit_job", recipe="nope", project="SpiRIT", why="w")["isError"])
        self.assertTrue(call(tok, "submit_job", recipe="skim", project="SpiRIT", server="stark-zt", why="w")["isError"])
        self.assertTrue(call(tok, "submit_job", recipe="skim", project="SpiRIT")["isError"])   # no why
        self.assertTrue(call(self.issue(write=False), "submit_job", recipe="skim", project="SpiRIT", why="w")["isError"])
        st = self.out(tok, "job_status", id="dddddd")
        self.assertEqual((st["status"], st["state"], st["files"], len(st["log_tail"])), ("실행", "running", ["out.root"], 2000))

    def test_a_note_becomes_slides_and_back(self):
        tok = self.issue()
        self.assertFalse(call(tok, "add_note", title="t", body="b", mode="slide", ratio="16x9")["isError"])
        self.assertEqual(self.calls[-1][2]["fields"], {"mode": "slide", "ratio": "16x9"})
        self.calls.clear()
        self.assertFalse(call(tok, "add_note", title="t", body="b")["isError"])
        self.assertNotIn("fields", self.calls[-1][2])
        self.calls.clear()
        self.assertFalse(call(tok, "update_note", id="plain", base_version="1", mode="slide")["isError"])
        self.assertEqual(self.calls[-1][2], {"baseVersion": "1", "fields": {"mode": "slide"}})
        self.assertTrue(call(tok, "update_note", id="paper", base_version="1", mode="slide")["isError"])   # tex
        self.assertTrue(call(tok, "add_note", title="t", body="b", mode="slide", ratio="3x2")["isError"])
        # heading numbers: a view field like mode, so no body has to go with it
        self.calls.clear()
        self.assertFalse(call(tok, "update_note", id="plain", base_version="1", numbered=True)["isError"])
        self.assertEqual(self.calls[-1][2], {"baseVersion": "1", "fields": {"numbered": True}})
        self.assertFalse(call(tok, "update_note", id="plain", base_version="1", numbered=False)["isError"])
        self.assertNotIn("numbered", self.calls[-1][2]["fields"])
        self.assertTrue(call(tok, "update_note", id="plain", base_version="1", numbered="yes")["isError"])
        self.assertFalse(call(tok, "add_note", title="t", body="b", numbered=True)["isError"])
        self.assertEqual(self.calls[-1][2]["fields"], {"numbered": True})

    def test_a_note_is_starred_and_unstarred(self):
        tok = self.issue()
        self.calls.clear()
        self.assertFalse(call(tok, "update_note", id="plain", base_version="1", favorite=True)["isError"])
        self.assertEqual(self.calls[-1][2], {"baseVersion": "1", "fields": {"favorite": True}})
        self.assertFalse(call(tok, "update_note", id="plain", base_version="1", favorite=False)["isError"])
        self.assertNotIn("favorite", self.calls[-1][2]["fields"])                 # the key gone = off
        self.assertTrue(call(tok, "update_note", id="plain", base_version="1", favorite="yes")["isError"])
        self.assertFalse(call(tok, "add_note", title="t", body="b", favorite=True)["isError"])
        self.assertEqual(self.calls[-1][2]["fields"], {"favorite": True})

    def test_a_token_bound_to_a_set_goes_to_its_projects(self):
        sets = [{"name": "jobboard", "members": {"note": "notes-job", "jobboard": "jobboard"}}]
        real = mcp.registry.share_sets
        mcp.registry.share_sets = lambda: (sets, True)
        self.addCleanup(lambda: setattr(mcp.registry, "share_sets", real))
        allowed = mcp_tokens.allowed
        self.assertTrue(allowed("set:jobboard", "note", "notes-job"))
        self.assertFalse(allowed("set:jobboard", "note", "note"))
        self.assertFalse(allowed("set:jobboard", "authors"))
        self.assertFalse(allowed("set:gone", "note", "note"))           # a set that is gone opens nothing
        self.assertEqual(mcp_tokens.home("note,set:jobboard"), {"note": "notes-job", "jobboard": "jobboard"})
        seen = []

        async def through(request, grant, method, url, **kw):
            seen.append(url)
            return httpx.Response(200, json={"hits": []})
        real_self, mcp._self = mcp._self, through
        try:
            grant = mcp.Grant("jwt", True, "t", "set:jobboard", mcp_tokens.home("set:jobboard"))
            asyncio.run(mcp._portal(None, grant, "note", "GET", "search"))
            self.assertEqual(seen, ["/pp/note/notes-job/api/search"])
            with self.assertRaises(mcp.ToolError):
                asyncio.run(mcp._portal(None, grant, "note", "GET", "search", "note"))
        finally:
            mcp._self = real_self

    def test_reads_cover_both_sets_and_a_delegate_stays_in_one_project(self):
        sets = [{"name": "manage", "members": {"note": "note", "authors": "authors"}},
                {"name": "jobboard", "members": {"note": "notes-job", "jobboard": "jobboard"}}]
        real = (mcp.registry.share_sets, mcp.registry.link_project)
        mcp.registry.share_sets = lambda: (sets, True)
        mcp.registry.link_project = lambda s, m=None: {"note": "note", "authors": "authors", "jobboard": "jobboard"}.get(s, "")
        self.addCleanup(lambda: setattr(mcp.registry, "share_sets", real[0]) or setattr(mcp.registry, "link_project", real[1]))
        # A token that opens everything, or both sets, reads note in BOTH projects; one bound to a set, its own.
        for scope in ("", "set:manage,set:jobboard"):
            g = mcp.Grant("jwt", True, "t", scope, mcp_tokens.home(scope))
            self.assertEqual(mcp._spread(g, ["note", "jobboard"]),
                             [("note", "note"), ("note", "notes-job"), ("jobboard", "jobboard")])
        g = mcp.Grant("jwt", True, "t", "set:jobboard", mcp_tokens.home("set:jobboard"))
        self.assertEqual(mcp._spread(g, ["note", "authors"]), [("note", "notes-job")])
        # delegate: no project named is the token's own project of that service, never the service as a whole.
        sent = []

        async def through(request, grant, method, url, **kw):
            sent.append(kw.get("json"))
            return httpx.Response(200, json={"id": 7, "status": "queued"})
        real_self, mcp._self = mcp._self, through
        try:
            asyncio.run(mcp._delegate(None, g, {"service": "note", "task": "x"}))
            self.assertEqual(sent[-1]["project"], "notes-job")
            with self.assertRaises(mcp.ToolError):
                asyncio.run(mcp._delegate(None, g, {"service": "note", "project": "note", "task": "x"}))
            with self.assertRaises(mcp.ToolError):
                asyncio.run(mcp._delegate(None, g, {"service": "authors", "task": "x"}))
        finally:
            mcp._self = real_self
        # The run's own token (scope svc/proj) defaults to that project, not the service's main one.
        self.assertEqual(mcp_tokens.home("note/notes-job"), {"note": "notes-job"})

    def test_a_sets_inbox_is_open_to_its_people_and_the_cover_lists_it(self):
        from app import permissions, security
        sets = [{"name": "manage", "members": {"note": "note", "inbox": "inbox"}},
                {"name": "jobboard", "members": {"note": "notes-job", "inbox": "research"}}]
        real = mcp.registry.share_sets
        mcp.registry.share_sets = lambda: (sets, True)
        self.addCleanup(lambda: setattr(mcp.registry, "share_sets", real))
        mcp.registry.write_manifest("inbox", {"kind": "rack", "capabilities": {"multi_project": True, "inbox": True}})
        mcp.registry.write_manifest("note", {"kind": "rack", "capabilities": {"multi_project": True}})
        db = SessionLocal()
        try:
            u = models.User(username="setmate", email="sm@x.org", password_hash=security.hash_password("pw-setmate-1"),
                            role="user", is_active=True, email_verified=True, email_verified_at=datetime.utcnow())
            db.add(u)
            db.commit()
            db.add(models.ServicePermission(user_id=u.id, service_name="note", project="notes-job"))
            db.commit()
            self.assertTrue(permissions.can_enter_project(db, u, "inbox", "research"))   # in the jobboard set
            self.assertFalse(permissions.can_enter_project(db, u, "inbox", "inbox"))     # not in manage
            self.assertFalse(permissions.can_enter_project(db, u, "note", "note"))       # nothing else opens
        finally:
            db.close()
        tok = c.post("/api/auth/login", json={"username": "setmate", "password": "pw-setmate-1"}).json()["access_token"]
        self.assertEqual(c.get("/api/inbox/sources", headers={"Authorization": f"Bearer {tok}"}).json(),
                         [{"svc": "inbox", "proj": "research", "set": "jobboard"}])
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        self.assertEqual([s["set"] for s in c.get("/api/inbox/sources", headers={"Authorization": f"Bearer {admin}"}).json()],
                         ["portal", "manage", "jobboard"])       # a manager also has the portal's own (paths, requests)
        self.assertEqual(c.get("/api/inbox/sources").status_code, 401)

    def test_a_proposal_goes_to_the_inbox_of_the_set_it_names_made_where_that_set_says(self):
        sets = [{"name": "manage", "members": {"note": "note", "activities": "activities", "inbox": "inbox"}},
                {"name": "jobboard", "members": {"note": "notes-job", "activities": "acts-job", "inbox": "research"}},
                {"name": "bare", "members": {"note": "x"}}]
        real = mcp.registry.share_sets
        mcp.registry.share_sets = lambda: (sets, True)
        self.addCleanup(lambda: setattr(mcp.registry, "share_sets", real))
        went = []

        async def inbox(request, grant, record, proj):
            went.append((proj, record.get("destProj")))
            return httpx.Response(200, json=record)
        real_inbox, mcp._inbox = mcp._inbox, inbox
        try:
            g = mcp.Grant("jwt", True, "t", "", {})
            asyncio.run(mcp._propose_note(None, g, {"title": "t", "body": "b", "why": "w", "set": "jobboard"}))
            asyncio.run(mcp._propose_activity(None, g, {"name": "n", "start": "2026-11-13", "why": "w", "set": "jobboard"}))
            self.assertEqual(went, [("research", "notes-job"), ("research", "acts-job")])
            for bad in ("nope", "bare"):                                   # no such set; a set with no inbox
                with self.assertRaises(mcp.ToolError):
                    asyncio.run(mcp._propose_note(None, g, {"title": "t", "body": "b", "why": "w", "set": bad}))
        finally:
            mcp._inbox = real_inbox

    def test_a_proposal_from_an_unbound_token_goes_to_its_owners_default_place(self):
        sets = [{"id": "s1", "name": "manage", "members": {"note": "note", "activities": "activities", "inbox": "inbox"}},
                {"id": "s2", "name": "jobboard", "members": {"note": "notes-job", "activities": "acts-job", "inbox": "research"}}]
        real = mcp.registry.share_sets
        mcp.registry.share_sets = lambda: (sets, True)
        went = []

        async def inbox(request, grant, record, proj):
            went.append((proj, record.get("destProj")))
            return httpx.Response(200, json=record)
        real_inbox, mcp._inbox = mcp._inbox, inbox
        fake_of, mcp._inbox_of = mcp._inbox_of, type(self).real_inbox_of          # the real choice, an inbox "installed"
        real_has, mcp.registry.manifest_path = mcp.registry.manifest_path, lambda n: Path(__file__)
        # Settings → My account: the jobboard set, with activities to a project of its own
        self.user.preferences_json = json.dumps({"home": {"set": "s2", "over": {"activities": "acts-own"}}})
        self.db.commit()
        try:
            g = mcp._authorize(self.issue())                     # a token bound to no set
            note = {"title": "t", "body": "b", "why": "w"}
            asyncio.run(mcp._propose_note(None, g, note))
            asyncio.run(mcp._propose_activity(None, g, {"name": "n", "start": "2026-11-13", "why": "w"}))
            self.assertEqual(went, [("research", "notes-job"), ("research", "acts-own")])
            went.clear()
            asyncio.run(mcp._propose_note(None, g, {**note, "set": "manage"}))                 # the call's set first
            asyncio.run(mcp._propose_note(None, g._replace(home={"note": "nb", "inbox": "ib"}), note))   # then the token's
            self.assertEqual(went, [("inbox", "note"), ("ib", "nb")])
        finally:
            mcp._inbox, mcp.registry.share_sets = real_inbox, real
            mcp._inbox_of, mcp.registry.manifest_path = fake_of, real_has
            self.user.preferences_json = None
            self.db.commit()

    def test_a_hash_or_question_mark_in_a_path_reaches_the_service(self):
        """A note titled "이슈 #43": its id goes through the proxy as %23, not cut at the # (nor ? and %)."""
        from app.routers import project_mgmt as pm
        got = []

        async def fake(request, target, fwd, **kw):
            got.append(target)
            return httpx.Response(200)
        saved = pm.stream_proxy, pm._proxy_guard, pm.pr.target_base, pm._require_multi
        pm.stream_proxy, pm._proxy_guard, pm._require_multi = fake, lambda *a: None, lambda *a: None
        pm.pr.target_base = lambda svc, proj: "http://svc"
        try:
            c.get("/pp/note/note/api/notes/%EC%9D%B4%EC%8A%88%20%2343%3F%25?x=1")
        finally:
            pm.stream_proxy, pm._proxy_guard, pm.pr.target_base, pm._require_multi = saved
        self.assertEqual(got, ["http://svc/api/notes/%EC%9D%B4%EC%8A%88%20%2343%3F%25?x=1"])

    def test_a_file_goes_up_as_text_or_base64(self):
        tok = self.issue()
        r = json.loads(call(tok, "add_file", name="fig.svg", text="<svg/>")["content"][0]["text"])
        self.assertEqual(self.calls[-1][:2], ("POST", "file"))
        self.assertIn("embed", r)
        for bad in ({"name": "../x.png", "text": "x"}, {"name": "a.png", "data": "!!"}, {"name": "a.png"},
                    {"name": "a.png", "text": "x", "data": "eA=="}):
            self.assertTrue(call(tok, "add_file", **bad)["isError"], bad)
        self.assertTrue(call(self.issue(write=False), "add_file", name="a.svg", text="x")["isError"])

    def test_a_file_on_this_computer_goes_up_once_its_folder_is_approved(self):
        import os, tempfile
        from app import config
        from app.routers import reach
        tok = self.issue()
        d = os.path.realpath(tempfile.mkdtemp())
        for n in ("a.png", "b.png"):
            Path(d, n).write_bytes(b"\x89PNG")
        self.assertTrue(call(tok, "add_file", path=f"{d}/a.png")["isError"])      # not approved: refused
        with reach._lock:
            r = reach._read()
            reach._svc(r, "mcp")["paths"].append({"path": d, "status": "approved", "by": "t", "at": 0, "why": ""})
            reach._write(r)
        got = json.loads(call(tok, "add_file", path=f"{d}/a.png")["content"][0]["text"])
        self.assertIn("embed", got)
        self.assertEqual(self.calls[-1][:2], ("POST", "file"))
        got = json.loads(call(tok, "add_file", paths=[f"{d}/a.png", f"{d}/b.png"])["content"][0]["text"])
        self.assertEqual(len(got["files"]), 2)
        os.makedirs(f"{d}/.hide")
        Path(d, ".hide", "c.png").write_bytes(b"x")
        for bad in ({"path": f"{d}/.hide/c.png"}, {"path": f"{d}/none.png"}, {"path": f"{d}/a.png", "text": "x"},
                    {"paths": [f"{d}/a.png"], "name": "x.png"}, {"path": str(config.DATA_ROOT / "x")},
                    {"path": f"{d}/../{os.path.basename(d)}/.hide/c.png"}):
            self.assertTrue(call(tok, "add_file", **bad)["isError"], bad)
        self.assertTrue(call(self.issue(write=False), "add_file", path=f"{d}/a.png")["isError"])
        db = SessionLocal()                                           # not a manager: refused, nothing left waiting
        try:
            u = models.User(username="pathuser", email="pu@x.org", password_hash=mcp.security.hash_password("pw-pathuser-1"),
                            role="user", is_active=True, email_verified=True)
            db.add(u)
            db.commit()
            r = call(mcp_tokens.issue(db, "pu", u, True, 30), "add_file", path=f"{d}/a.png")
            self.assertTrue(r["isError"])
            self.assertIn("403", r["content"][0]["text"])
            r = call(mcp_tokens.issue(db, "pu2", u, True, 30), "add_file", path=f"{d}2/x.png")
            self.assertTrue(r["isError"])
            self.assertFalse(any(e["path"] == f"{d}2/x.png" for e in reach._read()["services"]["mcp"]["paths"]))
        finally:
            db.close()

    def test_a_first_make_keeps_only_its_own_set(self):
        """Never saved: the derived sets are not stored along with the one made (atomx issue #3)."""
        from app import registry
        d = registry.service_dir("note")
        (d / "projects" / "base").mkdir(parents=True, exist_ok=True)
        (d / "service.json").write_text(json.dumps({"kind": "note", "capabilities": {"multi_project": True, "tags": True}}))
        registry._share_file().unlink(missing_ok=True)
        self.assertTrue(registry.default_share_sets())          # a derived set shows before anything is saved
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        r = c.post("/api/share-sets/make", headers={"Authorization": f"Bearer {admin}"},
                   json={"name": "fresh", "project": "fresh", "services": ["note"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([s["name"] for s in registry.share_sets()[0]], ["fresh"])

    def test_the_jobboard_template_brings_runboard(self):
        """A group made from it gets a runboard project; an older group without one is filled up with only that,
        and a token of the group reaches it with no change."""
        from app import mcp_tokens, registry
        from app.routers.project_mgmt import SET_TEMPLATES
        t = next(t for t in SET_TEMPLATES if t["name"] == "jobboard")
        keep = registry._share_file().read_text() if registry._share_file().exists() else None
        for svc in t["services"]:
            d = registry.service_dir(svc)
            (d / "projects").mkdir(parents=True, exist_ok=True)
            if not (d / "service.json").exists():
                (d / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True, "tags": True, **({"owner_rooms": True} if svc == "chat" else {})}}))
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        make = lambda name, services: c.post("/api/share-sets/make", headers={"Authorization": f"Bearer {admin}"},
                                             json={"name": name, "project": name, "services": services, "hidden": t["hidden"]}).json()
        try:
            self.assertIn("runboard/newrun", make("newrun", t["services"])["made"])
            make("oldrun", [s for s in t["services"] if s != "runboard"])
            sid = next(s["id"] for s in registry.share_sets()[0] if s["name"] == "oldrun")
            self.assertFalse(mcp_tokens.allowed(f"set:{sid}", "runboard", "oldrun"))
            self.assertEqual(make("oldrun", t["services"])["made"], ["runboard/oldrun"])
            # The chat room is in the group, not a member of the set; made once, and put into the notes each day.
            from app import rooms
            self.assertEqual(rooms.in_group(sid), ["chat/oldrun"])
            self.assertTrue(rooms.read("chat", "oldrun")["tidy"])
            self.assertNotIn("chat", next(s["members"] for s in registry.share_sets()[0] if s["id"] == sid))
            self.assertTrue(mcp_tokens.allowed(f"set:{sid}", "runboard", "oldrun"))
            from app.routers import service_groups
            g = next(g for g in service_groups._read()["groups"] if g.get("share_set_id") == sid)
            self.assertIn("runboard/oldrun", g["members"])
        finally:
            registry._share_file().unlink() if keep is None else registry._share_file().write_text(keep)

    def test_a_set_saved_as_a_template_makes_the_next_set(self):
        """A manager saves a set's shape (services, what it hides) as a template; Make from it gives a new
        set of new, empty projects named after it. Built-in names and other accounts are refused."""
        from app import registry, security
        for svc in ("conf", "people"):
            d = registry.service_dir(svc)
            (d / "projects" / "y2027").mkdir(parents=True, exist_ok=True)
            (d / "projects" / "y2027" / "data.json").write_text("{}")
            (d / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True, "tags": True}}))
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        r = c.put("/api/share-sets", headers=h, json={"sets": [*registry.share_sets()[0],
                  {"name": "y2027", "members": {"conf": "y2027", "people": "y2027"}, "hidden": ["people"]}]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(c.post("/api/share-sets/templates", headers=h, json={"name": "jobboard", "set": "y2027"}).status_code, 400)
        r = c.post("/api/share-sets/templates", headers=h, json={"name": "y-conf", "set": "y2027"})
        self.assertEqual(r.status_code, 200, r.text)
        t = next(x for x in c.get("/api/share-sets/templates", headers=h).json() if x["name"] == "y-conf")
        self.assertEqual((sorted(t["services"]), t["hidden"], t.get("saved")), (["conf", "people"], ["people"], True))
        with SessionLocal() as db:
            u = models.User(username="tplguest", email="tg@x.org", password_hash=security.hash_password("pw-tplguest-1"),
                            role="user", is_active=True, email_verified=True, email_verified_at=datetime.utcnow())
            db.add(u)
            db.commit()
        hu = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "tplguest", "password": "pw-tplguest-1"}).json()["access_token"]}
        self.assertEqual(c.post("/api/share-sets/templates", headers=hu, json={"name": "x", "set": "y2027"}).status_code, 403)
        r = c.post("/api/share-sets/make", headers=h, json={"name": "y2028", "services": t["services"], "hidden": t["hidden"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(sorted(r.json()["made"]), ["conf/y2028", "people/y2028"])
        self.assertFalse((registry.service_dir("conf") / "projects" / "y2028" / "data.json").exists())   # nothing copied
        self.assertEqual(c.delete("/api/share-sets/templates/y-conf", headers=h).status_code, 200)
        self.assertFalse(any(x["name"] == "y-conf" for x in c.get("/api/share-sets/templates", headers=h).json()))

    def test_a_saved_template_wins_over_a_built_in_of_its_name(self):
        """Review: "conference" became built in while some portals had saved one: it was listed twice,
        could not be saved again, and make_set took the built-in. Now the saved one is the one."""
        from app.routers import project_mgmt as pm
        f = pm._tpl_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"templates": [{"name": "conference", "services": ["note"], "hidden": []}]}))
        self.addCleanup(lambda: f.unlink(missing_ok=True))
        ts = [t for t in pm.all_templates() if t["name"] == "conference"]
        self.assertEqual([(t["services"], t.get("saved")) for t in ts], [(["note"], True)])
        f.unlink()
        self.assertFalse([t for t in pm.all_templates() if t["name"] == "conference"][0].get("saved"))

    def test_a_project_admin_cannot_make_a_set_of_projects_not_theirs(self):
        """Review: a first Make checked 'already in a set' against nothing (never saved), and joined
        a project already there without asking whether the maker administers it."""
        from app import registry, security
        d = registry.service_dir("note")
        for pj in ("base", "loose", "mine"):
            (d / "projects" / pj).mkdir(parents=True, exist_ok=True)
        (d / "service.json").write_text(json.dumps({"kind": "note", "capabilities": {"multi_project": True, "tags": True}}))
        real = registry.share_sets
        registry.share_sets = lambda: ([{"name": "manage", "members": {"note": "base"}}], False)   # derived, never saved
        self.addCleanup(lambda: setattr(registry, "share_sets", real))
        db = SessionLocal()
        try:
            u = models.User(username="padmin", email="pa@x.org", password_hash=security.hash_password("pw-padmin-1"),
                            role="user", is_active=True, email_verified=True, email_verified_at=datetime.utcnow())
            db.add(u)
            db.commit()
            db.add(models.ServicePermission(user_id=u.id, service_name="note", project="mine", is_admin=True))
            db.commit()
        finally:
            db.close()
        h = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "padmin", "password": "pw-padmin-1"}).json()["access_token"]}
        make = lambda pj: c.post("/api/share-sets/make", headers=h, json={"name": "own", "project": pj, "services": ["note"]}).status_code
        self.assertEqual(make("base"), 400)          # in the derived manage set
        self.assertEqual(make("loose"), 403)         # there already, not theirs
        self.assertEqual(make("mine"), 200)          # theirs

    def test_a_card_in_a_set_group_is_named_after_its_project(self):
        from app import registry
        d = registry.service_dir("board")
        (d / "projects" / "main").mkdir(parents=True, exist_ok=True)
        (d / "projects" / "main" / ".name").write_text("board (spirit)")
        (d / "service.json").write_text(json.dumps({"kind": "rack", "label": "board", "capabilities": {"multi_project": True}}))
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        card = lambda: next(x for x in c.get("/api/services", headers=h).json() if x["name"] == "board")
        self.assertEqual(card()["label"], "board")                                # outside a set: the service's name
        self.assertEqual(c.put("/api/share-sets", headers=h, json={"sets": [{"name": "spirit", "members": {"board": "main"}}]}).status_code, 200)
        got = card()
        self.assertFalse(got.get("project_card"))                                 # one set: still one whole card
        self.assertEqual((got["label"], got["service_label"]), ("board (spirit)", "board"))
        # opening it straight into that project (prefs.entry) keeps the service's own name, not the project's:
        # "Unify names" builds on service_label and appended the set again on every run (atomx, 2026-12-15)
        self.assertEqual(c.put("/api/services/board/entry", headers=h, json={"project": "main"}).status_code, 200)
        self.assertEqual((card()["label"], card()["service_label"]), ("board (spirit)", "board"))
        c.put("/api/services/board/entry", headers=h, json={"project": ""})
        (d / "projects" / "main" / ".name").unlink()            # no name of its own: the service's names stay
        self.assertEqual((card()["label"], card().get("labels")), ("board", None) if not card().get("labels") else ("board", card()["labels"]))
        self.assertFalse(card().get("service_label"))

    def test_the_inbox_joins_a_set_off_the_cover_and_stays_in_the_inbox_menu(self):
        from app import registry
        from app.routers import home
        d = registry.service_dir("inbox")
        d.mkdir(parents=True, exist_ok=True)
        (d / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True, "inbox": True}}))
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        r = c.post("/api/share-sets/make", headers=h, json={"name": "mailroom", "services": ["inbox"]})
        self.assertEqual(r.status_code, 200, r.text)
        from app import project_runtime, registry as reg
        want = f"{reg.read_manifest('inbox').get('label') or 'inbox'} (mailroom)"
        self.assertEqual(project_runtime.label_file("inbox", "mailroom").read_text(), want)   # named, not "mailroom"
        self.assertIn("inbox", home.hidden_services())             # its card leaves the cover
        src = c.get("/api/inbox/sources", headers=h).json()
        self.assertIn({"svc": "inbox", "proj": "mailroom", "set": "mailroom"}, src)   # still read in the Inbox menu
        # A portal whose set held the inbox before it was kept off the cover: hidden once, at start
        from app.routers import project_mgmt
        hd = home._read()
        hd["hidden_services"] = [x for x in hd.get("hidden_services") or [] if x != "inbox"]
        hd.pop("hidden_once", None)
        home._write(hd)
        project_mgmt.hide_joined_once()
        self.assertIn("inbox", home.hidden_services())
        hd = home._read()                                        # a person shows it again by hand
        hd["hidden_services"] = [x for x in hd["hidden_services"] if x != "inbox"]
        home._write(hd)
        project_mgmt.hide_joined_once()
        self.assertNotIn("inbox", home.hidden_services())        # not hidden over again
        home._FILE.write_text("{ half written")                  # unreadable: left as it is, not written over
        project_mgmt.hide_joined_once()
        self.assertEqual(home._FILE.read_text(), "{ half written")
        home._FILE.unlink()

    def test_a_set_is_made_from_a_template_in_one_go(self):
        from app import registry
        for name, m in (("note", {"kind": "note", "capabilities": {"multi_project": True, "tags": True}}),
                        ("project_manager", {"kind": "rack", "capabilities": {"multi_project": True}}),
                        ("analysis", {"kind": "generic"})):
            d = registry.service_dir(name)
            (d / "projects" / "base").mkdir(parents=True, exist_ok=True)
            (d / "service.json").write_text(json.dumps(m))
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        c.put("/api/share-sets", headers=h, json={"sets": [{"name": "jobboard", "members": {"note": "base"}}]})
        r = c.post("/api/share-sets/make", headers=h, json={"name": "jobboard", "services": ["note", "project_manager"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["made"], r.json()["joined"]), (["project_manager/jobboard"], ["project_manager"]))
        self.assertTrue((registry.service_dir("project_manager") / "projects" / "jobboard").is_dir())
        got = {s["name"]: s["members"] for s in r.json()["sets"]}
        self.assertEqual(got["jobboard"], {"note": "base", "project_manager": "jobboard"})
        # project_manager joins the set but leaves the cover: the tags tabs show its projects
        from app.routers import home
        self.assertIn("project_manager", home.hidden_services())
        self.assertNotIn("note", home.hidden_services())
        self.assertEqual(c.post("/api/share-sets/make", headers=h, json={"name": "x", "services": ["nope"]}).status_code, 400)
        # a one-project service joins as itself; there is one of it, so a second set is made without it
        r = c.post("/api/share-sets/make", headers=h, json={"name": "x", "services": ["analysis"]}).json()
        self.assertEqual((next(s["members"] for s in r["sets"] if s["name"] == "x"), r["skipped"]), ({"analysis": ""}, []))
        r = c.post("/api/share-sets/make", headers=h, json={"name": "x2", "services": ["analysis", "note"]}).json()
        self.assertEqual((next(s["members"] for s in r["sets"] if s["name"] == "x2"), r["skipped"]), ({"note": "x2"}, ["analysis"]))
        # a service that keeps to one project (single_project: mail) joins by it, and no way in makes a second
        d = registry.service_dir("solo")
        d.mkdir(parents=True)
        (d / "service.json").write_text(json.dumps({"kind": "generic", "entry_project": "box", "capabilities": {
            "multi_project": True, "single_project": True, "import_export": True}}))
        r = c.post("/api/share-sets/make", headers=h, json={"name": "x3", "services": ["solo", "note"]}).json()
        self.assertEqual((next(s["members"] for s in r["sets"] if s["name"] == "x3"), r["made"]), ({"solo": "box", "note": "x3"}, ["solo/box", "note/x3"]))
        r = c.post("/api/share-sets/make", headers=h, json={"name": "x4", "services": ["solo", "note"]}).json()
        self.assertEqual((next(s["members"] for s in r["sets"] if s["name"] == "x4"), r["skipped"]), ({"note": "x4"}, ["solo"]))
        import io, zipfile
        z = io.BytesIO()
        zipfile.ZipFile(z, "w").close()
        self.assertEqual(c.post("/api/services/solo/projects", headers=h, json={"name": "two"}).status_code, 400)
        self.assertEqual(c.post("/api/services/solo/projects/import", headers=h, files={"file": ("two.zip", z.getvalue())}).status_code, 400)
        self.assertEqual([x.name for x in (d / "projects").iterdir()], ["box"])
        # set_whole (mail's further mailboxes): more projects may be made, a set still joins the main one
        (d / "service.json").write_text(json.dumps({"kind": "generic", "entry_project": "box", "capabilities": {
            "multi_project": True, "single_project": True, "set_whole": True}}))
        self.assertEqual(c.post("/api/services/solo/projects", headers=h, json={"name": "a-second"}).status_code, 201)
        from app import project_runtime
        self.assertEqual(project_runtime.the_one("solo"), "box")            # not the first by name
        # registered before it had projects (a portal start adds the new capability alone): still joins as ""
        from app import project_runtime
        (registry.service_dir("analysis") / "service.json").write_text(json.dumps({"kind": "generic", "capabilities": {"multi_project": False, "single_project": True}}))
        self.assertEqual(project_runtime.the_one("analysis"), "")
        # the manage template names paperwork and mail; not installed here, they are missing, and no set made before changes
        t = next(t for t in c.get("/api/share-sets/templates", headers=h).json() if t["name"] == "manage")
        self.assertTrue({"paperwork", "mail"} <= set(t["missing"]))
        self.assertEqual(next(s["members"] for s in registry.share_sets()[0] if s["name"] == "jobboard"), got["jobboard"])
        # a project already in a set cannot join another
        self.assertEqual(c.post("/api/share-sets/make", headers=h,
                                json={"name": "other", "project": "jobboard", "services": ["project_manager"]}).status_code, 400)
        self.assertEqual(c.post("/api/share-sets/make", json={"name": "y", "services": []}).status_code, 401)
        names = [t["name"] for t in c.get("/api/share-sets/templates", headers=h).json()]
        self.assertIn("jobboard", names)
        # make_set: the same, from MCP; a new set only, a manager's (or project admin's) write token.
        # A jobboard set's new note project starts with the agent guideline, starred.
        d = registry.service_dir("jobboard")
        (d / "projects" / "base").mkdir(parents=True, exist_ok=True)
        (d / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True}}))
        r = json.loads(call(self.issue(), "make_set", template="jobboard", name="startup")["content"][0]["text"])
        self.assertEqual(r["members"], {"jobboard": "startup", "note": "startup", "project_manager": "startup"})
        self.assertIn("set:startup", r["next"])
        guide = registry.service_dir("note") / "projects" / "startup" / "notes" / f"{r['guideline']}.md"
        text = guide.read_text("utf-8")
        self.assertIn("favorite: true", text)
        self.assertIn("title: 프로젝트 에이전트 가이드라인", text)
        self.assertNotIn("#agent/portal", text)
        self.assertNotIn("<!--", text)
        self.assertTrue(call(self.issue(), "make_set", template="jobboard", name="startup")["isError"])      # exists
        self.assertTrue(call(self.issue(), "make_set", template="nope", name="z")["isError"])
        self.assertTrue(call(self.issue(), "make_set", template="jobboard", name="a,b")["isError"])     # a scope's comma
        run = mcp_tokens.issue(self.db, "agent-run-999", self.user, True, 1, "")     # a platform run: its project only
        for tool, a in (("make_set", {"template": "jobboard", "name": "zz"}), ("add_issue", {"subject": "s"}),
                        ("reply_issue", {"id": 1, "reply": "x"}), ("create_service", {"name": "zz"})):
            r = call(run, tool, **a)
            self.assertTrue(r["isError"], tool)
            self.assertIn("플랫폼 agent", r["content"][0]["text"])
        self.assertTrue(call(self.issue(write=False), "make_set", template="jobboard", name="z")["isError"])
        u = models.User(username="setless", email="sl@x.org", password_hash=mcp.security.hash_password("pw-setless-1"),
                        role="user", is_active=True, email_verified=True)
        self.db.add(u)
        self.db.commit()
        r = call(mcp_tokens.issue(self.db, "sl", u, True, 30), "make_set", template="jobboard", name="theirs")
        self.assertTrue(r["isError"], r)
        # what a set keeps off the cover is the template's, saved in the set; an older set keeps the old default
        from app.routers import project_mgmt
        tpl = {t["name"]: t for t in c.get("/api/share-sets/templates", headers=h).json()}
        self.assertEqual(tpl["analysis"]["hidden"], ["project_manager"])          # of runboard, project_manager, inbox: the installed
        r = c.post("/api/share-sets/make", headers=h, json={"name": "ana", "project": "ana", "services": ["note", "project_manager"],
                                                            "hidden": ["note"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(next(s["hidden"] for s in registry.share_sets()[0] if s["name"] == "ana"), ["note"])
        self.assertIn("note", home.hidden_services())
        self.assertEqual(project_mgmt.set_hidden({"members": {}}), {"project_manager", "inbox"})
        sets = registry.share_sets()[0]
        for st in sets:
            st["hidden"] = []                                                    # no set hides anything now
        c.put("/api/share-sets", headers=h, json={"sets": sets})
        self.assertNotIn("note", home.hidden_services())
        self.assertNotIn("project_manager", home.hidden_services())
        # a multi-project service without tags (scope) joins a set as a member shown with it: no tags, no MCP reach
        d = registry.service_dir("scope")
        (d / "projects").mkdir(parents=True, exist_ok=True)
        (d / "service.json").write_text(json.dumps({"kind": "monitor", "capabilities": {"multi_project": True}}))
        r = c.post("/api/share-sets/make", headers=h, json={"name": "withscope", "project": "ws", "services": ["note", "scope"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("scope/ws", r.json()["made"])
        st = next(x for x in registry.share_sets()[0] if x["name"] == "withscope")
        self.assertEqual(st["members"], {"note": "ws", "scope": "ws"})
        self.assertEqual(registry.share_for("note", "ws"), {"note": "ws"})                 # tags pass between tag services only
        self.assertEqual(mcp_tokens.expand(f"set:{st['id']}"), ["note/ws"])
        self.assertIn("scope", {t["name"]: t for t in c.get("/api/share-sets/templates", headers=h).json()}["analysis"]["services"])
        self.assertEqual(c.put("/api/share-sets", headers=h, json={"sets": registry.share_sets()[0]}).status_code, 200)
        # what a template names but this portal lacks is listed as missing, not dropped (atomx issue #4)
        flow = next(t for t in c.get("/api/share-sets/templates", headers=h).json() if t["name"] == "lilak flow")
        self.assertIn("lilak_flow", flow["missing"])
        self.assertNotIn("lilak_flow", flow["services"])

    def test_a_token_stays_bound_to_its_set_through_a_rename(self):
        from app import registry
        for name in ("note", "project_manager"):
            d = registry.service_dir(name)
            (d / "projects" / "keep").mkdir(parents=True, exist_ok=True)
            (d / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True}}))
        admin = c.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).json()["access_token"]
        h = {"Authorization": f"Bearer {admin}"}
        r = c.put("/api/share-sets", headers=h, json={"sets": [{"name": "lab", "members": {"note": "keep"}}]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(c.post("/api/admin/mcp-tokens", headers=h, json={"name": "x", "scope": "set:nope"}).status_code, 400)
        self.assertEqual(c.post("/api/admin/mcp-tokens", headers=h, json={"name": "lab", "scope": "set:lab"}).status_code, 201)
        sid = registry.share_sets()[0][0]["id"]
        row = next(t for t in c.get("/api/admin/mcp-tokens", headers=h).json() if t["name"] == "lab")
        self.assertEqual((row["scope"], row["scope_label"]), (f"set:{sid}", "set:lab"))
        # renamed on the screen (the id rides along), the token still opens the same projects
        c.put("/api/share-sets", headers=h, json={"sets": [{"id": sid, "name": "lab2", "members": {"note": "keep"}}]})
        self.assertTrue(mcp_tokens.allowed(row["scope"], "note", "keep"))
        self.assertEqual(mcp_tokens.home(row["scope"]), {"note": "keep"})
        row = next(t for t in c.get("/api/admin/mcp-tokens", headers=h).json() if t["name"] == "lab")
        self.assertEqual(row["scope_label"], "set:lab2")

    def test_a_jobs_plot_goes_into_notes_without_passing_through_the_agent(self):
        sent = []

        async def fake(request, grant, svc, method, path, proj="", **kw):
            sent.append((svc, path))
            if path == "data":
                return httpx.Response(200, json={"jobs": [{"id": "jobrun-1-e8c5b8", "jobId": "1-e8c5b8", "tags": ["job/e8c5b8"]}]})
            if path == "jobrun/1-e8c5b8/file/pid.png":
                return httpx.Response(200, content=b"\x89PNG...")
            if path == "file":
                return httpx.Response(200, json={"name": kw["files"]["f"][0], "size": len(kw["files"]["f"][1])})
            return httpx.Response(404, json={"detail": "not in this job's output"})
        real, mcp._portal = mcp._portal, fake
        real_note, mcp._note = mcp._note, (lambda request, grant, method, path, **kw: fake(request, grant, "note", method, path, **kw))
        try:
            tok = self.issue()
            r = self.out(tok, "add_file", job="e8c5b8", file="pid.png")
            self.assertEqual(r["embed"], "![[pid.png]]")
            self.assertIn(("jobboard", "jobrun/1-e8c5b8/file/pid.png"), sent)
            self.assertTrue(call(tok, "add_file", job="e8c5b8", file="nope.png")["isError"])
            self.assertTrue(call(tok, "add_file", job="e8c5b8", file="../x")["isError"])
            self.assertTrue(call(tok, "add_file", job="e8c5b8", file="pid.png", text="x")["isError"])
        finally:
            mcp._portal, mcp._note = real, real_note

    def test_purchases_are_read_made_changed_and_given_photos(self):
        import base64
        from unittest import mock
        doc = {"reports": [{"id": "trip", "kind": "trip_plan", "title": "t"}]}
        up = []

        async def fake(request, grant, svc, method, path, proj="", **kw):      # the rack store's four routes
            self.assertEqual(svc, "paperwork")
            j = kw.get("json") or {}
            if path == "data":
                return httpx.Response(200, json=doc)
            if path == "records":
                doc["reports"].insert(0, {**j["record"], "id": f"p{len(doc['reports'])}"})
                return httpx.Response(200, json={"record": doc["reports"][0]})
            if path == "records/update":
                hit = next(r for r in doc["reports"] if r["id"] == j["id"])
                hit.update(j["fields"])
                return httpx.Response(200, json={"record": hit})
            if path == "uploads":
                if kw["content"].startswith(b"MZ"):
                    return httpx.Response(415, json={"detail": "받지 않는 파일 형식입니다."})
                up.append(kw["content"])
                return httpx.Response(200, json={"id": f"f{len(up)}", "name": kw["params"]["name"], "type": "image/jpeg"})
            return httpx.Response(200, content=up[int(path.split("/")[1][1:]) - 1])

        b64 = lambda raw: base64.b64encode(raw).decode()
        jpg = b"\xff\xd8\xff" + b"x" * 20
        out = lambda r: json.loads(r["content"][0]["text"])
        with mock.patch.object(mcp, "_portal", fake), mock.patch.object(mcp, "_main", lambda g, s: "paperwork"):
            tok, read = self.issue(), self.issue(write=False)
            made = out(call(tok, "add_purchase", goods=" cable ", vendor="V", price="1,350,000", bought="2020-01-02", lead=7))
            self.assertEqual((made["goods"], made["price"], made["currency"], made["due"], made["state"]),
                             ("cable", 1350000, "KRW", "2020-01-09", "late"))
            pid = made["id"]
            for bad in ({"goods": ""}, {"goods": "x", "price": "-1"}, {"goods": "x", "price": "many"}, {"goods": "x", "bought": "2026-2-3"},
                        {"goods": "x", "currency": "BTC"}, {"goods": "x", "received": False, "received_on": "2026-01-01"},
                        {"goods": "x", "lead": 1.5}):
                self.assertTrue(call(tok, "add_purchase", **bad)["isError"], bad)
            self.assertEqual(len(doc["reports"]), 2)
            got = out(call(tok, "update_purchase", id=pid, qty="8", shipping="30000", extra="0"))
            self.assertEqual((got["qty"], got["extra"], got["unit_price"]), (8, 0, 165000))
            self.assertTrue(call(tok, "update_purchase", id=pid, qty="1.5")["isError"])
            self.assertTrue(call(tok, "update_purchase", id=pid, links=["javascript:alert(1)"])["isError"])
            call(tok, "update_purchase", id=pid, links=["https://a.kr/x ", "https://a.kr/x"])
            self.assertEqual(out(call(tok, "list_purchases", id=pid))["links"], ["https://a.kr/x"])
            # a day ticks, false takes the day away, what is not given stays
            deal = {"bundle": "Boards", "how": "foreign", "contract": "2026-B0000", "contract_from": "2026-03-01", "contract_to": "2026-04-01",
                    "paid_krw": "50,000,000", "duty_until": "2029-07-30"}
            got = out(call(tok, "update_purchase", id=pid, **deal))
            self.assertEqual({k: got[k] for k in deal}, {**deal, "paid_krw": 50000000})
            for bad in ({"how": "cash"}, {"contract_to": "July"}, {"contract_from": "2026-04-02", "contract_to": "2026-04-01"}, {"paid_krw": "-1"}):
                self.assertTrue(call(tok, "update_purchase", id=pid, **bad)["isError"], bad)
            plan = out(call(tok, "add_purchase", goods="quote only", contract_to="2020-02-01"))
            self.assertEqual((plan["state"], plan["due"]), ("planned", "2020-02-01"))
            doc["reports"].remove(next(r for r in doc["reports"] if r["id"] == plan["id"]))
            got = out(call(tok, "update_purchase", id=pid, received_on="2020-01-08"))
            self.assertEqual((got["state"], got["received_on"], got["price"]), ("received", "2020-01-08", 1350000))
            got = out(call(tok, "update_purchase", id=pid, received=False))
            self.assertEqual((got["state"], doc["reports"][0]["receivedOn"]), ("late", ""))
            for bad in ({"id": pid}, {"id": "trip", "memo": "x"}, {"id": "none", "memo": "x"}):
                self.assertTrue(call(tok, "update_purchase", **bad)["isError"], bad)
            self.assertNotIn("memo", doc["reports"][1])
            # files go after those there; a photo must be one
            self.assertEqual(len(out(call(tok, "add_purchase_files", **{"id": pid, "as": "goods", "name": "a.jpg", "data": b64(jpg)}))["added"]), 1)
            call(tok, "add_purchase_files", **{"id": pid, "as": "goods", "name": "b.jpg", "data": b64(jpg)})
            call(tok, "add_purchase_files", **{"id": pid, "as": "statement", "name": "s.pdf", "data": b64(b"%PDF-1")})
            self.assertEqual([f["name"] for f in doc["reports"][0]["goodsPhotos"]], ["a.jpg", "b.jpg"])
            for bad in ({"as": "goods", "name": "s.pdf", "data": b64(b"%PDF-1")}, {"as": "statement", "name": "x.exe", "data": b64(b"MZ")},
                        {"as": "other", "name": "a.jpg", "data": b64(jpg)}, {"as": "goods"}, {"as": "goods", "name": "../a.jpg", "data": b64(jpg)},
                        {"as": "goods", "path": "/etc/hosts"}, {"id": "trip", "as": "goods", "name": "a.jpg", "data": b64(jpg)}):
                self.assertTrue(call(tok, "add_purchase_files", **{"id": pid, **bad})["isError"], bad)
            self.assertEqual(len(up), 3)
            # a trip takes the photos of its report and any papers, by the same tool; its words are not changed here
            for as_, name in (("report", "r.jpg"), ("unsorted", "ticket.pdf")):
                call(tok, "add_purchase_files", **{"id": "trip", "as": as_, "name": name, "data": b64(jpg)})
            got = out(call(read, "list_purchases", id="trip"))
            self.assertEqual({k: [f["name"] for f in v] for k, v in got["files"].items()}, {"report": ["r.jpg"], "unsorted": ["ticket.pdf"]})
            self.assertEqual(call(read, "view_purchase_file", id="trip", file="f4")["content"][0]["type"], "image")
            self.assertTrue(call(tok, "add_purchase_files", **{"id": pid, "as": "report", "name": "a.jpg", "data": b64(jpg)})["isError"])
            self.assertTrue(call(tok, "add_purchase_files", **{"id": "trip", "as": "report", "name": "s.pdf", "data": b64(b"%PDF-1")})["isError"])
            del up[3:]
            # the fields a contract's papers fill, and a folder kept in its folders: once, however often it is asked
            more = {"fund": "F", "vat": "1,000", "paid_on": "2020-02-03", "duty_free": True, "place": "R101"}
            out(call(tok, "update_purchase", id=pid, **more))
            whole = out(call(read, "list_purchases", id=pid))
            self.assertEqual({k: whole[k] for k in more}, {**more, "vat": 1000})
            self.assertTrue(call(tok, "update_purchase", id=pid, duty_free="yes")["isError"])
            self.assertEqual(json.loads(call(tok, "update_purchase", id=pid, held="cancelled")["content"][0]["text"])["state"], "cancelled")
            self.assertTrue(call(tok, "update_purchase", id=pid, held=True)["isError"])
            call(tok, "update_purchase", id=pid, held="")
            shelf = out(call(tok, "add_purchase", goods="manuals", shelf=True))
            self.assertEqual((doc["reports"][0]["title"], doc["reports"][0]["kind"]), ("manuals", "shelf"))
            for bad in ({"price": "1"}, {"received": True}):
                self.assertTrue(call(tok, "update_purchase", id=shelf["id"], **bad)["isError"], bad)
            with tempfile.TemporaryDirectory() as d, mock.patch.object(mcp, "_owner_is_manager", lambda g: True), \
                    mock.patch("app.routers.reach.decide", lambda *a: {"allowed": True}):
                root = Path(d).resolve() / "buy"
                for name, raw in (("a.txt", b"1"), ("in/a.txt", b"2"), ("in/B.JPG", jpg), (".DS_Store", b"x"), ("private/id.png", b"p"), ("empty.txt", b"")):
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_bytes(raw)
                sid, ask = shelf["id"], {"id": shelf["id"], "as": "unsorted", "folder": str(root), "skip": ["private"]}
                call(tok, "add_purchase_files", **{"id": sid, "as": "unsorted", "name": "B.jpg", "data": b64(jpg)})
                with mock.patch.object(mcp, "FOLDER_ONCE", 1):
                    got = out(call(tok, "add_purchase_files", **ask))
                self.assertEqual((got["added"], got["given_a_folder"], got["left"]), (1, 1, 1))
                self.assertEqual(out(call(tok, "add_purchase_files", **ask))["added"], 1)
                got = out(call(tok, "add_purchase_files", **ask))
                self.assertEqual((got["added"], got["given_a_folder"], got["left"]), (0, 0, 0))
                self.assertEqual([(f.get("dir", ""), f["name"]) for f in doc["reports"][0]["docs"]], [("in", "B.jpg"), ("", "a.txt"), ("in", "a.txt")])
                self.assertTrue(call(tok, "add_purchase_files", **{**ask, "folder": str(root / "none")})["isError"])
                with mock.patch("app.routers.reach.decide", lambda *a: {"allowed": False, "status": "waiting"}):
                    self.assertTrue(call(tok, "add_purchase_files", **ask)["isError"])
            doc["reports"].pop(0)
            del up[3:]
            # reading: a read token too; trips are left out
            got = out(call(read, "list_purchases", query="cable", state="late", since="2020-01-01"))["purchases"]
            self.assertEqual([(x["id"], x["files"]) for x in got], [(pid, {"goods": 2, "statement": 1})])
            self.assertEqual(out(call(read, "list_purchases", state="inspected"))["purchases"], [])
            self.assertEqual(out(call(read, "list_purchases", id=pid))["files"]["goods"][1]["id"], "f2")
            pic = call(read, "view_purchase_file", id=pid, file="f2")["content"][0]
            self.assertEqual((pic["type"], pic["mimeType"], base64.b64decode(pic["data"])), ("image", "image/jpeg", jpg))
            for f in ("f3", "nope"):                                 # a PDF, one not of this purchase
                self.assertTrue(call(read, "view_purchase_file", id=pid, file=f)["isError"], f)
            for name, args in (("add_purchase", {"goods": "x"}), ("update_purchase", {"id": pid, "memo": "x"}),
                               ("add_purchase_files", {"id": pid, "as": "goods", "name": "a.jpg", "data": b64(jpg)})):
                self.assertTrue(call(read, name, **args)["isError"], name)

    def test_a_purchase_is_proposed_from_its_photos_once(self):
        from unittest import mock
        jpg = lambda i: {"id": i, "name": f"{i}.jpg"}
        doc = {"reports": [{"id": "p1", "kind": "purchase", "goods": "", "vendor": "V", "price": "", "currency": "KRW",
                            "received": False, "receivedOn": "", "goodsPhotos": [jpg("a")], "papers": [{"id": "s", "name": "s.pdf"}]},
                           {"id": "p2", "kind": "purchase", "goods": "no photo"}, {"id": "trip", "kind": "trip_plan", "goodsPhotos": [jpg("t")]}]}
        left, cards = [], []

        async def portal(request, grant, svc, method, path, proj="", **kw):
            return httpx.Response(200, json=doc)

        async def leave(request, grant, target, args, fields, dest="", home=None):
            left.append((target, fields, dest))
            cards.append({"id": f"c{len(cards)}", "status": "waiting", "purchase": {"id": fields["match"]["id"], "photos": fields["photos"]}})
            return {"id": cards[-1]["id"], "status": "waiting"}

        async def mine(request, grant, proj="", status=""):
            for x in cards:
                yield "inbox", x

        out = lambda r: json.loads(r["content"][0]["text"])
        with mock.patch.object(mcp, "_portal", portal), mock.patch.object(mcp, "_main", lambda g, s: "paperwork"), \
                mock.patch.object(mcp, "_leave", leave), mock.patch.object(mcp, "_mine", mine):
            tok = self.issue(write=False)                             # proposing writes nothing: a read token may
            todo = lambda: [x["id"] for x in out(call(tok, "list_purchases", to_fill=True))["purchases"]]
            self.assertEqual(todo(), ["p1"])
            self.assertTrue(call(tok, "list_purchases", limit="abc")["isError"])
            for bad in ({"vendor": "W"}, {}, {"currency": "USD"}, {"goods": "g", "photos": ["zz"]}, {"goods": "g", "id": "trip"},
                        {"goods": "g", "photos": ["s"]}, {"received": False}, {"goods": {"a": 1}}, {"goods": "x" * 2001},
                        {"price": "abc"}, {"qty": "-3"}, {"bought": ["x"]}, {"received": "yes"}):
                self.assertTrue(call(tok, "propose_purchase", **{"id": "p1", "why": "w", **bad})["isError"], bad)
            self.assertEqual(left, [])
            call(tok, "propose_purchase", id="p1", why="w", goods="g", price="10", currency="USD", shipping="0", received_on="2026-12-23", photos=["a"])
            target, fields, dest = left[0]
            self.assertEqual((target, fields["fill"], fields["mode"], dest), ("purchase",
                             {"goods": "g", "price": 10, "shipping": 0, "currency": "USD", "received": True, "receivedOn": "2026-12-23"}, "update", "paperwork"))
            self.assertTrue(call(tok, "propose_purchase", id="p1", why="w", goods="g", photos=["a"])["isError"])   # one is waiting
            self.assertEqual(todo(), [])
            self.assertEqual(out(call(tok, "my_proposals"))["proposals"][0]["purchase"], {"id": "p1", "photos": ["a"]})   # what a revise needs
            cards[0]["status"] = "discarded"                          # said no: the same photo is not read again,
            self.assertEqual(todo(), [])
            cards.clear()                                             # nor once the inbox has dropped the card
            self.assertEqual(todo(), [])
            doc["reports"][0]["inspectedPapers"] = [jpg("b")]         # a new one is, and only it is named
            self.assertEqual([(x["id"], x["new"]) for x in out(call(tok, "list_purchases", to_fill=True))["purchases"]], [("p1", ["b"])])
            self.assertEqual(out(call(tok, "propose_purchase", id="p1", why="nothing to read", photos=["b"]))["status"], "read")
            self.assertEqual((todo(), len(left)), ([], 1))            # read, nothing in it: noted, not proposed

    def test_purchase_tools_show_only_where_paperwork_is_reached(self):
        from unittest import mock
        names = lambda scope: {t["name"] for t in mcp._listed(True, scope) if "purchase" in t["name"]}
        with mock.patch.object(mcp.registry, "manifest_path", lambda s: Path(__file__)):
            self.assertEqual((len(names("")), len(names("paperwork/paperwork")), names("note/note")), (6, 6, set()))
        with mock.patch.object(mcp.registry, "manifest_path", lambda s: Path("/nonexistent")):
            self.assertEqual(names(""), set())

    def test_note_id_cannot_climb_out_of_the_path(self):
        for bad in ("../../x", "a/b", "a\\b", ".hidden"):
            self.assertTrue(call(self.issue(), "get_note", id=bad)["isError"])
        self.assertEqual(self.calls, [])

    def test_a_page_instead_of_json_is_an_error(self):
        with self.assertRaises(mcp.ToolError):
            mcp._ok(httpx.Response(200, text="<html>"))

    def test_search_by_tag_and_text_keeps_what_both_found(self):
        tok = self.issue()
        ids = lambda r: [h["id"] for h in json.loads(r["content"][0]["text"])]
        self.assertEqual(ids(call(tok, "search_notes", tag="#agent")), ["a", "b"])
        self.assertEqual(ids(call(tok, "search_notes", tag="agent", query="x")), ["b"])
        self.assertTrue(call(tok, "search_notes")["isError"])

    def test_protocol_edges(self):
        tok = self.issue()
        h = {"Authorization": f"Bearer {tok}"}
        init = rpc(tok, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
        self.assertEqual(init["protocolVersion"], "2025-06-18")
        self.assertEqual(c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code, 202)
        self.assertEqual(rpc(tok, "nope").json()["error"]["code"], -32601)
        self.assertEqual(c.post("/mcp", headers=h, json=[1]).json()["error"]["code"], -32600)
        self.assertEqual(c.get("/mcp").status_code, 405)



class McpNames(unittest.TestCase):
    """#50 (2026-12-11): every live token goes by one mcp-… name; senders and old candidates follow."""
    def test_rename_to_mcp(self):
        from app import senders
        db = SessionLocal()
        u = db.query(models.User).filter(models.User.username == "admin").one()
        mk = {}
        for name, client in (("set-zz", "lilak-zz"), ("zlaptop", ""), ("agent-run-77", ""), ("mcp-zok", "mcp-zok")):
            mcp_tokens.issue(db, name, u, True, 1, "")
            t = db.query(models.McpToken).filter(models.McpToken.name == name).order_by(models.McpToken.id.desc()).first()
            t.client = client
            mk[name] = t.id
        db.commit()
        senders.register(mk["set-zz"], "set-zz", "admin", "세션", ["note"], "session")
        moved = mcp_tokens.rename_to_mcp(db)
        self.assertEqual({k: moved[k] for k in ("set-zz", "zlaptop", "agent-run-77")},
                         {"set-zz": "mcp-zz", "zlaptop": "mcp-zlaptop", "agent-run-77": "mcp-agent-run-77"})
        self.assertNotIn("mcp-zok", moved)                              # already one name: left be
        t = db.get(models.McpToken, mk["set-zz"])
        self.assertEqual((t.name, t.client), ("mcp-zz", "mcp-zz"))
        self.assertEqual(senders.info(mk["set-zz"])["row"]["token"], "mcp-zz")    # its registration follows
        self.assertEqual(senders.current("set-zz"), "mcp-zz")           # a card stamped "MCP set-zz" still finds it
        self.assertIn("set-zz", senders.by_token_name())
        from app.routers import inbox
        self.assertEqual(inbox.sender_of({"from": "MCP set-zz"}), ("token", "mcp-zz"))
        self.assertEqual(mcp_tokens.rename_to_mcp(db), {})              # twice: nothing more
        self.assertTrue(mcp.re.fullmatch(r"(?:mcp-)?agent-run-\d+", "mcp-agent-run-77"))
        db.close()

    def test_old_task_tokens_land_on_the_seed_names_and_get_seeded_after_the_rename(self):
        """A portal with tokens but no senders.json (stark, atomx): the rename's aliases-only file must
        not stop the seed, and a client-less mail-task must become mcp-mail (the seed's key), not mcp-mail-task."""
        from app import senders
        self.assertEqual(mcp_tokens.mcp_name("mail-task"), "mcp-mail")
        self.assertEqual(mcp_tokens.mcp_name("tag-task"), "mcp-tag")
        self.assertEqual(mcp_tokens.mcp_name("set-manage"), "mcp-manage")
        f = senders._file()
        keep = f.read_text("utf-8") if f.exists() else None
        db = SessionLocal()
        try:
            u = db.query(models.User).filter(models.User.username == "admin").one()
            mcp_tokens.issue(db, "mail-task", u, True, 1, "")
            t = db.query(models.McpToken).filter(models.McpToken.name == "mail-task").order_by(models.McpToken.id.desc()).first()
            t.client = ""
            db.commit()
            if f.exists():
                f.unlink()
            senders.add_aliases({"mail-task": "mcp-mail"})              # what rename_to_mcp leaves on such a portal
            self.assertFalse(senders.seeded())
            mcp._seed_senders()
            self.assertEqual(senders.info(t.id)["row"]["reads"], "schedule")   # seeded as the mail task
            self.assertTrue(senders.seeded())
            senders.drop(t.id)
            mcp._seed_senders()                                          # once only: a drop is not undone
            self.assertIsNone(senders.info(t.id)["row"])
        finally:
            db.close()
            if keep is not None:
                f.write_text(keep, "utf-8")
            elif f.exists():
                f.unlink()

if __name__ == "__main__":
    unittest.main(verbosity=1)
