"""What runs by itself, on one list: what the portal does, what its services do, and the scheduled
agent tasks that work through an MCP token. A manager pauses one, or takes it off the list.

One way for all three: the task ASKS before each round, and a paused one is told no.
  portal/<id>   the portal's own timers (BUILTIN) call go()
  <svc>/<id>    a service declares it in its manifest (capabilities.auto: [{id, name: {ko, en},
                when: {ko, en}, to: [service or word]}]) and asks with lilak_portal_auth.auto_run(id)
                → POST /api/auto/check (routers/autotasks.py)
  mcp:<token id>   a scheduled agent task has an MCP token of its own, and every call with it asks
                (routers/mcp.py): it is answered with this task's tools only, and paused, with "stop here"
  new:<id>      one of those written down but not made yet: a manager makes its token (or binds the one it names)
The portal cannot reach an app's schedule or a service's loop: the session still starts. One that never
asks yet is shown without a pause (`asks` false).

data/_portal/autotasks.json: {"<key>": {state: on|paused|off, by, at, last}}; an MCP task's also has
{name, when, to, client, scope, can_write, tools, kinds} and, not made yet, existing: true to bind a live token.
"""
import json
import threading
import time

from fastapi import HTTPException

from . import config, registry

STATES = ("on", "paused", "off")
KEEP = 60                         # seconds: a loop asks every few seconds, the file is not written each time
BUILTIN = [
    {"id": "tidy", "name": {"ko": "빈 항목 찾아 지우기 제안", "en": "Propose deleting empty items"},
     "when": {"ko": "매일 9시·21시대", "en": "daily, in the 9 and 21 o'clock hours"}, "to": ["inbox"]},
    {"id": "rooms", "name": {"ko": "대화방을 노트로 정리", "en": "Put chat rooms into notes"},
     "when": {"ko": "켠 방마다 하루 한 번, 새 글이 있을 때", "en": "once a day for each room that has it on, when something was said"}, "to": ["note", "inbox"]},
    {"id": "issues", "name": {"ko": "이슈 연동", "en": "Issue sync"}, "when": {"ko": "1분마다", "en": "every minute"}},
    {"id": "sync", "name": {"ko": "서버 사이 동기화", "en": "Sync between servers"},
     "when": {"ko": "연결마다 정한 간격", "en": "as each link is set"}},
    {"id": "idle", "name": {"ko": "안 쓰는 프로젝트 끄기", "en": "Stop projects nobody uses"},
     "when": {"ko": "10분마다 확인", "en": "looks every 10 minutes"}, "to": [{"ko": "프로젝트", "en": "projects"}]},
    {"id": "watch", "name": {"ko": "꺼진 서비스 다시 켜기", "en": "Restart services that went down"},
     "when": {"ko": "늘", "en": "always"}, "to": [{"ko": "서비스", "en": "services"}], "fixed": True},      # what keeps the services up is not paused here
]
_lock = threading.Lock()
UNREADABLE = "자동 작업 목록(data/_portal/autotasks.json)을 읽지 못해 자동 작업을 멈췄습니다. 관리자가 그 파일을 고치면 다시 돕니다."


def _file():
    return config.DATA_ROOT / "_portal" / "autotasks.json"


def _read() -> dict:
    """The list. One that is there but cannot be read is a 503, never an empty list: what was paused would run."""
    try:
        d = json.loads(_file().read_text("utf-8"))
        if not isinstance(d, dict) or not all(isinstance(r, dict) for r in d.values()):
            raise ValueError("not a list of tasks")
        return d
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        print(f"[auto] {_file().name}: {type(e).__name__}: {e}", flush=True)
        raise HTTPException(503, UNREADABLE)


def _write(d: dict) -> None:
    registry._atomic_write_text(_file(), json.dumps(d, ensure_ascii=False, indent=2))


def go(key: str) -> bool:
    """May this round run? Says too that the task asked just now. A list that cannot be read stops everything."""
    with _lock:
        try:
            d = _read()
        except HTTPException:
            return False
        row = {"state": "on", **(d.get(key) or {})}
        if row["state"] == "on" and time.time() - row.get("last", 0) >= KEEP:
            d[key] = {**row, "last": time.time()}
            try:
                _write(d)
            except OSError as e:               # when it last ran is only shown
                print(f"[auto] {key}: {type(e).__name__}: {e}", flush=True)
        return row["state"] == "on"


def of_tokens() -> dict:
    """{token id: its task} of the tokens that are one scheduled task's own. HTTPException: the list cannot be read."""
    return {int(k[4:]): r for k, r in _read().items() if k.startswith("mcp:") and k[4:].isdigit()}


def written(key: str) -> dict:
    """An MCP task as it stands, made or not. KeyError: none."""
    return _read()[key]


def bind(old: str, tid: int, words: dict, by: str) -> None:
    """The task is this token's from now on; `old` is the key it had (new:… or another token's)."""
    with _lock:
        d = _read()
        d.pop(old, None)
        d[f"mcp:{tid}"] = {**words, "state": "on", "by": by, "at": time.time()}
        _write(d)


def declared(svc: str) -> dict:
    """{id: row} of what a service says it does by itself; the later of two with one id wins."""
    rows = (registry.read_manifest(svc).get("capabilities") or {}).get("auto") or []
    return {str(r["id"]): r for r in rows if isinstance(r, dict) and r.get("id")}


def rows(tokens: dict) -> list:
    """Every task. tokens: {token id: name} of the tokens still good."""
    d, out = _read(), []

    def add(key, kind, via, r, **more):
        s = d.get(key) or {}
        out.append({"key": key, "kind": kind, "via": via, "name": r.get("name") or key.split("/", 1)[1], "when": r.get("when") or "",
                    "to": r.get("to") or [], "fixed": bool(r.get("fixed")), "asks": bool(s.get("last")) or kind != "service",
                    "state": s.get("state") or "on", "last": s.get("last"), "by": s.get("by") or "", "at": s.get("at"), **more})
    for b in BUILTIN:
        add(f"portal/{b['id']}", "portal", "", b)
    for svc in registry.list_service_names():
        for i, r in declared(svc).items():
            add(f"{svc}/{i}", "service", svc, r)
    for key, s in d.items():
        kind, _, i = key.partition(":")
        if kind in ("mcp", "new"):
            add(key, "mcp", tokens.get(i) or s.get("client") or "", s, new=kind == "new", gone=kind == "mcp" and i not in tokens,
                **{k: s.get(k) for k in ("client", "scope", "can_write", "tools", "kinds", "existing")})
    return out


def put(key: str, state: str, by: str) -> None:
    """A manager's word on one task. KeyError: no such task; ValueError: not one to be paused."""
    if state not in STATES:
        raise ValueError("state 는 on, paused, off 중 하나입니다.")
    row = next((r for r in rows({}) if r["key"] == key), None)
    if not row:
        raise KeyError(key)
    if row["fixed"] or not row["asks"]:
        raise ValueError("이 작업은 여기서 멈출 수 없습니다.")
    if row.get("new") and state != "off":
        raise ValueError("토큰을 먼저 만드세요.")
    with _lock:
        d = _read()
        if row.get("new"):                    # never made: taken off, it is gone
            del d[key]
            return _write(d)
        d[key] = {**(d.get(key) or {}), "state": state, "by": by, "at": time.time()}
        _write(d)
