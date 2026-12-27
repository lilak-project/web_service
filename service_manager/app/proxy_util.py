"""
Shared reverse-proxy plumbing for `/p/…` (service) and `/pp/…` (project) proxies.

Both proxies used to buffer the ENTIRE request body and the ENTIRE upstream
response in memory (`request.body()` + `urllib …read()`), on a threadpool worker
per request. That meant a single large elog attachment or nptoy ROOT download
ballooned the portal process (the >11 GB incident), ~40 slow requests exhausted
the threadpool and froze the whole portal, and a streaming/SSE upstream never
returned (its buffer grew without bound).

This module replaces that with one pooled async `httpx` client that streams both
directions: request bodies flow upstream chunk-by-chunk and responses stream back
via `StreamingResponse`, so memory stays flat regardless of payload size and no
worker thread is held for the lifetime of a slow transfer. HTML from a self-UI
service is the one case we must buffer — it's small and needs `<base>` injection.
"""
from __future__ import annotations

import json
import socket
import ipaddress
import functools
from html import escape as html_escape
from typing import Optional
from urllib.parse import quote

import httpx
from fastapi import HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from . import gitinfo, registry


def on_wire(path: str) -> str:
    """A proxied path as it goes on to the service. The route hands it over decoded, so a `#`, `?` or `%`
    in it (a note titled "이슈 #43") would cut it short or be read as a query: put back as %23, %3F, %25."""
    return quote(path, safe="/:@!$&'()*+,;=~")


def login_redirect_or_401(request: Request) -> HTTPException:
    """Unauthenticated request hit a gated proxy. A browser *navigating* to a page
    (GET + Accept: text/html) is bounced to the portal login with ?next= back to
    the original URL — this is what makes home-screen PWAs work, whose isolated
    webview has no portal cookie on first launch. Non-HTML callers (fetch/API)
    keep the plain 401 JSON. A WebSocket has no `.method` at all, so it also takes
    the plain 401 — which the ws handler turns into a 1008 close."""
    if getattr(request, "method", None) == "GET" and "text/html" in request.headers.get("accept", ""):
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return HTTPException(302, headers={"Location": f"/projects?next={quote(target, safe='')}"})
    return HTTPException(401, "로그인이 필요합니다.")

# Hop-by-hop headers must not be forwarded across a proxy (RFC 7230 §6.1).
_HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade",
}
# Methods that carry a request body worth streaming upstream.
_BODY_METHODS = {"POST", "PUT", "PATCH"}

# One pooled client for all proxied traffic. read=None so SSE, long downloads and
# slow simulation streams aren't cut mid-flight; a short connect timeout still
# fails fast when a backend is down. A client disconnect cancels the response
# generator, which closes the upstream connection — the real backstop against a
# wedged backend (far cheaper now than a held threadpool thread).
_client: Optional[httpx.AsyncClient] = None


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=None, write=None, pool=10.0),
            follow_redirects=False,
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
        )
    return _client


