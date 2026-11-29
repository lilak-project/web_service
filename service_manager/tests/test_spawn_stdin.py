"""Every child the portal spawns gets stdin=DEVNULL.

Started with `nohup ./run.sh &` and the terminal closed, the portal's own fd 0 goes
bad; a child that inherits it dies at start-up (Python: "init_sys_streams ... Bad file
descriptor") and its service answers 500.
"""
import ast
from pathlib import Path

app = Path(__file__).resolve().parent.parent / "app"
bad = []
for f in app.rglob("*.py"):
    for n in ast.walk(ast.parse(f.read_text())):
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "Popen" \
                and "stdin" not in {k.arg for k in n.keywords}:
            bad.append(f"{f.relative_to(app.parent)}:{n.lineno}")
assert not bad, "Popen without stdin=: " + ", ".join(bad)
print("spawn stdin ok")
