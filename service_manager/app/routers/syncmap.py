"""The servers this portal is linked with, for Home's dashboard: one card a server, and under each the two
servers side by side, group by group.

  GET  /api/admin/sync-map          what this portal knows (its own link files, and what others last told it)
  POST /api/admin/sync-map/ask      ask the main portal again, then the same answer
  PUT  /api/admin/sync-map/tell     {id, on}: let that server read this one's groups and links, or stop
  PUT  /api/admin/sync-map/name     {ids, name}: what a server is called here ('' = its own name)
  POST /api/sync-map                another portal, with its issue-link token: gives its own map, takes this one's

A sync token cannot say WHO asks (every sub of a project holds the same one), so servers know each other by the
issue link, whose token is one per server. A sub always tells its main the links it has WITH that main (main
gave them out); a main answers no links of its own accord, as all it could go by is the asker's word. Anything
else (group names, other links) only once an admin here turned `tell` on for that server. What came from
another server is cleaned, kept as last heard, and only ever drawn (a link only it speaks of: `said`).
Kept in data/_portal/syncmap.json.
"""
import json
import threading
import time
from collections import Counter
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from .. import config, gitinfo, models, registry, rooms, sync
from .. import project_runtime as pr
from ..deps import require_portal_admin
from . import issues, service_groups
from . import sync as rs

router = APIRouter(tags=["sync-map"])
FILE = config.DATA_ROOT / "_portal" / "syncmap.json"
ASK_S = 600                       # a sub asks its main again this often by itself
MAX = 400                         # rows taken from another server, per list
MAX_BYTES = 256 * 1024            # … and its whole message (a real one is a few KB)
_flock = threading.Lock()
_state: dict[str, str] = {}       # peer id → '' answered | off | old | refused
_asked = 0.0


def _read() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _edit(fn) -> None:
    with _flock:
        d = _read()
        fn(d)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        registry._atomic_write_text(FILE, json.dumps(d, ensure_ascii=False, indent=2))


def _short(pid: str) -> str:
    """portal.stellarpiece.com → stellarpiece, kiki.local → kiki, atomx-portal → atomx; an IP stays whole."""
    if pid.replace(".", "").isdigit():
        return pid
    parts = [p for p in pid.split(".") if p]
    head = parts[1] if len(parts) > 2 and parts[0] in ("portal", "www") else (parts or [pid])[0]
    return head.removesuffix("-portal") or pid


# ── this portal's links ───────────────────────────────────────────────────────
def my_links() -> list[dict]:
    """Every link, project by project, each with the server at its other end (`peer`)."""
    heard = _read().get("heard") or {}
    out = []
    for svc in registry.list_service_names():
        if not registry.manifest_path(svc).exists() or (rs.no_sync(svc) and not rooms.has_rooms(svc)):
            continue
        own, whole = sync.own_links(svc), sync.read(svc)
        names = [p["name"] for p in pr.list_projects(svc)]
        rows = [(p, sync.read(svc, p), "project") for p in own]
        if whole.get("role"):
            free = [p for p in names if p not in own and (not whole.get("projects") or p in whole["projects"])]
            rows += [(p, whole, "service") for p in free or [""]]
        asks = [r for r in sync.read_list(svc, "sync-requests.json") if r.get("from_name") or r.get("from_url")]
        for proj, cfg, via in rows:
            base = {"svc": svc, "project": proj, "via": via, "last": cfg.get("last_sync"), "state": "ok", "error": "", "role": cfg.get("role"), "said": False, "url": ""}
            if cfg.get("role") == "sub" and cfg.get("main_url"):
                out.append({**base, "url": cfg["main_url"], "peer": issues._host(cfg["main_url"]), "dir": "both" if cfg.get("two_way") else "in",
                            "state": "bad" if cfg.get("last_error") else "ok", "error": str(cfg.get("last_error") or "")[:200]})
            elif cfg.get("role") == "main":
                # Who follows: what each sub said itself; one that never said (an older portal), its approved request.
                who = {k for k, h in heard.items() if any((x["svc"], x["project"]) == (svc, proj) for x in h.get("links") or [])}
                let = {r.get("from_name") or issues._host(r["from_url"]) for r in asks
                       if r.get("status") in ("approved", "delivered") and (r.get("project") or "") in ("", proj)}
                who |= {n for n in let if n not in heard}
                out += [{**base, "peer": n, "dir": "both" if cfg.get("accept_push") else "out", "said": n not in let} for n in sorted(who)]
        have = {(x["svc"], x["project"], x["peer"]) for x in out}
        waits = [(p.get("project") or "", issues._host(p.get("url") or "")) for p in sync.read_list(svc, "sync-pending.json") if p.get("status") == "pending"]
        waits += [(r.get("project") or "", r.get("from_name") or issues._host(r["from_url"])) for r in asks if r.get("status") == "pending"]
        out += [{"svc": svc, "project": p, "via": "", "peer": n, "dir": "both", "last": None, "state": "wait", "error": "", "role": "", "said": False, "url": ""}
                for p, n in waits if (svc, p, n) not in have]
    return out


