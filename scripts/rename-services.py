#!/usr/bin/env python3
"""Rename rack services in a portal's data: folders, links, settings, DB.

    python3 scripts/rename-services.py --data ~/web_service/data            # dry run: what would change
    python3 scripts/rename-services.py --data ~/web_service/data --apply    # do it: the portal and these services OFF

A running portal writes its lists back as it remembers them, so --apply refuses
while one answers on --portal-port ($PORTAL_PORT or 8025; 0 for a copy of the data).
A service linked with another portal: rename the SUB first (or unlink). A sub that
still asks a renamed main by the old name gets 404s.

The renames (2026-11-21): academic_activities -> activities,
author_manager -> authors, asset_manager2 -> inventory. The old asset_manager
is another service and is not touched. 2026-12-14: logbook -> runboard (lilak_log).
2026-12-23: reports -> paperwork, its project reports with it.

What changes, by the same few rules everywhere so nothing is renamed by guess:
  - data/<old>/ moves to data/<new>/; its manifest's paths (lilak_rack/<old>)
    follow; its .port/.pid go (the old process is not the new one's).
  - JSON files under data/ (records, home.json, groups, share sets, inbox):
    the id as a whole JSON string ("old"), as the head of one ("old/proj"),
    and in a portal path (/pp/old/, /p/old/).
  - Markdown (note bodies): portal paths only. A note that says the old name
    in prose keeps it: that is what was written then.
  - portal.db: every text column, by the JSON rules, a value that IS the id or
    starts "old/", and the MCP scopes' comma lists.
  - "reports" is also an ordinary word, so it changes only where a service is
    named: a "svc"/"service" key, "reports/<one of its projects>", a portal
    path, the portal's own lists (LISTS), its own manifest, and the DB columns
    that hold a service.
  - sync.json, sync-pending.json, sync/<project>.json and .sync-base are set
    aside as *.paused-rename: the other side still has the old name until it is
    renamed too; link again after.
Everything is checked before anything is written: a target folder that is
already there, or the portal or a backend still running, stops the whole run. A run cut
short is finished by running it again.
Backups, *.bak-* files and the _backups folder are left alone.
"""
import argparse
import os
import re
import socket
import sqlite3
from pathlib import Path

RENAMES = {"academic_activities": "activities", "author_manager": "authors", "asset_manager2": "inventory",
           "logbook": "runboard",     # 2026-12-14, lilak_log
           "reports": "paperwork"}    # 2026-12-23
# The project named after its service goes with it (paperwork/paperwork).
PROJECTS = {"reports": "paperwork"}
# "reports" is also the collection its records are kept under (data.json, _local.json, backups):
# that name stays, so its projects' files are not rewritten.
OWN_WORD = {"reports", "paperwork"}   # before the move and after it (a second run)
# Files under data/_portal that list services by bare name.
LISTS = {"home.json", "service_groups.json", "share_sets.json", "set_templates.json", "reach.json", "senders.json"}
BARE_COLS = {("portal_services", "name"), ("portal_agent_runs", "service"), ("users", "preferences_json")}   # and every service_name
SYNC = ("sync.json", "sync-pending.json", ".sync-base")


def word_rules(old, new, projects):
    """For a name that is also an ordinary word: only where it can only be the service."""
    o, own = re.escape(old), PROJECTS[old]
    heads = "|".join(re.escape(p) for p in sorted({old, *projects}, key=len, reverse=True))
    end = r"(?![A-Za-z0-9_-])"

    def proj(name):
        return own if name == old else name
    path = [(re.compile(rf"/(pp?)/{o}/(?:{o}{end})?"),
             lambda m: f"/{m[1]}/{new}/" + (own if m[0].endswith(f"/{old}") else ""))]
    svc, prj = rf'"(?:svc|service)"\s*:\s*"{o}"', rf'"(?:proj|project)"\s*:\s*"{o}"'

    def pair(m):                                  # {"svc": old, ..., "proj": old} within one flat object
        return re.sub(rf'(:\s*)"{o}"$', rf'\1"{own}"', m[0])
    strict = [(re.compile(rf'(?<=[{{}}])[^{{}}]*{svc}[^{{}}]*'),
               lambda m: re.sub(svc, lambda k: k[0].replace(f'"{old}"', f'"{new}"'), re.sub(prj, pair, m[0]))),
              (re.compile(rf'"{o}/({heads})(?=["/])'), lambda m: f'"{new}/{proj(m[1])}'),
              (re.compile(rf"(lilak_rack|lilak_log)/{o}{end}"), rf"\1/{new}"), *path]
    return {
        "json": strict,
        "bare": strict + [(re.compile(rf'("name"\s*:\s*)?"{o}"'), lambda m: m[0] if m[1] else f'"{new}"')],   # a shown name stays
        "md": path,
        "scope": [(re.compile(rf"(^|[,\s]){o}(?:/({heads}))?(?=$|[,/\s])"),
                   lambda m: f"{m[1]}{new}" + (f"/{proj(m[2])}" if m[2] else ""))],
    }


