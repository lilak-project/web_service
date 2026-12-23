"""One file browser for every NEON Python service (neon_ui FileDialog on the page).

    from lilak_daq.files import make_router
    app.include_router(make_router(
        roots=["/data/ganil", "/data/mutant"],
        patterns=[{"name": "mfm", "label": "MFM", "rule": "run_{run:04d}*.mfm"}],
        store=DATA_DIR / "files",            # where each person's Recent/Favorites live
    ))

The contract (scope's Rust server answers the same):

    GET  /api/files?path=P           {path, parent, roots, entries:[{name, path, isDirectory, size, mtime}], truncated}
    GET  /api/files?path=P&q=NAME    the same, entries = files under P whose name holds NAME
    GET  /api/files?run=N&pattern=K  entries = files under every root named by pattern K for run N
                                     (&path=P: only under folder P)
    GET  /api/files/patterns         [{name, label, rule}]
    GET  /api/files/marks            {recent:[path], favorites:[path]}   the caller's own
    PUT  /api/files/marks/favorite   {path, on}
    POST /api/files/marks/recent     {paths}

`path` empty means the first root. Paths go out absolute and real (symlinks resolved).
`rule` is a glob on the file's name with Python format fields: `{run}`, `{run:04d}`.
`truncated` is true when a search stopped at LIMIT hits.

Safety
  * Nothing outside the roots: every path is resolved (realpath: `..` and symlinks
    followed) and must then lie in a resolved root, compared by path component, not by
    string prefix (/data/ganil2 is not inside /data/ganil). Entries whose real target
    is outside -- a symlink out -- are left out of listings and searches.
  * Under the portal, only those the service lets in browse: `allow(request)` (the
    service's own control check), else a portal manager. A signed-in account alone is
    not enough -- these are host folders. Marks are per person, each changes only their
    own. Run on its own (no PORTAL_DATA_ROOT/PORTAL_SERVICE) it is one local user.
  * Each local root must also be approved as an outside path (lilak_portal_auth.reach,
    with `why`); one that is not is left out, as if not configured.
  * Hidden names (starting with ".") are never listed or found, but for those named in
    `dots` (compass shows the DAQ host's `.compass`, where CoMPASS keeps settings.xml).
  * Searches stop after LIMIT hits and MAX_DEPTH folders down.

`lister` reads folders. The default reads this machine; another (compass's SSH folders)
supplies `realpath(p) -> str` and `scandir(p) -> [{name, path, isDirectory, size, mtime}]`;
a remote one saves round trips with `realpaths([p]) -> [str]` and a `real` field on each
scanned entry (its resolved path). scandir raises FileNotFoundError / NotADirectoryError.

`context(request) -> (roots, lister)` picks both per request instead -- one router for
several remote machines, e.g. prefix="/api/sources/{sid}/files" reading the sid.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Callable, Iterable, Optional

from fastapi import APIRouter, Body, HTTPException, Request
from starlette.concurrency import run_in_threadpool

LIMIT = 500        # hits a search returns at most
MAX_DEPTH = 8      # folders a search goes down
RECENT = 30        # how many recent files are kept per person
#: Writes that change only the caller's own marks: a service whose writes need control
#: (monitoring vs control) lets these through, as reading is (the router still needs a signed-in person).
MARK_PATHS = {"/api/files/marks/favorite", "/api/files/marks/recent"}


def is_mark_path(path: str) -> bool:
    """MARK_PATHS under any prefix (compass's /api/sources/<id>/files/marks/...)."""
    return path.endswith(("/files/marks/favorite", "/files/marks/recent"))


class LocalLister:
    """Folders on this machine."""

    def realpath(self, p: str) -> str:
        return os.path.realpath(p)

    def scandir(self, p: str) -> list[dict]:
        out = []
        with os.scandir(p) as it:
            for e in it:
                try:
                    st = e.stat()                      # follows a symlink: its target's size/time
                    is_dir = e.is_dir()
                except OSError:
                    continue                           # a broken link
                out.append({"name": e.name, "path": os.path.join(p, e.name), "isDirectory": is_dir,
                            "size": 0 if is_dir else st.st_size, "mtime": st.st_mtime})
        return out


def _within(p: str, root: str) -> bool:
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


class Files:
    """The checks, apart from HTTP (selfcheck uses this directly)."""

    def __init__(self, roots: Iterable[str], patterns: Optional[list[dict]] = None, lister=None, dots: Iterable[str] = ()):
        self.lister = lister or LocalLister()
        self.dots = set(dots)                          # hidden names this service may show (compass: .compass)
        roots = [str(r) for r in roots]
        batch = getattr(self.lister, "realpaths", None)
        self.roots = batch(roots) if batch else [self.lister.realpath(r) for r in roots]
        self.patterns = patterns or []

    def inside(self, path: Optional[str]) -> str:
        """The real path of `path` (relative = to the first root), or 403 if it is outside every root."""
        if not self.roots:
            raise HTTPException(404, "no folders are open to browse")
        p = self.lister.realpath(os.path.join(self.roots[0], path or "."))
        if not any(_within(p, r) for r in self.roots):
            raise HTTPException(403, "outside the folders this service may show")
        return p

    def _entries(self, real: str) -> list[dict]:
        """A folder's entries, each with its real path, those leading out of the roots left out."""
        out = []
        for e in self.lister.scandir(real):
            if e["name"].startswith(".") and e["name"] not in self.dots:
                continue                               # hidden: .ssh, .env, .git … never shown
            rp = e.pop("real", None) or self.lister.realpath(e["path"])
            if any(_within(rp, r) for r in self.roots):
                out.append({**e, "path": rp})
        return out

    def list(self, path: Optional[str]) -> dict:
        real = self.inside(path)
        try:
            entries = self._entries(real)
        except NotADirectoryError:
            raise HTTPException(400, "not a folder")
        except FileNotFoundError:
            raise HTTPException(404, "no such folder")
        parent = os.path.dirname(real)
        at_root = real in self.roots
        return {"path": real, "parent": None if at_root else parent, "roots": self.roots,
                "entries": entries, "truncated": False}

    def _walk(self, tops: list[str], match: Callable[[dict], bool]) -> tuple[list[dict], bool]:
        hits, seen = [], set()
        stack = [(t, 0) for t in reversed(tops)]
        while stack and len(hits) < LIMIT:
            folder, depth = stack.pop()
            if folder in seen:
                continue                               # two roots, or a link loop, reach it twice
            seen.add(folder)
            try:
                entries = self._entries(folder)
            except OSError:
                continue
            for e in sorted(entries, key=lambda e: e["name"]):
                if e["isDirectory"]:
                    if depth < MAX_DEPTH:
                        stack.append((e["path"], depth + 1))
                elif match(e):
                    hits.append(e)
                    if len(hits) >= LIMIT:
                        break
        return hits, len(hits) >= LIMIT

    def find_name(self, path: Optional[str], q: str) -> dict:
        found = self.list(path)
        needle = q.strip().lower()
        found["entries"], found["truncated"] = self._walk([found["path"]], lambda e: needle in e["name"].lower())
        return found

    def find_run(self, run: int, pattern: str, path: Optional[str] = None) -> dict:
        """Files of `run` under every root, or (`path` given) only under that folder."""
        rule = next((p["rule"] for p in self.patterns if p["name"] == pattern), None)
        if rule is None:
            raise HTTPException(404, f"no file kind '{pattern}'")
        glob = rule.format(run=run)
        tops = [self.inside(path)] if path else list(self.roots)
        entries, cut = self._walk(tops, lambda e: fnmatch.fnmatch(e["name"], glob))
        return {"path": tops[0] if tops else "", "parent": None, "roots": self.roots,
                "entries": entries, "truncated": cut}


class Marks:
    """Each person's Recent and Favorites, one small JSON file each under `store`."""

    def __init__(self, store: Path):
        self.store = Path(store)
        self.lock = threading.Lock()

    def _file(self, who: str) -> Path:
        return self.store / (hashlib.sha256(who.encode()).hexdigest()[:24] + ".json")

    def get(self, who: str) -> dict:
        try:
            got = json.loads(self._file(who).read_text())
            return {"recent": list(got.get("recent", [])), "favorites": list(got.get("favorites", []))}
        except (OSError, ValueError):
            return {"recent": [], "favorites": []}

    def _put(self, who: str, marks: dict) -> dict:
        self.store.mkdir(parents=True, exist_ok=True)
        f = self._file(who)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(marks))
        tmp.replace(f)
        return marks

    def favorite(self, who: str, path: str, on: bool) -> dict:
        with self.lock:
            m = self.get(who)
            m["favorites"] = [p for p in m["favorites"] if p != path] + ([path] if on else [])
            return self._put(who, m)

    def recent(self, who: str, paths: list[str]) -> dict:
        with self.lock:
            m = self.get(who)
            m["recent"] = (list(dict.fromkeys(paths)) + [p for p in m["recent"] if p not in paths])[:RECENT]
            return self._put(who, m)


