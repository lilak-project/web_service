"""A manifest's `visibility` decides who sees a service the portal meets first — but never PUBLIC.

    cd service_manager && .venv/bin/python tests/test_first_visibility.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update({"PORTAL_DATA_ROOT": str(TMP / "data"), "PORTAL_SECRET_KEY": "test-secret"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import models                        # noqa: E402
from app.routers.services import first_visibility  # noqa: E402

for name, vis in (("mine", 1), ("loud", 0), ("odd", "1"), ("plain", None)):
    d = TMP / "data" / name
    d.mkdir(parents=True)
    (d / "service.json").write_text(json.dumps({"kind": "rack", **({} if vis is None else {"visibility": vis})}))

assert first_visibility("mine") == models.VIS_PRIVATE
for name in ("loud", "odd", "plain"):
    assert first_visibility(name) == models.DEFAULT_VISIBILITY, name
print("ok")
