"""
Service lifecycle — `/api/projects*` (kept name-compatible with the elog portal
frontend). Generic over kind/mode via the manifest + adapter; export/import move
a service's whole data dir as one zip.
"""
from __future__ import annotations

import sys
import io
import shutil
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from sqlalchemy.orm import Session

from .. import config, content, models, permissions, prefs, registry, rooms
from ..adapters import get_adapter
from ..adapters.base import NoFreePort
from ..db import get_db
from ..sync_merge import this_computer_only
from ..deps import require_portal_admin, require_portal_user

router = APIRouter(tags=["services-lifecycle"])


def raw_service(name: str) -> dict:
    """One service's launcher-level view: status (via its adapter) + cosmetics."""
    manifest = registry.read_manifest(name)
    adapter = get_adapter(manifest)
    st = adapter.status(name, manifest)
    caps = manifest.get("capabilities") or {}
    return {
        "name": name,
        "label": manifest.get("label"),     # optional display name (id stays the URL key)
        "labels": manifest.get("labels"),   # {lang: name}, where a language has its own
        "kind": manifest.get("kind"),
        "mode": manifest.get("mode"),
        "running": st.get("running", False),
        "port": st.get("port"),
        "url": st.get("url"),
        "icon": manifest.get("icon"),
        "color": manifest.get("color"),
        "multi_project": bool(caps.get("multi_project")),
        # A multi-project service can nominate ONE project as its entrance: the
        # cover then opens that project straight from the card, with no list in
        # between. The projects are all still there in manage mode — this says
        # which one a press means, not that the others are gone.
        "entry_project": manifest.get("entry_project") or "",
        # How the cover opens it: "panel" (inside the portal, in an iframe) or
        # "window" (its own tab). Panel unless the manifest asks for a window:
        # every service here, one project or many, sits in the panel well.
        "open": manifest.get("open") or "panel",
        # Shown on the sidebar card as `(4)`. A directory count, not list_projects():
        # that also probes each project's port, which is far too much for a label.
        "projects_count": (
            sum(1 for d in (config.DATA_ROOT / name / "projects").iterdir() if d.is_dir())
            if caps.get("multi_project") and (config.DATA_ROOT / name / "projects").is_dir()
            else None),
        "import_export": bool(caps.get("import_export")),
        # Keeps to one project (mail): the screens offer no "new project".
        "single_project": bool(caps.get("single_project")) and not caps.get("set_whole"),
        "rooms": bool(caps.get("owner_rooms")),      # its projects are chat rooms: which groups show one is said in the room
        # Shares its tags (GET /api/tags on `link_project`) with the services of
        # its group: true = the manager bundle (rack services, note), a name
        # ("log") = that bundle's own set.
        "tags": caps.get("tags") or False,
        # Has a number for its icon (GET /api/badge on `link_project`).
        "badge": caps.get("badge") or False,
        # Where that number is asked: the link project, or the entry one of a service that links none (mail).
        "badge_project": (registry.link_project(name, manifest) or manifest.get("entry_project") or "") if caps.get("badge") else "",
        # The one project the other services see of it (registry.link_project).
        "link_project": registry.link_project(name, manifest),
        # Which look its mark is framed in, and its list in the account menu: the manifest says
        # it (neon, dock, rack); a racklist service is rack without saying so; "" is plain.
        "look": manifest.get("look") or ("rack" if manifest.get("kind") == "rack" or caps.get("tags") else ""),
        "order": manifest.get("order", 1000),      # admin-set display order (manage mode)
        "autostart": bool(manifest.get("autostart")),   # portal brings it up on ITS start
        # Answers GET /api/live with a few compact numbers for the cover's live mode.
        "live": bool(manifest.get("live")),
        # Taken off this portal's cover in manage mode (data/_portal/home.json).
        "hidden": name in _hidden_services(),
        "live_hidden": name in _live_hidden(),
        "live_public": name in _live_public(),
    }


def _hidden_services() -> set[str]:
    from .home import hidden_services
    return hidden_services()


def _live_public() -> set[str]:
    from .home import live_public
    return live_public()


def _live_hidden() -> set[str]:
    from .home import live_hidden
    return live_hidden()


def list_raw_services() -> list[dict]:
    # Sort by the admin-set order (manage mode), then name for stability.
    out = []
    for n in registry.list_service_names():
        try:
            out.append(raw_service(n))
        except ValueError as e:
            # One bad manifest must not empty the whole cover: a `mode` this running portal does not
            # know (installed from newer files before a restart — atomx, 2026-12-22) leaves that one out.
            print(f"[services] skipped {n}: {e}", file=sys.stderr, flush=True)
    return sorted(out, key=lambda s: (s.get("order", 1000), s["name"]))