async def close_client() -> None:
    """Close the shared client on shutdown (wired from main.py)."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def service_facts(name: str, manifest: dict, project: str = "") -> dict:
    """What a service cannot know about itself, because the portal owns it: the
    colour and icon on its card, the label it is shown under, and which project
    it was opened for. Kept small on purpose — it is injected into every HTML
    response the proxy touches."""
    return {
        "name": name,
        "label": manifest.get("label") or name,
        "color": manifest.get("color") or "",
        "icon": manifest.get("icon") or "",
        "project": project,
        # Which portal and which build of it: a record address copied from a
        # page opened as localhost still says where it is from (racklist pathline).
        "host": gitinfo.hostname(),
        "version": gitinfo.portal_version() or "",
    }


# Bright or dark (the account's, kept in this origin's localStorage `lilak.theme`
# by the cover) on <html> before anything is drawn: a page that waited for its
# own script to say so was drawn once in the other theme first. The rack reads
# `data-lilak-theme="dark"`, NEON `data-neon-theme="bright"` (no attribute is
# its dark); a page with neither theme reads neither. ("neon.theme" was NEON's
# own key before the two shared one.) The cover also keeps a frame hidden until
# its page has loaded (SidebarPortal `loaded`).
THEME_JS = ("try{var d=document.documentElement,t=localStorage.getItem('lilak.theme')"
            "||localStorage.getItem('neon.theme');"
            "if(t==='dark')d.dataset.lilakTheme='dark';else d.dataset.neonTheme='bright'}catch(e){}")


def inject_base(html: bytes, base_path: str, service: Optional[dict] = None) -> bytes:
    """Make a self-UI service work under a `<base_path>/` prefix: inject a
    `<base href>` (so relative assets resolve under the prefix) + `__PORTAL_BASE__`
    (so a base-path-aware app routes its API/router through the proxy). See
    AI_SERVICE_GUIDE Q5.

    `service` rides along as `__PORTAL_SERVICE__`: the few things a service
    cannot know about itself because the PORTAL owns them — the colour on its
    card, its label. A service that paints its own nameplate with it matches the
    icon the user just pressed, without the colour being written down twice."""
    # Escaped for where each lands: an attribute, and JSON inside <script>
    # (where "</script>" in a label would end the script early).
    js = lambda v: json.dumps(v, ensure_ascii=False).replace("<", "\\u003c")
    extra = f'window.__PORTAL_SERVICE__={js(service)};' if service else ''
    inject = (f'<base href="{html_escape(base_path, quote=True)}/">'
              f'<script>window.__PORTAL_BASE__={js(base_path)};{extra}{THEME_JS}</script>').encode()
    low = html.lower()
    i = low.find(b"<head>")
    if i != -1:
        at = i + len(b"<head>")
        return html[:at] + inject + html[at:]
    i = low.find(b"<head")            # <head ...>
    if i != -1:
        end = low.find(b">", i)
        if end != -1:
            return html[:end + 1] + inject + html[end + 1:]
    return inject + html              # no <head> → prepend


def _copy_headers(upstream: httpx.Response, *, body_rewritten: bool):
    """Return (headers_dict, set_cookies) to relay downstream. Drops hop-by-hop,
    content-length (Starlette re-frames), and content-type (passed via media_type).
    When we rewrote the body (HTML injection) we also drop content-encoding, since
    `aread()` handed us the DECODED bytes. Set-Cookie is returned separately so
    multiple cookies survive (a dict would collapse them)."""
    headers: dict[str, str] = {}
    set_cookies: list[str] = []
    for k, v in upstream.headers.multi_items():
        kl = k.lower()
        if kl in _HOP_BY_HOP or kl in ("content-length", "content-type"):
            continue
        if kl == "set-cookie":
            # A service may set its own cookies, never the portal's session one.
            if v.lstrip().lower().startswith("lilak_portal_token="):
                continue
            set_cookies.append(v)
            continue
        if body_rewritten and kl == "content-encoding":
            continue
        headers[k] = v
    return headers, set_cookies


def _error_response(exc: Exception) -> Response:
    return Response(
        content=json.dumps({"detail": f"proxy error: {type(exc).__name__}"}).encode(),
        status_code=502,
        media_type="application/json",
    )



@functools.lru_cache(maxsize=256)
def _local_ip(ip: str) -> bool:
    """`ip` is one of this machine's own addresses: loopback, or one a socket can be bound to here."""
    try:
        a = ipaddress.ip_address(ip)
        if a.is_loopback:
            return True
        with socket.socket(socket.AF_INET6 if a.version == 6 else socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((ip, 0))
        return True
    except (ValueError, OSError):
        return False


def same_host(request) -> bool:
    """The browser runs on the portal's own machine: the peer is this machine's address and no proxy
    stood between (no x-forwarded-for / forwarded / x-real-ip). Sent on as `x-lilak-same-host: 1` or `0`, always
    (note hides and refuses "open folder" on 0); the routers forward a whitelist, so a browser cannot
    send this header itself. A server opened on itself by its own address counts; another machine opening it does not."""
    h = request.headers
    if "x-forwarded-for" in h or "forwarded" in h or "x-real-ip" in h:
        return False
    peer = request.client.host if request.client else ""
    return bool(peer) and _local_ip(peer)

async def stream_proxy(
    request: Request,
    target: str,
    fwd_headers: dict,
    *,
    html_base: Optional[str] = None,
    service: Optional[dict] = None,
) -> Response:
    """Proxy `request` to `target`, streaming both directions.

    `fwd_headers` is the caller-curated header set (the routers decide auth
    forwarding). `html_base`, when given, enables `<base>` injection for an HTML
    response under that prefix (e.g. "/p/elog") — the only buffered path.
    """
    client = get_client()
    method = request.method
    content = request.stream() if method in _BODY_METHODS else None
    req = client.build_request(method, target, headers=fwd_headers, content=content)
    try:
        upstream = await client.send(req, stream=True)
    except Exception as exc:                       # ConnectError/timeout/DNS/…
        return _error_response(exc)

    ctype = upstream.headers.get("content-type", "application/octet-stream")

    # Self-UI HTML needs <base> injection → buffer (small) then rewrite.
    if html_base is not None and "text/html" in ctype.lower() and upstream.status_code < 400:
        try:
            body = await upstream.aread()
        except Exception as exc:
            await upstream.aclose()
            return _error_response(exc)
        finally:
            await upstream.aclose()
        # Only here: this reads every manifest, and most responses are not a page.
        # `links`: where a link to each service points (its main project, or this
        # project's share set's); `share`: the set itself, whose tags it reads; `linkset`:
        # share and the members that take links but no tags. A page of those gets it too.
        if service and service.get("project"):
            share = registry.share_for(service["name"], service["project"])
            links = {**registry.link_projects(), **share}
            service = {**service, "linkset": registry.linkset_for(service["name"], service["project"])}
            if service["name"] in links:
                service = {**service, "links": links, "share": share,
                           "shareName": registry.share_name_for(service["name"], service["project"])}
        body = inject_base(body, html_base, service)
        headers, set_cookies = _copy_headers(upstream, body_rewritten=True)
        resp = Response(content=body, status_code=upstream.status_code,
                        headers=headers, media_type=ctype)
        for c in set_cookies:
            resp.headers.append("set-cookie", c)
        return resp

    # Everything else streams straight through as raw bytes (content-encoding and
    # framing preserved). aclose() runs when the generator is exhausted OR when
    # the client disconnects and Starlette cancels it.
    headers, set_cookies = _copy_headers(upstream, body_rewritten=False)

    async def body_iter():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()

    resp = StreamingResponse(body_iter(), status_code=upstream.status_code,
                             headers=headers, media_type=ctype)
    for c in set_cookies:
        resp.headers.append("set-cookie", c)
    return resp


def portal_cookie(request):
    """The `lilak_portal_token` cookie — unless the request came from a sandboxed page (a webpages
    page is an opaque origin: `Origin: null`, `Sec-Fetch-Site: cross-site`). Such a page must not act
    as the person through a cookie the browser attached on its own (a POST to a service's API)."""
    h = request.headers
    # A link followed from another site (an email) is a cross-site NAVIGATION and keeps the cookie.
    if h.get("origin") == "null" or (h.get("sec-fetch-site") == "cross-site" and h.get("sec-fetch-mode") != "navigate"):
        return None
    return request.cookies.get("lilak_portal_token")


def cookie_bearer(request, accepts_portal: bool):
    """The credential a service sees when the browser sent no Authorization.

    A page the portal serves calls its own API with the header, but an `<img>`,
    an `<a download>` and a top-level navigation carry nothing except the
    `lilak_portal_token` cookie — so a service that already accepts the portal
    token (SSO) gets that same token handed on as a bearer, and nothing else of
    the cookie jar travels with it. Without this an embedded picture is a 401
    on a page the user is plainly signed in to.
    """
    if not accepts_portal or request.headers.get("authorization"):
        return None
    token = portal_cookie(request)
    return f"Bearer {token}" if token else None