def _under_portal() -> bool:
    return bool(os.environ.get("PORTAL_DATA_ROOT") and os.environ.get("PORTAL_SERVICE"))


def _person(request: Request, allow: Optional[Callable[[Request], bool]] = None) -> str:
    """Key marks by portal email or, for email-less accounts, portal username.
    Under the portal: a signed-in person (else 401) whom
    `allow(request)` lets in -- or, with no `allow`, a portal manager (else 403)."""
    if not _under_portal():
        return "local"                                 # run on its own: one local user
    from lilak_portal_auth import identity, is_manager
    me = identity(request, request.headers.get("authorization"))
    if not me.get("authenticated") or not (me.get("email") or me.get("username")):
        raise HTTPException(401, "sign in to the portal to browse files")
    if not (allow(request) if allow is not None else is_manager(me)):
        raise HTTPException(403, "browsing this service's folders needs control of it")
    return me.get("email") or "username\0" + me["username"]


def _reached(roots: list[str], why: str) -> list[str]:
    """The roots the portal's manager approved as outside paths for this service."""
    if not _under_portal():
        return roots
    from lilak_portal_auth import reach
    return [r for r in roots if reach(r, why)]


def make_router(roots: Iterable[str] | Callable[[], Iterable[str]] = (), patterns: Optional[list[dict]] = None,
                store: Path | str | Callable[[Request], Path] = "files", lister=None, prefix: str = "/api/files",
                context: Optional[Callable[[Request], tuple]] = None,
                allow: Optional[Callable[[Request], bool]] = None, why: str = "file picker",
                dots: Iterable[str] = ()) -> APIRouter:
    """`roots` may be a callable, read on every call, for roots a manager can change while running.
    `context(request) -> (roots, lister)` instead picks both per request (see the module notes);
    `store` may then be a callable too, so each machine keeps its own marks.
    `allow(request) -> bool` is who may browse (blocking is fine: it runs off the event loop);
    without it, portal managers only. `why` goes with each local root's outside-path request.
    Roots read through another lister (another machine) are not this host's: not asked for."""
    def files(request: Request) -> Files:
        if context is not None:
            got_roots, got_lister = context(request)
            return Files(got_roots, patterns, got_lister, dots)
        listed = [str(x) for x in (roots() if callable(roots) else roots)]
        return Files(_reached(listed, why) if lister is None else listed, patterns, lister, dots)

    def person(request: Request) -> str:
        return _person(request, allow)

    def marks_for(request: Request) -> Marks:
        return Marks(Path(store(request))) if callable(store) else fixed_marks

    fixed_marks = None if callable(store) else Marks(Path(store))
    r = APIRouter(prefix=prefix)

    @r.get("")
    async def browse(request: Request, path: str = "", q: str = "", run: Optional[int] = None, pattern: str = ""):
        await run_in_threadpool(person, request)
        f = await run_in_threadpool(files, request)
        if run is not None:
            return await run_in_threadpool(f.find_run, run, pattern, path or None)    # path: that folder only
        if q.strip():
            return await run_in_threadpool(f.find_name, path, q)
        return await run_in_threadpool(f.list, path)

    @r.get("/patterns")
    async def kinds(request: Request):
        await run_in_threadpool(person, request)
        return patterns or []

    @r.get("/marks")
    async def get_marks(request: Request):
        return marks_for(request).get(await run_in_threadpool(person, request))

    @r.put("/marks/favorite")
    async def favorite(request: Request, body: dict = Body(...)):
        who = await run_in_threadpool(person, request)
        f = await run_in_threadpool(files, request)
        path = await run_in_threadpool(f.inside, str(body.get("path", "")))
        return await run_in_threadpool(marks_for(request).favorite, who, path, bool(body.get("on", True)))

    @r.post("/marks/recent")
    async def recent(request: Request, body: dict = Body(...)):
        who = await run_in_threadpool(person, request)
        f = await run_in_threadpool(files, request)
        paths = [await run_in_threadpool(f.inside, str(p)) for p in (body.get("paths") or [])][:RECENT]
        return await run_in_threadpool(marks_for(request).recent, who, paths)

    return r
