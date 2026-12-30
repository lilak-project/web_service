"""Run standalone with the portal venv. Uses a temporary DB and a loopback server."""
import socket
import sys
import threading
import time
import unittest
from unittest.mock import patch

import uvicorn

import test_chat as fixture
from app.routers import codex_events

sys.path.insert(0, str(fixture.Path(__file__).resolve().parents[1] / "scripts"))
import codex_session_relay as relay


class Events(unittest.TestCase):
    def test_compact_prompt(self):
        with patch.object(relay.subprocess, "run") as run:
            run.return_value.stderr = b""
            relay.enqueue("thread", 39, relay.prompt_for(39, "@Codex 안녕\n두 번째 줄 @codex"))
            self.assertEqual(run.call_args.args[0][1:6], ["queue", "--resume", "--thread", "thread", "--message"])
            self.assertEqual(run.call_args.args[0][-1], "포털 System #39\n안녕\n두 번째 줄 @codex")

    def test_attachment_prompt(self):
        files = [{"name":"화면.PNG"}, {"name":"a.csv", "type":"text/csv"}]
        self.assertEqual(relay.prompt_for(95, "@codex 확인", files),
                         '포털 System #95\n[첨부 이미지] "화면.PNG"\n[첨부 파일] "a.csv"\n확인')
        self.assertEqual(relay.prompt_for(95, "@codex", [{"name":"a\nb", "type":"image/png"}]),
                         '포털 System #95\n[첨부 이미지] "a\\nb"')

    def test_health(self):
        with patch.object(codex_events, "_listeners", {}):
            self.assertEqual(codex_events.status(1), "offline")
            codex_events._listeners[object()] = (1, None)
            self.assertEqual(codex_events.status(2), "offline")
            with patch.object(codex_events.Path, "home", return_value=fixture.TMP):
                folder = fixture.TMP / ".config/lilak"
                folder.mkdir(parents=True, exist_ok=True)
                health = folder / "codex-chat.health"
                health.write_text("running")
                self.assertEqual(codex_events.status(1), "connected")
                health.write_text("stopped")
                self.assertEqual(codex_events.status(1), "daemon")
                with patch.object(codex_events.time, "time", return_value=health.stat().st_mtime + 60):
                    self.assertEqual(codex_events.status(1), "offline")

    def test_public_progress(self):
        prompt = relay.prompt_for(57, "@codex test")
        def message(role, text, phase=None):
            return {"type":"response_item", "payload":{"type":"message", "role":role, "phase":phase,
                "content":[{"type":"input_text" if role == "user" else "output_text", "text":text}]}}
        public = message("assistant", "checking", "commentary")
        records = [public, message("user", prompt + "extra"), public, message("user", prompt),
                   message("assistant", "other"), {"type":"response_item","payload":{"type":"function_call"}},
                   public, message("assistant", "done", "final_answer"), public]
        self.assertEqual(list(relay.public_updates(records, prompt)), ["checking"])
        self.assertEqual(list(relay.public_updates([message("user",prompt),message("user","next"),public],prompt)), [])
        data = {"room":"system", "me":"user","messages":[dict(id=57, via="", who="user", text="@codex test")]}
        with patch.object(relay, "follow", return_value=records), patch.object(relay.chat_relay, "mcp", return_value=data) as mcp:
            relay.forward("token", 57, prompt, None, 0)
            mcp.assert_called_with("token", "chat_send", room="system", reply_to=57, text="[진행] checking")
            data["messages"].clear()
            relay.forward("token", 57, prompt, None, 0)
            self.assertEqual(mcp.call_args.args[1], "chat_read")

    def test_live_and_reconnect(self):
        fixture.Chat.setUpClass()
        admin = fixture.Chat.admin
        client = fixture.c
        path = "/api/chat/codex-events"
        self.assertEqual(client.get(path).status_code, 401)
        def token(write):
            return client.post("/api/admin/mcp-tokens", headers=admin,
                json={"name": f"relay-{write}", "can_write": write}).json()["token"]
        self.assertEqual(client.get(path, headers=fixture.bearer(token(False))).status_code, 403)
        key = token(True)
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(fixture.main.app, lifespan="off", log_level="error",
                                             timeout_graceful_shutdown=2))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        def shutdown():
            server.should_exit = True
            worker.join(5)
        self.addCleanup(shutdown)
        for _ in range(100):
            if server.started:
                break
            time.sleep(.02)
        self.assertTrue(server.started)
        cursor = fixture.TMP / "cursor"
        def send(text):
            r = client.post("/api/chat/messages", headers=admin, json={"room":"system", "body":"@codex " + text})
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()["id"]
        send("history")
        # Exercise the real urllib listener and MCP reads. End each simulated
        # connection after its last expected event without invoking Codex.
        original = relay.catch_up
        class Disconnected(Exception):
            pass
        def watch(first, count):
            def receive(*args):
                more = original(*args)
                if first:
                    first.pop()()
                elif queued.call_count == count:
                    raise Disconnected
                return more
            with patch.object(relay, "catch_up", receive), self.assertRaises(Disconnected):
                relay.listen("thread", key, cursor)
        ids = []
        def live():
            codex_events.notify(99999)
            relay.chat_relay.mcp(key, "chat_send", room="system", text="@codex bot")
            upload = client.post("/api/chat/upload", headers=admin, files={"file": ("shot.png", b"PNG", "image/png")})
            ids.append(client.post("/api/chat/messages", headers=admin, json={
                "room": "system", "body": "@codex", "attachments": [upload.json()]}).json()["id"])
        with (patch.object(relay.chat_relay, "URL", url), patch.object(relay, "update_health"),
              patch.object(relay, "session_tail", return_value=None), patch.object(relay, "enqueue") as queued):
            watch([live], 1)
            self.assertIn('[첨부 이미지] "shot.png"', queued.call_args.args[2])
            deleted = send("deleted before delivery")
            self.assertEqual(client.delete(f"/api/chat/messages/{deleted}", headers=admin).status_code, 200)
            ids.extend([send("offline"), send("offline again")])
            watch([], 3)
            watch([], 3)
            self.assertEqual([c.args[1] for c in queued.call_args_list], ids)
            self.assertEqual(int(cursor.read_text()), ids[-1])
        for _ in range(50):
            if not codex_events._listeners:
                break
            time.sleep(.02)
        self.assertFalse(codex_events._listeners)


if __name__ == "__main__":
    unittest.main()
