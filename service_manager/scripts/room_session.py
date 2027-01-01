"""Keep a session of your own open for a chat room (room settings → "my open session"). In a terminal, in the folder to work in:

    room_session.py chat/<room>                     claude, or codex: whichever is connected to the room
    room_session.py chat/<room> --resume            claude: what follows goes to `claude`
    room_session.py chat/<room> <thread id>         codex: an existing thread instead of the room's own

Claude starts this file again with --channel, as the MCP server the room's words come in by (app/room_live.py).
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
from app import room_live        # noqa: E402

NAME = "lilak-room"
REPLY = {"name": "reply", "description": "Say something in the chat room the message came from.", "inputSchema": {
    "type": "object", "required": ["run", "text", "done"], "properties": {
        "run": {"type": "string", "description": "The run attribute of the message you answer"},
        "text": {"type": "string", "description": "Plain text; the room shows no Markdown"},
        "done": {"type": "boolean", "description": "true: this is the answer. false: a word on what you are about to do, while you go on"}}}}
ABOUT = (f"Messages from a chat room of the LILAK portal arrive as <channel source=\"{NAME}\" run=\"…\">. Whoever wrote reads the room, not this "
         "terminal: answer each with the reply tool, with its run and done=true, exactly once, also when you cannot do it. Before a step that "
         "takes a while, say so in one short sentence with done=false. Nothing else you write reaches the room.")


class Channel:
    """MCP by stdio on one side, the room's worker on the other: one at a time, as a room has one run at a time."""
    def __init__(self, key: str):
        self.key, self.run, self.worker, self.lock, self.out = key, "", None, threading.Lock(), threading.Lock()

    def send(self, **m) -> None:
        with self.out:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", **m}, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    def say(self, **m) -> bool:
        """To the room's worker; False when nobody waits for it any more."""
        with self.lock:
            try:
                self.worker.sendall(json.dumps(m).encode() + b"\n")
                return True
            except (OSError, AttributeError):
                return False

    def listen(self) -> None:
        at = room_live.sock(self.key)
        try:
            room_live._claude(self.key).close()
            print("another session already has this room", file=sys.stderr)
            return
        except room_live.Off:
            at.unlink(missing_ok=True)                          # left by one that died
        s = socket.socket(socket.AF_UNIX)
        s.bind(str(at))
        at.chmod(0o600)
        s.listen()
        while True:
            w, _ = s.accept()
            with w, w.makefile("r", encoding="utf-8") as lines:
                try:
                    for line in lines:                          # ends when the worker has its answer, or stopped waiting
                        m = json.loads(line)
                        run, text = str(m["run"]), str(m["text"])
                        with self.lock:
                            self.run, self.worker = run, w
                        self.send(method="notifications/claude/channel", params={"content": text, "meta": {"run": run}})
                except (ValueError, KeyError, TypeError, OSError):      # not a word of ours: hang up, and hear the next
                    pass
            with self.lock:
                self.run, self.worker = "", None

    def reply(self, a: dict) -> tuple[str, bool]:
        if not self.run or str(a.get("run")) != self.run:
            return "The room no longer waits for this one: it was stopped or answered.", False
        text = str(a.get("text") or "").strip() or "(…)"
        ok = self.say(answer=text) if a.get("done") is not False else self.say(say=text)
        return ("sent" if ok else "The room no longer waits for this one."), ok

    def serve(self) -> None:
        for line in sys.stdin:
            m = json.loads(line)
            what, p, i = m.get("method"), m.get("params") or {}, m.get("id")
            if what == "initialize":
                self.send(id=i, result={"protocolVersion": "2025-06-18", "serverInfo": {"name": NAME, "version": "1"}, "instructions": ABOUT,
                                        "capabilities": {"tools": {}, "experimental": {"claude/channel": {}, "claude/channel/permission": {}}}})
            elif what == "notifications/initialized":
                threading.Thread(target=self.listen, daemon=True).start()
            elif what == "notifications/claude/channel/permission_request":
                self.say(waits=str(p.get("tool_name") or ""))   # the room is told; the terminal answers it, never the room
            elif what == "tools/list":
                self.send(id=i, result={"tools": [REPLY]})
            elif what == "tools/call" and p.get("name") == "reply":
                text, ok = self.reply(p.get("arguments") or {})
                self.send(id=i, result={"content": [{"type": "text", "text": text}], "isError": not ok})
            elif what == "ping":
                self.send(id=i, result={})
            elif i is not None:
                self.send(id=i, error={"code": -32601, "message": "no such method"})


def claude(key: str, rest: list[str]) -> list[str]:
    env = {k: os.environ[k] for k in ("PORTAL_DATA_ROOT",) if k in os.environ}
    cfg = {"mcpServers": {NAME: {"command": sys.executable, "args": [str(Path(__file__).resolve()), "--channel", key], "env": env}}}
    return ["claude", *rest, "--mcp-config", json.dumps(cfg), "--dangerously-load-development-channels", f"server:{NAME}"]


def codex(key: str, rest: list[str]) -> list[str]:
    subprocess.run(["codex", "app-server", "daemon", "start"], check=True, stdout=subprocess.DEVNULL)
    thread = rest[0] if rest else room_live.read(key).get("thread", "")
    with room_live.Codex() as c:
        if thread:
            try:
                c.call("thread/resume", threadId=thread, excludeTurns=True)
            except RuntimeError as e:
                if rest:
                    sys.exit(str(e))
                thread = ""                                     # the room's own is gone: a new one
        if not thread:
            thread = c.call("thread/start", cwd=os.getcwd())["thread"]["id"]
            c.call("thread/name/set", threadId=thread, name=key)
    room_live.put(key, True, thread)
    return ["codex", "resume", thread]


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--channel":
        Channel(sys.argv[2]).serve()
        os._exit(0)
    key, rest = sys.argv[1], sys.argv[2:]
    d = room_live.read(key)
    if not d:
        sys.exit(f"{key}: 방 설정에서 먼저 '켜 둔 내 세션'을 고르세요. (Choose \"my open session\" in the room's settings first.)")
    if not shutil.which(d["agent"]):
        sys.exit(f"{d['agent']}: not installed here")
    argv = (claude if d["agent"] == "claude" else codex)(key, rest)
    os.execvp(argv[0], argv)


if __name__ == "__main__":
    main()
