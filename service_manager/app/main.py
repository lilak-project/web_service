"""
Service Manager — the generalized LILAK portal.

Central accounts + a kind-agnostic service registry (manifest + adapters) + a
stable reverse-proxy entry point, serving a cover UI. Routes are registered most-
specific first so the catch-all SPA/static handler never shadows the API.
"""
from __future__ import annotations

from pathlib import Path

import json
import html as _html

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from . import config, content, project_runtime, registry
from . import autostart, idle
from .adapters.base import NoFreePort
from .routers import service_groups  # noqa: E402
from .routers import accounts, agent, auth, autotasks as auto_router, captures, chat, dashboard, passkeys, help as help_router, home, iconlab, inbox, issues, links, mcp, project_mgmt, projects, proxy, reach, reports, scaffold, services, store, sync as sync_router, syncmap, system, webpages

config.ensure_dirs()

app = FastAPI(title="LILAK Service Manager")
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])
# The cover UI ships a ~1.7 MB JS bundle; served raw it dominates first paint over
# the network (localhost hides it). gzip cuts it to ~460 KB. minimum_size skips
# tiny JSON so we only pay compression on payloads where it wins.
app.add_middleware(GZipMiddleware, minimum_size=1024)


# Compat with the elog React app, which addresses the portal as `/launcher/api/*`
# and `/launcher/p/<name>/*` (Vite strips the prefix in dev). Strip it here so the
# same calls resolve to our own `/api/*` and `/p/*` routes.
@app.middleware("http")
async def _strip_launcher_prefix(request: Request, call_next):
    p = request.scope.get("path", "")
    if p == "/launcher" or p.startswith("/launcher/"):
        new = p[len("/launcher"):] or "/"
        request.scope["path"] = new
        request.scope["raw_path"] = new.encode("utf-8")
        p = new
    # Services renamed 2026-11-21 (scripts/rename-services.py): a bookmark or a
    # link written before goes on to the same page under the new name (once this portal's data has moved).
    parts = p.split("/", 3)
    if len(parts) > 2 and parts[1] in ("p", "pp") and parts[2] in RENAMED and not registry.manifest_path(parts[2]).exists():
        old, parts[2] = parts[2], RENAMED[parts[2]]
        proj, *rest = (parts[3] if len(parts) > 3 else "").split("/", 1)
        if parts[1] == "pp" and (old, proj) in RENAMED_PROJECTS and not (registry.service_dir(parts[2]) / "projects" / proj).is_dir():
            parts[3] = "/".join([RENAMED_PROJECTS[old, proj], *rest])
        q = request.url.query
        return RedirectResponse("/".join(parts) + (f"?{q}" if q else ""), status_code=307)
    return await call_next(request)


RENAMED = {"academic_activities": "activities", "author_manager": "authors", "asset_manager2": "inventory",
           "logbook": "runboard",      # 2026-12-14
           "reports": "paperwork"}   # 2026-12-23
RENAMED_PROJECTS = {("reports", "reports"): "paperwork"}   # its project of the same name went with it


# A browser NAVIGATING into a proxied service (/p, /pp) that errors used to get a
# bare JSON body — which standalone PWAs render as an unstyled (and, without a
# charset, mojibake) dead end. Serve a tiny UTF-8 HTML page with a retry button
# instead; API/fetch callers and auth redirects (3xx with Location) keep the
# default JSON behaviour.
@app.exception_handler(HTTPException)
async def _proxy_error_page(request: Request, exc: HTTPException):
    path = request.scope.get("path", "")
    wants_page = (
        request.method == "GET"
        and (path.startswith("/p/") or path.startswith("/pp/"))
        and "text/html" in request.headers.get("accept", "")
        and not (exc.headers or {}).get("Location")
    )
    if not wants_page:
        return await http_exception_handler(request, exc)
    msg = _html.escape(str(exc.detail or "요청을 처리할 수 없습니다."))
    body = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LILAK</title></head>
<body style="margin:0;display:grid;place-items:center;height:100dvh;background:#f5f7f8;
  font-family:ui-sans-serif,system-ui,sans-serif;color:#182026">
<div style="text-align:center;padding:24px;max-width:420px">
  <p style="font-size:15px;line-height:1.5">{msg}</p>
  <p style="display:flex;gap:8px;justify-content:center">
    <a href="javascript:location.reload()" style="padding:10px 18px;border-radius:8px;
      background:#3d5a80;color:#fff;text-decoration:none">다시 시도</a>
    <a href="/projects" style="padding:10px 18px;border-radius:8px;
      border:1px solid #3d5a80;color:#3d5a80;text-decoration:none">포털로</a>
  </p>
