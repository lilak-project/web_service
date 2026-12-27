"""
Reverse proxy — `/p/{name}/...` → that service's backend.

A single stable entry point (this portal's port): external systems save
`http://<host>/p/<service>` and the service's real location (local port or remote
URL) can change freely. Managed services are booted on demand; the target and any
auth headers come from the service's adapter.
"""
from __future__ import annotations

import asyncio

import websockets
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from .. import permissions, registry, security
from ..adapters import get_adapter
from ..db import SessionLocal
from ..proxy_util import cookie_bearer, login_redirect_or_401, on_wire, same_host, service_facts, stream_proxy

router = APIRouter()


def _block_if_mirror(request: Request, svc: str, proj: str = "") -> None:
    """A synced sub holds a MIRROR: anything written here is silently discarded by
    the next pull, so refuse writes outright rather than lose the user's work.
    Method-based because the portal proxies opaque services — GET/HEAD/OPTIONS read,
    everything else writes.

    Also called for a WebSocket, which Starlette gives NO `.method` (that lives on
    Request alone) — reading it unguarded raised AttributeError, which `except
    HTTPException` in the ws handler does not catch, so every socket through the
    proxy died as a 500 before it ever reached the service. A socket is not a read
    either: it carries writes in both directions once open. So it takes the mirror
    check below — passing on a normal service, refused on a mirror."""
    if getattr(request, "method", None) in ("GET", "HEAD", "OPTIONS"):
        return
    from .. import sync
    if sync.is_read_only(svc, proj):            # a project may be linked on its own
        raise HTTPException(403, "이 서비스는 다른 서버(main)를 미러링 중이라 읽기 전용입니다.")


#: Services that give out tokens of their own, and check them: elog (API tokens, a DAQ on another
#: host pushes with one) and mail (the inbound key).
OWN_TOKENS = {"elog", "mail"}


def machine_caller(request, manifest: dict, name: str = "") -> bool:
    """True when this is a service-to-service call the TARGET authenticates itself.

    A service on another host cannot hold a portal user's JWT, and the loopback
    `portal://` lookup only works for something the portal started — so for a
    remote service (CoMPASS on .37 pushing run boundaries to elog) this proxy is
    the only way in, and it answered 401 to the only credential it had.

    So: an Authorization bearer that is NOT a portal token is passed through
    without a portal identity — but only

      • when an Authorization header was actually sent (a browser navigation
        carries the cookie instead and never takes this path), and
      • to a service in OWN_TOKENS. Any other has no token to know the caller by, and
        most let everybody read, trusting this door: a made-up bearer read the hv and
        vacuum pages without a login (2026-12-26). Services on this host call each
        other on loopback and never come this way.

    The portal is not vouching for the caller here; it is forwarding a credential
    that only the target can judge. What that widens is real and worth saying
    plainly: anyone holding a valid token FOR THAT SERVICE reaches it through the
    portal, including one registered private.
    """
    identity = manifest.get("identity") or {}
    if not identity.get("accepts_portal_token", manifest.get("mode") == "managed"):
        return False
    if name not in OWN_TOKENS and manifest.get("kind") not in OWN_TOKENS:
        return False
    tok = security.bearer(request.headers.get("authorization"))
    # A PORTAL token that found no user here (expired, ended, or a delegated token
    # outside its scope) is refused, not handed on for the service to judge.
    # Read without checking: an expired one does not decode, and would otherwise look like
    # some other service's bearer.
    try:
        from jose import jwt
        claims = jwt.get_unverified_claims(tok) if tok else {}
    except Exception:  # noqa: BLE001 — not a JWT at all: a service's own kind of token
        claims = {}
    return bool(tok) and not claims.get("portal")


def _guard(request: Request, name: str) -> None:
    """Enter-permission on a single service (project=''). Token from header or the
    `lilak_portal_token` cookie (top-level navigations carry no auth header)."""
    _block_if_mirror(request, name)
    db = SessionLocal()
    try:
        user = permissions.user_at_proxy(db, request)
        if not user:
            if machine_caller(request, registry.read_manifest(name), name):
                return                      # the service checks the bearer itself
            raise login_redirect_or_401(request)
        if not permissions.can_enter_project(db, user, name, ""):
            if not permissions.verification_current(user):
                raise HTTPException(403, "이메일 재인증이 필요합니다 (연 1회).")
            raise HTTPException(403, "이 서비스에 대한 권한이 없습니다.")
    finally:
        db.close()


def _to_project(name: str, path: str, qs: str, manifest: dict):
    """A multi-project service has no instance of its own: `/p/<svc>/…` is never started as one (it ran
    with no project and wrote into the code folder's data/, lilak_flow 2026-12-09). The address is sent
    on to a project — `/p/<svc>/<proj>/…` to that project, anything else to the main project."""
    from fastapi.responses import RedirectResponse
    from .. import project_runtime as pr
    head, _, rest = path.partition("/")
    if head and registry.valid_name(head) and pr.project_dir(name, head).is_dir():
        proj, tail = head, rest
    else:
        proj, tail = registry.link_project(name, manifest), path
        if not proj or not pr.project_dir(name, proj).is_dir():     # no main project (scope): its first
            proj = next((x["name"] for x in pr.list_projects(name)), "")
        if not proj:
            raise HTTPException(404, f"'{name}' 는 프로젝트를 골라 여는 서비스입니다 (/pp/{name}/<프로젝트>/).")
    return RedirectResponse(f"/pp/{name}/{proj}/{tail}" + (f"?{qs}" if qs else ""), status_code=307)


