"""A share set's shortcuts (`links`): a card of another group shown in this set's group too. Only shown.

    cd service_manager && .venv/bin/python tests/test_set_links.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.update({"PORTAL_DATA_ROOT": str(Path(tempfile.mkdtemp()) / "data"), "PORTAL_SECRET_KEY": "test-secret"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient              # noqa: E402
from app import config, forget, main, models, registry   # noqa: E402
from app.db import SessionLocal                        # noqa: E402
from app.deps import require_portal_admin, require_portal_user  # noqa: E402
from app.routers import service_groups as sg, sync as rs   # noqa: E402

R = config.DATA_ROOT
RB = "runboard/atomx"


def svc(name, projs, **caps):
    (R / name).mkdir(parents=True)
    (R / name / "service.json").write_text(json.dumps({"kind": "rack", "capabilities": {"multi_project": True, "tags": "log", **caps}}))
    for p in projs:
        (R / name / "projects" / p).mkdir(parents=True)


svc("runboard", ["atomx"])
svc("jobboard", ["atomx"])
svc("lilak_flow", ["flows"])
svc("chat", ["lab"], owner_rooms=True)
c = TestClient(main.app)                               # no `with`: startup tasks stay off
main.app.dependency_overrides[require_portal_user] = main.app.dependency_overrides[require_portal_admin] = \
    lambda: models.User(id=1, username="admin", role="manager", is_active=True)


def put(sets, want=200):
    r = c.put("/api/share-sets", json={"sets": sets})
    assert r.status_code == want, r.text
    return r.json().get("sets")


def group(name):
    return next(g for g in c.get("/api/service-groups").json() if g["name"] == name)


def rb(name):
    """The runboard card of a group, whichever way the service is drawn."""
    return [k for k in group(name)["members"] if k.split("/")[0] == "runboard"]


AX, DEV = {"name": "atomx", "members": {"lilak_flow": "flows"}}, {"name": "dev", "members": {"jobboard": "atomx", "runboard": "atomx"}}
for order in ([{**AX, "links": [RB]}, DEV], [DEV, {**AX, "links": [RB]}]):        # whichever set comes first
    sets = put(order)
    assert rb("atomx") == rb("dev") == ["runboard"] and group("atomx")["links"] == ["runboard"] and group("dev")["links"] == []
ax = next(s for s in sets if s["name"] == "atomx")
assert ax["links"] == [RB] and ax["members"] == {"lilak_flow": "flows"}

# Only shown: tags, links, grants on the whole group and the group's sync go by the members.
assert set(registry.linkset_for("lilak_flow", "flows")) == {"lilak_flow"} and set(registry.linkset_for("runboard", "atomx")) == {"jobboard", "runboard"}
g = next(x for x in sg.all_groups() if x["name"] == "atomx")
assert sg._service_members(g) == ["lilak_flow"] and [m["svc"] for m in rs._group_members(g)] == ["lilak_flow"]

# A page that does not know of them, or renames the set, keeps them; [] clears them.
old = [{k: v for k, v in s.items() if k != "links"} for s in sets]
sets = put([{**s, "name": "ATOMX"} if s["name"] == "atomx" else s for s in old])
assert next(s for s in sets if s["name"] == "ATOMX")["links"] == [RB] and rb("ATOMX") == ["runboard"]
sets = put([{**s, "name": "atomx"} if s["name"] == "ATOMX" else s for s in sets])
# Following a main server writes the sets too: the shortcuts stay, and are not told to a sub.
assert rs._follow(ax["id"], "http://127.0.0.1:9", {"id": "ffff0000", "name": "atomx", "members": {}}) == ""
assert next(s for s in registry.share_sets()[0] if s["name"] == "atomx")["links"] == [RB]
assert "links" not in rs._clean_set({"id": "a1", "name": "x", "members": {}, "links": [RB]})
sets = put([{k: v for k, v in s.items() if k != "main"} for s in registry.share_sets()[0]])

# Reordering a group leaves the other's card; one card per project and back, the shortcut follows in its place.
for name in ("dev", "atomx"):
    g = group(name)
    assert c.put(f"/api/admin/service-groups/{g['id']}", json={"members": g["members"][::-1]}).status_code == 200
    assert group(name)["members"] == g["members"][::-1] and rb("dev") and rb("atomx"), name
at = group("atomx")["members"].index("runboard")
for split, card in ((True, RB), (False, "runboard")):
    assert c.put("/api/admin/home-service", json={"name": "runboard", "split": split}).status_code == 200
    assert rb("atomx") == rb("dev") == [card] and group("atomx")["links"] == [card] and group("atomx")["members"].index(card) == at

# A plain group keeps its own card beside a shortcut to it.
sets = put([{**s, "members": {k: v for k, v in s["members"].items() if k != "runboard"}} for s in sets])
pid = c.post("/api/admin/service-groups", json={"name": "plain", "members": ["runboard"]}).json()["id"]
sets = put(sets)
assert rb("plain") == rb("atomx") == ["runboard"]
# The set is gone: the group left is an ordinary one, without the shortcut (deleting it must not take the card).
put([s for s in sets if s["name"] != "atomx"])
assert rb("plain") == ["runboard"] and rb("atomx") == [] and not group("atomx")["links"]
c.delete(f"/api/admin/service-groups/{pid}")

# Refused: what is not here, a chat room. A member needs none. A project deleted takes its shortcut with it.
put([{**AX, "links": ["runboard/nope"]}], 400)
put([{**AX, "links": ["../x"]}], 400)
put([{**AX, "links": ["chat/lab"]}], 400)
assert "links" not in put([{**AX, "links": ["lilak_flow/flows"]}])[0]
sets = put([{**AX, "links": [RB]}, DEV])
sets2 = [dict(s, links=[]) if s["name"] == "atomx" else s for s in sets]
assert "links" not in next(s for s in put(sets2) if s["name"] == "atomx") and rb("atomx") == []
put([{**AX, "links": [RB]}, DEV])
with SessionLocal() as db:
    forget.forget(db, "runboard", "atomx")
assert not any(s.get("links") for s in registry.share_sets()[0]) and rb("atomx") == rb("dev") == []

# Only a manager writes the sets.
main.app.dependency_overrides.pop(require_portal_admin)
main.app.dependency_overrides[require_portal_user] = lambda: models.User(id=2, username="kim", role="user", is_active=True)
put([{**AX, "links": [RB]}], 403)
print("set shortcuts: ok")