def rules(old, new):
    o = re.escape(old)
    # Not followed by a name character, so asset_manager2 never touches asset_manager2x
    # and the old asset_manager (a different service) is never matched at all.
    end = r"(?![A-Za-z0-9_])"
    return {
        "json": [(re.compile(rf'"{o}(?=["/])'), f'"{new}'),
                 (re.compile(rf"/(pp?)/{o}/"), rf"/\1/{new}/"),
                 (re.compile(rf"(lilak_rack|lilak_log)/{o}{end}"), rf"\1/{new}")],
        "md": [(re.compile(rf"/(pp?)/{o}/"), rf"/\1/{new}/")],
        "scope": [(re.compile(rf"(^|[,\s]){o}(?=$|[,/\s])"), rf"\1{new}")],
    }


RULES = {}


def load_rules(data: Path):
    for old, new in RENAMES.items():
        if old in PROJECTS:
            projects = {p.name for s in (old, new) for p in (data / s / "projects").glob("*") if p.is_dir()} - {new}
            RULES[old] = word_rules(old, new, projects)
        else:
            RULES[old] = rules(old, new)


def sub_all(text, kind):
    n = 0
    for r in RULES.values():
        for pat, rep in r.get(kind) or r["json"]:
            new = pat.sub(rep, text)
            n += new != text
            text = new
    return text, n


def skipped(p: Path, data: Path):
    rel = p.relative_to(data).parts
    if rel[0] in OWN_WORD and rel[1:2] == ("projects",):
        return True
    return rel[0] == "_backups" or ".bak-" in p.name or p.name.endswith((".paused-rename", ".pre-split", ".before-restore"))


def is_sync(p: Path, data: Path):
    rel = p.relative_to(data).parts
    return rel[0] in RENAMES and (rel[1] in SYNC or rel[1] == "sync")


def files(data: Path, report: dict):
    """[(path, new text)] — nothing is written here."""
    todo = []
    for p in sorted(data.rglob("*")):
        if not p.is_file() or skipped(p, data) or p.suffix not in (".json", ".jsonl", ".md") or is_sync(p, data):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = p.relative_to(data).parts
        lists = rel[0] == "_portal" and rel[1] in LISTS or rel[0] in OWN_WORD and rel[1:] == ("service.json",)
        new, n = sub_all(text, "md" if p.suffix == ".md" else "bare" if lists else "json")
        if n:
            report.setdefault(rel[0], [0, 0])
            report[rel[0]][0] += 1
            report[rel[0]][1] += n
            todo.append((p, new))
    return todo


def listening(port):
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.5):
            return True
    except (OSError, ValueError):
        return False


def folders(data: Path, out: list):
    """([(from, to)], [files to drop], [what stands in the way]) — nothing is moved here."""
    moves, drop, bad = [], [], []
    for old, new in RENAMES.items():
        src, dst = data / old, data / new
        if old in PROJECTS and ((src if src.exists() else dst) / "projects" / old).is_dir():   # dst: a run cut short
            if (dst / "projects" / PROJECTS[old]).exists() or (src / "projects" / PROJECTS[old]).exists():
                bad.append(f"{new}: a project {PROJECTS[old]} already exists beside {old}")
            last = [(dst / "projects" / old, dst / "projects" / PROJECTS[old])]
        else:
            last = []
        if not src.exists():
            out.append(f"  {old}: no folder (already moved?)")
            out += [f"  data/{new}/projects/{old} -> {PROJECTS[old]}" for _ in last]
            moves += last
            continue
        if dst.exists():
            bad.append(f"{dst} already exists")
        bad += [f"still running: {f}" for f in [src / ".port", *src.glob("projects/*/.port"), *src.glob(".run/*/.port")] if f.is_file() and listening(f.read_text().strip() or 0)]
        gone = [src / f for f in (".port", ".pid") if (src / f).exists()]
        paused = [f for f in [*(src / n for n in SYNC), *sorted(src.glob("sync/*.json"))] if f.exists()]
        out.append(f"  data/{old} -> data/{new}" + (f"; drop {', '.join(f.name for f in gone)}" if gone else "")
                   + (f"; pause {', '.join(str(f.relative_to(src)) for f in paused)}" if paused else ""))
        drop += gone
        for f in paused:
            to = f.with_name(f"{f.name}.paused-rename")
            if to.exists():
                bad.append(f"{to} already exists")
            moves.append((f, to))
        moves.append((src, dst))
        out += [f"  data/{new}/projects/{old} -> {PROJECTS[old]}" for _ in last]
        moves += last
    return moves, drop, bad


