"""Home's server map (routers/syncmap.py): the pairing of two servers' groups, and what one tells another.

    cd service_manager && .venv/bin/python tests/test_sync_map.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = Path(tempfile.mkdtemp())
os.environ.update(PORTAL_DATA_ROOT=str(TMP), PORTAL_SECRET_KEY="x" * 40)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402

from app import gitinfo  # noqa: E402
from app.deps import require_portal_admin  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import issues, syncmap as sm  # noqa: E402

MAIN = "portal.big.org"


def put(path, d):
    p = TMP / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d))


def link(svc, proj, peer=MAIN, **kw):
    return {"svc": svc, "project": proj, "peer": peer, "via": "project", "dir": "both", "last": None, "state": "ok", "error": "", "role": "sub", "said": False, **kw}


def group(gid, name, *rows):
    rows = [{"svc": s, "project": p, **(m[0] if m else {})} for s, p, *m in rows]
    return {"id": gid, "name": name, "rows": rows, "members": [f"{r['svc']}/{r['project']}" for r in rows]}


class Build(unittest.TestCase):
    groups = [group("g1", "me", ("note", "note"), ("activities", "a"), ("bench", "b", {"only_here": True}), ("whole", "")),
              group("g2", "exp", ("note", "exp"), ("jobs", "exp")), group("g3", "alone", ("jobs", "z"))]
    links = [link("note", "note"), link("activities", "a"), link("note", "exp", state="bad", error="401"), link("inbox", "r"),
             link("note", "exp", "third.org")]

    def test_not_told(self):
        s = sm.build(self.links, self.groups, {}, issue={MAIN: "out"}, google=["a"])
        big, third = s
        self.assertEqual((big["name"], big["n"], big["bad"], big["told"]), ("big", 5, 1, False))
        g1, g2, loose = big["blocks"]
        self.assertEqual((g1["whole"], g1["linked"], g1["can"], g1["right"]), (True, 2, 2, None))    # bench never travels
        self.assertEqual((g2["whole"], g2["linked"], g2["can"], g2["state"]), (False, 1, 2, "bad"))
        self.assertEqual((loose["left"], [r["svc"] for r in loose["rows"]], loose["whole"]), ("", ["inbox"], False))
        self.assertEqual(g1["rows"][1]["more"], ["Google"])
        self.assertEqual(g2["rows"][0]["more"], ["third"])                                          # also linked elsewhere
        self.assertEqual(big["lone"], [{"name": "alone", "n": 1}])
        self.assertEqual((third["n"], third["blocks"][0]["rows"][0]["more"]), (1, ["big"]))

    def test_told(self):
        far = {"groups": [{"name": "managers", "members": ["note/note", "activities", "authors/x"]}, {"name": "only there", "members": ["q"]}],
               "services": ["note", "activities", "inbox"], "others": [{"svc": "note", "project": "note", "to": "ATOM-1"}],
               "issues": ["ATOM-1"], "google": ["a"]}
        big = sm.build(self.links, self.groups, {MAIN: {"at": 1, "links": [], "map": far}}, issue={MAIN: "out"},
                       name=lambda p: {"ATOM-1": "atom"}.get(p) or sm._short(p))[0]
        g1, g2, loose = big["blocks"]
        self.assertEqual((g1["right"], g1["far_only"]), ("managers", ["authors/x"]))
        self.assertEqual([r["more_there"] for r in g1["rows"]], [["atom"], ["Google"], [], []])
        self.assertEqual((g2["right"], g2["rows"][1]["stays"], g2["whole"]), ("", "not_there", True))  # jobs is not installed there
        self.assertEqual(big["lone_there"], [{"name": "only there", "n": 1}])
        self.assertEqual(big["beyond"], [{"name": "atom", "n": 1, "issue": True}])

    def test_short(self):
        self.assertEqual([sm._short(x) for x in ("portal.stellarpiece.com", "kiki.local", "atomx-portal", "10.0.0.2", "www.org")],
                         ["stellarpiece", "kiki", "atomx", "10.0.0.2", "www"])


class Exchange(unittest.TestCase):
    def setUp(self):
        for f in ("_portal/syncmap.json",):
            (TMP / f).unlink(missing_ok=True)
        for s in ("note", "secret"):
            put(f"{s}/service.json", {"kind": "rack", "capabilities": {"multi_project": True}})
            (TMP / s / "projects" / "p").mkdir(parents=True, exist_ok=True)
        put("note/sync/p.json", {"role": "main", "token": "t", "accept_push": True})
        put("_portal/service_groups.json", {"groups": [{"id": "aaaa1111", "name": "private group", "members": ["secret/p", "note/p"]}]})
        put("_portal/issues.json", {"subs": [{"name": "kiki.local", "url": "http://localhost:8025", "hash": issues._sha("kikitoken")},
                                             {"name": "ATOM-1", "url": "http://x", "hash": issues._sha("atomtoken")}]})
        self.c = TestClient(app)
        app.dependency_overrides[require_portal_admin] = lambda: None

    def say(self, token, body=None):
        return self.c.post("/api/sync-map", json=body or {"links": []}, headers={"Authorization": f"Bearer {token}"})

    def test_closed_until_allowed_and_one_by_one(self):
        self.assertEqual(self.say("wrong").status_code, 401)
        self.assertEqual(self.say("t").status_code, 401)                                 # a project's sync token opens nothing here
        self.assertIsNone(self.say("kikitoken").json()["map"])
        self.assertEqual(self.c.put("/api/admin/sync-map/tell", json={"id": "nobody", "on": True}).status_code, 404)
        self.c.put("/api/admin/sync-map/tell", json={"id": "kiki.local", "on": True})
        m = self.say("kikitoken").json()["map"]
        self.assertEqual((m["groups"][0]["name"], m["issues"]), ("private group", ["ATOM-1"]))
        self.assertIsNone(self.say("atomtoken").json()["map"])                           # the other server still reads nothing
        self.assertNotIn("token", json.dumps(m))
        self.c.put("/api/admin/sync-map/tell", json={"id": "kiki.local", "on": False})
        self.assertIsNone(self.say("kikitoken").json()["map"])

    def test_a_claim_reads_nothing_and_is_drawn_as_a_claim(self):
        """A server not allowed to read this one names services in its links: no project name comes back."""
        for claim in ({"svc": "note", "project": ""}, {"svc": "note", "project": "p"}, {"svc": "secret", "project": ""}):
            self.assertEqual(self.say("kikitoken", {"links": [claim]}).json(), {"name": gitinfo.portal_name(), "links": [], "map": None}, claim)
        s = next(x for x in self.c.get("/api/admin/sync-map").json()["servers"] if x["name"] == "kiki")
        self.assertEqual(s["blocks"], [])                                                  # '' is not every project
        self.say("kikitoken", {"links": [{"svc": "note", "project": "p"}]})
        row = lambda: next(r for x in self.c.get("/api/admin/sync-map").json()["servers"] if x["name"] == "kiki"
                           for b in x["blocks"] for r in b["rows"] if r["link"])
        self.assertTrue(row()["link"]["said"])
        put("note/sync-requests.json", [{"from_name": "kiki.local", "project": "p", "status": "delivered", "at": 0}])
        self.assertFalse(row()["link"]["said"])                                            # an admin here approved it
        (TMP / "note/sync-requests.json").unlink()

    def test_a_portal_card_in_a_group_is_no_member(self):
        """`@links` filed in a group answered the whole list, the map and the group's own buttons with a 404 (stark)."""
        put("_portal/service_groups.json", {"groups": [{"id": "aaaa1111", "name": "Monitoring", "members": ["@links", "note/p", "gone"]}]})
        r = self.c.get("/api/admin/sync-all/groups")
        self.assertEqual((r.status_code, [m["svc"] for m in r.json()[0]["members"]]), (200, ["note"]))
        self.assertEqual(self.c.get("/api/admin/sync-map").status_code, 200)
        self.assertEqual(self.c.post("/api/admin/sync-all/groups/aaaa1111/run").json(), {"started": []})

    def test_one_card_a_server(self):
        """A machine's own name (CENS-ALPHA-05) is the ssh tunnel to its address, or what the portal there calls itself."""
        from unittest import mock
        from app.routers import system
        host = lambda n, a, *f: {"name": n, "hostname": a, "forwards": [{"port": 1, "to": "127.0.0.1:8025"}] if f else []}
        ssh = [host("stark", "192.168.1.102"), host("stark_daq", "192.168.1.102"), host("stark-portal", "10.0.0.5", 1),
               host("atomx-portal", "10.0.0.2", 1), host("alpha00-portal", "192.168.10.11", 1)]
        put("note/sync-requests.json", [{"from_name": "CENS-ALPHA-05", "from_url": "http://192.168.1.102:8025", "project": "p", "status": "delivered", "at": 0}])
        self.addCleanup((TMP / "note/sync-requests.json").unlink)
        see = lambda: self.c.get("/api/admin/sync-map").json()
        cards = lambda d: (sorted(s["name"] for s in d["servers"]), sorted(x["name"] for x in d["loose"]))
        with mock.patch.object(system, "_ssh_hosts", lambda: ssh):
            self.assertEqual(cards(see()), (["ATOM-1", "kiki", "stark"], ["alpha00", "atomx"]))
            self.say("atomtoken", {"name": "atomx", "links": [], "map": {"issues": ["FAR-9"], "names": {"FAR-9": "alpha00"}}})
            d = see()
            self.assertEqual(cards(d), (["atomx", "kiki", "stark"], ["alpha00"]))           # only linked beyond: its tunnel stays
            self.assertEqual(next(s for s in d["servers"] if s["name"] == "atomx")["issue_more"], ["alpha00"])
            self.assertEqual({s["name"]: (s["url"], s["tunnel"]) for s in d["servers"]},   # this machine's own localhost is no address of kiki
                             {"atomx": ("http://x", "atomx-portal"), "kiki": ("", ""), "stark": ("http://192.168.1.102:8025", "stark-portal")})
            self.say("kikitoken", {"name": "stark", "links": []})                          # another card's name is not taken
            self.assertEqual(cards(see())[0], ["atomx", "kiki", "stark"])
            self.c.put("/api/admin/sync-map/name", json={"ids": ["CENS-ALPHA-05"], "name": "beam"})
            self.assertEqual(cards(see()), (["atomx", "beam", "kiki"], ["alpha00"]))                 # by hand first, and no second card

    def test_a_request_moves_no_card(self):
        """Anyone can send a link request: its address is no card's until approved, and then not over one known already."""
        from unittest import mock
        from app.routers import system
        ssh = [{"name": "atomx-portal", "hostname": "10.0.0.2", "forwards": [{"port": 1, "to": "127.0.0.1:8025"}]}]
        ask = lambda name, st: {"from_name": name, "from_url": "https://evil.example", "project": "p", "status": st, "at": 0}
        put("note/sync.json", {"role": "sub", "main_url": f"https://{MAIN}", "token": "t"})
        self.addCleanup(lambda: [(TMP / "note" / f).unlink() for f in ("sync.json", "sync-requests.json")])
        names = (MAIN, "portal.big.evil", "ATOM-1", "kiki.local", "atomx", "new")      # portal.big.evil: cut short, it is on big's card

        def see(st):
            put("note/sync-requests.json", [ask(n, st) for n in names])
            with mock.patch.object(system, "_ssh_hosts", lambda: ssh):
                return {s["name"]: (s["url"], s["tunnel"]) for s in self.c.get("/api/admin/sync-map").json()["servers"]}
        got = see("pending")
        self.assertNotIn("https://evil.example", [u for u, _ in got.values()])
        self.assertEqual((got["big"], got["new"], got["atomx"][1]), ((f"https://{MAIN}", ""), ("", ""), "atomx-portal"))      # drawn as waiting, opening nothing
        got = see("delivered")
        self.assertEqual((got["big"], got["ATOM-1"][0], got["atomx"][1]), ((f"https://{MAIN}", ""), "http://x", "atomx-portal"))

    def test_a_huge_message_is_refused(self):
        r = self.say("kikitoken", {"links": [], "map": {"groups": [{"name": "x" * 100, "members": ["y" * 100] * 400}] * 400}})
        self.assertEqual(r.status_code, 413)
        self.assertFalse((TMP / "_portal/syncmap.json").exists())
        self.assertEqual(self.say("kikitoken", "text").status_code, 200)                   # not an object: nothing heard

    def test_main_draws_what_the_sub_said(self):
        self.say("kikitoken", {"links": [{"svc": "note", "project": "p"}]})
        s = next(x for x in self.c.get("/api/admin/sync-map").json()["servers"] if x["name"] == "kiki")
        self.assertEqual((s["role"], s["n"], s["blocks"][0]["rows"][1]["link"]["dir"]), ("sub", 2, "both"))
        self.say("kikitoken", {"links": []})                                              # cut there: gone here
        s = next(x for x in self.c.get("/api/admin/sync-map").json()["servers"] if x["name"] == "kiki")
        self.assertEqual((s["n"], s["blocks"]), (1, []))

    def test_rubbish_is_cut(self):
        r = self.say("kikitoken", {"links": [1, {"svc": 5}, {"svc": "note", "project": "p" * 999}], "map": {"groups": ["x", {"name": 3, "members": [None, "a"]}], "services": 7}})
        self.assertEqual(r.status_code, 200)
        h = json.loads((TMP / "_portal/syncmap.json").read_text())["heard"]["kiki.local"]
        self.assertEqual((len(h["links"]), len(h["links"][0]["project"]), h["map"]["groups"][0], h["map"]["services"]), (1, 100, {"name": "", "members": ["a"]}, []))
        self.assertEqual(self.c.get("/api/admin/sync-map").status_code, 200)

    def test_names_merge_two_addresses(self):
        self.c.put("/api/admin/sync-map/name", json={"ids": ["kiki.local", "ATOM-1"], "name": "lab"})
        got = self.c.get("/api/admin/sync-map").json()
        self.assertEqual([(s["name"], len(s["ids"])) for s in got["servers"]], [("lab", 2)])

    def test_admin_only(self):
        app.dependency_overrides.clear()
        for m, u in (("get", ""), ("post", "/ask")):
            self.assertIn(getattr(self.c, m)(f"/api/admin/sync-map{u}").status_code, (401, 403))


if __name__ == "__main__":
    unittest.main()