</div></body></html>"""
    return HTMLResponse(body, status_code=exc.status_code)


@app.exception_handler(NoFreePort)
@app.exception_handler(content.Gone)
async def _no_free_port(conn, exc: RuntimeError):
    """No port to start a service on, or no content folder: said, with what happens next, instead of a bare 500."""
    if conn.scope["type"] == "websocket":
        return await conn.close(code=1013)        # try again later
    return await _proxy_error_page(conn, HTTPException(503, str(exc)))


# Order matters: auth + specific service routes, then lifecycle, then proxy.
app.include_router(auth.router)
app.include_router(passkeys.router)         # /api/auth/passkey* (Touch ID / Face ID sign-in)
app.include_router(chat.router)             # /api/chat/* (speech bubbles over the cover)
app.include_router(help_router.router)      # /api/help* (guides and release notes, read-only)
app.include_router(syncmap.router)          # /api/admin/sync-map + /api/sync-map (servers and what links them)
app.include_router(dashboard.router)        # /api/dashboard/mcp (Home's dashboard, read-only)
app.include_router(agent.router)            # /api/agent/* (AI keys + platform agent runs)
app.include_router(accounts.router)
app.include_router(services.router)
app.include_router(scaffold.router)        # /api/admin/services/scaffold (+ job status)
app.include_router(store.router)           # /api/admin/store (catalog install + portal build)
app.include_router(sync_router.router)      # /api/sync + /api/admin/services/{svc}/sync
app.include_router(links.router)          # /api/links + /api/admin/links (home bookmark card)
app.include_router(home.router)            # /api/admin/home (builtin overrides + card order)
app.include_router(service_groups.router)  # /api/service-groups (+ admin: home cover groups)
app.include_router(iconlab.router)
app.include_router(reports.router)         # /api/reports + /api/admin/reports (feedback)
app.include_router(issues.router)          # /api/github/webhook + /api/issues/* (reports ↔ GitHub / main portal)
app.include_router(inbox.router)           # /api/inbox/sources (the caller's inbox projects, for the cover)
app.include_router(captures.router)        # /api/captures (screen captures, each its sender's alone)
app.include_router(reach.router)           # /api/reach/check + /api/admin/reach (host paths a service may use)
app.include_router(auto_router.router)     # /api/admin/auto + /api/auto/check (what runs by itself: pause it)
app.include_router(system.router)          # /api/admin/system/ports (managed-service port window)
app.include_router(project_mgmt.router)   # /api/services/{svc}/projects… + /pp/…
app.include_router(webpages.router)       # /pg/<ticket>/… (a static page, sandboxed) + its uploads
app.include_router(projects.router)
app.include_router(proxy.router)
app.include_router(mcp.router)              # /mcp (Claude's tools, its own tokens)


@app.on_event("startup")
async def _security_preflight():
    """Log a loud checklist of dev-only settings still active, so an operator who
    exposes the portal publicly sees exactly what to lock down (see DEPLOYMENT.md).
    Warnings only — never blocks startup — but makes an insecure deploy impossible
    to miss in the logs."""
    warns = []
    # Where the signing key came from is worth saying out loud every start: a
    # service that silently disagreed with the portal about it once cost a day of
    # "the password is wrong" with nothing in any log to show for it.
    print(f"[SECURITY] JWT signing key source: {config.SECRET_KEY_SOURCE}", flush=True)
    if config.SECRET_KEY_SOURCE.startswith("generated:"):
        warns.append(
            f"A new JWT signing key was generated at {config.SECRET_KEY_FILE}. "
            "Every existing session is now invalid. Back this file up with the data root.")
    if config.EMAIL_VERIFY_DEV_ECHO:
        warns.append("EMAIL_VERIFY_DEV_ECHO is ON — verification codes / reset passwords are returned in HTTP responses. Do not expose publicly.")
    if config.CORS_ORIGINS == ["*"]:
        warns.append("CORS is open to any origin (*). Set PORTAL_ALLOWED_ORIGINS for production.")
    if config.AUTO_ADMIN:
        warns.append("PORTAL_AUTO_ADMIN is ON — anyone at THIS machine opens the portal as admin with no password "
                      "(requests through a proxy or from other hosts still sign in).")
    if not config.BASE_URL.startswith("https://"):
        warns.append(f"PORTAL_BASE_URL is not https ({config.BASE_URL}). Serve the portal over TLS in production.")
    # Start the cross-portal sync poller (no-op unless a service is a 'sub' with an
    # interval set).
    sync_router.start_scheduler()
    # Twice a day, empty notes are put to their owner in the inbox (app/tidy.py).
    from . import tidy
    tidy.start_scheduler(app)
    # Once a day, the chat rooms that ask for it are put into notes (app/room_tidy.py).
    from . import room_tidy
    room_tidy.start_scheduler()
    # Portal issues ↔ GitHub (main) or ↔ the main portal (a paired sub); idle when neither is set.
    issues.start_scheduler()

    # Bring up the services that asked to be running. Spawning them HERE is what
    # puts them in the portal's cgroup — and so under its memory ceiling — instead
    # of wherever whoever opened them first happened to be.
    # Manifests gain what their seeds added since install (a pull updates seeds only).
    try:
        from .routers import store
        store.seed_capabilities()
    except Exception as e:                       # never blocks startup
        print(f"[store] seed capabilities: {e}", flush=True)
    try:                                         # a service newly kept off the cover in sets: once
        from .routers import project_mgmt
        project_mgmt.hide_joined_once()
    except Exception as e:                       # never blocks startup
        print(f"[sets] hide joined once: {e}", flush=True)
    try:                                         # a set's fixed group holds its set's cards only (a card that
        from . import registry                   # slipped in before split_members knew is let go)
        from .routers import service_groups
        if registry.share_sets()[1]:
            service_groups.sync_set_groups()
    except Exception as e:
        print(f"[sets] sync set groups: {e}", flush=True)
    try:                                         # every token goes by one mcp-… name (#50, 2026-12-11): once
        from . import mcp_tokens
        from .db import SessionLocal
        done = config.DATA_ROOT / "_portal" / "mcp-names"
        if not done.exists():
            db = SessionLocal()
            try:
                moved = mcp_tokens.rename_to_mcp(db)
            finally:
                db.close()
            done.write_text(json.dumps(moved, ensure_ascii=False, indent=1), "utf-8")
            print(f"[mcp] token names → mcp-…: {moved}", flush=True)
    except Exception as e:                       # never blocks startup
        print(f"[mcp] rename tokens: {e}", flush=True)
    try:                                         # the open content folder, and run files out of the content
        content.link_all()
        project_runtime.move_run_files()
        if (why := content.fault()):
            print(f"[content] {why}", flush=True)
    except Exception as e:                       # never blocks startup
        print(f"[content] {type(e).__name__}: {e}", flush=True)
    autostart.run()
    idle.run()                                   # stops what nobody used for the set hours, once a manager said yes

    if warns:
        bar = "!" * 72
        print(f"\n{bar}\n[SECURITY] Portal is running with dev-only settings:", flush=True)
        for w in warns:
            print(f"[SECURITY]   • {w}", flush=True)
        print(f"[SECURITY] See service_manager/DEPLOYMENT.md before public deployment.\n{bar}\n", flush=True)


@app.on_event("shutdown")
async def _close_proxy_client():
    """Release the pooled reverse-proxy httpx client (see proxy_util)."""
    from .proxy_util import close_client
    await close_client()


@app.get("/api/health")
def health(request: Request):
    from . import gitinfo, models
    from .db import SessionLocal
    # needs_setup: a portal with no accounts yet — the cover asks for the superuser's
    # password instead of offering sign in / sign up. Piggybacks on the call the
    # frontend already makes at load, so first run costs no extra round trip.
    db = SessionLocal()
    try:
        needs_setup = db.query(models.User).count() == 0
    except Exception:                            # noqa: BLE001 — never fail liveness
        needs_setup = False
    finally:
        db.close()
    return {"ok": True, "service": "service_manager",
            "port": config.PORTAL_PORT, "data_root": str(config.DATA_ROOT),
            "host": gitinfo.hostname(), "version": gitinfo.portal_version(),
            "needs_setup": needs_setup,
            # The cover signs in as admin by itself (PORTAL_AUTO_ADMIN, from this machine only).
            "auto_admin": config.AUTO_ADMIN and auth.is_local(request)}


# Serve the AI integration guide so it's viewable/copyable from the portal UI.
_GUIDES = {
    "service-guide": config.ROOT / "AI_SERVICE_GUIDE.md",
    "service-contract": config.ROOT / "SERVICE_CONTRACT.md",
}


@app.get("/api/guide")
def guide(doc: str = "service-guide"):
    path = _GUIDES.get(doc)
    if not path or not path.is_file():
        return {"doc": doc, "markdown": ""}
    return {"doc": doc, "markdown": path.read_text(encoding="utf-8")}


# ── Cover UI (React SPA) ──────────────────────────────────────────────────────
# Serve the elog React build (the same ProjectsPage cover as :8010/projects) when
# available; otherwise fall back to the bundled minimal cover (app/static). The
# React app addresses us as `/launcher/api/*` (stripped above) — all of which this
# backend implements — so `/projects` renders and talks to us unchanged.
_DIST = config.FRONTEND_DIST if config.FRONTEND_DIST.is_dir() else (Path(__file__).parent / "static")
_INDEX = _DIST / "index.html"
if _DIST.is_dir():
    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path:
            candidate = (_DIST / path).resolve()
            if candidate.is_file() and candidate.is_relative_to(_DIST.resolve()):
                return FileResponse(str(candidate))
        if _INDEX.is_file():
            return FileResponse(str(_INDEX))
        return Response(status_code=404)
