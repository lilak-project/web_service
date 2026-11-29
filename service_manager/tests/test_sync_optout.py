"""`capabilities.sync: false` (agents): never in Settings → Sync, no link can be set,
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
