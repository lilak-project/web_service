#!/usr/bin/env python3
"""Rename this machine's portal MCP connections lilak-<set> → mcp-<set> (#50, 2026-12-11).

    python3 ~/web_service/scripts/rename-mcp-clients.py           # dry run: what would change
    python3 ~/web_service/scripts/rename-mcp-clients.py --apply   # back up, then write
    ... --apply --rules   # also ~/.claude/settings*.json and ~/.claude/CLAUDE.md (only on the user's own yes)

The portal renames its tokens itself on start (app/mcp_tokens.rename_to_mcp); this does the client
side: the mcpServers keys in ~/.claude.json (token values untouched) and every file that names a
connection or its tools (mcp__lilak-manage__… → mcp__mcp-manage__…). Each changed file is copied to
~/.claude/backup-mcp-names-<time>/ first, under its path from $HOME. Sessions already running keep
the old names until they reconnect.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

NAME = re.compile(r"(?<![A-Za-z0-9-])lilak-(manage|jobboard|lm|tag|mail|spirit)(?![A-Za-z0-9-])")   # mcp__lilak-manage__ too


def rule_files(home: Path) -> set:
    """The user's own rules: changed only with --rules."""
    return {home / ".claude/CLAUDE.md", *home.glob(".claude/settings*.json")}


def text_files(home: Path) -> list:
    return [*rule_files(home), home / ".codex/config.toml", *home.glob(".claude/scheduled-tasks/*/SKILL.md"),
            *home.glob(".claude/skills/*/SKILL.md"), *home.glob(".claude/projects/*/memory/*.md")]


def new_name(m):
    return "mcp-" + m.group(1)


def claude_json(text: str) -> str:
    """Rename mcpServers keys (top level and per project), keeping their order; other text as is."""
    d = json.loads(text)

    def fix(servers):
        return {NAME.sub(new_name, k) if NAME.fullmatch(k) else k: v for k, v in servers.items()}
    if isinstance(d.get("mcpServers"), dict):
        d["mcpServers"] = fix(d["mcpServers"])
    for p in (d.get("projects") or {}).values():
        if isinstance(p, dict) and isinstance(p.get("mcpServers"), dict):
            p["mcpServers"] = fix(p["mcpServers"])
    return json.dumps(d, ensure_ascii=False, indent=2)     # only the keys: history and paths stay as they are


def write(f: Path, text: str) -> None:
    """Whole or not at all: a temp file beside it, then one rename (keeps its mode)."""
    tmp = f.with_name(f".{f.name}.tmp-{os.getpid()}")
    tmp.write_text(text, "utf-8")
    shutil.copymode(f, tmp)
    os.replace(tmp, f)


def main(apply: bool, rules: bool = False, home: Path | None = None) -> None:
    home = home or Path.home()
    back = home / ".claude" / time.strftime("backup-mcp-names-%Y%m%d-%H%M%S")
    plan, skip = [], set() if rules else rule_files(home)
    cj = home / ".claude.json"
    if cj.exists():
        old = cj.read_text("utf-8")
        new = claude_json(old)
        if json.loads(new) != json.loads(old):
            plan.append((cj, old, new))
    for f in text_files(home):
        if f.is_file() and f not in skip:
            old = f.read_text("utf-8")
            new = NAME.sub(new_name, old)
            if new != old:
                plan.append((f, old, new))
    for f, old, new in plan:
        print(f"{len(NAME.findall(old)):3d}  {f}")
    if not apply:
        print("dry run — nothing written. --apply to back up and write" + ("" if rules else
              " (settings*.json and CLAUDE.md only with --rules)") + ".")
        return
    for f, old, new in plan:
        dst = back / f.relative_to(home)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        write(f, new)
    print(f"written; backups in {back}")


if __name__ == "__main__":
    main("--apply" in sys.argv[1:], "--rules" in sys.argv[1:])
