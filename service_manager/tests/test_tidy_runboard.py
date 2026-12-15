"""Portal tidy: runboard runs are named by their run number, so a run with no title is not "nameless".
Run: .venv/bin/python tests/test_tidy_runboard.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("PORTAL_DATA_ROOT", tempfile.mkdtemp(prefix="tidy-runboard-"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import tidy   # noqa: E402

seed = Path(__file__).resolve().parents[2] / "lilak_log/seed/runboard/service.json"
rule = json.loads(seed.read_text())["capabilities"]["tidy"]
doc = {
    "runs": [{"id": "a", "run": "473", "title": ""},          # made by the DAQ: number only
             {"id": "b", "run": "0"},                          # run 0 is a name too
             {"id": "c", "run": "", "title": "beam test"},
             {"id": "d", "run": "", "title": ""}],             # truly nameless
    "tasks": [{"id": "t1", "name": ""}],                       # not in the rule: never asked
    "settings": [{"id": "s"}],
}
assert [(k, r["id"]) for k, r in tidy.empty_records(doc, rule)] == [("runs", "d")]
# without the rule the DAQ run is wrongly nameless (title is used by others) — what the seed prevents
assert ("runs", "a") in [(k, r["id"]) for k, r in tidy.empty_records(doc)]
print("tidy runboard ok")
