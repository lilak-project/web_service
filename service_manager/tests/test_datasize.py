"""#47: data sizes are split by kind, and the data folder is not counted as code."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import datasize as d

assert d.kind_of(("projects", "a", "notes", "x.md")) == "records"
assert d.kind_of(("projects", "a", "uploads", "x.json")) == "files"
assert d.kind_of(("projects", "a", "r.root")) == "files"
assert d.kind_of((".port",)) == "runtime"
assert d.kind_of(("projects", ".trash", "x.md")) == "backup"
assert d.kind_of(("store", "a.json.bak-20261109")) == "backup"

top = Path(tempfile.mkdtemp())
(top / "data" / "svc" / "uploads").mkdir(parents=True)
(top / "data" / "svc" / "a.json").write_text("x" * 10)
(top / "data" / "svc" / "uploads" / "p.png").write_text("x" * 20)
(top / "data" / "_backups").mkdir()
(top / "data" / "_backups" / "s.zip").write_text("x" * 5)
(top / "app" / "node_modules").mkdir(parents=True)
(top / "app" / "m.py").write_text("x" * 3)
(top / "app" / "node_modules" / "l.js").write_text("x" * 7)

svc = {s["name"]: s for s in d.services(top / "data")}
assert (svc["svc"]["records"], svc["svc"]["files"]) == (10, 20), svc
assert svc["_backups"]["backup"] == 5, svc
c = d.code(top, top / "data")
assert (c["code"], c["deps"], c["total"]) == (3, 7, 10), c
print("datasize ok")