def _google() -> list[str]:
    return [g["project"] for g in rs.all_gcal(None) if g["here"]]


def _subs() -> list[dict]:
    return issues._read().get("subs") or []


def _group_of(groups: list[dict]) -> dict:
    """{'svc/proj' | 'svc': group name} — a card for a whole service holds every project of it."""
    return {m: g["name"] for g in groups for m in g["members"]}


def _in(of: dict, svc: str, proj: str) -> str:
    return of.get(f"{svc}/{proj}") or of.get(svc) or ""


def _groups() -> list[dict]:
    return [{"id": g["id"], "name": g.get("name") or "", "rows": rows,
             "members": [f"{m['svc']}/{m['project']}" if m["project"] else m["svc"] for m in rows]}
            for g in service_groups.all_groups() for rows in [rs._group_members(g)]]


def _told(peer: str) -> dict:
    """What this portal says to `peer`."""
    links, groups = my_links(), _groups()
    out = {"name": gitinfo.portal_name(), "links": [{"svc": x["svc"], "project": x["project"]} for x in links if x["peer"] == peer and x["role"] == "sub"], "map": None}
    if (_read().get("tell") or {}).get(peer):
        out["map"] = {
            "groups": [{"name": g["name"], "members": g["members"]} for g in groups if g["members"]],
            "services": [n for n in registry.list_service_names() if registry.manifest_path(n).exists()],
            "others": [{"svc": x["svc"], "project": x["project"], "to": x["peer"]} for x in links if x["peer"] != peer and x["state"] != "wait"],
            "issues": [s["name"] for s in _subs() if s.get("name") != peer],
            "names": {p: h["name"] for p, h in (_read().get("heard") or {}).items() if h.get("name") and p != peer},   # what they call themselves
            "google": _google()}
    return out


# ── what another portal said ──────────────────────────────────────────────────
def _clean(d) -> dict:
    """Another server's answer, cut to the shape drawn here. It is never followed, only shown."""
    d = d if isinstance(d, dict) else {}
    word = lambda v, n=100: v[:n] if isinstance(v, str) and v.isprintable() else ""
    items = lambda v: [x for x in v if x][:MAX] if isinstance(v, list) else []
    ref = lambda x, *more: {k: word(x.get(k)) for k in ("svc", "project", *more)}
    refs = lambda v, *more: [r for r in (ref(x, *more) for x in items(v) if isinstance(x, dict)) if r["svc"]]
    m = d.get("map")
    names = m.get("names") if isinstance(m, dict) and isinstance(m.get("names"), dict) else {}
    return {"name": word(d.get("name"), 40), "links": refs(d.get("links")), "map": None if not isinstance(m, dict) else {
        "groups": [{"name": word(g.get("name")), "members": [w for w in map(word, items(g.get("members"))) if w]}
                   for g in items(m.get("groups")) if isinstance(g, dict)],
        "services": [w for w in map(word, items(m.get("services"))) if w],
        "others": refs(m.get("others"), "to"),
        "issues": [w for w in map(word, items(m.get("issues"))) if w],
        "names": {k: word(v, 40) for k, v in list(names.items())[:MAX] if word(k) and word(v, 40)},
        "google": [w for w in map(word, items(m.get("google"))) if w]}}


def _hear(peer: str, d) -> None:
    got = _clean(d)

    def put(f):
        f.setdefault("heard", {})[peer] = {"at": time.time(), **got}
    _edit(put)


