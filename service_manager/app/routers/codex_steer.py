"""Move one verified private portal input from the local queue into its active turn."""
import json
import time
import uuid
from pathlib import Path
from threading import Lock

from fastapi import HTTPException

from ..codex_prompt import prompt_for

_lock = Lock()


class Rejected(Exception):
    """An explicit RPC rejection, distinct from an unknown delivery outcome."""


def _move(call, prompt):
    status = call("thread/read", includeTurns=False)["thread"]["status"]
    if status["type"] != "active":
        raise HTTPException(409, "데몬에서 진행 중인 작업이 없어요. 대기열은 변경하지 않았어요.")
    turns = call("thread/turns/list", limit=1, sortDirection="desc", itemsView="notLoaded")["data"]
    if not turns or turns[0]["status"] != "inProgress":
        raise HTTPException(409, "진행 중인 작업을 확인할 수 없어요.")
    turn = turns[0]["id"]
    cursor = None
    while True:
        page = call("thread/queue/list", cursor=cursor, limit=100)
        item = next((q for q in page["data"] if len(q["input"]) == 1
                     and q["input"][0]["type"] == "text" and q["input"][0]["text"] == prompt), None)
        cursor = page.get("nextCursor")
        if item or not cursor:
            break
    if not item:
        raise HTTPException(409, "이 메시지는 아직 대기열에 없거나 이미 처리가 시작됐어요.")
    payload = {k: item[k] for k in ("input", "clientUserMessageId", "responsesapiClientMetadata") if k in item}
    if not call("thread/queue/delete", queuedSubmissionId=item["id"])["deleted"]:
        raise HTTPException(409, "이미 대기열에서 빠진 메시지예요.")
    try:
        call("turn/steer", expectedTurnId=turn, **payload)
    except Rejected:
        # Only retry a definitive rejection. A timed-out steer may already be running.
        call("thread/queue/add", **payload)
        raise HTTPException(409, "현재 작업에 전달하지 못해 대기열 끝에 다시 넣었어요.")


def _interrupt(call, prompts):
    turns = call("thread/turns/list", limit=1, sortDirection="desc",
                 itemsView="full", deferImages=True)["data"]
    if not turns or turns[0]["status"] != "inProgress":
        raise HTTPException(409, "현재 실행 중인 Codex 작업이 없어요.")
    turn = turns[0]
    inputs = [item["content"] for item in turn["items"] if item["type"] == "userMessage"]
    texts = [parts[0]["text"] for parts in inputs
             if len(parts) == 1 and parts[0]["type"] == "text"]
    # Never interrupt an unrelated terminal task, even if it received a steer.
    if not inputs or len(inputs[0]) != 1 or inputs[0][0]["type"] != "text" or inputs[0][0]["text"] not in prompts:
        raise HTTPException(409, "현재 작업이 이 대화의 요청과 일치하지 않아요.")
    ids = [prompts[t] for t in texts if t in prompts]
    call("turn/interrupt", turnId=turn["id"])
    return ids


def interrupt(messages):
    prompts = {prompt_for(m.id, m.body, json.loads(m.attachments_json or "[]")): m.id for m in messages}
    return _session(_interrupt, prompts)


def steer(message):
    prompt = prompt_for(message.id, message.body, json.loads(message.attachments_json or "[]"))
    return _session(_move, prompt)


def _session(action, argument):
    from websockets.sync.client import unix_connect
    home = Path.home()
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "다른 메시지를 전달 중이에요.")
    try:
        env = (home / ".config/lilak/codex-chat.env").read_text().splitlines()
        thread = str(uuid.UUID(next(v.split("=", 1)[1].strip().strip('"') for v in env
                                    if v.startswith("LILAK_CODEX_THREAD="))))
        socket = home / ".codex/app-server-control/app-server-control.sock"
        with unix_connect(str(socket), open_timeout=2, close_timeout=1, max_size=16 * 1024 * 1024) as ws:
            seq = 0
            deadline = time.monotonic() + 8

            def call(method, **params):
                nonlocal seq
                seq += 1
                if method != "initialize":
                    params["threadId"] = thread
                ws.send(json.dumps(dict(id=seq, method=method, params=params)))
                while True:
                    msg = json.loads(ws.recv(timeout=max(0, deadline - time.monotonic())))
                    if msg.get("id") == seq and "method" not in msg:
                        if "error" in msg:
                            raise Rejected()
                        return msg["result"]

            call("initialize", clientInfo={"name": "lilak", "version": "1"}, capabilities={"experimentalApi": True})
            ws.send('{"method":"initialized"}')
            return action(call, argument)
    except Rejected:
        raise HTTPException(409, "Codex가 요청을 거절했어요. 작업 상태를 확인하세요.") from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Codex 연결 또는 전달 결과를 확인할 수 없어요. 중복 전송 전에 대기열을 확인하세요.") from None
    finally:
        _lock.release()
