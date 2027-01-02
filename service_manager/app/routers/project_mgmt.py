"""
Project management for multi-project services (model A) + per-project proxy.

Endpoints live under `/api/services/{svc}/projects…`; entering a project goes
through `/pp/{svc}/{proj}/…` (the per-project reverse proxy). A service must be
`capabilities.multi_project` to have projects; import/export needs
`capabilities.import_export`.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from .. import models, permissions, prefs, project_runtime as pr
from .. import forget, idle, ports, registry, room_agent, rooms, security
from ..adapters.base import NoFreePort
from ..db import SessionLocal, get_db
from ..deps import require_portal_admin, require_portal_user
from ..proxy_util import cookie_bearer, login_redirect_or_401, on_wire, same_host, service_facts, stream_proxy

router = APIRouter(tags=["project-management"])


def _require_enter(db: Session, user: models.User, svc: str, proj: str) -> None:
    """403 unless the caller may enter this project (admin, or a current grant)."""
    if not permissions.can_enter_project(db, user, svc, proj):
        if not permissions.verification_current(user):
            raise HTTPException(403, "이메일 재인증이 필요합니다 (연 1회). 인증 후 입장할 수 있습니다.")
        raise HTTPException(403, "이 프로젝트에 대한 권한이 없습니다.")


def _require_not_anothers(user: models.User, svc: str, proj: str) -> None:
    """A manager's own ways into a project's data stop at one that is another account's alone."""
    if not permissions.owner_allows(user, svc, proj):
        raise HTTPException(403, "이 프로젝트에 대한 권한이 없습니다.")


def _require_multi(svc: str) -> dict:
    if not registry.service_dir(svc).exists():
        raise HTTPException(404, f"'{svc}' 서비스 없음")
    manifest = registry.read_manifest(svc)
    caps = manifest.get("capabilities") or {}
    if not caps.get("multi_project"):
        raise HTTPException(400, f"'{svc}' is not a multi-project service")
    return manifest


def _require_import_export(svc: str):
    caps = (registry.read_manifest(svc).get("capabilities") or {})
    if not caps.get("import_export"):
        raise HTTPException(400, f"'{svc}' does not support import/export")


@router.get("/api/services/{svc}/projects")
def list_projects(svc: str, user: models.User = Depends(require_portal_user),
                 db: Session = Depends(get_db)):
    _require_multi(svc)
    admin = permissions.is_admin(user)

    # Visibility guard: a non-admin may list a service's projects only if they can
    # see the service — admin-tier is hidden, private needs some grant, protected
    # is open (so they can browse + request individual projects).
    row = db.query(models.Service).filter(models.Service.name == svc).first()
    vis = row.visibility if row else models.DEFAULT_VISIBILITY
    if not admin:
        if vis == models.VIS_ADMIN:
            raise HTTPException(404, "서비스를 찾을 수 없습니다.")
        if vis == models.VIS_PRIVATE and not permissions.has_any_grant(db, user.id, svc):
            raise HTTPException(404, "서비스를 찾을 수 없습니다.")

    svc_grant = admin or permissions.has_service_grant(db, user.id, svc)
    proj_grants = set() if admin else permissions.project_grants(db, user.id, svc)
    enter_ok = admin or permissions.verification_current(user)
    out = []
    for p in pr.list_projects(svc):
        proj = p["name"]
        asked = rooms.guest(user, svc, proj)
        mine = asked or permissions.owner_allows(user, svc, proj)      # an owner's own room is shut to managers too
        has_grant = asked or (mine and (svc_grant or proj in proj_grants))
        enter = has_grant and enter_ok
        can_req = mine and (not admin) and (not has_grant)
        out.append({
            **p,
            "resting": not p["running"] and f"{svc}/{proj}" in idle.resting,    # stopped for want of use (idle.py)
            "can_enter": enter,
            "can_request": can_req,
            "requested": (can_req and _pending_proj(db, user.id, svc, proj)),
            "view_only": (has_grant and not enter),     # has access but verification lapsed
            # May rename it, set its admins …: what the cover offers this account for it.
            "can_manage": admin or permissions.is_project_admin(db, user, svc, proj),
        })
    return out


def _pending_proj(db: Session, user_id: int, svc: str, proj: str) -> bool:
    return db.query(models.AccessRequest).filter(
        models.AccessRequest.user_id == user_id,
        models.AccessRequest.service_name == svc,
        models.AccessRequest.project == proj,
        models.AccessRequest.status == "pending",
    ).first() is not None


def _needs_port(svc: str) -> int:
    """1 where a project of it runs on a port here, 0 where nothing is started (webpages, a remote service)."""
    return int(registry.read_manifest(svc).get("mode", "managed") == "managed")


class NewProject(BaseModel):
    name: str


@router.post("/api/services/{svc}/projects", status_code=201)
def create_project(svc: str, body: NewProject,
                  user: models.User = Depends(require_portal_admin), db: Session = Depends(get_db)):
    caps = _require_multi(svc).get("capabilities") or {}
    # A deleted room's messages stay: a new room of its name would show them to whoever may enter it.
    if caps.get("owner_rooms") and db.query(models.ChatMessage).filter_by(room=f"{svc}/{body.name.strip()}").first():
        raise HTTPException(409, f"Messages from an earlier '{body.name}' are still kept. Choose another name."
                            if prefs.get(user).get("lang") == "en" else
                            f"'{body.name}' 이름의 지난 대화가 남아 있습니다. 다른 이름을 쓰세요.")
    try:
        made = pr.create_project(svc, body.name.strip())
        if caps.get("owner_rooms"):
            room_agent.forget(f"{svc}/{made['name']}")
        try:
            from . import service_groups
            service_groups.file_in_own_group(svc, made["name"], user.username)
        except Exception as e:  # noqa: BLE001 — the project is made; only its place on the cover is not
            print(f"[groups] {svc}/{made['name']}: {e}", flush=True)
        return {**made, "ports": ports.ask(_needs_port(svc), f"{svc}/{made['name']}")}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileExistsError:
        raise HTTPException(409, f"'{body.name}' 이미 존재합니다")


class RenameProject(BaseModel):
    name: str


@router.put("/api/services/{svc}/projects/{proj}/name")
def rename_project(svc: str, proj: str, body: RenameProject,
                  user: models.User = Depends(require_portal_user),
                  db: Session = Depends(get_db)):
    """Set a project's display name (the folder/URL id is unchanged). Anyone who
    can enter the project may rename it — e.g. asset_manager pushes its in-app
    rename here so the portal shows the same name."""
    _require_multi(svc)
    _require_enter(db, user, svc, proj)
    try:
        label = pr.set_label(svc, proj, body.name)
    except FileNotFoundError:
        raise HTTPException(404, f"'{proj}' 없음")
    return {"name": proj, "label": label or None}