@router.post("/api/sync-map")
async def exchange(request: Request, authorization: Optional[str] = Header(default=None)):
    peer = await run_in_threadpool(issues._sub, authorization)    # 401 unless it is a server whose issues come here
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > MAX_BYTES:
            raise HTTPException(413, "너무 큽니다")
    try:
        said = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "JSON이 아닙니다")
    await run_in_threadpool(_hear, peer, said)
    return await run_in_threadpool(_told, peer)


def ask() -> None:
    """Swap maps with the main portal this one's issues go to."""
    global _asked
    _asked = time.time()
    main = issues._main()
    if not main:
        return
    peer = issues._host(main["url"])
    try:
        with httpx.stream("POST", f"{main['url']}/api/sync-map", json=_told(peer), timeout=8,
                          headers={**issues.UA, "Authorization": f"Bearer {main['token']}"}) as r:
            if r.status_code == 200:
                raw = b""
                for part in r.iter_bytes():
                    raw += part
                    if len(raw) > MAX_BYTES:
                        raise ValueError("too large")
                _hear(peer, json.loads(raw))
        _state[peer] = "" if r.status_code == 200 else "refused" if r.status_code in (401, 403) else "old" if r.status_code in (404, 405) else "off"
    except (httpx.HTTPError, ValueError):
        _state[peer] = "off"


def tick() -> None:
    if time.time() - _asked > ASK_S:
        ask()


# ── the map ───────────────────────────────────────────────────────────────────
def build(links: list[dict], groups: list[dict], heard: dict, *, name=_short, issue: Optional[dict] = None, google=()) -> list[dict]:
    """One entry a server: `blocks` (a group here beside the one there, its rows), `lone` (groups with no link)."""
    issue = issue or {}                               # peer → 'out' (ours go there) | 'in' (theirs come here)
    peers = list(dict.fromkeys([x["peer"] for x in links] + list(issue)))
    servers: dict[str, dict] = {}
    for p in peers:
        servers.setdefault(name(p), {"name": name(p), "ids": []})["ids"].append(p)
    for label, s in servers.items():
        said = next((heard[p] for p in s["ids"] if (heard.get(p) or {}).get("map")), None) or {}
        far = said.get("map") or {}
        mine = {(x["svc"], x["project"]): x for x in links if x["peer"] in s["ids"]}
        else_ = lambda svc, proj: sorted({name(x["peer"]) for x in links if (x["svc"], x["project"]) == (svc, proj) and x["peer"] not in s["ids"]}
                                         | ({"Google"} if svc == "activities" and proj in google else set()))
        far_of = _group_of(far.get("groups") or [])

        def row(svc, proj, stays="", there=""):
            x = mine.get((svc, proj))
            out = {"svc": svc, "project": proj, "link": None, "stays": stays, "more": else_(svc, proj), "there": there, "more_there": []}
            if x:
                out["link"] = {k: x[k] for k in ("via", "dir", "last", "state", "error", "said")}
                out["there"] = _in(far_of, svc, proj)
                out["more_there"] = sorted({name(o["to"]) for o in far.get("others") or [] if (o["svc"], o["project"]) == (svc, proj)}
                                           | ({"Google"} if svc == "activities" and proj in (far.get("google") or []) else set()))
            elif far and not stays and svc not in far["services"]:
                out["stays"] = "not_there"            # that server does not have the service at all
            return out

        seen, blocks, lone = set(), [], []
        for g in groups:
            rows = []
            for m in g["rows"]:
                svc, proj = m["svc"], m["project"]
                stays = "only_here" if m.get("only_here") else "not_there" if m.get("not_there") else ""
                own = [k for k in mine if k[0] == svc and k not in seen] if not proj else [(svc, proj)]
                rows += [row(*k, stays) for k in own or [(svc, "")]]
            seen |= {(r["svc"], r["project"]) for r in rows}
            if any(r["link"] for r in rows):
                blocks.append({"id": g["id"], "left": g["name"], "rows": rows})
            elif rows:
                lone.append({"name": g["name"], "n": len(rows)})
        loose = [row(*k) for k in sorted(mine) if k not in seen]
        if loose:
            blocks.append({"id": "", "left": "", "rows": loose})
        used = set()
        for b in blocks:
            on = [r for r in b["rows"] if r["link"]]
            top = Counter(r["there"] for r in on).most_common(1)[0][0]
            b["right"] = top if far else None         # None = it has not said
            for r in on:
                r["there"] = r["there"] if far and r["there"] != top else ""
            used |= {top} | {r["there"] for r in on}
            can = sum(1 for r in b["rows"] if r["link"] or (r["project"] and not r["stays"]))    # a card with no project has nothing to link
            b.update(linked=len(on), can=can, whole=bool(b["id"]) and len(on) == can,
                     state=next((t for t in ("bad", "wait") if any(r["link"]["state"] == t for r in on)), "ok"))
            here = {f"{r['svc']}/{r['project']}" for r in on} | {r["svc"] for r in on}
            b["far_only"] = next(([m for m in g["members"] if m not in here] for g in far.get("groups") or [] if top and g["name"] == top), [])
        kinds = {issue[p] for p in s["ids"] if p in issue}
        s.update(blocks=blocks, lone=lone, lone_there=[{"name": g["name"], "n": len(g["members"])} for g in far.get("groups") or [] if g["name"] not in used],
                 issue=next(iter(kinds), ""), issue_more=sorted({name(n) for n in far.get("issues") or []} - {label}),
                 issue_more_here=sorted({name(p) for p, k in issue.items() if p not in s["ids"]}),
                 n=sum(b["linked"] for b in blocks) + bool(kinds),
                 bad=sum(1 for x in mine.values() if x["state"] == "bad"), wait=sum(1 for x in mine.values() if x["state"] == "wait"),
                 told=bool(far), at=said.get("at"), beyond=[])
        cross: dict[str, dict] = {}
        for n in s["issue_more"]:
            cross.setdefault(n, {"name": n, "n": 0, "issue": True})
        for o in far.get("others") or []:
            cross.setdefault(name(o["to"]), {"name": name(o["to"]), "n": 0, "issue": False})["n"] += 1
        s["beyond"] = [cross[k] for k in sorted(cross) if k != label]
    return sorted(servers.values(), key=lambda s: (-s["n"], s["name"].lower()))


