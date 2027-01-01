"""The folders of this computer a chat room's agent may read while files and commands are shut to it (app/room_agent.py):
a portal manager names them for one room. The agent has the portal's `room_files` tool for them (routers/mcp.py), so it is
here, not in the CLI, that what is outside is refused, and Claude and Codex get the same. Read only."""
import fnmatch
import os
import shutil
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path

from . import config, room_agent

TEXT, PAGE, BIG, ROWS = 20 << 20, 20_000, 3 << 20, 300       # bytes of a file read; characters a time; bytes of a picture; names listed

# The system's own, and where programs keep what they are at (an agent run's token among it). macOS: /tmp, /etc and /var are in /private.
SYSTEM = tuple(map(Path, ("/private", "/System", "/usr", "/etc", "/var", "/tmp", "/bin", "/sbin", "/dev", "/proc", "/sys", "/run", "/boot", "/root")))


class Refused(Exception):
    """Said to who asked."""


def _under(p: Path, top: Path) -> bool:
    """`p` is `top` or in it, as a disk that takes A for a, and 가 however it is spelled, has it."""
    p, top = (Path(unicodedata.normalize("NFC", str(x)).casefold()) for x in (p, top))
    return p.is_relative_to(top)


def check(text: str) -> str:
    """The folder a manager names, as it is kept; Refused when it may not be one."""
    p = Path(text.strip()).expanduser()
    if not p.is_absolute():
        raise Refused("폴더는 /로 시작하는 전체 경로로 적어 주세요.")
    try:
        p = p.resolve(strict=True)
        os.listdir(p)
    except (OSError, RuntimeError):
        raise Refused(f"포털이 열 수 없는 폴더입니다: {text}")
    home, data = Path.home().resolve(), config.DATA_ROOT.resolve()
    if len(p.parts) < 3 or _under(home, p):
        raise Refused("너무 넓은 폴더입니다. 필요한 폴더만 골라 주세요.")
    if any(_under(p, s) for s in SYSTEM):
        raise Refused("시스템 폴더와 임시 폴더는 넣을 수 없습니다.")
    if _under(data, p) or _under(p, data):
        raise Refused("포털 데이터가 든 폴더는 넣을 수 없습니다.")
    if any(x.startswith(".") for x in p.parts) or _under(p, home / "Library"):
        raise Refused("숨긴 폴더와 홈의 Library는 넣을 수 없습니다. 비밀번호와 로그인 정보가 들어 있을 수 있습니다.")
    return str(p)


def _inside(key: str, text: str) -> Path:
    tops = [Path(f) for f in room_agent.folders(key)]
    try:
        p = Path(text).resolve()                       # a link out of the folder is where it leads
    except (OSError, RuntimeError, ValueError):
        p = None
    top = p and next((t for t in tops if p.is_relative_to(t)), None)
    if not top or any(x.startswith(".") for x in p.relative_to(top).parts):
        raise Refused("이 방에 허용된 폴더 밖이거나 숨긴 파일입니다. 허용된 폴더: " + (", ".join(map(str, tops)) or "없음"))
    return p


def _row(p: Path) -> dict:
    s = p.lstat()
    return {"path": str(p), "kind": "link" if p.is_symlink() else "folder" if p.is_dir() else "file", "bytes": s.st_size,
            "changed": datetime.fromtimestamp(s.st_mtime).isoformat(" ", "minutes")}


def _find(top: Path, find: str) -> dict:
    word, out, seen = find.casefold(), [], 0
    word = word if any(c in word for c in "*?[") else f"*{word}*"
    for d, dirs, files in os.walk(top):                # does not follow links
        dirs[:] = sorted(x for x in dirs if not x.startswith("."))
        for n in [*dirs, *sorted(files)]:
            seen += 1
            if not n.startswith(".") and fnmatch.fnmatch(n.casefold(), word):
                out.append(_row(Path(d) / n))
        if len(out) >= ROWS or seen > 100_000:
            return {"path": str(top), "found": out[:ROWS], "more": True}
    return {"path": str(top), "found": out, "more": False}


def _text(p: Path, raw: bytes) -> str:
    if raw.startswith(b"%PDF"):
        exe = shutil.which("pdftotext", path=os.pathsep.join([os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin"]))
        if not exe:
            raise Refused("이 컴퓨터에 pdftotext가 없어 PDF를 읽을 수 없습니다.")
        try:
            r = subprocess.run([exe, "-layout", "-", "-"], input=raw, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            r = None
        if not r or r.returncode:
            raise Refused(f"읽을 수 없는 PDF입니다: {p.name}")
        return r.stdout.decode("utf-8", "replace")
    if b"\0" in raw[:8192]:
        raise Refused(f"글, 그림(PNG, JPEG), PDF만 읽을 수 있습니다: {p.name}")
    return raw.decode("utf-8", "replace")


def look(key: str, path: str = "", find: str = "", start: int = 0) -> dict | tuple[bytes, str]:
    """The room's folders; a folder's names, or those in it that match `find`; a file's words from `start`, or a picture (bytes, type)."""
    if not path:
        return {"folders": room_agent.folders(key)}
    p = _inside(key, path)
    try:
        if p.is_dir():
            if find:
                return _find(p, find)
            names = sorted(x for x in os.listdir(p) if not x.startswith("."))
            return {"path": str(p), "names": [_row(p / x) for x in names[:ROWS]], "more": len(names) > ROWS}
        if not p.is_file():                            # nor a device or a pipe, which would never end
            raise Refused(f"없는 파일입니다: {path}")
        size = p.stat().st_size
        if size > TEXT:
            raise Refused(f"{TEXT >> 20} MB보다 큰 파일은 읽을 수 없습니다: {p.name}")
        raw = p.read_bytes()
    except OSError as e:
        raise Refused(f"읽을 수 없습니다: {p.name} ({e.strerror})")
    kind = "image/png" if raw.startswith(b"\x89PNG") else "image/jpeg" if raw.startswith(b"\xff\xd8\xff") else ""
    if kind:
        if size > BIG:
            raise Refused(f"{BIG >> 20} MB보다 큰 그림은 볼 수 없습니다: {p.name}")
        return raw, kind
    words, start = _text(p, raw), max(0, start)
    end = start + PAGE
    return {"path": str(p), "text": words[start:end], "start": start, "length": len(words), **({"next": end} if end < len(words) else {})}