@router.get("/api/services/{svc}/projects/{proj}/log")
def project_log(svc: str, proj: str, lines: int = 400,
                user: models.User = Depends(require_portal_admin)):
    """Tail one project's captured stdout/stderr (data/<svc>/.run/<proj>/
    service.log, truncated each start). For a multi-project service this is the
    log that matters: each project is its own process, and the service-level
    file says nothing about any of them. Manager-only — it shows server paths
    and the service's own errors as they are."""
    _require_multi(svc)
    # Only a project that exists: the name is a path segment.
    if proj not in {p["name"] for p in pr.list_projects(svc)}:
        raise HTTPException(404, f"'{proj}' 없음")
    _require_not_anothers(user, svc, proj)
    logp = pr.run_dir(svc, proj) / "service.log"
    try:
        text = pr.tail_text(logp, lines)
    except OSError as e:
        raise HTTPException(500, f"로그를 읽을 수 없습니다: {e}")
    return {"service": svc, "project": proj, "path": str(logp), "text": text}


def _project_files(svc: str) -> list[dict]:
    """The settings files a service lets a manager edit per project, from its
    manifest: capabilities.project_files = [{file, ko, en}] (e.g. scope's
    browse-path, the folders its viewer may read)."""
    caps = (registry.read_manifest(svc).get("capabilities") or {})
    # A plain file name in the project folder: never a path.
    return [f for f in caps.get("project_files") or []
            if isinstance(f, dict) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", str(f.get("file", "")))]


def _project_file(svc: str, proj: str, name: str) -> Path:
    if name not in {f["file"] for f in _project_files(svc)}:
        raise HTTPException(404, f"'{name}' is not a settings file of '{svc}'")
    if proj not in {p["name"] for p in pr.list_projects(svc)}:
        raise HTTPException(404, f"'{proj}' 없음")
    return pr.project_dir(svc, proj) / name


@router.get("/api/services/{svc}/project-files")
def project_files(svc: str, _: models.User = Depends(require_portal_admin)):
    _require_multi(svc)
    return _project_files(svc)


class ProjectFileText(BaseModel):
    text: str


@router.get("/api/services/{svc}/projects/{proj}/files/{name}")
def read_project_file(svc: str, proj: str, name: str, user: models.User = Depends(require_portal_admin)):
    """Manager-only: these files set what a service may reach on the host (scope's
    browse-path is the edge of what its viewer can read)."""
    _require_multi(svc)
    path = _project_file(svc, proj, name)
    _require_not_anothers(user, svc, proj)
    return {"file": name, "text": path.read_text(encoding="utf-8") if path.is_file() else ""}


@router.put("/api/services/{svc}/projects/{proj}/files/{name}")
def write_project_file(svc: str, proj: str, name: str, body: ProjectFileText,
                       user: models.User = Depends(require_portal_admin)):
    """Save a project's settings file, then restart the project if it was running
    (services read these at start); a stopped one picks it up on its next start."""
    _require_multi(svc)
    if len(body.text) > 64_000:
        raise HTTPException(413, "too long")
    path = _project_file(svc, proj, name)
    _require_not_anothers(user, svc, proj)
    path.write_text(body.text.rstrip("\n") + "\n" if body.text.strip() else "", encoding="utf-8")
    was = pr.stop_project(svc, proj)
    restarted = bool(was.get("stopped") or was.get("was_running"))
    if restarted:
        try:
            pr.start_project(svc, proj)
        except Exception as e:                                    # the file is saved either way
            raise HTTPException(500, f"saved, but the restart failed: {e}")
    return {"file": name, "restarted": restarted}


class EntryProject(BaseModel):
    project: str = ""        # "" clears it


@router.put("/api/services/{svc}/entry")
def set_entry_project(svc: str, body: EntryProject,
                      user: models.User = Depends(require_portal_user),
                      db: Session = Depends(get_db)):
    """Nominate one project as this service's entrance FOR THIS ACCOUNT, or clear it.

    With it set, pressing the service on the cover opens that project rather
    than listing them. It is the account's own choice (prefs.entry): someone
    else pressing the same service still gets theirs — or the service's
    default entrance (manifest `entry_project`) when they have made none.
    Clearing it stores an empty choice, so the list shows even where the
    service has a default.
    """
    _require_multi(svc)
    want = (body.project or "").strip()
    if want and want not in {p["name"] for p in pr.list_projects(svc)}:
        raise HTTPException(404, f"'{want}' 없음")
    entry = dict(prefs.get(user).get("entry") or {})
    entry[svc] = want
    prefs.put(user, entry=entry)
    db.commit()
    return {"service": svc, "entry_project": want}


class LinkProject(BaseModel):
    project: str


def _project_names(svc: str) -> list[str]:
    root = registry.service_dir(svc) / "projects"
    return sorted(d.name for d in root.iterdir() if d.is_dir()) if root.is_dir() else []


def _dicts_in(svc: str, proj: str):
    """Every {…} inside the records stored in a project."""
    root = pr.project_dir(svc, proj) / "data"
    def inside(v):
        if isinstance(v, dict):
            yield v
            v = list(v.values())
        if isinstance(v, list):
            for x in v:
                yield from inside(x)
    for f in root.rglob("*.json"):
        if any(part.startswith(".") for part in f.relative_to(root).parts):
            continue                     # .trash, .history: not what a link is read from
        try:
            yield from inside(json.loads(f.read_text("utf-8")))
        except (OSError, ValueError):
            continue


@router.get("/api/services/{svc}/link-project/impact")
def link_project_impact(svc: str, _: models.User = Depends(require_portal_admin)):
    """What moving this service's link project leaves behind, to say before it is
    moved. Links are not rewritten: an id means nothing in another project.

      links_in   links elsewhere addressed to it: still open it, but their names
                 are looked up in the new one
      links_out  its own links to other services: the reverse lists there stop
                 showing them
      notes_by_title  (note) a note field holds only {id, title}: it finds a note
                 of that title in the new project, or offers to make one
    """
    _require_multi(svc)
    old = registry.link_project(svc)
    if not old:
        raise HTTPException(404, f"'{svc}' 는 다른 서비스와 연동하지 않습니다")
    links_in = links_out = by_title = 0
    for other in registry.link_projects():
        if other == svc:
            continue
        for proj in _project_names(other):
            for d in _dicts_in(other, proj):
                if d.get("svc") == svc and d.get("proj") == old and d.get("id"):
                    links_in += 1
                elif svc == "note" and set(d) == {"id", "title"}:
                    by_title += 1
    for d in _dicts_in(svc, old):
        if d.get("svc") not in (None, svc) and d.get("proj") and d.get("id"):
            links_out += 1
    return {"project": old, "links_in": links_in, "links_out": links_out, "notes_by_title": by_title}


@router.put("/api/services/{svc}/link-project")
def set_link_project(svc: str, body: LinkProject, _: models.User = Depends(require_portal_admin)):
    """Choose the one project the other services see. The whole service's, so a
    manager's — and it is `entry_project`, what an account with no entrance of
    its own opens too."""
    manifest = _require_multi(svc)
    if not registry.link_project(svc, manifest):
        raise HTTPException(400, f"'{svc}' 는 다른 서비스와 연동하지 않습니다")
    if body.project not in _project_names(svc):
        raise HTTPException(404, f"'{body.project}' 없음")
    manifest["entry_project"] = body.project
    registry.write_manifest(svc, manifest)
    return {"service": svc, "link_project": body.project}


class ShareSet(BaseModel):
    name: str
    members: dict[str, str]
    id: str = ""                    # kept across renames; a new set gets one when written
    hidden: list[str] | None = None  # its services kept off the cover; None: the old default (set_hidden)
    # Shortcuts: "svc/project" ("svc", a one-project service) of elsewhere, shown in this set's sidebar group too. Only
    # shown: no tags, links, tokens or sync go by it, and who may open it is that project's. None: as stored
    # (a page that does not know of them must not clear them). This server's own: not told to a sub.
    links: list[str] | None = None


class ShareSets(BaseModel):
    sets: list[ShareSet]


def _set_service(svc: str) -> bool:
    """May join a set: any multi-project service. Those that do not share tags (registry.shares_tags: scope,
    a monitor) are members shown with the set — cover, sidebar group, hiding — and get no tags or links."""
    return bool((registry.read_manifest(svc).get("capabilities") or {}).get("multi_project"))


def _no_room(svc: str) -> None:
    """A set holds one project of a service; a group may have many rooms, so the room says which groups it is in."""
    if rooms.has_rooms(svc):
        raise HTTPException(400, "대화방은 방 설정에서 그룹을 고릅니다. (A chat room's groups are chosen in its own settings.)")


def _set_maker(user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)) -> models.User:
    """A manager, or a project's admin: they may make a set from a template (and are
    made admin of the projects it creates)."""
    if permissions.is_admin(user) or permissions.has_any_admin(db, user.id):
        return user
    raise HTTPException(403, "세트는 매니저나 프로젝트 관리자가 만듭니다.")