def _urls() -> dict[str, str]:
    """peer id → where that portal opens, as it said when it asked to be linked (a localhost is its own, not ours).
    Anyone can send a request, with any name on it: only one an admin approved gives an address, and never over a sub's."""
    rows = []
    for svc in registry.list_service_names():
        rows += [(r.get("from_name"), r.get("from_url")) for r in sync.read_list(svc, "sync-requests.json") if r.get("status") in ("approved", "delivered")]
    rows += [(s.get("name"), s.get("url")) for s in _subs()]
    return {n: u.rstrip("/") for n, u in rows if n and (u or "").startswith(("http://", "https://")) and _outside(u)}


def _outside(url: str) -> bool:
    return issues._host(url) not in ("localhost", "127.0.0.1", "::1")


def _namer(names: dict, heard: dict, peers: list[str], me: str, addr: dict):
    """A peer's id → the name its card has: given here by hand, else that of the ssh tunnel to its address, else
    what it calls itself, else its id cut short. With it: the same without the names given by hand, and the tunnel's name."""
    from .system import _ssh_hosts
    hosts = _ssh_hosts()
    tunnels = {_short(t["name"]): t["name"] for t in hosts if t["forwards"]}
    at: dict[str, set] = {}                           # address → the tunnels whose server is there (`stark` and `stark-zt` are stark-portal's)
    for h in hosts:
        t = tunnels.get(_short(h["name"]).removesuffix("-zt").removesuffix("-local"))
        if t and h["hostname"]:
            at.setdefault(h["hostname"].lower(), set()).add(t)

    def known(p):
        t = at.get(addr.get(p, p), ())
        return next(iter(t)) if len(t) == 1 else ""
    plain = lambda p: names.get(p) or names.get(known(p)) or _short(known(p) or p)
    said = {k: _short(v) for h in heard.values() for k, v in ((h.get("map") or {}).get("names") or {}).items()}
    said = {k: v for k, v in said.items() if k not in peers and v != plain(me)}
    # A linked server's word for itself never takes a name another server's card has: its settings would sit on that card.
    same = lambda a, b: a == b or (addr.get(a) is not None and addr.get(a) == addr.get(b))
    for p in peers:
        v = _short((heard.get(p) or {}).get("name") or "")
        if v and v not in {plain(me), *(n for x in peers if not same(x, p) for n in (plain(x), said.get(x) or _short(known(x) or x)))}:
            said[p] = v
    auto = lambda p: names.get(known(p)) or _short(known(p)) if known(p) else said.get(p) or _short(p)
    return (lambda p: names.get(p) or auto(p)), auto, lambda p: known(p) or tunnels.get(auto(p)) or ""