def cell(table, col, v, row):
    """A DB value under the new names. `row`: the whole row, for a project column's service."""
    named = col == "service_name" or (table, col) in BARE_COLS
    for old, new in RENAMES.items():
        if old in PROJECTS:
            if v == old and named:
                return new
            if v == old and col == "project" and old in (row.get("service_name"), row.get("service")):
                return PROJECTS[old]
        elif v == old:
            v = new
        elif v.startswith(old + "/"):
            v = new + v[len(old):]
    if col == "scope":
        return sub_all(v, "scope")[0]
    head = sub_all(f'"{v}"', "json")[0][1:-1]      # a value that IS "service/project"
    return sub_all(head, "bare" if named else "json")[0]


def database(con, out: list):
    """The changes, inside the connection's open transaction: the caller commits or rolls back."""
    for (table,) in con.execute("select name from sqlite_master where type='table'").fetchall():
        cols = [r[1] for r in con.execute(f'pragma table_info("{table}")') if (r[2] or "").upper().startswith(("VARCHAR", "TEXT", "JSON")) or r[2] == ""]
        if not cols:
            continue
        n_table = 0
        for rowid, *vals in con.execute(f'select rowid, {", ".join(f"[{c}]" for c in cols)} from "{table}"').fetchall():
            row = dict(zip(cols, vals))
            changes = {c: nv for c, v in row.items() if isinstance(v, str) and (nv := cell(table, c, v, row)) != v}
            if changes:
                n_table += 1
                sets = ", ".join(f"[{c}] = ?" for c in changes)
                con.execute(f'update "{table}" set {sets} where rowid = ?', (*changes.values(), rowid))
        if n_table:
            out.append(f"  {table}: {n_table} rows")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--portal-port", type=int, default=int(os.environ.get("PORTAL_PORT") or 8025))
    a = ap.parse_args()
    data = a.data.expanduser().resolve()
    print(("APPLY" if a.apply else "DRY RUN") + f" in {data}")
    for old, new in RENAMES.items():
        print(f"  {old} -> {new}")
    db = data / "_portal" / "portal.db"
    if not db.is_file():
        raise SystemExit(f"refusing: no {db}")
    load_rules(data)
    report, out, db_out = {}, [], []
    moves, drop, bad = folders(data, out)
    if a.portal_port and listening(a.portal_port):
        bad.append(f"the portal is running (port {a.portal_port})")
    if bad and a.apply:
        raise SystemExit("refusing, nothing written:\n  " + "\n  ".join(bad))
    todo = files(data, report)
    con = sqlite3.connect(db, isolation_level=None)
    if not a.apply:                                # a dry run works on a copy: the live DB is only read
        live, con = con, sqlite3.connect(":memory:", isolation_level=None)
        live.backup(con)
        live.close()
    con.execute("begin immediate")                 # a busy DB stops the run here
    try:
        database(con, db_out)
        if a.apply:                                # all of it worked out: write (a second run finishes a broken one)
            for p, text in todo:
                p.write_text(text, encoding="utf-8")
            for f in drop:
                f.unlink()
            for src, dst in moves:
                src.rename(dst)
            con.execute("commit")
        else:
            con.execute("rollback")
    finally:
        con.close()
    print("\nfiles (folder: files changed, rules used):")
    for top, (nf, n) in sorted(report.items()):
        print(f"  {top}: {nf} files, {n}")
    print("\nportal.db:")
    print("\n".join(db_out) or "  nothing")
    print("\nfolders:")
    print("\n".join(out))
    if bad:
        print("\nIN THE WAY (--apply would refuse):\n  " + "\n  ".join(bad))


if __name__ == "__main__":
    main()
