"""Private System-room wakeups for the local relay. The native portal runs one worker."""
import asyncio
import time
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from .. import config, mcp_tokens, permissions, security
from ..db import SessionLocal

router = APIRouter(tags=["portal-chat"])
_lock = Lock()
_listeners = {}


def configured(user_id):
    owner = config.DATA_ROOT / "_portal" / "codex-session-user"
    return owner.is_file() and owner.read_text().strip() == str(user_id)


def status(user_id):
    with _lock:
        if not any(owner == user_id for owner, _ in _listeners.values()):
            return "offline"
    health = Path.home() / ".config/lilak/codex-chat.health"
    try:
        if time.time() - health.stat().st_mtime <= 55:
            return "connected" if health.read_text().strip() == "running" else "daemon"
    except OSError:
        pass
    return "offline"


def notify(user_id: int):
    """Called from a sync request thread only after commit. Coalesce bursts."""
    with _lock:
        for event, (owner, loop) in _listeners.items():
            if owner == user_id and not loop.is_closed():
                loop.call_soon_threadsafe(event.set)


def _owner(token):
    with SessionLocal() as db:
        found = mcp_tokens.owner_of(db, token) if token else None
        if not found:
            raise HTTPException(401, "MCP token required")
        key, user = found
        if not key.can_write or not permissions.is_admin(user):
            raise HTTPException(403, "Manager write token required")
        return user.id


async def events(owner, token):
    event = asyncio.Event()
    with _lock:
        _listeners[event] = (owner, asyncio.get_running_loop())
    try:
        # Subscribe before catch-up so writes racing the initial read cannot be lost.
        yield "data: ready\n\n"
        while True:
            try:
                await asyncio.wait_for(event.wait(), timeout=20)
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"
                continue
            event.clear()
            try:
                if await run_in_threadpool(_owner, token) != owner:
                    return
            except HTTPException:
                return
            yield "data: changed\n\n"
    finally:
        with _lock:
            _listeners.pop(event, None)


@router.get("/api/chat/codex-events")
def stream(authorization: str = Header(default="")):
    token = security.bearer(authorization)
    owner = _owner(token)
    return StreamingResponse(events(owner, token), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