def _view() -> dict:
    d, main = _read(), issues._main()
    names, heard, tell = d.get("names") or {}, d.get("heard") or {}, d.get("tell") or {}
    me, links = gitinfo.portal_name(), my_links()
    issue = {issues._host(main["url"]): "out"} if main else {}
    issue |= {s["name"]: "in" for s in _subs() if s.get("name")}
    own = {x["peer"]: x["url"].rstrip("/") for x in links if x["url"] and _outside(x["url"])} | ({issues._host(main["url"]): main["url"].rstrip("/")} if main else {})
    urls = _urls() | own                              # an address set here goes before one another server gave
    label, auto, tunnel = _namer(names, heard, list(dict.fromkeys([x["peer"] for x in links] + list(issue))), me, {p: issues._host(u) for p, u in urls.items()})
    groups = _groups()
    servers = build(links, groups, heard, name=label, issue=issue, google=_google())
    for s in servers:
        known = [p for p in s["ids"] if p in issue]   # the ones an exchange can name
        s["tell_id"] = known[0] if known else ""
        s["tell"] = any(tell.get(p) for p in known)
        s["ask"] = next((_state[p] for p in s["ids"] if _state.get(p)), "") if any(issue.get(p) == "out" for p in s["ids"]) else "waits" if known else "mute"
        # Its card opens it: at the public address set here, else through this Mac's ssh tunnel, else at the address it gave.
        s["url"] = next((u[p] for u in (own, urls) for p in s["ids"] if p in u), "")
        s["tunnel"] = "" if any(own.get(p, "").startswith("https://") for p in s["ids"]) else next((t for p in s["ids"] if (t := tunnel(p))), "")
        ways = {issue[p] for p in known}
        s["role"] = "main" if "out" in ways or any(r["link"] and r["link"]["dir"] == "in" for b in s["blocks"] for r in b["rows"]) else "sub" if known else ""
    from .system import _tunnels
    seen = {s["name"] for s in servers} | {label(me)}
    # A card given another name by hand still is that tunnel's server.
    seen |= {auto(p) for s in servers for p in s["ids"]}
    loose = [{"name": label(t["name"]), "ids": [t["name"]], "tunnel": t["name"], "url": "", "up": bool(t["up"])} for t in _tunnels() if label(t["name"]) not in seen]
    svcs = {}
    for n in registry.list_service_names():
        m = registry.read_manifest(n)
        svcs[n] = {"icon": m.get("icon"), "color": m.get("color"), "look": m.get("look") or "rack", "label": m.get("label") or n, "labels": m.get("labels") or {}}
    return {"here": {"name": label(me), "ids": [me], "groups": sum(1 for g in groups if g["rows"])}, "servers": servers, "loose": loose, "services": svcs}


@router.get("/api/admin/sync-map")
def sync_map(_: models.User = Depends(require_portal_admin)):
    return _view()


@router.post("/api/admin/sync-map/ask")
def sync_map_ask(_: models.User = Depends(require_portal_admin)):
    ask()
    return _view()


class Tell(BaseModel):
    id: str
    on: bool


@router.put("/api/admin/sync-map/tell")
def sync_map_tell(b: Tell, _: models.User = Depends(require_portal_admin)):
    main = issues._main()
    if b.id not in {s.get("name") for s in _subs()} | ({issues._host(main["url"])} if main else set()):
        raise HTTPException(404, "이슈로 연결된 서버가 아닙니다.")

    def put(d):
        t = d.setdefault("tell", {})
        t[b.id] = True
        if not b.on:
            t.pop(b.id)
    _edit(put)
    if main and b.id == issues._host(main["url"]):
        ask()                                         # it holds what we said last: say it again, with or without
    return _view()


class Name(BaseModel):
    ids: list[str]
    name: str = ""


@router.put("/api/admin/sync-map/name")
def sync_map_name(b: Name, _: models.User = Depends(require_portal_admin)):
    name = b.name.strip()
    if len(name) > 40 or not name.isprintable() or not b.ids or len(b.ids) > 20:
        raise HTTPException(400, "이름이 올바르지 않습니다.")

    def put(d):
        n = d.setdefault("names", {})
        for i in b.ids:
            n.pop(i[:100], None)
            if name:
                n[i[:100]] = name
    _edit(put)
    return _view()
