"""A chat room whose agent is a session its manager keeps open on this computer, seen from the terminal and from the
room alike, in place of one the portal starts for each message (agent_worker.run_room).

  Codex   the thread lives in Codex's own daemon; the worker writes into its queue and follows its turn over the
          daemon's socket. The terminal shows the same thread (`codex resume`), and may be shut.
  Claude  an interactive `claude` with this room as a channel: scripts/room_session.py runs it, and is the channel too.
          The worker hands it the words over a socket of ours. The terminal has to stay open.

Only who connected the agent uses it (room_agent.may_use): the session has whatever they gave it, this computer too.
"""
import hashlib
import json
import os
import shlex
import socket
import sys
import time
from pathlib import Path

from . import config, project_runtime, registry, room_agent

LIMIT = 2 * 60 * 60                 # seconds one message may take: a person may have to allow something in the terminal
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "room_session.py"
WAITING = "터미널에서 허락을 기다리고 있습니다"


class Off(RuntimeError):
    """No session there to write to."""
    def __init__(self):
        super().__init__("켜 둔 세션에 연결할 수 없습니다. 방 설정에 나온 명령을 터미널에서 실행한 뒤 다시 보내 주세요.")


def _file(key: str) -> Path:
    return room_agent.folder(key) / "live.json"


def _since(key: str) -> int:
    """When the room's agent was connected: each time writes room.json anew."""
    try:
        return (project_runtime.projects_root(key.partition("/")[0]) / key.partition("/")[2] / "room.json").stat().st_mtime_ns
    except OSError:
        return 0


