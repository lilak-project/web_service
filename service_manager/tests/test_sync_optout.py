"""`capabilities.sync: false` (data that belongs to one host): never in Settings → Sync, no link can be set,
and a sync token gets nothing.

    cd service_manager && .venv/bin/python tests/test_sync_optout.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException            # noqa: E402

from app import registry                     # noqa: E402
from app.routers import sync as rs           # noqa: E402

for name, caps in (("keep", {"multi_project": True}), ("mine", {"multi_project": True, "sync": False})):
    d = TMP / "data" / name
    (d / "projects" / "p").mkdir(parents=True)
    (d / "projects" / "p" / "data.json").write_text("{}")
    (d / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": caps}))

assert rs.no_sync("mine") and not rs.no_sync("keep")
svcs = rs._services()
assert "keep" in svcs and "mine" not in svcs, svcs
for call in (lambda: rs._put("mine", rs.SyncCfg(role="main")),
             lambda: rs._require_sync_token("mine", "Bearer x", "p")):
    try:
        call()
        raise AssertionError("allowed")
    except HTTPException as e:
        assert e.status_code in (400, 404), e
print("ok")

# conference's sensitive bundle stays on this computer (conference/backend/secure.py): not in a one-way
# pull's manifest, a two-way one, the file fetch, nor a project's export (review 2026-12-08).
import io, zipfile                           # noqa: E402
from app import project_runtime as pr        # noqa: E402
from app import sync_merge                   # noqa: E402
pd = pr.project_dir("keep", "p")
for rel in ("data_secure/r1.json", "uploads_secure/r1/pass.pdf", "secure_access.jsonl", "data/x/r1.json"):
    (pd / rel).parent.mkdir(parents=True, exist_ok=True)
    (pd / rel).write_text("1")
for skip in (None, sync_merge.local_only):
    files = pr.project_manifest("keep", "p", skip=skip)["files"]
    assert "data/x/r1.json" in files and not any(sync_merge.this_computer_only(k) for k in files), files
try:
    pr.project_file("keep", "p", "data_secure/r1.json")
    raise AssertionError("served")
except FileNotFoundError:
    pass
names = zipfile.ZipFile(io.BytesIO(pr.export_project("keep", "p"))).namelist()
assert "data/x/r1.json" in names and not any(sync_merge.this_computer_only(n) for n in names), names
print("secure bundle stays ok")

