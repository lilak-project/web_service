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

# The row's kind follows its manifest (data_viewer moved from rack to monitor): /api/services reads the row.
from app.db import Base, SessionLocal, engine          # noqa: E402
from app.routers.services import annotate_services, get_or_create_service  # noqa: E402
Base.metadata.create_all(engine)
db = SessionLocal()
get_or_create_service(db, "plain", "rack")
admin = models.User(username="a", email="a@x", password_hash="x", role="admin", is_active=True)
out = annotate_services(db, admin, [{"name": "plain", "kind": "monitor"}])
assert out[0]["kind"] == "monitor", out
assert db.query(models.Service).filter(models.Service.name == "plain").one().kind == "monitor"
db.close()
print("ok")