def read(key: str) -> dict:
    """{"agent", "by", "since", "thread"?} when the room is on a session of its own; {} once the agent was connected anew, by whomever."""
    try:
        d = json.loads(_file(key).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    c = room_agent.connected(key)
    return d if isinstance(d, dict) and c and all(d.get(k) == c[k] for k in ("agent", "by")) and d.get("since", 0) in (0, _since(key)) else {}


def put(key: str, on: bool, thread: str = "") -> None:
    if not on:
        _file(key).unlink(missing_ok=True)
        return
    old = read(key)
    registry._atomic_write_text(_file(key), json.dumps({**room_agent.connected(key), "since": _since(key), "thread": thread or old.get("thread", "")}))


def sock(key: str) -> Path:
    """Where a room's Claude session listens. In the account's own folder: a socket's path may have 104 letters at most."""
    d = Path.home() / ".config" / "lilak" / "rooms"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d / (hashlib.sha256(f"{config.DATA_ROOT}\n{key}".encode()).hexdigest()[:16] + ".sock")


def command(key: str) -> str:
    """What to run in a terminal of this computer."""
    env = [f"PORTAL_DATA_ROOT={os.environ['PORTAL_DATA_ROOT']}"] if os.environ.get("PORTAL_DATA_ROOT") else []
    return shlex.join([*(["env", *env] if env else []), sys.executable, str(SCRIPT), key])


def ready(key: str) -> bool:
    d = read(key)
    try:
        if d.get("agent") == "claude":
            _claude(key).close()
        elif not d.get("thread"):
            return False
        else:
            with Codex():
                pass
        return True
    except Exception:  # noqa: BLE001 — not there, or not answering: the same to who asks
        return False


def ask(key: str, run: int, prompt: str, stopping, tell) -> str:
    """The session's answer to `prompt`. `tell`: what it says on the way; "" when `stopping()` ended it."""
    d = read(key)
    return (_ask_claude if d.get("agent") == "claude" else _ask_codex)(key, run, prompt, stopping, tell)


# ── Claude: one JSON object a line. We say {run, text}; it says {say}, {waits: tool} and, last, {answer} ──
def _claude(key: str) -> socket.socket:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(3)
    try:
        s.connect(str(sock(key)))
    except OSError:
        s.close()
        raise Off from None
    return s


def _ask_claude(key, run, prompt, stopping, tell) -> str:
    end, got = time.monotonic() + LIMIT, b""
    with _claude(key) as s:
        s.sendall(json.dumps({"run": str(run), "text": prompt}).encode() + b"\n")
        s.settimeout(.5)
        while not stopping():
            if time.monotonic() > end:
                raise TimeoutError
            try:
                more = s.recv(65536)
            except TimeoutError:
                continue
            if not more:
                raise RuntimeError("답하기 전에 Claude 세션이 닫혔습니다.")
            *lines, got = (got + more).split(b"\n")
            for m in map(json.loads, lines):
                if "answer" in m:
                    return str(m["answer"])
                tell(str(m["say"]) if "say" in m else f"{WAITING}: {m.get('waits')}")
    return ""


# ── Codex ──
class Codex:
    """The daemon's app-server, over its socket: `call` a method, `next` what it reports."""
    def __enter__(self):
        from websockets.sync.client import unix_connect
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        try:
            self.ws = unix_connect(str(home / "app-server-control" / "app-server-control.sock"), open_timeout=3, close_timeout=1, max_size=1 << 26)
        except Exception:
            raise Off from None
        self.n, self.heard = 0, []
        try:
            self.call("initialize", clientInfo={"name": "lilak", "version": "1"}, capabilities={"experimentalApi": True})
            self.ws.send('{"method":"initialized"}')
        except Exception:
            self.ws.close()
            raise Off from None
        return self

    def __exit__(self, *_):
        self.ws.close()

    def call(self, method: str, **params) -> dict:
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        end = time.monotonic() + 30
        while True:
            m = json.loads(self.ws.recv(timeout=max(0, end - time.monotonic())))
            if m.get("id") == self.n and "method" not in m:
                if "error" in m:
                    raise RuntimeError(f"Codex: {(m['error'] or {}).get('message')}")
                return m.get("result") or {}
            self.heard.append(m)

    def next(self) -> dict | None:
        if self.heard:
            return self.heard.pop(0)
        try:
            return json.loads(self.ws.recv(timeout=.5))
        except TimeoutError:
            return None


def _ask_codex(key, run, prompt, stopping, tell) -> str:
    thread, mine = read(key).get("thread"), f"lilak-{run}"
    if not thread:
        raise Off
    with Codex() as c:
        c.call("thread/resume", threadId=thread, excludeTurns=True)              # loads it, and lets us hear it
        item = c.call("thread/queue/add", threadId=thread, clientUserMessageId=mine, input=[{"type": "text", "text": prompt}])["queuedSubmission"]["id"]
        turn, answer, end = "", "", time.monotonic() + LIMIT
        while True:
            if stopping():
                # Ours alone: what was typed in the terminal goes on.
                try:
                    c.call("turn/interrupt", threadId=thread, turnId=turn) if turn else c.call("thread/queue/delete", threadId=thread, queuedSubmissionId=item)
                except RuntimeError:                                             # over, or begun, in the meantime
                    pass
                return ""
            if time.monotonic() > end:
                raise TimeoutError
            m = c.next()
            p = (m or {}).get("params") or {}
            if not m or p.get("threadId") != thread:
                continue
            what, it = m.get("method"), p.get("item") or {}
            if what in ("item/started", "item/completed") and it.get("type") == "userMessage" and it.get("clientId") == mine:
                turn = p.get("turnId") or ""
            elif not turn or (p.get("turnId") or (p.get("turn") or {}).get("id")) != turn:
                continue                                                         # another turn's: not for the room
            elif "id" in m and str(what).endswith("requestApproval"):
                tell(WAITING)                                                    # the terminal answers it, never we
            elif what == "item/completed" and it.get("type") == "agentMessage":
                if it.get("phase") == "commentary":
                    tell(it.get("text") or "")
                else:
                    answer = it.get("text") or ""
            elif what == "turn/completed":
                t = p["turn"]
                if t.get("status") == "completed":
                    return answer
                raise RuntimeError((t.get("error") or {}).get("message") or "Codex가 답하기 전에 멈췄습니다.")
