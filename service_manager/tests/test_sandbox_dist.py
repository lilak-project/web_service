"""A sandbox portal never rebuilds the live dist/ (2026-11-29: a sandbox start shipped
an unchecked activities build to the live portal).

Each service's portal-serve.sh runs in a fake stack with a stub `npm` (records
--outDir, writes index.html there) and a stub venv python (prints the *_DIST_DIR
it was handed). Live data root → dist/ under the service; any other → the
sandbox's own `<data root>/_dist/<service>`, the service's dist/ untouched.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

WS = Path(__file__).resolve().parents[2]
# Archived copies (_archive/, data/) are not services that run.
scripts = sorted(p for p in WS.rglob("portal-serve.sh") if not {"node_modules", "_archive", "data"} & set(p.parts))
assert len(scripts) >= 10, scripts

NPM = """#!/bin/sh
while [ $# -gt 0 ]; do [ "$1" = --outDir ] && out=$2; shift; done
mkdir -p "$out" && echo built > "$out/index.html"
"""
PY = """#!/bin/sh
env | grep '_DIST_DIR=' ; exit 0
"""

def stub(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)

for s in scripts:
    rel = s.parent.relative_to(WS)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        stack, svc = t / "stack", t / "stack" / rel
        (svc / "backend").mkdir(parents=True)
        (svc / "backend" / "main.py").write_text("")
        (svc / "dist").mkdir()
        (svc / "dist" / "index.html").write_text("live")
        (svc / "src-lilak").mkdir()
        (stack / "data").mkdir()
        shutil.copy(s, svc / "portal-serve.sh")
        stub(stack / "service_manager" / ".venv" / "bin" / "python", PY)
        stub(t / "bin" / "npm", NPM)
        os.utime(svc / "dist" / "index.html", (0, 0))        # sources newer → stale
        env = {"PATH": f"{t / 'bin'}:/usr/bin:/bin", "HOME": str(t)}

        def run(root):
            r = subprocess.run(["sh", str(svc / "portal-serve.sh"), "9999"], env={**env, "PORTAL_DATA_ROOT": str(root)},
                               capture_output=True, text=True, timeout=20)
            got = [l.split("=", 1)[1] for l in r.stdout.splitlines() if "_DIST_DIR=" in l]
            assert got, (rel, r.stdout, r.stderr)
            return Path(got[0]).resolve()

        sb = t / "sandbox"
        sb.mkdir()
        assert run(sb) == (sb / "_dist" / svc.name).resolve(), rel
        assert (svc / "dist" / "index.html").read_text() == "live", f"{rel}: sandbox rebuilt the live dist"
        assert run(stack / "data") == (svc / "dist").resolve(), rel
        assert (svc / "dist" / "index.html").read_text().strip() == "built", rel
print(f"sandbox dist ok ({len(scripts)} services)")