@router.get("/api/projects")
def api_projects(user=Depends(require_portal_user), db: Session = Depends(get_db)):
    # Which project a card opens straight away is each account's own choice
    # (prefs.entry), falling back to the service's default entrance.
    rows = list_raw_services()
    if not permissions.is_admin(user):
        # Only what /api/services shows this user — not hidden or admin-only ones.
        from .services import list_services
        seen = {s["name"] for s in list_services(user, db)}
        rows = [r for r in rows if r["name"] in seen]
    return prefs.with_entries(user, rows, db)


def entry_labels(rows: list[dict], user=None) -> list[dict]:
    """A service card this account set to open one project directly (its own
    "open directly", prefs.entry) is named after that project, the way a project
    card is; the service's own name moves to `service_label`. The service's
    default main project (manifest entry_project) does not rename the card."""
    from .. import prefs, project_runtime as pr
    mine = (prefs.get(user).get("entry") or {}) if user is not None else {}
    for r in rows:
        proj = mine.get(r["name"]) if r.get("multi_project") and not r.get("project_card") else ""
        if not proj:
            continue
        p = next((x for x in pr.list_projects(r["name"]) if x["name"] == proj), None)
        if p:
            # split_cards may have named a set's card after its project already: the service's own name
            # is then in service_label, not label (else "Unify names" appends the set again and again).
            r.update(label=p["label"] or p["name"], labels=None,
                     service_label=r.get("service_label") or r.get("label"),
                     service_labels=r.get("service_labels") if r.get("service_label") else r.get("labels"))
    return rows


def split_cards(rows: list[dict], user, db: Session) -> list[dict]:
    """A service set to one card per project becomes that many cards: the same
    service, each opening its own project (`entry_project`), named after it."""
    from .home import split_cards as split_names
    from .. import project_runtime as pr
    split = split_names()
    from .home import _read as _home
    by_set, sets = set(_home().get("hidden_by_set") or []), registry.share_sets()[0]
    from .service_groups import _read as _groups
    in_set_groups = {k for g in _groups().get("groups") or [] if g.get("share_set") for k in g.get("members") or []}
    out: list[dict] = []
    for r in rows:
        ps = pr.list_projects(r["name"]) if r["name"] in split and r["multi_project"] else []
        if not permissions.is_admin(user):
            ps = [p for p in ps if permissions.can_enter_project(db, user, r["name"], p["name"])]
        if not ps:
            # A whole-service card in a set's group is that set's project: named after it, as the
            # split cards beside it are ("notes (spirit)", not "jobboard"). Only in that group, and
            # only when the project has a name of its own: else the service's names, every language.
            proj = next((st["members"][r["name"]] for st in sets if (st.get("members") or {}).get(r["name"])), None)
            own = pr.get_label(r["name"], proj) if proj and r["name"] in in_set_groups else None
            if own:
                r = {**r, "label": own, "labels": None, "service_label": r["label"], "service_labels": r["labels"]}
            out.append(r)
            continue
        if r.get("hidden") and r["name"] in by_set:
            # Hidden because it joined a set: that is the set's project; its other projects stay on the cover.
            from .project_mgmt import set_hidden
            ps = [{**p, "shown": not any((st.get("members") or {}).get(r["name"]) == p["name"] and r["name"] in set_hidden(st)
                                         for st in sets)} for p in ps]
        elif r.get("hidden") and rooms.has_rooms(r["name"]):
            ps = [{**p, "shown": f"{r['name']}/{p['name']}" in in_set_groups} for p in ps]   # a room put in a group is opened from there
        static = r.get("mode") == "static"           # webpages: each page's card shows its number
        if static:
            from .webpages import page_number
        out += [{**r, **({"hidden": False} if p.get("shown") else {}),
                 **({"icon": f"box:{page_number(r['name'], p['name'])}"} if static else {}),
                 "project_card": p["name"], "entry_project": p["name"], "running": p["running"],
                 "label": p["label"] or p["name"], "labels": None,
                 "service_label": r["label"], "service_labels": r["labels"]} for p in ps]
    return out


@router.get("/api/public-services")
def api_public_services(db: Session = Depends(get_db)):
    """The services a visitor may see BEFORE signing in — the signed-out cover
    lists these beside the login card.

    No auth on purpose, so it carries the bare minimum: a name, what it is
    called, its mark. Nothing here says who may enter or how to reach it, and a
    service is only in this list because an admin set its visibility to PUBLIC
    — the default is PROTECTED, so an untouched portal returns [].
    """
    public = {s.name for s in db.query(models.Service)
              .filter(models.Service.visibility == models.VIS_PUBLIC).all()}
    if not public:
        return []
    return [{k: s.get(k) for k in ("name", "label", "labels", "icon", "color", "kind",
                                   "multi_project", "open", "order", "look")}
            for s in list_raw_services() if s["name"] in public]


