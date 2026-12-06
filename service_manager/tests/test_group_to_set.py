"""Service groups screen → "Link projects": a plain sidebar group marked with share_set and then
given a set of that name is ADOPTED by the set (same id, place), not doubled by a new group.

    cd service_manager && .venv/bin/python tests/test_group_to_set.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.update({"PORTAL_DATA_ROOT": str(Path(tempfile.mkdtemp()) / "data"), "PORTAL_SECRET_KEY": "test-secret"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, registry                     # noqa: E402
from app.routers import service_groups as sg         # noqa: E402

(config.DATA_ROOT / "_portal").mkdir(parents=True, exist_ok=True)
for svc in ("daq_a", "daq_b"):
    (config.DATA_ROOT / svc).mkdir()
    (config.DATA_ROOT / svc / "service.json").write_text(json.dumps({"kind": "generic"}))
sg._write({"groups": [{"id": "aaaa1111", "name": "DAQ", "members": ["daq_a", "daq_b"], "order": 3},
                      {"id": "bbbb2222", "name": "old", "members": [], "order": 4, "share_set": "gone"}]})

# What the screen does: mark the group, then save the sets with the new one.
d = sg._read(); g = sg._find(d, "aaaa1111")
sg._apply(g, sg.GroupBody(share_set="DAQ"), d); sg._write(d)
registry.write_share_sets([{"name": "DAQ", "members": {"daq_a": "", "daq_b": ""}}])
sg.sync_set_groups()

groups = sg.all_groups()
daq = [x for x in groups if x.get("name") == "DAQ"]
assert len(daq) == 1, groups                                       # adopted, not doubled
assert daq[0]["id"] == "aaaa1111" and daq[0]["order"] == 3, daq     # same group, same place
assert daq[0]["share_set"] == "DAQ" and daq[0].get("share_set_id") == registry.share_sets()[0][0]["id"]
assert set(daq[0]["members"]) == {"daq_a", "daq_b"}, daq
assert not next(x for x in groups if x["id"] == "bbbb2222").get("share_set")   # a stale mark is cleared
print("group → set: ok")