@router.get("/api/share-sets")
def get_share_sets(_: models.User = Depends(_set_maker)):
    sets, stored = registry.share_sets()
    return {"sets": sets, "stored": stored}


@router.put("/api/share-sets")
def put_share_sets(body: ShareSets, _: models.User = Depends(require_portal_admin)):
    """Replace every set. A project may sit in one set only (a link from it must
    have one place to point), and only a rack service's real projects count."""
    names = set(registry.list_service_names())
    seen: dict[tuple[str, str], str] = {}
    out = []
    for st in body.sets:
        name = st.name.strip()
        if not name:
            raise HTTPException(400, "세트 이름이 비어 있습니다")
        for svc, proj in st.members.items():
            # Any installed service may join: a multi-project one by a project of it, a one-project one
            # (GANIL DAQ, hv, elog) by "" — the service itself. Neither shares tags unless it does (shares_tags).
            if svc not in names:
                raise HTTPException(400, f"'{svc}' 는 설치된 서비스가 아닙니다")
            _no_room(svc)
            if not _set_service(svc):
                if proj != "":
                    raise HTTPException(400, f"'{svc}' 는 프로젝트가 하나인 서비스라 프로젝트 이름 없이(\"\") 넣습니다")
            elif proj not in _project_names(svc):
                raise HTTPException(400, f"'{svc}/{proj}' 프로젝트가 없습니다")
            if (svc, proj) in seen:
                raise HTTPException(400, f"'{svc}/{proj}' 가 '{seen[(svc, proj)]}' 와 '{name}' 두 세트에 있습니다")
            seen[(svc, proj)] = name
        out.append({"name": name, "members": dict(st.members), **({"id": st.id} if st.id else {}),
                    **({"hidden": sorted(set(st.hidden))} if st.hidden is not None else {})})
    before = registry.share_sets()[0]
    # A set sent without its id (a page that loaded before ids, or never took one back) keeps the id
    # the set of that name has: a new id each save would unbind its tokens and its sidebar group.
    had = {s.get("name"): s.get("id") for s in before if s.get("id")}
    used = {s["id"] for s in out if s.get("id")}
    for s in out:
        if not s.get("id") and had.get(s["name"]) and had[s["name"]] not in used:
            s["id"] = had[s["name"]]
    # How a set is shared with other servers is changed on the Sync screen only (routers/sync.py), so it is
    # taken from the stored set, not from the page; and a set that follows main's keeps main's name.
    kept = {s["id"]: s for s in before if s.get("id")}
    from .service_groups import link_there
    for s, sent in zip(out, body.sets):
        was = kept.get(s.get("id")) or {}
        had_links = was.get("links") or []
        links = []
        for k in dict.fromkeys(had_links if sent.links is None else sent.links):
            svc, _, proj = k.partition("/")
            if not link_there(svc, proj):
                if k in had_links:            # its project has gone since: dropped, not a reason to refuse the save
                    continue
                raise HTTPException(400, f"바로가기로 둘 '{k}' 가 없습니다")
            if s["members"].get(svc) != proj:          # a member needs none
                links.append(k)
        if links:
            s["links"] = links
        s.update({k: was[k] for k in ("share", "main") if was.get(k)})
        if was.get("main"):
            s["name"] = was["name"]
    if len({s["name"] for s in out}) < len(out) and any(s.get("main") for s in out):
        raise HTTPException(400, "메인 서버의 이름을 따르는 세트와 같은 이름은 쓸 수 없습니다.")
    registry.write_share_sets(out)
    labels_follow(before, out)
    _sync_groups()
    return {"sets": registry.share_sets()[0], "stored": True}


@router.delete("/api/share-sets")
def reset_share_sets(_: models.User = Depends(require_portal_admin)):
    """Back to the sets the manifests give. A set that keeps its name keeps its id, so the
    sidebar group and the MCP tokens bound to it (by id) stay bound; the file is rewritten
    rather than removed for that reason."""
    keep = {s.get("name"): {k: s[k] for k in ("id", "share", "main", "links") if s.get(k)} for s in registry.share_sets()[0]}
    registry._share_file().unlink(missing_ok=True)
    sets = [{**s, **keep.get(s["name"], {})} for s in registry.default_share_sets()]
    if any(s.get("id") for s in sets):
        registry.write_share_sets(sets)
    _sync_groups()
    got, stored = registry.share_sets()
    return {"sets": got, "stored": stored}


