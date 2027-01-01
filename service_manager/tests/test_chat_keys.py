"""The rooms ⌘I and ⌘J open are kept on the account: only those two keys, only a room's name.
    .venv/bin/python tests/test_chat_keys.py"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["PORTAL_DATA_ROOT"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import HTTPException  # noqa: E402

from app.routers import accounts  # noqa: E402

put = {}
accounts.prefs.put = lambda user, **kw: put.update(kw)
accounts.prefs.get = lambda user: put
db = SimpleNamespace(commit=lambda: None, refresh=lambda u: None)


def save(keys):
    put.clear()
    try:
        accounts.update_prefs(accounts.PrefsBody(chatKeys=keys), db=db, user=SimpleNamespace(id=1, preferences_json="{}"))
    except HTTPException as e:
        return e.status_code
    return put.get("chatKeys")


assert save({"i": "portal", "j": "chat/room1"}) == {"i": "portal", "j": "chat/room1"}
assert save({"i": ""}) is None                     # back to the default
for bad in ({"k": "portal"}, {"i": "../x"}, {"j": 3}, {"j": "system:2"}):
    assert save(bad) == 400, bad
print("ok test_chat_keys.py")
