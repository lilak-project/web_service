"""
Per-project permission + annual-verification helpers, shared by the service list,
the project list, and the reverse proxies.

A ServicePermission row with project="" is a *whole-service* grant (covers every
project); a non-empty project grants just that one. Managers bypass everything.
Email verification expires after VERIFY_VALID_DAYS — a stale account keeps its
login and can still SEE its projects, but can't enter them until it re-verifies.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from . import models, security
from .models import VERIFY_VALID_DAYS


def is_admin(user: models.User) -> bool:
    """Global manager — admin everywhere."""
    return user.role == "manager"


def admin_scopes(db: Session, user_id: int) -> list[dict]:
    """The service/project scopes a user is a SCOPED admin of — their own is_admin
    grants plus ones inherited from groups. project="" = whole-service admin;
    non-empty = that project only."""
    seen = set()
    out = []
    rows = db.query(models.ServicePermission).filter(
        models.ServicePermission.user_id == user_id,
        models.ServicePermission.is_admin.is_(True)).all()
    gids = user_group_ids(db, user_id)
    if gids:
        rows += db.query(models.GroupPermission).filter(
            models.GroupPermission.group_id.in_(gids),
            models.GroupPermission.is_admin.is_(True)).all()
    for r in rows:
        key = (r.service_name, r.project)
        if key not in seen:
            seen.add(key)
            out.append({"service": r.service_name, "project": r.project})
    return out


def has_any_admin(db: Session, user_id: int) -> bool:
    """True if the user is a scoped admin of anything, directly or via a group
    (→ dark-grey avatar)."""
    if db.query(models.ServicePermission).filter(
        models.ServicePermission.user_id == user_id,
        models.ServicePermission.is_admin.is_(True),
    ).first() is not None:
        return True
    gids = user_group_ids(db, user_id)
    if not gids:
        return False
    return db.query(models.GroupPermission).filter(
        models.GroupPermission.group_id.in_(gids),
        models.GroupPermission.is_admin.is_(True),
    ).first() is not None


def _scoped_admin(db: Session, user_id: int, svc: str, proj: str) -> bool:
    """An is_admin grant for exactly (svc, proj) — direct or group-inherited."""
    if db.query(models.ServicePermission).filter(
        models.ServicePermission.user_id == user_id,
        models.ServicePermission.service_name == svc,
        models.ServicePermission.project == proj,
        models.ServicePermission.is_admin.is_(True),
    ).first() is not None:
        return True
    gids = user_group_ids(db, user_id)
    if not gids:
        return False
    return db.query(models.GroupPermission).filter(
        models.GroupPermission.group_id.in_(gids),
        models.GroupPermission.service_name == svc,
        models.GroupPermission.project == proj,
        models.GroupPermission.is_admin.is_(True),
    ).first() is not None


def is_service_admin(db: Session, user: models.User, svc: str) -> bool:
    """Global manager, or a whole-service scoped admin of `svc` (direct or group)."""
    if is_admin(user):
        return True
    return _scoped_admin(db, user.id, svc, "")


def is_project_admin(db: Session, user: models.User, svc: str, proj: str) -> bool:
    """Global manager, whole-service admin of `svc`, or the admin of this project."""
    if is_service_admin(db, user, svc):
        return True
    return _scoped_admin(db, user.id, svc, proj)


def verification_current(user: models.User) -> bool:
    """True if the account's email verification is still within its yearly window."""
    if is_admin(user):
        return True
    if not user.email_verified or not user.email_verified_at:
        return False
    return (datetime.utcnow() - user.email_verified_at) <= timedelta(days=VERIFY_VALID_DAYS)


def user_group_ids(db: Session, user_id: int) -> list[int]:
    return [m.group_id for m in db.query(models.GroupMembership).filter(
        models.GroupMembership.user_id == user_id).all()]


# Effective grants = a user's OWN ServicePermission rows ∪ the GroupPermission
# rows of every group they belong to. Helpers below fold both together.
def has_service_grant(db: Session, user_id: int, svc: str) -> bool:
    if db.query(models.ServicePermission).filter(
        models.ServicePermission.user_id == user_id,
        models.ServicePermission.service_name == svc,
        models.ServicePermission.project == "",
    ).first() is not None:
        return True
    gids = user_group_ids(db, user_id)
    if not gids:
        return False
    return db.query(models.GroupPermission).filter(
        models.GroupPermission.group_id.in_(gids),
        models.GroupPermission.service_name == svc,
        models.GroupPermission.project == "",
    ).first() is not None


