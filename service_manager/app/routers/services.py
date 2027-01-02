"""
Portal-facing service list + permissions + access requests.

Visibility tiers (per service):
  1 private   — visible only to permitted accounts; hidden otherwise.
  2 protected — visible to all; only permitted may enter, others can request.  ← default
  3 admin     — visible to admins only.
Admins (role "manager") see and enter everything.
"""
from __future__ import annotations

import os
import re
import shutil
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, models, permissions, registry, security, prefs
from ..db import get_db
from ..deps import require_portal_admin, require_portal_user
from ..models import (
    VIS_ADMIN, VIS_PRIVATE, VIS_PROTECTED, VIS_PUBLIC, DEFAULT_VISIBILITY,
    AccessRequest, Service, ServicePermission,
)
from .projects import entry_labels, list_raw_services, split_cards

router = APIRouter(tags=["portal-services"])


# ── Helpers ───────────────────────────────────────────────────────────────────
def _is_admin(user: models.User) -> bool:
    return user.role == "manager"


def first_visibility(name: str) -> int:
    """Who sees a service the portal meets for the first time: its manifest may ask for
    PRIVATE, PROTECTED or ADMIN (`"visibility": 1`, e.g. a service for one group only).
    Never PUBLIC — that stays a manager's choice. Later the row decides, not the manifest."""
    v = registry.read_manifest(name).get("visibility")
    return v if v in (models.VIS_PRIVATE, models.VIS_PROTECTED, models.VIS_ADMIN) else DEFAULT_VISIBILITY


def get_or_create_service(db: Session, name: str, kind: str = "elog") -> Service:
    svc = db.query(Service).filter(Service.name == name).first()
    if svc is None:
        svc = Service(name=name, kind=kind, visibility=first_visibility(name))
        db.add(svc)
        db.flush()
    return svc


def has_permission(db: Session, user_id: int, name: str) -> bool:
    """Any grant within the service (whole-service or a single project)."""
    return permissions.has_any_grant(db, user_id, name)


def _pending(db: Session, user_id: int, name: str, project: str = "") -> bool:
    return db.query(AccessRequest).filter(
        AccessRequest.user_id == user_id,
        AccessRequest.service_name == name,
        AccessRequest.project == project,
        AccessRequest.status == "pending",
    ).first() is not None


def annotate_services(db: Session, user: models.User, raw: list[dict]) -> list[dict]:
    admin = _is_admin(user)
    verified = permissions.verification_current(user)
    out: list[dict] = []
    for p in raw:
        svc = get_or_create_service(db, p["name"], p.get("kind") or "elog")
        if p.get("kind") and svc.kind != p["kind"]:
            svc.kind = p["kind"]          # the row follows its manifest (data_viewer: rack → monitor)
        vis = svc.visibility
        multi = bool(p.get("multi_project"))
        if admin:
            can_enter, can_request = True, False
        elif vis == VIS_PUBLIC:
            can_enter, can_request = True, False
        elif vis == VIS_ADMIN:
            continue
        elif vis == VIS_PRIVATE:
            if not has_permission(db, user.id, p["name"]):
                continue
            can_enter, can_request = True, False
        elif multi:                                   # VIS_PROTECTED, multi-project
            # Open the box to request access to individual projects inside — no
            # all-or-nothing service-level request.
            can_enter, can_request = True, False
        else:                                         # VIS_PROTECTED, single service
            perm = has_permission(db, user.id, p["name"])
            can_enter, can_request = perm, (not perm)
        out.append({
            **p,
            "kind": svc.kind,
            "visibility": vis,
            "can_enter": can_enter,
            "can_request": can_request,
            # view_only: the box opens (to see projects) but entering is blocked
            # until the account re-verifies its email.
            "view_only": (can_enter and not verified and not admin),
            "requested": _pending(db, user.id, p["name"]) if can_request else False,
        })
    db.commit()
    return out


