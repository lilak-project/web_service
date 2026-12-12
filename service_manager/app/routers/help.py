"""Help (#55, #27): how-to and release notes kept as markdown in the repositories, read-only.

Three places, the same ones the note service reads (its "도움말" bundle), so one file is written once:
  - service_manager/docs/*.md           the portal's own guides
  - service_manager/docs/releases/*.md  release notes, YYYY-MM-DD-<title>.md
  - <service folder>/HELP.md            each installed service's own (the folder its manifest starts in,
                                        or the one above it — `…/backend` starts one level down)
Front matter: `title` (else the file name), `order` (smaller first). Only these files are served,
by an id this module makes; a path never comes from the caller.
"""
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import config, models, registry
from ..db import get_db
from ..deps import require_portal_user

router = APIRouter(tags=["help"])

DOCS = config.ROOT / "docs"


def _front(text: str) -> tuple[dict, str]:
    """`---` front matter (key: value lines) and the body after it."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[4:end].splitlines():
        k, _, v = line.partition(":")
        if k.strip():
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, text[end + 4:].lstrip("\n")


def _service_help(name: str) -> Optional[Path]:
    cwd = (registry.read_manifest(name).get("start") or {}).get("cwd")
    if not cwd:
        return None
    for d in (Path(cwd), Path(cwd).parent):
        f = d / "HELP.md"
        if f.is_file():
            return f
    return None


def _docs(visible: Optional[set] = None) -> list[dict]:
    """Every help file there is: {id, kind, title, order, path}. `visible`: the services to include."""
    out = []
    for kind, folder in (("portal", DOCS), ("release", DOCS / "releases")):
        for f in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            out.append({"id": f"{kind}:{f.stem}", "kind": kind, "path": f})
    for name in registry.list_service_names():
        if visible is not None and name not in visible:
            continue
        f = _service_help(name)
        if f:
            out.append({"id": f"service:{name}", "kind": "service", "service": name, "path": f})
    for d in out:
        meta, _ = _front(d["path"].read_text("utf-8"))
        d["title"] = meta.get("title") or d.get("service") or d["path"].stem
        try:
            d["order"] = float(meta.get("order", 1000))
        except ValueError:
            d["order"] = 1000.0
    # Release notes newest first; the rest by order, then title.
    out.sort(key=lambda d: (("portal", "release", "service").index(d["kind"]),
                            -int(d["path"].stem[:10].replace("-", "") or 0) if d["kind"] == "release" and d["path"].stem[:10].replace("-", "").isdigit() else d["order"],
                            d["title"]))
    return out


def _visible(user: models.User, db: Session) -> set:
    from .services import list_services
    return {s["name"] for s in list_services(user, db)}


@router.get("/api/help")
def help_list(user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    return [{k: d[k] for k in ("id", "kind", "title") if k in d} | ({"service": d["service"]} if "service" in d else {})
            for d in _docs(_visible(user, db))]


@router.get("/api/help/doc")
def help_doc(id: str, user: models.User = Depends(require_portal_user), db: Session = Depends(get_db)):
    d = next((x for x in _docs(_visible(user, db)) if x["id"] == id), None)
    if d is None:
        raise HTTPException(404, "도움말을 찾을 수 없습니다.")
    meta, body = _front(d["path"].read_text("utf-8"))
    return {"id": d["id"], "kind": d["kind"], "title": d["title"], "body": body,
            "date": meta.get("date") or (d["path"].stem[:10] if d["kind"] == "release" else None)}