def project_grants(db: Session, user_id: int, svc: str) -> set[str]:
    out = {r.project for r in db.query(models.ServicePermission).filter(
        models.ServicePermission.user_id == user_id,
        models.ServicePermission.service_name == svc,
        models.ServicePermission.project != "",
    ).all()}
    gids = user_group_ids(db, user_id)
    if gids:
        out |= {r.project for r in db.query(models.GroupPermission).filter(
            models.GroupPermission.group_id.in_(gids),
            models.GroupPermission.service_name == svc,
            models.GroupPermission.project != "",
        ).all()}
    return out


def has_any_grant(db: Session, user_id: int, svc: str) -> bool:
    """Any permission within the service (whole-service or any single project),
    direct OR via a group the user belongs to."""
    if db.query(models.ServicePermission).filter(
        models.ServicePermission.user_id == user_id,
        models.ServicePermission.service_name == svc,
    ).first() is not None:
        return True
    gids = user_group_ids(db, user_id)
    if not gids:
        return False
    return db.query(models.GroupPermission).filter(
        models.GroupPermission.group_id.in_(gids),
        models.GroupPermission.service_name == svc,
    ).first() is not None


def owner_allows(user: models.User, svc: str, proj: str) -> bool:
    """A project whose folder holds `.owner` (a username, written by the service: chat's private rooms)
    is that account's alone, managers included. No such file: no such rule. One that cannot be read
    shuts the project rather than opening it, and so does a folder that is gone (archived, deleted, its
    drive away) where the service has such rooms (`capabilities.owner_rooms`): their messages stay in the portal.
    By username, which no screen changes; an account made after the file was written is a later one that
    took a deleted owner's name, and does not get in.
    # ponytail: by the file's time, so a copy that does not keep times (cp without -p) loses that last check."""
    if not proj:
        return True
    from . import project_runtime, registry
    folder = project_runtime.projects_root(svc) / proj
    try:
        f = folder / ".owner"
        return f.read_text("utf-8").strip() == user.username \
            and user.created_at is not None \
            and user.created_at <= datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).replace(tzinfo=None)   # the DB's: UTC, unmarked
    except (FileNotFoundError, NotADirectoryError):
        return folder.is_dir() or not (registry.read_manifest(svc).get("capabilities") or {}).get("owner_rooms")
    except (OSError, ValueError):
        return False


def can_enter_project(db: Session, user: models.User, svc: str, proj: str) -> bool:
    from . import rooms
    if rooms.guest(user, svc, proj):                 # asked into the room: enters it, runs nothing there
        return verification_current(user)
    if not owner_allows(user, svc, proj):
        return False
    if is_admin(user) or is_project_admin(db, user, svc, proj):
        return True
    if not verification_current(user):
        return False
    return has_service_grant(db, user.id, svc) or (proj in project_grants(db, user.id, svc)) \
        or follows_its_set(db, user, svc, proj)


def follows_its_set(db: Session, user: models.User, svc: str, proj: str) -> bool:
    """A set's inbox (a project of a service whose manifest says `capabilities.inbox`) is open to
    whoever may enter another project of that share set: what waits there is the set's people's to
    decide, so it needs no grant of its own."""
    from . import registry
    if not proj or not (registry.read_manifest(svc).get("capabilities") or {}).get("inbox"):
        return False
    for st in registry.share_sets()[0]:
        m = st.get("members") or {}
        if m.get(svc) == proj:
            return any(can_enter_project(db, user, s, p) for s, p in m.items()
                       if s != svc and not (registry.read_manifest(s).get("capabilities") or {}).get("inbox"))
    return False


def user_from_request(db: Session, token: str | None, path: str = "") -> models.User | None:
    """Resolve a portal user from a raw JWT (used by the proxies, which read it
    from a cookie because a top-level navigation carries no Authorization header)."""
    payload = security.decode_access_token(token) if token else None
    # `portal: true`, as require_portal_user asks: a managed service signs its OWN users' tokens
    # with the same secret (elog), and one of those is not the portal account whose id it shares.
    if not payload or not payload.get("portal"):
        return None
    # A delegated token (scope) counts only at the proxy path its scope names.
    if payload.get("scope") and not security.scope_fits(payload["scope"], path):
        return None
    u = db.query(models.User).filter(models.User.id == int(payload.get("sub", 0))).first()
    from . import prefs
    return u if (u and u.is_active and prefs.session_ok(u, payload)) else None


def user_at_proxy(db: Session, request) -> models.User | None:
    """The portal user behind a proxied request: the Authorization bearer when it is a portal
    token, else the `lilak_portal_token` cookie (a navigation carries no header; a page of a
    service may send that service's own token in the header while the cookie is the person's)."""
    from .proxy_util import portal_cookie
    return (user_from_request(db, security.bearer(request.headers.get("authorization")), request.url.path)
            or user_from_request(db, portal_cookie(request)))