# ── Routes ────────────────────────────────────────────────────────────────────
@router.get("/api/services/{svc}/version")
def service_version(svc: str, user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    """Which code a service runs ({sha, url, pushed} or null): asked of git only here, when its
    manage page opens — not for every service on every /api/services."""
    if not (permissions.is_admin(user) or permissions.is_service_admin(db, user, svc)):
        raise HTTPException(403, "관리자만 볼 수 있습니다.")
    if not registry.manifest_path(svc).exists():
        raise HTTPException(404, "서비스를 찾을 수 없습니다.")
    from .. import gitinfo
    return gitinfo.service_version((registry.read_manifest(svc).get("start") or {}).get("cwd"))


@router.get("/api/services")
def list_services(
    user: models.User = Depends(require_portal_user),
    db: Session = Depends(get_db),
):
    # Which project a card opens straight away is the account's own choice.
    out = entry_labels(split_cards(annotate_services(db, user, prefs.with_entries(user, list_raw_services(), db)), user, db), user)
    if not _is_admin(user):
        # Hidden in manage mode, or inside a group that is hidden as a whole.
        # "No group" hidden takes every service filed nowhere with it.
        from .service_groups import all_groups, loose, own_members
        shown = {m for g in all_groups() if not g.get("hidden") for m in g.get("members", [])}      # a room, or a shortcut's card, may be in both
        in_hidden_group = {m for g in all_groups() if g.get("hidden") for m in own_members(g)} - shown
        filed = {m for g in all_groups() for m in own_members(g)} | shown
        loose_hidden = bool(loose().get("hidden"))
        key = lambda s: f"{s['name']}/{s['project_card']}" if s.get("project_card") else s["name"]   # noqa: E731
        out = [s for s in out if not s.get("hidden") and key(s) not in in_hidden_group
               and not (loose_hidden and key(s) not in filed)]
    return out


class AccessRequestBody(BaseModel):
    service: str
    project: Optional[str] = ""   # a specific project, or "" for a single service


@router.post("/api/access-requests", status_code=201)
def create_access_request(
    body: AccessRequestBody,
    user: models.User = Depends(require_portal_user),
    db: Session = Depends(get_db),
):
    name = body.service
    proj = (body.project or "").strip()
    # Only for what exists: a made-up name would otherwise leave a service row and a
    # request for a manager to puzzle over.
    from .. import project_runtime
    if name not in registry.list_service_names() or \
            (proj and proj not in {p["name"] for p in project_runtime.list_projects(name)}):
        raise HTTPException(status_code=404, detail="서비스를 찾을 수 없습니다.")
    svc = get_or_create_service(db, name)
    if svc.visibility == VIS_ADMIN and not _is_admin(user):
        raise HTTPException(status_code=404, detail="서비스를 찾을 수 없습니다.")
    # A private service is only requestable by someone who can already see it
    # (has some grant in it); otherwise it's hidden.
    if svc.visibility == VIS_PRIVATE and not _is_admin(user) and not permissions.has_any_grant(db, user.id, name):
        raise HTTPException(status_code=404, detail="서비스를 찾을 수 없습니다.")
    already = (permissions.has_service_grant(db, user.id, name) or proj in permissions.project_grants(db, user.id, name)) if proj \
        else has_permission(db, user.id, name)
    if already:
        return {"requested": False, "reason": "already_permitted"}
    if not _pending(db, user.id, name, proj):
        db.add(AccessRequest(user_id=user.id, service_name=name, project=proj))
        db.commit()
    else:                                    # asked again after an opinion: a held one waits again
        from .. import held
        for r in db.query(AccessRequest).filter_by(user_id=user.id, service_name=name, project=proj, status="pending"):
            held.release(held.pid("access", str(r.id)))
    return {"requested": True}


# ── Admin endpoints ───────────────────────────────────────────────────────────
class ServiceMetaBody(BaseModel):
    visibility: Optional[int] = None
    kind: Optional[str] = None


@router.get("/api/admin/services")
def admin_list_services(
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    rows = {s.name: s for s in db.query(Service).all()}
    out = []
    for p in list_raw_services():
        s = rows.get(p["name"]) or get_or_create_service(db, p["name"], p.get("kind") or "elog")
        out.append({"name": p["name"], "running": p["running"],
                    "kind": s.kind, "visibility": s.visibility, "mode": p.get("mode"),
                    "multi_project": p.get("multi_project"), "import_export": p.get("import_export")})
    db.commit()
    return out


@router.put("/api/admin/services/{name}")
def admin_set_service(
    name: str, body: ServiceMetaBody,
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    svc = get_or_create_service(db, name)
    if body.visibility is not None:
        if body.visibility not in (VIS_PUBLIC, VIS_PRIVATE, VIS_PROTECTED, VIS_ADMIN):
            raise HTTPException(status_code=400, detail="visibility must be 1, 2 or 3")
        svc.visibility = body.visibility
    if body.kind is not None:
        svc.kind = body.kind
    db.commit()
    return {"name": svc.name, "kind": svc.kind, "visibility": svc.visibility}


class ServiceAppearanceBody(BaseModel):
    icon: Optional[str] = None
    color: Optional[str] = None
    label: Optional[str] = None


class ServiceOrderBody(BaseModel):
    names: list[str]


# NOTE: registered before the generic `/{name}` PUT so "service-order" isn't
# swallowed as a service name. (Distinct path avoids the collision entirely.)
@router.put("/api/admin/service-order")
def admin_set_order(
    body: ServiceOrderBody,
    _: models.User = Depends(require_portal_admin),
):
    """Persist the Home display order (manage mode). Writes an `order` index into
    each named service's manifest; the service list sorts by it."""
    n = 0
    for i, name in enumerate(body.names):
        if registry.service_dir(name).exists():
            manifest = registry.read_manifest(name)
            manifest["order"] = i
            registry.write_manifest(name, manifest)
            n += 1
    return {"ok": True, "count": n}


@router.put("/api/admin/services/{name}/appearance")
def admin_set_appearance(
    name: str, body: ServiceAppearanceBody,
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    """Edit a service's card icon + colour + display name (stored in its manifest,
    surfaced in the Home list). All optional; a blank value clears the override."""
    if not registry.service_dir(name).exists():
        raise HTTPException(404, f"'{name}' 서비스를 찾을 수 없습니다.")
    manifest = registry.read_manifest(name)
    if body.icon is not None:
        icon = registry.clean_icon(body.icon)
        manifest["icon"] = icon or None
    if body.color is not None:
        color = body.color.strip()
        if color and not re.match(r"^#[0-9a-fA-F]{6}$", color):
            raise HTTPException(400, "color는 #rrggbb 형식이어야 합니다.")
        manifest["color"] = color or None
    if body.label is not None:
        manifest["label"] = body.label.strip() or None
        manifest.pop("labels", None)     # the name just typed is the name, in every language
    registry.write_manifest(name, manifest)
    return {"name": name, "icon": manifest.get("icon"),
            "color": manifest.get("color"), "label": manifest.get("label")}


@router.get("/api/admin/users")
def admin_list_users(
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    from datetime import datetime as _dt
    # group memberships, one query
    gnames = {g.id: g.name for g in db.query(models.Group).all()}
    memb: dict[int, list] = {}
    for m in db.query(models.GroupMembership).all():
        memb.setdefault(m.user_id, []).append({"id": m.group_id, "name": gnames.get(m.group_id)})
    # direct (per-user) service permissions, one query
    perms: dict[int, list] = {}
    for p in db.query(ServicePermission).all():
        perms.setdefault(p.user_id, []).append({"service": p.service_name, "project": p.project or None, "admin": bool(p.is_admin)})
    # group grants (inherited by members), one query, indexed by group
    gperms: dict[int, list] = {}
    for p in db.query(models.GroupPermission).all():
        gperms.setdefault(p.group_id, []).append({"service": p.service_name, "project": p.project or None})
    out = []
    for u in db.query(models.User).order_by(models.User.id.asc()).all():
        left = None
        if u.email_verified_at:
            left = models.VERIFY_VALID_DAYS - (_dt.utcnow() - u.email_verified_at).days
        inherited = [{"service": pp["service"], "project": pp["project"], "group": gm.get("name")}
                     for gm in memb.get(u.id, []) for pp in gperms.get(gm["id"], [])]
        uperms = perms.get(u.id, [])
        scoped = any(pp.get("admin") for pp in uperms)
        # Same rule as accounts.effective_color, but fed from the batched `perms`
        # above so listing every user stays one query, not one per user.
        color = config.avatar_color(manager=u.role == "manager", scoped_admin=scoped,
                                    stored=u.profile_color)
        out.append({"id": u.id, "username": u.username, "email": u.email, "role": u.role,
                    "is_active": u.is_active,
                    "display_name": u.display_name, "pending_email": u.pending_email,
                    "verification_current": permissions.verification_current(u),
                    "verify_days_left": left, "groups": memb.get(u.id, []),
                    "permissions": uperms,
                    "inherited_permissions": inherited,
                    "admin_scopes": [pp for pp in uperms if pp.get("admin")],
                    "scoped_admin": scoped,
                    "profile_shape": u.profile_shape,
                    "profile_color": color})
    return out


class PermissionBody(BaseModel):
    user_id: int
    service: str
    project: Optional[str] = ""   # "" = whole-service grant
    admin: Optional[bool] = None  # make (or unmake) them a scoped admin of this scope; None = leave as is


@router.post("/api/admin/permissions", status_code=201)
def admin_grant(
    body: PermissionBody,
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    proj = (body.project or "").strip()
    exists = db.query(ServicePermission).filter(
        ServicePermission.user_id == body.user_id,
        ServicePermission.service_name == body.service,
        ServicePermission.project == proj,
    ).first()
    if exists:
        if body.admin is not None:             # a plain re-grant must not quietly take the admin flag away
            exists.is_admin = body.admin
    else:
        db.add(ServicePermission(user_id=body.user_id, service_name=body.service, project=proj, is_admin=bool(body.admin)))
    for r in db.query(AccessRequest).filter(
        AccessRequest.user_id == body.user_id,
        AccessRequest.service_name == body.service,
        AccessRequest.project == proj,
        AccessRequest.status == "pending",
    ).all():
        r.status = "approved"
    db.commit()
    return {"granted": True}


@router.delete("/api/admin/permissions")
def admin_revoke(
    body: PermissionBody,
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    db.query(ServicePermission).filter(
        ServicePermission.user_id == body.user_id,
        ServicePermission.service_name == body.service,
        ServicePermission.project == (body.project or "").strip(),
    ).delete()
    db.commit()
    return {"granted": False}


@router.get("/api/services/{svc}/admins")
def service_admins(svc: str, _: models.User = Depends(require_portal_admin), db: Session = Depends(get_db)):
    """Who administers this service — global managers (all projects) + scoped admins
    (whole-service or a single project). For the manage-mode "who runs this" view."""
    rows = db.query(ServicePermission).filter(
        ServicePermission.service_name == svc, ServicePermission.is_admin.is_(True)).all()
    uids = {r.user_id for r in rows}
    unames = {u.id: u.username for u in db.query(models.User).filter(models.User.id.in_(uids)).all()} if uids else {}
    scoped = [{"username": unames.get(r.user_id, str(r.user_id)), "project": r.project or None} for r in rows]
    # Group-inherited admins: an is_admin group grant makes every member a scoped admin.
    grows = db.query(models.GroupPermission).filter(
        models.GroupPermission.service_name == svc, models.GroupPermission.is_admin.is_(True)).all()
    if grows:
        gnames = {g.id: g.name for g in db.query(models.Group).filter(
            models.Group.id.in_({r.group_id for r in grows})).all()}
        for r in grows:
            members = db.query(models.GroupMembership).filter(
                models.GroupMembership.group_id == r.group_id).all()
            mnames = {u.id: u.username for u in db.query(models.User).filter(
                models.User.id.in_({m.user_id for m in members})).all()}
            for m in members:
                scoped.append({"username": mnames.get(m.user_id, str(m.user_id)),
                               "project": r.project or None, "group": gnames.get(r.group_id)})
    managers = [u.username for u in db.query(models.User).filter(models.User.role == "manager").all()]
    return {"managers": managers, "scoped": scoped}


@router.get("/api/admin/permissions")
def admin_list_permissions(
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    return [{"user_id": p.user_id, "service": p.service_name, "project": p.project}
            for p in db.query(ServicePermission).all()]


def _to_resolve(db: Session, user: models.User) -> list:
    """The pending requests this account may answer: a manager all of them, a service or
    project admin those for what they administer."""
    return [r for r in db.query(AccessRequest).filter(AccessRequest.status == "pending").all()
            if permissions.is_project_admin(db, user, r.service_name, r.project)]


@router.get("/api/access-requests")
def my_requests(user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    """What the account card counts: requests waiting for this account's answer, and the
    answers to its own that it has not looked at yet."""
    from .. import held
    seen = set(prefs.get(user).get("req_seen") or [])
    said = prefs.get(user).get("held_seen") or {}        # {pid: opinions read so far}
    mine = db.query(AccessRequest).filter(AccessRequest.user_id == user.id).order_by(AccessRequest.id.desc()).limit(20).all()
    rows = []
    for r in mine:
        # A pending one a manager put on hold says so, with the opinions (to read, and to ask again).
        p = held.pid("access", str(r.id))
        h = held.get(p) if r.status == "pending" else {"held": False, "comments": []}
        rows.append({"id": r.id, "service": r.service_name, "project": r.project,
                     "status": "held" if h["held"] else r.status, "comments": h["comments"],
                     "created_at": r.created_at.isoformat() if r.created_at else None,
                     "unseen": (r.status != "pending" and r.id not in seen) or len(h["comments"]) > int(said.get(p) or 0)})
    out = {"mine": rows, "unseen": sum(r["unseen"] for r in rows), "to_resolve": len(_to_resolve(db, user))}
    if user.pending_email:                   # its change of address, waiting or held with an opinion
        p = held.pid("email", str(user.id))
        h = held.get(p)
        out["email"] = {"pending": user.pending_email, "status": "held" if h["held"] else "waiting", "comments": h["comments"]}
        out["unseen"] += len(h["comments"]) > int(said.get(p) or 0)
    if permissions.is_admin(user):           # host paths a service asked for, waiting for a manager
        from . import reach
        out["paths_waiting"] = reach.waiting()
    return out


@router.post("/api/access-requests/seen")
def my_requests_seen(user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    rows = db.query(AccessRequest.id).filter(AccessRequest.user_id == user.id, AccessRequest.status != "pending") \
        .order_by(AccessRequest.id.desc()).limit(20).all()
    from .. import held
    pids = [held.pid("email", str(user.id))] + [held.pid("access", str(r.id)) for r in db.query(AccessRequest.id).filter(
        AccessRequest.user_id == user.id, AccessRequest.status == "pending").all()]
    prefs.put(user, req_seen=[r.id for r in rows],
              held_seen={p: n for p in pids if (n := len(held.get(p)["comments"]))})
    db.commit()
    return {"ok": True}


@router.get("/api/admin/access-requests")
def admin_list_requests(
    user: models.User = Depends(require_portal_user),
    db: Session = Depends(get_db),
):
    rows = _to_resolve(db, user)
    users = {u.id: u for u in db.query(models.User).all()}
    return [
        {"id": r.id, "user_id": r.user_id,
         "username": users[r.user_id].username if r.user_id in users else None,
         "service": r.service_name, "project": r.project,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]


class ResolveBody(BaseModel):
    action: str   # "approve" | "reject"


@router.post("/api/admin/access-requests/{rid}")
def admin_resolve_request(
    rid: int, body: ResolveBody,
    user: models.User = Depends(require_portal_user),
    db: Session = Depends(get_db),
):
    r = db.query(AccessRequest).filter(AccessRequest.id == rid).first()
    if not r or not permissions.is_project_admin(db, user, r.service_name, r.project):
        raise HTTPException(status_code=404, detail="요청을 찾을 수 없습니다.")
    if body.action == "approve":
        exists = db.query(ServicePermission).filter(
            ServicePermission.user_id == r.user_id,
            ServicePermission.service_name == r.service_name,
            ServicePermission.project == r.project,
        ).first()
        if not exists:
            db.add(ServicePermission(user_id=r.user_id, service_name=r.service_name, project=r.project))
        r.status = "approved"
    elif body.action == "reject":
        r.status = "rejected"
    else:
        raise HTTPException(status_code=400, detail="action must be approve or reject")
    db.commit()
    from .. import held
    held.drop(held.pid("access", str(r.id)))
    return {"id": rid, "status": r.status}


# ── Handshake self-registration ───────────────────────────────────────────────
# A service registers ITSELF in one call: it POSTs its descriptor with the
# registration token (no admin form). Repeating the call updates the entry
# (re-handshake). Defaults to an `external` service announcing its own URL.

class HandshakeBody(BaseModel):
    name: str
    kind: str = "service"
    mode: str = "external"
    url: Optional[str] = None
    token: Optional[str] = None
    health: Optional[str] = "/"
    entry: Optional[str] = "/"
    accepts_portal_token: bool = False
    multi_project: bool = False
    import_export: bool = False
    link_by: str = "email"


class AutostartBody(BaseModel):
    autostart: bool


@router.put("/api/admin/services/{name}/autostart")
def admin_set_autostart(name: str, body: AutostartBody,
                        _: models.User = Depends(require_portal_admin)):
    """Whether the portal brings this service up when IT starts.

    Lives in the manifest, so it travels with the service's data. A multi-project
    service keeps a list of projects instead of a bare true; toggling it on here
    means "every project you already have", which is the only sensible reading
    without asking which — the list form is for editing by hand or by seed.
    """
    if not registry.service_dir(name).exists():
        raise HTTPException(404, f"'{name}' 없음")
    manifest = registry.read_manifest(name)
    multi = bool((manifest.get("capabilities") or {}).get("multi_project"))
    if not body.autostart:
        manifest.pop("autostart", None)
    elif multi and not isinstance(manifest.get("autostart"), list):
        manifest["autostart"] = True
    else:
        manifest["autostart"] = manifest.get("autostart") if multi else True
    registry.write_manifest(name, manifest)
    return {"ok": True, "name": name, "autostart": manifest.get("autostart", False)}


@router.get("/api/admin/handshake-info")
def handshake_info(_: models.User = Depends(require_portal_admin)):
    """The portal URL + registration token an admin pastes into a service's
    handshake script (token is admin-only)."""
    return {"portal_url": config.BASE_URL, "register_token": config.REGISTER_TOKEN,
            "endpoint": f"{config.BASE_URL}/api/handshake"}


@router.post("/api/handshake", status_code=201)
def handshake(body: HandshakeBody, authorization: Optional[str] = Header(default=None),
             db: Session = Depends(get_db)):
    if not config.REGISTER_ENABLED:
        # Refuse rather than accept the public default token (which would let anyone
        # register a service on an exposed portal). Set PORTAL_REGISTER_TOKEN to use.
        raise HTTPException(503, "self-registration is disabled (set PORTAL_REGISTER_TOKEN)")
    if security.bearer(authorization) != config.REGISTER_TOKEN:
        raise HTTPException(401, "유효하지 않은 등록 토큰입니다.")
    name = body.name.strip()
    if not registry.valid_name(name):
        raise HTTPException(400, "이름은 영문자·숫자·_·- 만 가능합니다 (1~64자)")
    if body.mode not in ("managed", "external"):
        raise HTTPException(400, "mode must be 'managed' or 'external'")
    if body.mode == "external" and not (body.url or "").strip():
        raise HTTPException(400, "external 서비스는 url이 필요합니다.")

    sdir = registry.service_dir(name)
    existed = sdir.exists()
    # Layer the descriptor over the existing manifest (so a re-handshake updates
    # only what it sends), or over kind defaults for a brand-new service.
    manifest = registry.read_manifest(name) if existed else registry.default_manifest(body.kind, body.mode)
    # A service the portal runs stays one: the shared registration token must
    # not turn it into a forward to somewhere else (and every user's token with it).
    if existed and manifest.get("mode") == "managed" and body.mode != "managed":
        raise HTTPException(409, f"'{name}' 은 포털이 실행하는 서비스라 등록으로 바꿀 수 없습니다.")
    manifest.update({
        "kind": body.kind, "mode": body.mode,
        "health": body.health or "/", "entry": body.entry or "/",
        "identity": {"accepts_portal_token": body.accepts_portal_token, "link_by": body.link_by or "email"},
        # A project-creating (multi-project) service gets import/export by default.
        "capabilities": {"multi_project": body.multi_project,
                         "import_export": body.import_export or body.multi_project},
    })
    if body.mode == "external":
        manifest["url"] = body.url.strip()
        manifest["token"] = body.token or None
    if not existed:
        sdir.mkdir(parents=True)
    registry.write_manifest(name, manifest)
    get_or_create_service(db, name, body.kind)   # default visibility on first sight
    db.commit()
    return {"ok": True, "name": name, "updated": existed,
            "entry": f"{config.BASE_URL}/p/{name}{manifest.get('entry', '/')}"}


# ── External service registration (Phase B) ───────────────────────────────────

def _probe(url: str, token: Optional[str], health: str) -> dict:
    """GET <url><health> (with optional bearer); 'reachable' means it answered
    below 500 (a 401/403 still proves it's up)."""
    if not url:
        return {"reachable": False, "detail": "url required"}
    probe = url.rstrip("/") + "/" + (health or "/").lstrip("/")
    req = urllib.request.Request(probe, method="GET")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            return {"reachable": r.status < 500, "status": r.status}
    except urllib.error.HTTPError as e:
        return {"reachable": e.code < 500, "status": e.code}
    except Exception as e:
        return {"reachable": False, "detail": str(e)}


class ExternalProbeBody(BaseModel):
    url: str
    token: Optional[str] = None
    health: Optional[str] = "/"


@router.post("/api/admin/external-services/test")
def admin_test_external(
    body: ExternalProbeBody,
    _: models.User = Depends(require_portal_admin),
):
    return _probe(body.url, body.token, body.health or "/")


class ServiceRegisterBody(BaseModel):
    name: str
    kind: str = "elog"
    mode: str = "managed"              # managed | external
    visibility: Optional[int] = None
    # Intake answers (capabilities + identity)
    accepts_portal_token: bool = False   # Q1 login → SSO
    multi_project: bool = False          # Q2 multi-project (model A: portal manages)
    import_export: bool = False          # Q8 import/export channel
    # managed
    start_cmd: Optional[str] = None
    start_cwd: Optional[str] = None
    start_env: Optional[dict] = None     # env mapping; values may use {project} etc.
    # external
    url: Optional[str] = None
    token: Optional[str] = None
    # both
    health: Optional[str] = "/"
    entry: Optional[str] = "/"
    link_by: str = "email"


@router.post("/api/admin/services", status_code=201)
def admin_register_service(
    body: ServiceRegisterBody,
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    """Unified registration for a managed OR external service. Captures the
    intake answers as manifest capabilities + identity (see AI_SERVICE_GUIDE)."""
    name = body.name.strip()
    if not registry.valid_name(name):
        raise HTTPException(400, "이름은 영문자·숫자·_·- 만 가능합니다 (1~64자)")
    if body.mode not in ("managed", "external"):
        raise HTTPException(400, "mode must be 'managed' or 'external'")
    if body.mode == "external" and not (body.url or "").strip():
        raise HTTPException(400, "external 서비스는 url이 필요합니다.")
    sdir = registry.service_dir(name)
    if sdir.exists():
        raise HTTPException(409, f"'{name}' 이미 존재합니다")

    manifest = {
        "kind": body.kind,
        "mode": body.mode,
        "health": body.health or "/",
        "entry": body.entry or "/",
        "identity": {"accepts_portal_token": body.accepts_portal_token, "link_by": body.link_by or "email"},
        # A project-creating (multi-project) service gets import/export by default.
        "capabilities": {"multi_project": body.multi_project,
                         "import_export": body.import_export or body.multi_project},
        "icon": None,
        "color": None,
    }
    if body.mode == "managed":
        manifest["start"] = {"cmd": (body.start_cmd or "uvicorn main:app"),
                             "cwd": (body.start_cwd or None), "env": (body.start_env or {})}
    else:
        manifest["url"] = body.url.strip()
        manifest["token"] = (body.token or None)

    sdir.mkdir(parents=True)
    if body.mode == "managed":
        (sdir / "uploads").mkdir(exist_ok=True)
    registry.write_manifest(name, manifest)

    svc = get_or_create_service(db, name, body.kind)
    if body.visibility in (VIS_PUBLIC, VIS_PRIVATE, VIS_PROTECTED, VIS_ADMIN):
        svc.visibility = body.visibility
    db.commit()
    return {"name": name, "kind": body.kind, "mode": body.mode}


@router.delete("/api/admin/services/{name}")
def admin_remove_service(
    name: str,
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    """Remove a service (any mode) + its portal-DB rows. Managed services are
    stopped first; external ones just drop the registry entry."""
    sdir = registry.service_dir(name)
    if not sdir.exists():
        raise HTTPException(404, f"'{name}' 없음")
    from ..adapters import get_adapter
    manifest = registry.read_manifest(name)
    try:
        get_adapter(manifest).stop(name, manifest)
    except Exception:
        pass
    shutil.rmtree(sdir)
    # Default-layout scaffolded services keep their CODE at SERVICES_ROOT/<name>,
    # separate from the data dir just removed. Drop it too so the name is fully free
    # to recreate (the scaffold's create-check looks at BOTH dirs). Guard hard: only
    # a plain folder directly under SERVICES_ROOT with NO .git — never a co-located
    # repo/submodule (nptoy, elog, lilak_ui, …).
    try:
        services_root = Path(os.environ.get("PORTAL_SERVICES_ROOT", str(config.ROOT.parent)))
        code_dir = services_root / name
        # …and only a service's own code (it has the portal's start script),
        # never the data root or the portal beside it.
        if (code_dir.is_dir() and code_dir.parent == services_root and not (code_dir / ".git").exists()
                and (code_dir / "portal-serve.sh").is_file()
                and code_dir.resolve() not in (config.DATA_ROOT.resolve(), config.ROOT.resolve())):
            shutil.rmtree(code_dir)
    except Exception:
        pass
    registry.tombstone(name)                 # keep it gone across redeploys (no re-seed)
    db.query(Service).filter(Service.name == name).delete()
    db.query(ServicePermission).filter(ServicePermission.service_name == name).delete()
    db.query(AccessRequest).filter(AccessRequest.service_name == name).delete()
    db.commit()
    return {"deleted": name}


@router.get("/api/admin/services/{name}/log")
def admin_service_log(
    name: str,
    lines: int = 400,
    _: models.User = Depends(require_portal_admin),
):
    """Tail a managed service's captured stdout/stderr (data/<name>/service.log,
    truncated each start). Manager-only. Returns the last `lines` lines."""
    from .. import project_runtime as pr
    sdir = registry.service_dir(name)
    if not sdir.exists():
        raise HTTPException(404, f"'{name}' 없음")
    logp = sdir / "service.log"
    try:
        text = pr.tail_text(logp, lines)
    except OSError as e:
        raise HTTPException(500, f"로그를 읽을 수 없습니다: {e}")
    return {"name": name, "path": str(logp), "text": text}


def _drop_service_rows(db: Session, name: str) -> None:
    db.query(Service).filter(Service.name == name).delete()
    db.query(ServicePermission).filter(ServicePermission.service_name == name).delete()
    db.query(AccessRequest).filter(AccessRequest.service_name == name).delete()
    db.commit()


@router.post("/api/admin/services/{name}/archive")
def admin_archive_service(
    name: str,
    _: models.User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
):
    """Data-only delete: stop the service, drop its data, but keep its definition in
    the archive (보관함) so it can be restored or permanently deleted later."""
    if not registry.service_dir(name).exists():
        raise HTTPException(404, f"'{name}' 없음")
    from ..adapters import get_adapter
    manifest = registry.read_manifest(name)
    try:
        get_adapter(manifest).stop(name, manifest)
    except Exception:
        pass
    registry.archive_service(name)
    _drop_service_rows(db, name)
    return {"archived": name}


@router.get("/api/admin/archived")
def admin_list_archived(_: models.User = Depends(require_portal_admin)):
    out = []
    for n in registry.list_archived():
        m = registry.read_archived_manifest(n)
        out.append({"name": n, "label": m.get("label") or n, "icon": m.get("icon"),
                    "color": m.get("color"), "kind": m.get("kind")})
    return out


@router.post("/api/admin/archived/{name}/restore")
def admin_restore_service(name: str, _: models.User = Depends(require_portal_admin)):
    if name not in registry.list_archived():
        raise HTTPException(404, f"'{name}' 보관함에 없음")
    registry.restore_service(name)
    return {"restored": name}


@router.delete("/api/admin/archived/{name}")
def admin_purge_archived(name: str, _: models.User = Depends(require_portal_admin)):
    if name not in registry.list_archived():
        raise HTTPException(404, f"'{name}' 보관함에 없음")
    registry.purge_archived(name)
    return {"purged": name}
