"""Every portal-serve.sh runs its backend on $PORTAL_PYTHON first, then the stack's
.venv, and never falls back to a static server (it answered health 200 with no /api
on atomx, whose portal runs .venv-portal). The portal hands PORTAL_PYTHON to services."""
import pathlib, re

STACK = pathlib.Path(__file__).resolve().parents[2]
APP = STACK / "service_manager" / "app"

scripts = sorted(p for p in STACK.glob("**/portal-serve.sh") if not {"node_modules", "_archive", "data"} & set(p.parts))
assert len(scripts) >= 10, scripts
for p in scripts:
    s = p.read_text()
    assert "http.server" not in s, f"{p}: static fallback"
    for line in s.splitlines():
        if ".venv/bin/python" in line and not line.lstrip().startswith("#"):
            assert re.search(r"\$\{PORTAL_PYTHON:-[^}]*\.venv/bin/python", line), f"{p}: {line.strip()}"
for f in ("adapters/managed.py", "project_runtime.py"):
    assert '"PORTAL_PYTHON": os.environ.get("PORTAL_PYTHON") or sys.executable' in (APP / f).read_text(), f
print(f"serve python: {len(scripts)} scripts ok")