def labels_follow(before: list[dict], after: list[dict]) -> None:
    """A renamed set's project names made by "Unify names" ("notes (old)") end in the new name. Any other
    name was typed by a person and stays. A label is this server's own: sync does not carry it."""
    old = {s["id"]: s.get("name") for s in before if s.get("id")}
    for s in after:
        was = old.get(s.get("id"))
        if not was or was == s["name"]:
            continue
        for svc, proj in (s.get("members") or {}).items():
            label = proj and pr.get_label(svc, proj)
            if label and label.endswith(f" ({was})"):
                pr.set_label(svc, proj, f"{label[:-len(was) - 2]}({s['name']})")


# What a set is usually made of, so one is made in one go rather than service by service.
# ponytail: three shapes named here; a manager's own templates can live in share_sets.json when wanted.
# `hidden`: the services a set made from it keeps off the cover (saved in the set, changed on the set screen).
SET_TEMPLATES = [
    {"name": "jobboard", "services": ["jobboard", "runboard", "project_manager", "inbox", "parameters", "reference_manager", "note", "chat"],
     "hidden": ["project_manager", "inbox"]},
    {"name": "manage", "services": ["project_manager", "inbox", "activities", "authors", "reference_manager",
                                    "note", "paperwork", "mail"], "hidden": ["project_manager", "inbox"]},
    {"name": "lilak flow", "services": ["lilak_flow", "runboard", "note", "project_manager", "inbox"],
     "hidden": ["project_manager", "inbox"]},
    {"name": "analysis", "services": ["lilak_flow", "si_mapping", "nptool_runner", "note", "runboard", "scope", "project_manager", "inbox"],
     "hidden": ["project_manager", "inbox"]},
    {"name": "conference", "services": ["conference", "authors", "activities", "note", "inbox", "project_manager"],
     "hidden": ["inbox", "project_manager"]},
]
# A set saved before sets had `hidden` keeps these off the cover, as every set did then: project_manager
# holds the set's projects, which every service's tags tab shows and edits, so its own card is not opened;
# the inbox's waiting items are read in the account menu's Inbox (GET /api/inbox/sources, by the sets).
HIDDEN_IN_SETS = {"project_manager", "inbox"}


def set_hidden(st: dict) -> set:
    """The services this set keeps off the cover: its own `hidden`, else the old default."""
    return set(st["hidden"]) if isinstance(st.get("hidden"), list) else set(HIDDEN_IN_SETS)


def _sync_groups():
    from . import service_groups
    service_groups.sync_set_groups()
    _show_left()


@router.get("/api/share-sets/templates")
def share_set_templates(_: models.User = Depends(_set_maker)):
    """The shapes a set can be made from: the named templates. `missing`: what a template names
    that this portal has not installed, said on screen rather than dropped silently (atomx: a
    "lilak flow" set without lilak flow)."""
    have = set(registry.list_service_names())
    ok = lambda x: x in have           # a one-project service (mail) joins whole, as PUT /api/share-sets has it
    return [{**t, "services": [x for x in t["services"] if ok(x)], "missing": [x for x in t["services"] if not ok(x)],
             "hidden": [x for x in t["hidden"] if ok(x)],
             # A project each; one that joins as it is (mail) brings nothing new to run.
             "ports": sum(_needs_port(x) for x in t["services"] if ok(x) and _set_service(x) and not pr.the_one(x))}
            for t in all_templates()]


# ── Templates saved from a set (a set's panel → Save as template) ────────────
# data/_portal/set_templates.json {"templates": [{name, services, hidden, from}]}: the shape of a set
# (its services and what it keeps off the cover), so the next conference's set is made like this one —
# new, empty projects named after the new set; no data is copied.
def _tpl_file() -> Path:
    from .. import config
    return config.DATA_ROOT / "_portal" / "set_templates.json"


def saved_templates() -> list[dict]:
    try:
        d = json.loads(_tpl_file().read_text("utf-8"))
        return [t for t in d.get("templates") or [] if isinstance(t, dict) and t.get("name")]
    except (OSError, ValueError, AttributeError):
        return []


def all_templates() -> list[dict]:
    """The built-in templates, then the saved ones (`saved`: true, may be removed). A saved one under
    a built-in's name (a portal that saved "conference" before it was built in) wins: it is listed
    once, as the saved one, and make_set uses it."""
    saved = [{"name": t["name"], "services": list(t.get("services") or []),
              "hidden": list(t.get("hidden") or []), "saved": True} for t in saved_templates()]
    names = {t["name"] for t in saved}
    return [t for t in SET_TEMPLATES if t["name"] not in names] + saved


def _write_templates(ts: list[dict]) -> None:
    registry._atomic_write_text(_tpl_file(), json.dumps({"templates": ts}, ensure_ascii=False, indent=2))


class SaveTemplate(BaseModel):
    name: str
    set: str                        # the set's id or name


@router.post("/api/share-sets/templates")
def save_set_template(body: SaveTemplate, _: models.User = Depends(require_portal_admin)):
    """A set's shape kept as a template (a manager's). Saving under a saved template's name replaces
    it; a built-in template's name is refused, unless a saved one already holds it (then it is replaced)."""
    name = body.name.strip()[:80]
    if not name:
        raise HTTPException(400, "템플릿 이름이 비어 있습니다")
    if any(t["name"] == name for t in SET_TEMPLATES) and not any(t["name"] == name for t in saved_templates()):
        raise HTTPException(400, f"'{name}' 는 기본 템플릿 이름입니다. 다른 이름을 쓰세요.")
    st = next((x for x in registry.share_sets()[0] if body.set and body.set in (x.get("id"), x.get("name"))), None)
    if not st or not st.get("members"):
        raise HTTPException(404, "그런 세트가 없습니다.")
    services = list(st["members"]) + sorted({k.partition("/")[0] for k in rooms.in_group(st.get("id") or "-")})
    t = {"name": name, "services": services, "hidden": sorted(set_hidden(st) & set(services)), "from": st.get("name")}
    _write_templates([x for x in saved_templates() if x["name"] != name] + [t])
    return t


@router.delete("/api/share-sets/templates/{name}")
def delete_set_template(name: str, _: models.User = Depends(require_portal_admin)):
    ts = saved_templates()
    if not any(t["name"] == name for t in ts):
        raise HTTPException(404, "저장한 템플릿이 아닙니다.")
    _write_templates([t for t in ts if t["name"] != name])
    return {"ok": True}


