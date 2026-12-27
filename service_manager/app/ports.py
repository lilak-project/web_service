"""Service ports running out: said plainly, and widened by a manager's yes in the inbox.

Every running service or project holds one port of the window (settings_store.port_range). When
it is short, one request waits in the portal's inbox (routers/inbox.py, kind `ports`) to widen it
by a step. Nothing changes until a manager approves; then the next start finds a port, with no
restart. A request belongs to the window it was made for, so there is never a second one, and one
the window has since left behind (widened by hand in Settings → System) is simply gone.
"""
from __future__ import annotations

import json
import time

from . import config, settings_store
from .adapters import base

STEP = 50            # ports added at a time
LOW = 5              # this few left: ask before a start fails
SANDBOX_FROM = 8200  # throwaway test portals keep their services here; the window stops short of it
QUIET = 24 * 3600    # after a no, the same thing is not asked again for a day
KEY = "service_port_ask"


def free() -> int:
    start, end = settings_store.port_range()
    taken = base.reserved_ports()
    return sum(1 for p in range(start, end + 1) if p not in taken and not base.port_alive(p))


def _wider(start: int, end: int, short: int) -> int | None:
    """The end the window could grow to, or None when there is no room above it."""
    to = end + STEP * max(1, -(-short // STEP))
    if end < SANDBOX_FROM <= to:
        to = SANDBOX_FROM - 1
    if end < config.PORTAL_PORT <= to:
        to = config.PORTAL_PORT - 1
    to = min(to, start + settings_store.MAX_SLOTS - 1, settings_store.PORT_MAX)
    return to if to > end else None


def _asked() -> dict | None:
    """The request about the window as it is now, waiting or refused; None = there is none."""
    try:
        a = json.loads(settings_store.get(KEY) or "")
        return a if (a["start"], a["end"]) == settings_store.port_range() else None
    except (ValueError, KeyError, TypeError):
        return None


def waiting() -> dict | None:
    a = _asked()
    return a if a and not a.get("refused") else None


def room(need: int = 0) -> dict:
    """What a page says before (or after) something that will take `need` ports.
    state: asked (a request waits in the inbox), refused, can (one can be made), full (no room to grow)."""
    start, end = settings_store.port_range()
    left, a = free(), _asked()
    to = a["to"] if a else _wider(start, end, need - left)
    state = ("refused" if a.get("refused") else "asked") if a else "can" if to else "full"
    return {"start": start, "end": end, "free": left, "need": need, "short": need > left, "to": to, "state": state}


def ask(need: int = 1, who: str = "") -> dict:
    """room(need), with the request made if the ports are short (or nearly) and none waits yet."""
    r = room(need)
    if not r["short"] and r["free"] > LOW:
        return r
    a = _asked()
    # ponytail: read-then-write without a lock; two at once write the same request twice, not two requests.
    if r["to"] and (not a or (a.get("refused") and time.time() - a["refused"] > QUIET)):
        settings_store.set(KEY, json.dumps({"start": r["start"], "end": r["end"], "to": r["to"], "at": time.time(),
                                            "who": who, "free": r["free"]}, ensure_ascii=False))
        r["state"] = "asked"
    return r


def decide(yes: bool) -> None:
    a = waiting()
    if not a:
        raise ValueError("기다리는 포트 요청이 없습니다.")
    if yes:
        settings_store.set_port_range(a["start"], a["to"])     # the window moves on, and the request with it
    else:
        settings_store.set(KEY, json.dumps({**a, "refused": time.time()}, ensure_ascii=False))


def full_message(who: str = "") -> str:
    """What someone opening a service is told when there is no port for it; the request is made on the way."""
    r = ask(1, who)
    head = f"서비스를 띄울 포트가 모자랍니다({r['start']}–{r['end']}, 모두 사용 중)."
    return head + " " + {
        "asked": f"포트 범위를 {r['to']}까지 늘리는 승인 요청이 관리자 편지함에 있습니다. 승인되면 다시 시도해 주세요.",
        "refused": "범위를 늘리는 요청은 거절되었습니다. 쓰지 않는 서비스를 끄거나, 관리자가 시스템 설정에서 범위를 바꿀 수 있습니다.",
    }.get(r["state"], "저절로 더 늘릴 자리가 없습니다. 쓰지 않는 서비스를 끄거나, 관리자가 시스템 설정에서 범위를 바꿀 수 있습니다.")
