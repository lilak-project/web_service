"""
Home cover customisation — the admin "manage mode" also covers the built-in cards
(lilak icon, create service), which have no manifest. Their label/icon/colour
overrides and the unified card order (builtins + services) live in one small store:
`data/_portal/home.json`.

Service order is ALSO mirrored into each service's manifest so non-admins (who
never read this store) see the same ordering.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import config, models, registry
from ..deps import require_portal_admin

router = APIRouter(tags=["portal-home"])

_FILE = config.DATA_ROOT / "_portal" / "home.json"
_BUILTINS = ("iconlab", "newservice", "store", "links", "rack", "live", "prev", "prev2", "inbox")


def _read() -> dict:
    try:
        d = json.loads(_FILE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("order", [])
            d.setdefault("builtins", {})
            d.setdefault("hidden_services", [])
            d.setdefault("live_hidden", [])
            d.setdefault("live_public", [])
            d.setdefault("split_cards", [])
            return d
    except Exception:
        pass
    return {"order": [], "builtins": {}, "hidden_services": [], "live_hidden": [], "live_public": [], "split_cards": []}


def live_public() -> set[str]:
    """Services whose live numbers a visitor may see without signing in."""
    return set(_read().get("live_public") or [])


def split_cards() -> set[str]:
    """Multi-project services drawn as one cover card per project, so that their
    projects can sit in different groups."""
    return set(_read().get("split_cards") or [])


def live_hidden() -> set[str]:
    """Services kept off the LIVE wall only; still on the cover."""
    return set(_read().get("live_hidden") or [])


def hidden_services() -> set[str]:
    """Services taken off THIS portal's cover in manage mode. Per server, like the
    builtin hides. Managers still see them in manage mode (dimmed); nobody sees
    them on the normal cover or in live mode."""
    return set(_read().get("hidden_services") or [])


def _write(d: dict) -> None:
    _FILE.parent.mkdir(parents=True, exist_ok=True)
    registry._atomic_write_text(_FILE, json.dumps(d, ensure_ascii=False, indent=2))


@router.post("/api/admin/home-backup")
def backup_home(_: models.User = Depends(require_portal_admin)):
    """A copy of the cover's arrangement (home.json, service_groups.json) in data/_backups, made before
    a change that rewrites much of it at once (Manage → Default → "Same as my sidebar")."""
    import shutil
    from datetime import datetime
    out = config.DATA_ROOT / "_backups" / f"home-{datetime.now():%Y%m%d-%H%M%S-%f}"
    out.mkdir(parents=True, exist_ok=True)
    kept = []
    for name in ("home.json", "service_groups.json"):
        src = config.DATA_ROOT / "_portal" / name
        if src.is_file():
            shutil.copy2(src, out / name)
            kept.append(name)
    return {"dir": f"_backups/{out.name}", "files": kept}


@router.get("/api/admin/home")
def get_home(_: models.User = Depends(require_portal_admin)):
    return _read()


class OrderBody(BaseModel):
    keys: list[str]      # e.g. ["@iconlab", "elog", "asset_manager", "@newservice"]


@router.put("/api/admin/home-order")
def set_order(body: OrderBody, _: models.User = Depends(require_portal_admin)):
    d = _read()
    d["order"] = body.keys
    _write(d)
    # Mirror the relative service order into manifests (non-admins sort by that).
    i = 0
    for k in body.keys:
        if k.startswith("@") or k.startswith("#") or "/" in k:      # "/": one project's card
            continue
        if registry.service_dir(k).exists():
            m = registry.read_manifest(k)
            m["order"] = i
            registry.write_manifest(k, m)
            i += 1
    from . import service_groups
    service_groups.set_orders(body.keys)
    return {"ok": True}


class HiddenServiceBody(BaseModel):
    name: str
    hidden: Optional[bool] = None        # off the cover (and therefore off the live wall)
    live_hidden: Optional[bool] = None   # off the live wall only
    live_public: Optional[bool] = None   # on the signed-out live wall too
    split: Optional[bool] = None         # one card per project instead of one for the service


@router.put("/api/admin/home-service")
def set_service_hidden(body: HiddenServiceBody, _: models.User = Depends(require_portal_admin)):
    if not registry.valid_name(body.name):
        raise HTTPException(400, "잘못된 서비스 이름")
    d = _read()
    for key, flag in (("hidden_services", body.hidden), ("live_hidden", body.live_hidden),
                      ("live_public", body.live_public)):
        if flag is None:
            continue
        current = set(d.get(key) or [])
        (current.add if flag else current.discard)(body.name)
        d[key] = sorted(current)
    if body.split is not None:
        _set_split(d, body.name, body.split)
    _write(d)
    if body.split is not None:                   # the sets' fixed groups hold their own projects, no others
        from . import service_groups
        service_groups.sync_set_groups()
        d = _read()
    return {"name": body.name, "split": body.name in d["split_cards"], "hidden": body.name in d["hidden_services"], "live_hidden": body.name in d["live_hidden"],
            "live_public": body.name in d.get("live_public", [])}


def _set_split(d: dict, name: str, on: bool) -> None:
    """Turn a service's card into one per project, or back. The new cards take the
    old one's place in its group and in the order, so nothing jumps on the cover."""
    from . import service_groups
    m = registry.read_manifest(name)
    if not (m.get("capabilities") or {}).get("multi_project"):
        raise HTTPException(400, "프로젝트가 여러 개인 서비스만 나눌 수 있습니다.")
    # A service with projects in two share sets stays one card per project: each set's fixed
    # group holds its own, and one card could sit in only one of them.
    if not on and len({(s.get("members") or {}).get(name) for s in registry.share_sets()[0] if name in (s.get("members") or {})}
                      | {k.split("/")[1] for s in registry.share_sets()[0] for k in s.get("links") or [] if k.startswith(f"{name}/")}) > 1:
        raise HTTPException(409, "두 공유 세트에 걸친 서비스는 프로젝트별 카드로 둡니다.")
    from .. import project_runtime as pr
    projs = [p["name"] for p in pr.list_projects(name)]
    current = set(d["split_cards"])
    (current.add if on else current.discard)(name)
    d["split_cards"] = sorted(current)
    d["order"] = service_groups.swap_card(d["order"], name, projs, on)
    service_groups.split_members(name, projs, on)


class BuiltinBody(BaseModel):
    key: str
    label: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    # Take the card off this portal's home screen. Per-SERVER, not per-build: it
    # lives in the data volume beside the label/colour overrides, so a site that
    # has no use for the icon editor or the scaffolder drops them without forking
    # the code, and a redeploy of the same image keeps the choice.
    hidden: Optional[bool] = None


@router.put("/api/admin/home-builtin")
def set_builtin(body: BuiltinBody, _: models.User = Depends(require_portal_admin)):
    if body.key not in _BUILTINS:
        raise HTTPException(400, "알 수 없는 빌트인입니다.")
    d = _read()
    b = d.setdefault("builtins", {}).setdefault(body.key, {})
    if body.label is not None:
        b["label"] = body.label.strip() or None
    if body.icon is not None:
        b["icon"] = registry.clean_icon(body.icon) or None
    if body.color is not None:
        color = body.color.strip()
        if color and not re.match(r"^#[0-9a-fA-F]{6}$", color):
            raise HTTPException(400, "color는 #rrggbb 형식이어야 합니다.")
        b["color"] = color or None
    if body.hidden is not None:
        b["hidden"] = bool(body.hidden)
    _write(d)
    return {"ok": True, "builtins": d["builtins"]}