class MakeSet(BaseModel):
    name: str
    services: list[str]
    project: str = ""
    hidden: list[str] | None = None   # kept off the cover (the template's); a new set saves it, None: the old default


GUIDELINE = Path(__file__).resolve().parent.parent / "set_guideline.md"


def _seed_guideline(proj: str, user: models.User) -> str:
    """A new jobboard set's note project gets the agent guideline as its first note, starred.
    The text is app/set_guideline.md (a copy of the Mac's note/note one): `# title`, then the body."""
    try:
        lines = GUIDELINE.read_text("utf-8").splitlines()
    except OSError:
        return ""
    lines = [l for l in lines if not l.startswith("<!--")]
    title = next((l[2:].strip() for l in lines if l.startswith("# ")), "")
    if not title:
        return ""
    body = "\n".join(lines[lines.index(f"# {title}") + 1:]).strip() + "\n"
    today = date.today().isoformat()
    d = pr.project_dir("note", proj) / "notes"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{today}-{title.replace('/', '-')}.md"
    owner = user.email or user.username
    f.write_text(f"---\ntitle: {title}\ndate: {today}\nfavorite: true\nowner: {owner}\n---\n\n{body}", "utf-8")
    return f.stem


@router.post("/api/share-sets/make")
def make_share_set(body: MakeSet, user: models.User = Depends(_set_maker), db: Session = Depends(get_db)):
    """A set made, or filled up, in one go: for each service it lacks, a project
    (named `project`, else the set's name) is made where it does not exist yet
    and joined to the set. Members the set already has stay as they are. Of a service of rooms (chat), which are
    no members, a room is made in the group unless it has one; it is put into the group's notes each day once an agent is connected."""
    import copy
    name = body.name.strip()
    proj = (body.project or name).strip()
    if not name or not registry.valid_name(proj):
        raise HTTPException(400, "세트 이름과, 영문자·숫자·_·- 로 된 프로젝트 이름이 필요합니다")
    if len(name) > 64 or any(ch in name for ch in ",\n\r\t") or not name.isprintable():
        raise HTTPException(400, "세트 이름은 64자까지, 쉼표·줄바꿈 없이 씁니다(토큰 범위 set:<이름> 에 들어갑니다).")
    # Never saved yet: the sets on screen are only derived from the manifests. Making one keeps
    # that one, not every derived set beside it (atomx: "lilak flow" made manage and jobboard too).
    shown, stored = registry.share_sets()
    sets = copy.deepcopy(shown) if stored else []
    target = next((s for s in sets if s.get("name") == name), None)
    if target is None:
        target = {"name": name, "members": {}}
        sets.append(target)
    if body.hidden is not None:
        target["hidden"] = sorted(set(body.hidden))
    names = set(registry.list_service_names())
    roomy = [svc for svc in dict.fromkeys(body.services) if rooms.has_rooms(svc)]
    todo = [svc for svc in dict.fromkeys(body.services) if svc not in target["members"] and svc not in roomy]
    # A one-project service joins as itself, "", or by the one project it keeps to (mail). There is one of
    # it: held by another set, or not this person's to give, it is left out and the set is made without it.
    whole = {svc: pr.the_one(svc) for svc in todo if svc in names and (not _set_service(svc) or pr.the_one(svc))}
    held = {k for s in (sets if stored else shown) for k in (s.get("members") or {}) if k in whole}
    skipped = [svc for svc in whole if svc in held or not permissions.is_service_admin(db, user, svc)]
    todo = [svc for svc in todo if svc not in skipped]
    for svc in todo:                 # everything checked before anything is made
        if svc not in names:
            raise HTTPException(400, f"'{svc}' 는 설치된 서비스가 아닙니다")
        if svc in whole:
            continue
        # Against the sets as shown: never saved, they are the derived ones, which still hold projects.
        owner = next((s["name"] for s in (sets if stored else shown) if (s.get("members") or {}).get(svc) == proj), None)
        if owner:
            raise HTTPException(400, f"'{svc}/{proj}' 는 이미 '{owner}' 세트에 있습니다")
        # A project that is there already joins only by its admin's hand (a manager's, or the project's).
        if proj in _project_names(svc) and not (permissions.is_admin(user) or permissions.is_project_admin(db, user, svc, proj)):
            raise HTTPException(403, f"'{svc}/{proj}' 프로젝트를 관리하지 않습니다.")
    made = []
    if not permissions.is_admin(user) and target["members"]:
        # A project admin fills up only a set that is theirs: every project in it theirs to administer.
        if not all(permissions.is_project_admin(db, user, sv, pj) for sv, pj in target["members"].items()):
            raise HTTPException(403, f"'{name}' 세트의 프로젝트를 관리하지 않습니다.")
    for svc in todo:
        if svc in whole:
            if whole[svc] and whole[svc] not in _project_names(svc):
                pr.create_project(svc, whole[svc])
                made.append(f"{svc}/{whole[svc]}")
            target["members"][svc] = whole[svc]
            continue
        if proj not in _project_names(svc):
            pr.create_project(svc, proj)
            # Named as "Unify names" would name it, so a set's cards are told apart from the start.
            pr.set_label(svc, proj, f"{registry.read_manifest(svc).get('label') or svc} ({name})")
            made.append(f"{svc}/{proj}")
            if not permissions.is_admin(user):
                db.add(models.ServicePermission(user_id=user.id, service_name=svc, project=proj, is_admin=True))
        target["members"][svc] = proj
    db.commit()
    registry.write_share_sets(sets)
    _sync_groups()
    sid = next((s.get("id") for s in registry.share_sets()[0] if s["name"] == name), None)      # none: nothing joined it
    for svc in roomy if sid else []:
        if any(k.startswith(f"{svc}/") for k in rooms.in_group(sid)):
            continue
        from . import chat
        room = chat.new_room(db, svc, f"{registry.read_manifest(svc).get('label') or svc} ({name})", user, proj)
        made.append(f"{svc}/{room}")
        if not permissions.is_admin(user):
            db.add(models.ServicePermission(user_id=user.id, service_name=svc, project=room, is_admin=True))
            db.commit()
        rooms.write(svc, room, {**rooms.read(svc, room), "tidy": True})
        chat._set_access(svc, room, user, groups=[sid])
        chat.open_room(chat.RoomBody(service=svc, project=room), db, user)
    # A jobboard set's fresh note project starts with the guideline for the agents who will work in it.
    guide = _seed_guideline(proj, user) if f"note/{proj}" in made and "jobboard" in target["members"] else ""
    return {"sets": sets, "stored": True, "made": made, "joined": todo, "skipped": skipped, "guideline": guide,
            "ports": ports.ask(sum(_needs_port(m.split("/")[0]) for m in made), name)}


