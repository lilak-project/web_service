"""`.pid` files: written as a line, read only as a PID that names one process.

2026-11-30: four .pid values written without a newline ran together under
`kill $(cat a/.pid b/.pid …)`; the overflowing number became -1 and every user
process on the Mac got SIGTERM. 0 and -1 signal a group / everyone too.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.adapters.base import _pid_alive, read_pid, valid_pid, write_pid  # noqa: E402

with tempfile.TemporaryDirectory() as t:
    d = Path(t)
    write_pid(d / ".port", 4321)
    assert (d / ".pid").read_text() == "4321\n"
    assert read_pid(d / ".pid") == 4321
    for bad in ("0", "-1", "1", "82843846288455783161", "2147483648", "x", ""):
        (d / ".pid").write_text(bad)
        assert read_pid(d / ".pid") is None, bad
    assert read_pid(d / "missing") is None

assert valid_pid(2) and valid_pid(2 ** 31 - 1)
assert not any(valid_pid(p) for p in (0, -1, 1, 2 ** 31, 10 ** 20, "123", None, True))
assert not _pid_alive(-1) and not _pid_alive(0) and not _pid_alive(10 ** 20)   # never reaches kill()
print("pid file ok")
