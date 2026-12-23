"""server_admin backend — what the servers in targets.json are doing, read-only.

Who may enter: the portal account named `admin` (SERVER_ADMIN_OWNER). Everyone else, managers
included, gets 403: it shows every account's logins, logs and command lines. (The portal has two
roles, user and manager; "admin" is an account, not a role — as in the mail service.)
Only /api/health and the built page itself are open.
"""
import json
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from lilak_portal_auth import say, signed_in
import sysread
from layout import build_layout_router

app = FastAPI(title="server_admin")

OWNER = os.environ.get("SERVER_ADMIN_OWNER") or "admin"


def owner(me: dict = Depends(signed_in)) -> dict:
    # a token another service asked for on someone's behalf (via) is not that person at the screen
    if me.get("via") or (me.get("role") or "").lower() != "manager" or me.get("username") != OWNER:
        raise HTTPException(403, say(f"{OWNER} 계정만 볼 수 있습니다.", f"Only the {OWNER} account may see this.", me.get("lang")))
    return me


# Configurable tab / menu-bar layout — the SAME source the Settings 탭 and the portal
# Manage UI edit. defaults is this service's code-provided layout (single-panel
# tabs); a tab given rail menu items in the editor renders the kit Rail.
_LAYOUT_DEFAULT = {"tabs": [
    {"id": "load", "icon": "gauge"},
    {"id": "logs", "icon": "logs"},
    {"id": "users", "icon": "users"},
    {"id": "logins", "icon": "plug"},
    {"id": "disk", "icon": "folder"},
    {"id": "k8s", "icon": "hexagon"},
]}
app.include_router(build_layout_router(
    path=sysread.DATA / "layout.json",
    identity=owner, defaults=_LAYOUT_DEFAULT))


@app.get("/api/health")
def health():
    return {"ok": True, "service": "server_admin"}


@app.get("/api/whoami")
def whoami(user: dict = Depends(owner)):
    """Portal identity of the caller."""
    return user


# ── read-only server views (the owner only: logs and accounts are host data) ──
def _target(tid: str) -> dict:
    try:
        return sysread.target(tid)
    except KeyError:
        raise HTTPException(404, f"no target {tid}")


@app.get("/api/targets")
def list_targets(_: dict = Depends(owner)):
    return [{"id": t["id"], "label": t.get("label") or t["id"],
             "where": "ssh " + t["ssh"]["host"] if t.get("ssh") else "local"} for t in sysread.targets()]


@app.get("/api/{tid}/run/{name}")
def run_one(tid: str, name: str, lines: int = 300, path: int = 0, _: dict = Depends(owner)):
    t = _target(tid)
    try:
        r = sysread.run(t, name, {"lines": lines, "path": path})
    except KeyError:
        raise HTTPException(404, f"no command {name}")
    if name == "df":
        r["rows"] = sysread.parse_df(r["out"])
    elif name in ("du", "homes"):
        r["rows"] = sysread.parse_du(r["out"])
    return r


@app.get("/api/{tid}/load")
def load(tid: str, _: dict = Depends(owner)):
    """Running jobs and what the machine uses now (probe.py)."""
    r = sysread.run(_target(tid), "load")
    try:
        return {**json.loads(r["out"]), "ms": r["ms"]}
    except ValueError:
        raise HTTPException(502, r["err"].strip() or "no answer")


@app.get("/api/{tid}/users")
def users(tid: str, _: dict = Depends(owner)):
    t = _target(tid)
    pw, gr = sysread.run(t, "passwd"), sysread.run(t, "group")
    return {"rows": sysread.parse_passwd(pw["out"], gr["out"]), "err": pw["err"] + gr["err"]}


@app.get("/api/{tid}/du_paths")
def du_paths(tid: str, _: dict = Depends(owner)):
    return _target(tid).get("du_paths") or sysread.DEFAULT_DU


# Serve the built frontend (frontend/dist) behind the portal.
DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