# ── A set's admins: every project of the set at once ─────────────────────────
# A manager, or someone who administers EVERY project of the set (the set is theirs),
# edits who administers it. Taking someone off keeps their way in, as Accounts does.
def _the_set(key: str) -> dict:
    s = next((x for x in registry.share_sets()[0] if key and key in (x.get("id"), x.get("name"))), None)
    if not s or not s.get("members"):
        raise HTTPException(404, "그런 세트가 없습니다.")
    return s


def _set_admin_ok(db: Session, user: models.User, st: dict) -> None:
    if not (permissions.is_admin(user) or all(permissions.is_project_admin(db, user, sv, pj)
                                             for sv, pj in st["members"].items())):
        raise HTTPException(403, "이 세트의 프로젝트를 모두 관리하는 사람만 고칠 수 있습니다.")


@router.get("/api/share-sets/admins")
def set_admins(set: str, user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    """The accounts, each with the set's projects they administer (directly, or by a group)."""
    st = _the_set(set)
    _set_admin_ok(db, user, st)
    members = {(sv, pj) for sv, pj in st["members"].items()}
    direct: dict[int, list] = {}
    for p in db.query(models.ServicePermission).filter(models.ServicePermission.is_admin.is_(True)).all():
        if (p.service_name, p.project or "") in members:
            direct.setdefault(p.user_id, []).append({"service": p.service_name, "project": p.project or None, "admin": True})
    gname = {g.id: g.name for g in db.query(models.Group).all()}
    ggrants: dict[int, list] = {}
    for p in db.query(models.GroupPermission).filter(models.GroupPermission.is_admin.is_(True)).all():
        if (p.service_name, p.project or "") in members:
            ggrants.setdefault(p.group_id, []).append({"service": p.service_name, "project": p.project or None, "group": gname.get(p.group_id)})
    inherited: dict[int, list] = {}
    for m in db.query(models.GroupMembership).all():
        inherited.setdefault(m.user_id, []).extend(ggrants.get(m.group_id, []))
    return [{"id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role, "is_active": u.is_active,
             "admin_scopes": direct.get(u.id, []), "inherited_permissions": inherited.get(u.id, [])}
            for u in db.query(models.User).order_by(models.User.id).all() if u.is_active]


class SetAdmin(BaseModel):
    set: str
    user_id: int
    admin: bool


@router.post("/api/share-sets/admins")
def set_set_admin(body: SetAdmin, user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    st = _the_set(body.set)
    _set_admin_ok(db, user, st)
    if not db.get(models.User, body.user_id):
        raise HTTPException(404, "그런 계정이 없습니다.")
    # A set's admin may not take its last admin off (themselves included): only a manager could
    # then give the set back to anyone. A manager may.
    if not body.admin and not permissions.is_admin(user) and not any(
            u.id != body.user_id and all(permissions.is_project_admin(db, u, sv, pj) for sv, pj in st["members"].items())
            for u in db.query(models.User).filter(models.User.is_active == True, models.User.role != "manager").all()):  # noqa: E712
        raise HTTPException(409, "이 세트의 마지막 관리자는 내릴 수 없습니다. 먼저 다른 관리자를 두거나 매니저에게 맡기세요.")
    for sv, pj in st["members"].items():
        row = db.query(models.ServicePermission).filter_by(user_id=body.user_id, service_name=sv, project=pj).first()
        if row:
            row.is_admin = body.admin
        elif body.admin:
            db.add(models.ServicePermission(user_id=body.user_id, service_name=sv, project=pj, is_admin=True))
    db.commit()
    return {"ok": True}


def _hide_joined(svcs: list[str]) -> None:
    """Off the cover, as Manage → hide does (home.json hidden_services); a manager still
    sees it dimmed in manage mode and can show it again there."""
    if not svcs:
        return
    from . import home as _home
    hd = _home._read()
    hs = hd.setdefault("hidden_services", [])
    hs.extend(s for s in svcs if s not in hs)
    by = hd.setdefault("hidden_by_set", [])          # so leaving every set can show it again
    by.extend(s for s in svcs if s not in by)
    _home._write(hd)


def hide_joined_once() -> None:
    """Run at start: a HIDDEN_IN_SETS service that sat in a set before it joined that list (inbox,
    2026-12-02) leaves the cover once, as a new join does. home.json `hidden_once` remembers which
    were done, so a card a person shows again by hand stays shown. project_manager was in the list
    from the start: every join already hid it."""
    from . import home as _home
    try:                                         # unreadable: leave it as it is rather than write over it
        json.loads(_home._FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    done = set(_home._read().get("hidden_once") or ["project_manager"])
    if HIDDEN_IN_SETS <= done:
        return
    joined = {svc for st in registry.share_sets()[0] for svc in (st.get("members") or {})}
    _hide_joined(sorted((HIDDEN_IN_SETS - done) & joined))
    hd = _home._read()
    hd["hidden_once"] = sorted(done | HIDDEN_IN_SETS)
    _home._write(hd)


def _show_left() -> None:
    """The cover follows the sets: a service some set holds and keeps hidden (set_hidden) leaves it the
    first time (hidden_by_set remembers, so a manager who shows it again by hand is not overruled), and one
    no set hides any more comes back; one a manager hid by hand is not in that list and stays hidden."""
    from . import home as _home
    want = {svc for st in registry.share_sets()[0] for svc in (st.get("members") or {}) if svc in set_hidden(st)}
    _hide_joined(sorted(want - set(_home._read().get("hidden_by_set") or [])))
    hd = _home._read()
    gone = [s for s in hd.get("hidden_by_set") or [] if s not in want]
    if gone:
        hd["hidden_by_set"] = [s for s in hd["hidden_by_set"] if s not in gone]
        hd["hidden_services"] = [s for s in hd.get("hidden_services") or [] if s not in gone]
        _home._write(hd)


@router.post("/api/services/{svc}/projects/{proj}/start")
def start_project(svc: str, proj: str, user: models.User = Depends(require_portal_user),
                 db: Session = Depends(get_db)):
    _require_multi(svc)
    _require_enter(db, user, svc, proj)
    try:
        return {"name": proj, **pr.start_project(svc, proj)}
    except FileNotFoundError:
        raise HTTPException(404, f"'{proj}' 없음")
    except NoFreePort:
        raise                                    # main.py says it, as a 503
    except RuntimeError as e:
        raise HTTPException(500, str(e))


@router.post("/api/services/{svc}/projects/{proj}/stop")
def stop_project(svc: str, proj: str, user: models.User = Depends(require_portal_user),
                db: Session = Depends(get_db)):
    _require_multi(svc)
    _require_enter(db, user, svc, proj)
    return pr.stop_project(svc, proj)


def _archive_one(db: Session, svc: str, proj: str) -> dict:
    """Delete a project from the portal by moving it to the archive (pr.archive_project): its grants,
    the sets it sat in and whether it was the main project go along in meta.json, so it can come back."""
    main = proj == registry.link_project(svc)
    new_main = forget.next_main(svc, proj) if main else ""
    rows = db.query(models.ServicePermission).filter(
        models.ServicePermission.service_name == svc, models.ServicePermission.project == proj)
    meta = {"main": main,
            "sets": [s.get("name") for s in registry.share_sets()[0] if (s.get("members") or {}).get(svc) == proj],
            # By email too: an account deleted and made again has a new id, the same address.
            "grants": [{"user_id": r.user_id, "email": getattr(db.get(models.User, r.user_id), "email", None),
                        "is_admin": bool(r.is_admin)} for r in rows]}
    try:
        aid = pr.archive_project(svc, proj, meta)
    except FileNotFoundError:
        raise HTTPException(404, f"'{proj}' 없음")
    # Drop this project's per-project grants + pending requests. Otherwise creating a
    # NEW project with the same name later would silently re-grant everyone who had
    # access to the old one (permissions key on the name string, not identity). They are
    # in meta.json: restoring the project brings them back.
    rows.delete()
    db.query(models.AccessRequest).filter(
        models.AccessRequest.service_name == svc,
        models.AccessRequest.project == proj,
    ).delete()
    db.commit()
    forget.forget(db, svc, proj, new_main)
    return {"deleted": proj, "archived": aid, "main": main, "new_main": new_main}


@router.delete("/api/services/{svc}/projects/{proj}")
def delete_project(svc: str, proj: str, _: models.User = Depends(require_portal_admin),
                   db: Session = Depends(get_db)):
    """To the archive (Settings → Archive), not gone: it can be restored there or deleted for good.
    The main project may go too (#45): the screen warned which one takes its place."""
    _require_multi(svc)
    return _archive_one(db, svc, proj)


# ── Archived projects (Settings → Archive) ───────────────────────────────────
@router.get("/api/admin/archived-projects")
def archived_projects(_: models.User = Depends(require_portal_admin)):
    return pr.list_archived_projects()


@router.post("/api/admin/archived-projects/{svc}/{aid}/restore")
def restore_archived_project(svc: str, aid: str, _: models.User = Depends(require_portal_admin),
                             db: Session = Depends(get_db)):
    """Back under its own name, with its grants (of accounts still here). Its sets are not
    remade — the screen says which they were, to join again in Share sets."""
    if not registry.manifest_path(svc).exists():
        raise HTTPException(404, f"'{svc}' 서비스가 없습니다 (먼저 설치하거나 되살리세요).")
    try:
        m = pr.restore_archived_project(svc, aid)
    except ValueError as e:
        raise HTTPException(409, str(e))
    except FileNotFoundError:
        raise HTTPException(404, "보관된 프로젝트를 찾을 수 없습니다.")
    except FileExistsError as e:
        raise HTTPException(409, f"'{svc}/{e}' 가 이미 있습니다. 그 이름의 프로젝트를 먼저 옮기거나 지우세요.")
    proj = m["project"]
    for g in m.get("grants") or []:
        u = db.get(models.User, g["user_id"])
        if g.get("email") and (u is None or u.email != g["email"]):
            u = db.query(models.User).filter(models.User.email == g["email"]).first()
        if u and not db.query(models.ServicePermission).filter_by(
                user_id=u.id, service_name=svc, project=proj).first():
            db.add(models.ServicePermission(user_id=u.id, service_name=svc, project=proj, is_admin=bool(g.get("is_admin"))))
    db.commit()
    return {"service": svc, "project": proj, "sets": m.get("sets") or []}


@router.delete("/api/admin/archived-projects/{svc}/{aid}")
def purge_archived_project(svc: str, aid: str, _: models.User = Depends(require_portal_admin)):
    try:
        pr.purge_archived_project(svc, aid)
    except FileNotFoundError:
        raise HTTPException(404, "보관된 프로젝트를 찾을 수 없습니다.")
    return {"ok": True}


# ── A group and its projects at once (Manage sidebar → the group's panel) ────
def _group_plan(gid: str, db: Session) -> dict:
    """What deleting group `gid` with its projects takes: the projects (a set group's: the set's
    members; another group's: its project cards), the whole-service cards it leaves alone, the
    set that goes with it and the MCP tokens that lose that set."""
    from . import service_groups
    g = service_groups._find(service_groups._read(), gid)
    st = None
    if g.get("share_set"):
        st = next((x for x in registry.share_sets()[0]
                   if (g.get("share_set_id") and x.get("id") == g["share_set_id"]) or x.get("name") == g["share_set"]), None)
    if st:
        pairs = list((st.get("members") or {}).items())
        kept = []
    else:
        keys = g.get("members") or []
        pairs = [tuple(k.split("/", 1)) for k in keys if "/" in k]
        kept = [k for k in keys if "/" not in k]
    projects = [{"service": s, "project": p, "main": p == registry.link_project(s), "synced": pr._synced(s)} for s, p in pairs
                if s and p and registry.manifest_path(s).exists() and pr.project_dir(s, p).is_dir()]
    tokens = []
    if st:
        marks = {f"set:{st.get('id')}", f"set:{st.get('name')}"}
        tokens = [t.name for t in db.query(models.McpToken).filter(models.McpToken.revoked_at.is_(None))
                  if any(x.strip() in marks for x in (t.scope or "").split(","))]
    return {"group": g.get("name") or "", "id": g["id"], "set": st.get("name") if st else None,
            "set_id": st.get("id") if st else None, "projects": projects, "kept": kept, "tokens": tokens}


@router.get("/api/admin/service-groups/{gid}/delete-all")
def group_delete_plan(gid: str, _: models.User = Depends(require_portal_admin), db: Session = Depends(get_db)):
    return _group_plan(gid, db)


class GroupDeleteAll(BaseModel):
    name: str                       # the group's name, typed: what makes the button work


@router.post("/api/admin/service-groups/{gid}/delete-all")
def group_delete_all(gid: str, body: GroupDeleteAll, _: models.User = Depends(require_portal_admin),
                     db: Session = Depends(get_db)):
    """The group, its projects (to the archive) and — a set's group — its set. MCP tokens bound to
    the set stay (they may reach other things); they just reach nothing of it any more."""
    from . import service_groups
    plan = _group_plan(gid, db)
    if body.name.strip() != plan["group"]:
        raise HTTPException(400, "그룹 이름이 맞지 않습니다.")
    done = [_archive_one(db, x["service"], x["project"]) for x in plan["projects"]]
    if plan["set"] is not None:
        sets, _stored = registry.share_sets()
        registry.write_share_sets([s for s in sets if not ((plan["set_id"] and s.get("id") == plan["set_id"]) or s.get("name") == plan["set"])])
        _sync_groups()
    d = service_groups._read()
    g = next((x for x in d["groups"] if x["id"] == gid), None)
    if g is not None:                # a set's group is an ordinary one once its set is gone
        g.pop("share_set", None)
        g.pop("share_set_id", None)
        service_groups._write(d)
        service_groups.delete_group(gid)
    return {"archived": [x["archived"] for x in done], "set": plan["set"], "tokens": plan["tokens"]}


@router.get("/api/services/{svc}/projects/{proj}/delete-info")
def delete_info(svc: str, proj: str, _: models.User = Depends(require_portal_admin)):
    """What the delete step warns about: is it the main project, and which one follows."""
    _require_multi(svc)
    main = proj == registry.link_project(svc)
    return {"main": main, "new_main": forget.next_main(svc, proj) if main else "", "synced": pr._synced(svc)}


@router.get("/api/services/{svc}/projects/{proj}/export")
def export_project(svc: str, proj: str, user: models.User = Depends(require_portal_admin)):
    _require_multi(svc)
    _require_import_export(svc)
    _require_not_anothers(user, svc, proj)
    try:
        data = pr.export_project(svc, proj)
    except FileNotFoundError:
        raise HTTPException(404, f"'{proj}' 없음")
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{proj}.zip"'})


@router.post("/api/services/{svc}/projects/import", status_code=201)
async def import_project(svc: str, file: UploadFile = File(...), name: str | None = Form(None),
                        _: models.User = Depends(require_portal_admin)):
    _require_multi(svc)
    _require_import_export(svc)
    raw = await file.read()
    proj_name = (name or "").strip()
    if not proj_name:
        # Export names the file `<svc>-<proj>.zip`; take the project back out of it
        # so a round trip keeps the name (else `note` comes back as `note-note`).
        proj_name = Path(file.filename or "imported").stem.strip()
        if proj_name.startswith(f"{svc}-") and len(proj_name) > len(svc) + 1:
            proj_name = proj_name[len(svc) + 1:]
    try:
        return pr.import_project(svc, raw, proj_name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileExistsError:
        raise HTTPException(409, f"'{proj_name}' 이미 존재합니다")


# ── Per-project reverse proxy: /pp/{svc}/{proj}/… → that project's instance ────
def _proxy_guard(request: Request, svc: str, proj: str):
    """Enforce enter-permission on the project proxy. A top-level navigation has
    no Authorization header, so the token is read from the `lilak_portal_token`
    cookie (set by the frontend on login) or the header when present."""
    from .proxy import _block_if_mirror, machine_caller
    _block_if_mirror(request, svc, proj)         # mirrored copy → reads only
    db = SessionLocal()
    try:
        user = permissions.user_at_proxy(db, request)
        if not user:
            # Same service-to-service path as /p/ — this is the one a remote DAQ
            # actually needs, since a run boundary is pushed to a PROJECT.
            if machine_caller(request, registry.read_manifest(svc), svc):
                return None
            raise login_redirect_or_401(request)
        if not permissions.can_enter_project(db, user, svc, proj):
            if not permissions.verification_current(user):
                raise HTTPException(403, "이메일 재인증이 필요합니다 (연 1회).")
            raise HTTPException(403, "이 프로젝트에 대한 권한이 없습니다.")
        return user
    finally:
        db.close()


# A service renamed in place: its old address (a bookmark, a tab a page kept, an
# account's recent list) goes to the new one. {old service: (service, project)}.
RENAMED = {"jobbook": ("jobboard", "jobboard")}


@router.api_route("/pp/{svc}/{proj}/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def project_proxy(svc: str, proj: str, path: str, request: Request):
    if svc in RENAMED and not registry.service_dir(svc).exists():
        from fastapi.responses import RedirectResponse
        nsvc, nproj = RENAMED[svc]
        q = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(f"/pp/{nsvc}/{nproj}/{path}{q}", status_code=307)   # 307 keeps the method and body
    _require_multi(svc)
    # Guard hits SQLite synchronously — run it off the event loop (see proxy.py).
    user = await run_in_threadpool(_proxy_guard, request, svc, proj)
    if registry.read_manifest(svc).get("mode") == "static":
        # A webpages page: the portal serves it itself, sandboxed, under a ticket (routers/webpages.py).
        from .webpages import redirect_to_ticket
        return redirect_to_ticket(svc, proj, path, request.scope.get("query_string", b"").decode("latin-1"), user)
    if request.method == "GET" and path == "api/badge":
        if f"{svc}/{proj}" in idle.resting:      # a number for an icon is no reason to start it
            return JSONResponse({})
    elif idle.SWEEP not in request.headers:
        idle.used(svc, proj)
    try:
        base = await run_in_threadpool(pr.target_base, svc, proj)
    except FileNotFoundError:
        raise HTTPException(404, f"'{svc}/{proj}' 프로젝트가 없습니다")
    if not base:
        raise HTTPException(502, f"'{svc}/{proj}' is not reachable")
    qs = request.scope.get("query_string", b"").decode("latin-1")    # not url.query: a # in the path would hide it
    target = f"{base}/{on_wire(path)}" + (f"?{qs}" if qs else "")
    fwd = {}
    for h in ("authorization", "content-type", "accept",
              # Cache validators and ranges, so a build the browser already holds
              # is answered 304 instead of sent again (2.6 MB of script, 2 MB of
              # fonts, on every opening of a service).
              "if-none-match", "if-modified-since", "if-range", "range",
              "x-lang"):            # which language a service writes its errors in (rackstore/lang.py)
        if h in request.headers:
            fwd[h] = request.headers[h]
    fwd["x-lilak-same-host"] = "1" if same_host(request) else "0"    # always said: note hides "open folder" on "0"
    manifest = registry.read_manifest(svc)
    ident = manifest.get("identity") or {}
    carried = cookie_bearer(
        request, ident.get("accepts_portal_token", manifest.get("mode") == "managed"))
    if carried:
        fwd["authorization"] = carried
    return await stream_proxy(request, target, fwd, html_base=f"/pp/{svc}/{proj}",
                              service=service_facts(svc, registry.read_manifest(svc), proj))