# ── the live wall for visitors (signed out) ───────────────────────────────────
_PUBLIC_LIVE_CACHE: dict = {}


def _public_live_names() -> list[dict]:
    from .home import hidden_services
    out = []
    for s in list_raw_services():
        if s.get("live") and s.get("live_public") and not s.get("live_hidden") and s["name"] not in hidden_services():
            out.append(s)
    return out


@router.get("/api/public-live")
def api_public_live():
    """The cards a visitor's live wall shows: only services a manager opened
    to the signed-out wall (Manage → the service → Live wall). Name and mark,
    nothing about who may enter."""
    return [{k: s.get(k) for k in ("name", "label", "icon", "color", "multi_project", "look")} | {"live": True, "public_live": True}
            for s in _public_live_names()]


@router.get("/api/public-live/{name}")
def api_public_live_one(name: str):
    """That service's live numbers, fetched by the portal on the visitor's
    behalf — the same `/api/live` answer a signed-in wall gets, for what is
    already running (nothing is started for an anonymous viewer). Cached a
    few seconds so a wall left open on many screens costs one request."""
    import json as _json
    import time
    import urllib.request
    if name not in {s["name"] for s in _public_live_names()}:
        raise HTTPException(404, "공개된 라이브가 아닙니다.")
    hit = _PUBLIC_LIVE_CACHE.get(name)
    if hit and time.time() - hit[0] < 3:
        return hit[1]
    manifest = registry.read_manifest(name)
    adapter = get_adapter(manifest)

    def ask(base, headers=None):
        req = urllib.request.Request(f"{base.rstrip('/')}/api/live", headers=headers or {})
        with urllib.request.urlopen(req, timeout=5) as r:
            return _json.loads(r.read())
    items, note, layout = [], None, None
    if (manifest.get("capabilities") or {}).get("multi_project"):
        from .. import project_runtime as pr
        for p in pr.list_projects(name):
            if not p.get("port"):
                continue
            try:
                d = ask(f"http://127.0.0.1:{p['port']}")
                items += [{**it, "label": f"{p['name']} · {it.get('label', '')}"} for it in d.get("items") or []]
            except Exception:                    # noqa: BLE001 — a project with nothing to say
                pass
    else:
        if not adapter.status(name, manifest).get("running"):
            out = {"items": [], "note": None}
            _PUBLIC_LIVE_CACHE[name] = (time.time(), out)
            return out
        try:
            d = ask(adapter.target_base(name, manifest), adapter.proxy_headers(manifest))
            items, note, layout = d.get("items") or [], d.get("note"), d.get("layout")
        except Exception:                        # noqa: BLE001
            pass
    out = {"items": items, "note": note, "layout": layout}
    _PUBLIC_LIVE_CACHE[name] = (time.time(), out)
    return out


class NewProject(BaseModel):
    name: str
    kind: str = "elog"
    icon: str | None = None
    color: str | None = None


@router.post("/api/projects", status_code=201)
def api_create(body: NewProject, _admin=Depends(require_portal_admin)):
    name = body.name.strip()
    if not registry.valid_name(name):
        raise HTTPException(400, "영문자·숫자·_·- 만 가능합니다 (1~64자)")
    sdir = registry.service_dir(name)
    if sdir.exists():
        raise HTTPException(409, f"'{name}' 이미 존재합니다")
    sdir.mkdir(parents=True)
    (sdir / "uploads").mkdir(exist_ok=True)
    manifest = registry.default_manifest(body.kind)
    manifest["icon"] = body.icon
    manifest["color"] = body.color
    registry.write_manifest(name, manifest)
    return {"name": name, "kind": body.kind, "icon": body.icon, "color": body.color}



def _require_enter(db: Session, user: models.User, name: str) -> None:
    """403 unless the caller may enter this service (project="" = whole service).

    Deliberately NOT admin-only. A permitted user can already cause a start just
    by opening `/p/<name>/` — the proxy's target_base boots an idle service on
    demand and gates only on this same permission — so requiring `manager` here
    made the button fail for exactly the people the proxy lets through, and made a
    single service behave unlike a project (project_mgmt.start_project has always
    used this check).
    """
    if not permissions.can_enter_project(db, user, name, ""):
        if not permissions.verification_current(user):
            raise HTTPException(403, "이메일 재인증이 필요합니다 (연 1회). 인증 후 입장할 수 있습니다.")
        raise HTTPException(403, "이 서비스에 대한 권한이 없습니다.")


