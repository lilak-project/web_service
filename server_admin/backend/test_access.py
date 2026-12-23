"""Only the owner account gets in: every /api route but health, whatever is added later.
Run: python test_access.py"""
import os
import re

os.environ.pop("SERVER_ADMIN_OWNER", None)
from fastapi.testclient import TestClient      # noqa: E402

import main                                    # noqa: E402
import sysread                                 # noqa: E402
from lilak_portal_auth import identity         # noqa: E402

ran = []
sysread.run = lambda t, name, arg=None: ran.append(name) or {"cmd": "", "rc": 0, "out": "{}", "err": "", "ms": 0}
sysread.targets = lambda: [{"id": "local", "label": "here"}]
c = TestClient(main.app)
routes = [(m.upper(), re.sub(r"{name}", "who", re.sub(r"{tid}", "local", path)))
          for path, ways in main.app.openapi()["paths"].items() for m in ways if path != "/api/health"]
assert len(routes) >= 9 and ("GET", "/api/local/load") in routes, routes


def ask(**me):
    main.app.dependency_overrides[identity] = lambda: {"lang": "ko", "via": None, **me}
    return {c.request(m, p, json={}).status_code for m, p in routes}


admin = {"authenticated": True, "username": "admin", "role": "manager"}
assert ask(authenticated=False) == {401}
assert ask(**{**admin, "username": "jungwoo"}) == {403}                 # another manager
assert ask(**{**admin, "username": "someone", "name": "admin"}) == {403}   # only called admin
assert ask(**{**admin, "role": "user"}) == {403}
assert ask(**{**admin, "via": "runboard"}) == {403}                     # a delegated token
assert ran == [], "a command ran for someone refused"
main.app.dependency_overrides[identity] = lambda: {"lang": "ko", "via": None, **admin}
assert all(c.get(p).status_code == 200 for m, p in routes if m == "GET") and ran
main.app.dependency_overrides.clear()
assert c.get("/api/health").status_code == 200 and c.get("/api/targets").status_code == 401
assert "access-control-allow-origin" not in c.get("/api/health", headers={"Origin": "http://else.where"}).headers
print("ok")
