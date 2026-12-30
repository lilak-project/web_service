"""Forward private @codex requests over SSE to an existing local thread (Python 3.10+).

Run with the portal venv: codex_session_relay.py THREAD_UUID
Starts at the latest message on first use. Stop the process to disconnect.
"""
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import threading
import urllib.request
import uuid
from pathlib import Path

import chat_relay

sys.path.append(str(Path(__file__).resolve().parents[1]))      # the portal's own app/, whatever folder this runs in
from app.codex_prompt import prompt_for      # noqa: E402

chat_relay.URL = "http://127.0.0.1:8025"


def enqueue(thread, mid, prompt):
    result = subprocess.run(
        [str(Path.home()/".local/bin/codex"), "queue", "--resume", "--thread", str(thread),
         "--message", prompt], check=True, timeout=30,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    # A failed resume still leaves a queued message. Never retry the enqueue
    # solely because of a warning, or log stderr containing private text.
    if result.stderr:
        print("Codex CLI warning for", mid, "- check daemon status", flush=True)


def public_updates(records, prompt):
    """Only the public assistant commentary of the exact queued turn."""
    active = False
    for item in records:
        data = item.get("payload") or {}
        kind = data.get("type")
        if item.get("type") == "event_msg" and kind in ("task_started", "task_complete", "turn_aborted"):
            if active:
                return
            continue
        if item.get("type") != "response_item" or kind != "message":
            continue
        parts = data.get("content") or []
        if data.get("role") == "user":
            if active:
                return
            active = (len(parts) == 1 and parts[0].get("type") == "input_text"
                      and parts[0].get("text") == prompt)
        elif active and data.get("role") == "assistant":
            if data.get("phase") == "final_answer":
                return
            if data.get("phase") == "commentary":
                text = "".join(p["text"] for p in parts if p.get("type") == "output_text")
                if text.strip():
                    yield text


def follow(path, offset):
    # Only follow new records, and stop even if the queued turn never starts.
    deadline = time.monotonic() + 7200
    with path.open("rb") as stream:
        stream.seek(offset)
        while time.monotonic() < deadline:
            pos = stream.tell()
            line = stream.readline()
            if not line.endswith(b"\n"):
                stream.seek(pos)
                time.sleep(.5)
                continue
            if b'"response_item"' in line or b'"event_msg"' in line:
                yield json.loads(line)


def forward(token, mid, prompt, path, offset):
    try:
        for text in public_updates(follow(path, offset), prompt):
            data = chat_relay.mcp(token, "chat_read", room="system", after=mid - 1, limit=200)
            lines = data["messages"]
            if data["room"] != "system" or not any(
                m["id"] == mid and not m["via"] and m["who"] == data["me"]
                and prompt_for(mid, m["text"], m.get("attachments")) == prompt for m in lines
            ):
                return
            if any(m.get("reply_to") == mid and m.get("via") and
                   not m["text"].startswith(("[진행]", "⏳ 자동 안내 · ")) for m in lines):
                return
            chat_relay.mcp(token, "chat_send", room="system", reply_to=mid, text="[진행] " + text)
    except Exception as exc:
        print("Progress unavailable", mid, type(exc).__name__, flush=True)


def session_tail(thread):
    base = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex") / "sessions"
    try:
        path = next(base.glob(f"*/*/*/rollout-*-{thread}.jsonl"))
        return path, path.stat().st_size
    except (StopIteration, OSError):
        return None


def catch_up(thread, token, cursor):
    last = int(cursor.read_text()) if cursor.exists() else None
    data = chat_relay.mcp(token, "chat_read", room="system", after=last or 0, limit=200)
    if data["room"] != "system":
        raise ValueError("unexpected room")
    latest = last or 0
    for line in data["messages"]:
        mid = int(line["id"])
        if mid <= latest:
            continue
        queued = (last is not None and line.get("via") == "" and not line.get("agent")
                and line["who"] == data["me"] and re.match(r"^@codex(?:\s|$)", line["text"], re.I))
        if queued:
            tail = session_tail(thread)
            prompt = prompt_for(mid, line["text"], line.get("attachments"))
            enqueue(thread, mid, prompt)
            print("Queued", mid, flush=True)
        latest = mid
        if last is not None:
            save(cursor, latest)
        if queued and tail:
            threading.Thread(target=forward, args=(token, mid, prompt, *tail),
                             daemon=True).start()
    if last is None:
        save(cursor, latest)
        print("Listening after", latest, flush=True)
    return len(data["messages"]) == 200 and latest > (last or 0)


def update_health(cursor):
    # Local daemon check only. No model request and no portal polling.
    try:
        result = subprocess.run([str(Path.home()/".local/bin/codex"), "app-server", "daemon", "version"],
                                capture_output=True, timeout=5, check=True)
        running = json.loads(result.stdout).get("status") == "running"
    except (OSError, ValueError, subprocess.SubprocessError):
        running = False
    save(cursor.parent / "codex-chat.health", "running" if running else "stopped")


def listen(thread, token, cursor):
    req = urllib.request.Request(chat_relay.URL + "/api/chat/codex-events", headers={
        "Authorization": f"Bearer {token}", "Accept": "text/event-stream", "Accept-Encoding": "identity",
    })
    with urllib.request.urlopen(req, timeout=50) as stream:
        if stream.headers.get_content_type() != "text/event-stream":
            raise ValueError("expected event stream")
        for line in stream:
            if line.strip() in (b"data: ready", b": keepalive"):
                update_health(cursor)
            if line.strip() in (b"data: ready", b"data: changed"):
                while catch_up(thread, token, cursor):
                    pass
                if line.strip() == b"data: ready":
                    print("SSE connected", flush=True)


def save(cursor, value):
    tmp = cursor.with_name(cursor.name + ".tmp")
    tmp.write_text(str(value))
    tmp.replace(cursor)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("thread", type=uuid.UUID)
    thread = parser.parse_args().thread
    os.umask(0o077)
    home = chat_relay.HOME
    lock = (home/"codex-session.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    while True:
        try:
            token = (home/"mcp-token").read_text().strip()
            listen(thread, token, home/f"codex-{thread}.cursor")
        except Exception as exc:
            print("Relay error:", type(exc).__name__, flush=True)
        time.sleep(2)