@router.post("/api/projects/{name}/start")
def api_start(name: str, user: models.User = Depends(require_portal_user),
              db: Session = Depends(get_db)):
    if not registry.valid_name(name):
        raise HTTPException(400, "잘못된 서비스 이름")
    if not registry.service_dir(name).exists():
        raise HTTPException(404, f"'{name}' 없음")
    _require_enter(db, user, name)
    manifest = registry.read_manifest(name)
    if (manifest.get("capabilities") or {}).get("multi_project"):
        # Started one project at a time (/api/services/<svc>/projects/<proj>/start); never as itself.
        raise HTTPException(400, f"'{name}' 는 프로젝트를 골라 시작합니다.")
    try:
        st = get_adapter(manifest).start(name, manifest)
    except NoFreePort:
        raise                                    # main.py says it, as a 503
    except (FileNotFoundError, RuntimeError) as e:
        raise HTTPException(500, str(e))
    return {"name": name, **st}


@router.post("/api/projects/{name}/stop")
def api_stop(name: str, user: models.User = Depends(require_portal_user),
             db: Session = Depends(get_db)):
    # Same rule as start, and the same rule a project's stop already uses.
    if not registry.valid_name(name):
        raise HTTPException(400, "잘못된 서비스 이름")
    if not registry.service_dir(name).exists():
        raise HTTPException(404, f"'{name}' 없음")
    _require_enter(db, user, name)
    manifest = registry.read_manifest(name)
    return get_adapter(manifest).stop(name, manifest)


@router.delete("/api/projects/{name}")
def api_delete(name: str, _admin=Depends(require_portal_admin)):
    if not registry.valid_name(name):
        raise HTTPException(400, "잘못된 서비스 이름")
    sdir = registry.service_dir(name)
    if not sdir.exists():
        raise HTTPException(404, f"'{name}' 없음")
    manifest = registry.read_manifest(name)
    try:                                  # stop a managed service before removal
        get_adapter(manifest).stop(name, manifest)
    except Exception:
        pass
    content.remove(name)
    registry.tombstone(name)                 # keep it deleted across redeploys
    return {"deleted": name}


# ── Export / Import — the whole data dir as one .zip ──────────────────────────
@router.get("/api/projects/{name}/export")
def api_export(name: str, admin=Depends(require_portal_admin)):
    if not registry.valid_name(name):
        raise HTTPException(400, "잘못된 서비스 이름")
    sdir = registry.service_dir(name)
    if not sdir.exists():
        raise HTTPException(404, f"'{name}' 없음")
    buf = io.BytesIO()
    root = sdir / "projects"                    # another account's own projects stay out of a manager's zip
    shut = {d.name for d in root.iterdir() if not permissions.owner_allows(admin, name, d.name)} if root.is_dir() else set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        # projects/ may be a link to the content folder (content.py), which rglob does not enter
        for f in sorted([*sdir.rglob("*"), *((sdir / "projects").rglob("*") if (sdir / "projects").is_symlink() else ())]):
            # .port is runtime-only; a sensitive bundle stays on this computer (sync_merge.SECURE)
            at = f.relative_to(sdir).parts
            if at[0] == "projects" and len(at) > 1 and at[1] in shut:
                continue
            if f.is_file() and f.name != ".port" and not {".run", "links", ".folders"} & set(f.relative_to(sdir).parts[:1]) and not this_computer_only(f.relative_to(sdir).as_posix()):
                z.write(f, f.relative_to(sdir))
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
    )


@router.post("/api/projects/import", status_code=201)
async def api_import(file: UploadFile = File(...), name: str | None = Form(None),
                     _admin=Depends(require_portal_admin)):
    raw = await file.read()
    proj_name = (name or Path(file.filename or "imported").stem).strip()
    if not registry.valid_name(proj_name):
        raise HTTPException(400, "이름은 영문자·숫자·_·- 만 가능합니다 (1~64자)")
    sdir = registry.service_dir(proj_name)
    if sdir.exists():
        raise HTTPException(409, f"'{proj_name}' 이미 존재합니다")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise HTTPException(400, "올바른 .zip 파일이 아닙니다")
    sdir.mkdir(parents=True)
    root = sdir.resolve()
    for member in zf.namelist():
        dest = (sdir / member).resolve()
        if not dest.is_relative_to(root):            # zip-slip guard
            continue
        if member.endswith("/"):
            dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(member))
    (sdir / "uploads").mkdir(exist_ok=True)
    (sdir / ".port").unlink(missing_ok=True)        # never import a stale port
    content.take(proj_name)
    registry.clear_tombstone(proj_name)             # re-importing un-deletes the name
    return {"name": proj_name}
