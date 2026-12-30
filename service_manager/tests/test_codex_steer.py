"""Exercise queue transitions without touching the user's daemon."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch
import test_chat as fixture
from app.routers import codex_steer as control

class Steer(unittest.TestCase):
    def test_handoff(self):
        args = dict(input=[dict(type="text", text="portal")], clientUserMessageId="client")
        start = [{"thread":{"status":{"type":"active"}}}, {"data":[{"status":"inProgress","id":"turn"}]},
                 {"data":[dict(id="queued", **args)]}]
        rpc = Mock(side_effect=[*start, {"deleted":True}, {"turnId":"turn"}])
        control._move(rpc, "portal")
        self.assertEqual(rpc.call_args_list[-2:], [
            call("thread/queue/delete", queuedSubmissionId="queued"),
            call("turn/steer", expectedTurnId="turn", **args)])
        rpc = Mock(side_effect=[*start, {"deleted":True}, control.Rejected(), {}])
        with self.assertRaises(control.HTTPException):
            control._move(rpc, "portal")
        rpc.assert_called_with("thread/queue/add", **args)
        rpc = Mock(side_effect=[*start, {"deleted":True}, TimeoutError()])
        with self.assertRaises(TimeoutError):
            control._move(rpc, "portal")
        self.assertEqual(rpc.call_count, 5)
        for prompt, expected in [("portal",4), ("other",3)]:
            rpc = Mock(side_effect=[*start, {"deleted":False}])
            with self.assertRaises(control.HTTPException):
                control._move(rpc, prompt)
            self.assertEqual(rpc.call_count, expected)

    def test_interrupt_only_matching_active_turn(self):
        turn = dict(id="current", status="inProgress", items=[
            dict(type="userMessage", content=[dict(type="text", text="original")]),
            dict(type="userMessage", content=[dict(type="text", text="extra")])])
        rpc = Mock(return_value={"data":[turn]})
        self.assertEqual(control._interrupt(rpc, {"original":1, "extra":2, "queued":3}), [1, 2])
        rpc.assert_called_with("turn/interrupt", turnId="current")
        for status, prompts in [("inProgress", {"extra":2}), ("completed", {"original":1})]:
            turn["status"] = status
            rpc.reset_mock()
            with self.assertRaises(control.HTTPException):
                control._interrupt(rpc, prompts)
            self.assertEqual(rpc.call_count, 1)

    def test_owner(self):
        fixture.Chat.setUpClass()
        c = fixture.c
        owner = fixture.TMP / "data" / "_portal" / "codex-session-user"
        owner.write_text("1")
        with patch.object(control, "steer") as move:
            for text, status in [("# note",404),("@codex test",200)]:
                mid = c.post("/api/chat/messages", headers=fixture.Chat.admin,
                             json=dict(room="system",body=text)).json()["id"]
                url = f"/api/chat/messages/{mid}/steer"
                self.assertEqual(c.post(url,headers=fixture.Chat.user).status_code,403)
                self.assertEqual(c.post(url,headers=fixture.Chat.admin).status_code,status)
            move.assert_called_once()
        with patch.object(control, "interrupt", return_value=[mid]) as stop:
            url = "/api/chat/interrupt"
            self.assertEqual(c.post(url,headers=fixture.Chat.user,json=[mid]).status_code,403)
            self.assertEqual(c.post(url,headers=fixture.Chat.admin,json=[mid-1]).status_code,404)
            self.assertEqual(c.post(url,headers=fixture.Chat.admin,json=[mid]).json(), {"ids":[mid]})
            stop.assert_called_once()
            rows = c.get("/api/chat/messages",headers=fixture.Chat.admin,params={"room":"system"}).json()["messages"]
            self.assertEqual(rows[-1]["reply_to_id"],mid)

    def test_starts_anywhere(self):
        """The portal and the relay load from another folder, with another `scripts` package first on the path."""
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "scripts").mkdir()
            (Path(d) / "scripts" / "__init__.py").write_text("")
            env = {**os.environ, "PORTAL_DATA_ROOT": d, "PORTAL_SECRET_KEY": "t"}
            for path, code in [(root, "import app.main"), (root / "scripts", "import codex_session_relay as r; r.prompt_for(1, 'x')")]:
                r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=d, capture_output=True, text=True,
                                   env={**env, "PYTHONPATH": f"{d}{os.pathsep}{path}"})
                self.assertEqual(r.returncode, 0, r.stderr[-600:])

if __name__ == "__main__":
    unittest.main()