@router.api_route("/p/{name}/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def service_proxy(name: str, path: str, request: Request):
    if not registry.service_dir(name).exists():
        raise HTTPException(404, f"'{name}' not found")
    # The guard hits SQLite synchronously — run it off the event loop so DB
    # contention can't freeze the whole portal's async proxy path.
    await run_in_threadpool(_guard, request, name)
    manifest = registry.read_manifest(name)
    qs = request.scope.get("query_string", b"").decode("latin-1")    # not url.query: a # in the path would hide it
    if (manifest.get("capabilities") or {}).get("multi_project"):
        return _to_project(name, path, qs, manifest)
    adapter = get_adapter(manifest)
    base = await run_in_threadpool(adapter.target_base, name, manifest)
    if not base:
        raise HTTPException(502, f"'{name}' is not reachable")

    target = f"{base}/{on_wire(path)}" + (f"?{qs}" if qs else "")

    fwd = {}
    for h in ("content-type", "accept",
              # Cache validators and ranges, so a build the browser already holds
              # is answered 304 instead of sent again (2.6 MB of script, 2 MB of
              # fonts, on every opening of a service).
              "if-none-match", "if-modified-since", "if-range", "range",
              "x-lang"):            # which language a service writes its errors in (rackstore/lang.py)
        if h in request.headers:
            fwd[h] = request.headers[h]
    fwd["x-lilak-same-host"] = "1" if same_host(request) else "0"    # always said: note hides "open folder" on "0"

    # Auth handoff per the service contract (§7): a service that accepts the
    # portal token (SSO) gets the caller's Authorization forwarded; otherwise the
    # user's token is NOT leaked — the service's own token (if any) is attached.
    identity = manifest.get("identity") or {}
    accepts_portal = identity.get("accepts_portal_token", manifest.get("mode") == "managed")
    if accepts_portal:
        if "authorization" in request.headers:
            fwd["authorization"] = request.headers["authorization"]
        else:
            carried = cookie_bearer(request, accepts_portal)
            if carried:
                fwd["authorization"] = carried
    else:
        fwd.update(adapter.proxy_headers(manifest))

    return await stream_proxy(request, target, fwd, html_base=f"/p/{name}",
                              service=service_facts(name, manifest))


@router.websocket("/p/{name}/{path:path}")
async def service_proxy_ws(name: str, path: str, websocket: WebSocket):
    """WebSocket sibling of `service_proxy`. HTTP-only proxying breaks any service
    that needs a live socket under `/p/<name>/` (e.g. nptoy's RBrowser, whose JSROOT
    UI opens `…/root.websocket`). We bridge the browser socket to the service's own
    socket; the service proxies onward from there. Guard via the portal cookie —
    browser WebSocket handshakes carry cookies but no Authorization header."""
    if not registry.service_dir(name).exists():
        await websocket.close(code=1008)
        return
    try:
        _guard(websocket, name)                      # reads .headers/.cookies — WS has both
    except HTTPException:
        await websocket.close(code=1008)
        return
    manifest = registry.read_manifest(name)
    if (manifest.get("capabilities") or {}).get("multi_project"):
        await websocket.close(code=1008)          # a project's socket is under /pp/<svc>/<proj>/
        return
    adapter = get_adapter(manifest)
    base = await run_in_threadpool(adapter.target_base, name, manifest)
    if not base:
        await websocket.close(code=1011)
        return

    # http(s)://host:port → ws(s)://host:port, keeping the path + query intact.
    ws_base = ("wss://" + base[len("https://"):]) if base.startswith("https://") \
        else ("ws://" + base[len("http://"):])
    qs = websocket.scope.get("query_string", b"").decode("latin-1")
    target = f"{ws_base}/{on_wire(path)}" + (f"?{qs}" if qs else "")

    await websocket.accept()
    try:
        async with websockets.connect(target, max_size=None) as upstream:
            async def client_to_upstream():
                try:
                    while True:
                        msg = await websocket.receive()
                        if msg.get("text") is not None:
                            await upstream.send(msg["text"])
                        elif msg.get("bytes") is not None:
                            await upstream.send(msg["bytes"])
                        elif msg.get("type") == "websocket.disconnect":
                            break
                except WebSocketDisconnect:
                    pass
                finally:
                    await upstream.close()

            async def upstream_to_client():
                try:
                    async for m in upstream:
                        if isinstance(m, (bytes, bytearray)):
                            await websocket.send_bytes(m)
                        else:
                            await websocket.send_text(m)
                except Exception:
                    pass

            done, pending = await asyncio.wait(
                [asyncio.create_task(client_to_upstream()),
                 asyncio.create_task(upstream_to_client())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for t in pending:
                t.cancel()
    except Exception:
        pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
