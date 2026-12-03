import unittest
"""GHO-33: ARSENAL = CLI tools only, GRID read-only, traffic light/ANALYZE rules, cases, run assign/discard.
Run from dashboard/server: OPSAT_VAULT=<tmp> python3 -m pytest tests"""
import json, os, sys, tempfile, unittest
from pathlib import Path

os.environ.setdefault("OPSAT_VAULT", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_STATE", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from opsatd import app as appmod, cases, config, insight, runner, vault  # noqa

TOOLS = [
    {"id": "nmap", "name": "nmap", "runnable": True, "inputs": [{"name": "target", "type": "own_host"}]},
    {"id": "httpx", "name": "httpx", "runnable": True, "inputs": [{"name": "target", "type": "domain_or_ip"}]},
    {"id": "whatweb", "name": "WhatWeb", "runnable": True, "inputs": [{"name": "target", "type": "public_target"}]},
    {"id": "holehe", "name": "holehe", "runnable": True, "inputs": [{"name": "email", "type": "email"}]},
    {"id": "sherlock", "name": "Sherlock", "runnable": True, "inputs": [{"name": "username", "type": "username"}]},
    {"id": "maigret", "name": "Maigret", "runnable": True, "inputs": [{"name": "username", "type": "username"}]},
    {"id": "gev", "name": "GEV", "runnable": True, "kind": "web", "inputs": [{"name": "x", "type": "domain"}]},
    {"id": "ghunt", "name": "GHunt", "runnable": False, "inputs": []},
]


class HardRuleTest(unittest.TestCase):
    def test_no_service_start_stop_route_and_grid_is_read_only(self):
        routes = {(m, r.path) for r in appmod.app.routes for m in getattr(r, "methods", ())}
        self.assertNotIn(("POST", "/api/v1/tools/{tid}/service"), routes)
        self.assertIn(("GET", "/api/v1/tools/{tid}/service"), routes)
        self.assertIn(("GET", "/api/v1/grid"), routes)
        self.assertFalse(any(p == "/api/v1/grid" and m != "GET" and m != "HEAD" for m, p in routes))

    def test_tools_list_has_no_web_uis(self):
        orig_l, orig_w = runner.listing, appmod._web_tools
        runner.listing = lambda: {"phases": [], "tools": [{"id": "nmap", "kind": "cli"}, {"id": "gev", "kind": "web"}]}
        appmod._web_tools = lambda: [{"id": "gev", "title": "GEV", "href": "/gev/", "service": {"state": "running"}},
                                     {"id": "artex", "title": "ARTEX", "href": "/artex/", "service": {"state": "failed"}}]
        try:
            ids = [t["id"] for t in appmod.tools_list()["tools"]]
            self.assertEqual(ids, ["nmap"])
            tiles = appmod.grid()["tiles"]
            self.assertEqual([(t["id"], t["dot"]) for t in tiles], [("gev", "green"), ("artex", "red")])
            for t in tiles:
                self.assertEqual(set(t), {"id", "name", "subtitle", "icon", "href", "state", "dot"})
            with self.assertRaises(Exception):
                appmod.tools_detail("gev")
        finally:
            runner.listing, appmod._web_tools = orig_l, orig_w


class SuggestTest(unittest.TestCase):
    def test_kinds(self):
        for t, k in (("8.8.8.8", "ip"), ("10.0.0.0/24", "cidr"), ("example.org", "domain"), ("https://x.org/a", "url"),
                     ("a.b@example.org", "email"), ("alpha_ex", "username"), ("Acme GmbH & Co. KG", "company"), ("", None)):
            self.assertEqual(insight.target_kind(t), k, t)

    def test_suggest_skips_web_and_non_runnable(self):
        self.assertEqual([t["id"] for t in insight.suggest("example.org", TOOLS)["tools"]], ["nmap", "httpx", "whatweb"])
        self.assertEqual([t["id"] for t in insight.suggest("a@example.org", TOOLS)["tools"]], ["holehe"])
        self.assertEqual([t["id"] for t in insight.suggest("alpha_ex", TOOLS)["tools"]], ["sherlock", "maigret"])


def nm(*ports):
    return {"summary": "", "sections": [{"title": "PORTS", "columns": ["Port", "State", "Service"], "rows": [[p, "open", "x"] for p in ports]}]}


class AssessTest(unittest.TestCase):
    def test_traffic_light_rules(self):
        self.assertEqual(insight.assess("nmap", nm("22/tcp"), "done")["usefulness"], "green")
        self.assertEqual(insight.assess("nmap", nm(), "done")[("usefulness")], "yellow")
        a = insight.assess("nmap", nm(), "failed")
        self.assertEqual((a["usefulness"], a["confidence"]), ("red", "low"))
        self.assertEqual(insight.assess("nmap", nm("22/tcp"), "done")["layout"], "table")

    def test_weak_profiles_and_cards(self):
        parsed = {"sections": [{"title": "PROFILES", "columns": ["Site", "URL"],
                                "rows": [["GitHub", "https://github.com/a"], ["obscuresite", "https://o.example/a"]]}]}
        a = insight.assess("plus_links", parsed, "done")
        self.assertEqual(a["layout"], "cards")
        self.assertEqual([f["strength"] for f in a["findings"]], ["strong", "weak"])
        self.assertEqual((a["usefulness"], a["strong"], a["weak"]), ("green", 1, 1))
        self.assertEqual(a["findings"][0]["url"], "https://github.com/a")
        only_weak = {"sections": [{"title": "PROFILES", "columns": ["Site", "URL"], "rows": [["obscuresite", "https://o.example/a"]]}]}
        self.assertEqual(insight.assess("maigret", only_weak, "done")["usefulness"], "yellow")

    def test_analyze_risks_and_suggestions_prefilled(self):
        run = {"parser": "nmap", "target": "scanme.nmap.org", "state": "done", "result": nm("23/tcp", "443/tcp")}
        a = insight.analyze(run, TOOLS)
        self.assertTrue(any("Telnet" in r for r in a["risks"]))
        self.assertEqual([(s["tool"], s["target"]) for s in a["suggestions"]],
                         [("httpx", "scanme.nmap.org"), ("whatweb", "scanme.nmap.org")])
        self.assertTrue(a["plain"])


class CaseTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.environ["OPSAT_VAULT"])
        for d in ("Personen", "Cases"):
            (self.root / d).mkdir(exist_ok=True)
        for p in (self.root / "Cases").glob("*.md"):
            p.unlink()
        (self.root / "Personen" / "Alpha.md").write_text("---\nstatus: draft\n---\n# Alpha\n", "utf-8")
        self._c = vault._commit
        vault._commit = lambda *a, **k: "abc1234"

    def tearDown(self):
        vault._commit = self._c

    def test_create_edit_assign_and_orphans(self):
        c = cases.create("Operation Test", "person", "aktiv")
        self.assertEqual(c["path"], "Cases/Operation Test.md")
        with self.assertRaises(vault.VaultError):
            cases.create("Operation Test", "person", "aktiv")
        with self.assertRaises(vault.VaultError):
            cases.create("bad/title", "person", "aktiv")
        u = cases.update(c["path"], title="Op: Renamed", lage="ruhend", status="reviewed")
        self.assertEqual((u["title"], u["lage"], u["status"]), ("Op: Renamed", "ruhend", "reviewed"))
        self.assertIn("Personen/Alpha.md", [e["path"] for e in cases.orphans()])
        cases.assign_entity("Personen/Alpha.md", c["path"])
        self.assertEqual([e["path"] for e in cases.entities(c["path"])], ["Personen/Alpha.md"])
        self.assertEqual(cases.entities(group="personen")[0]["case"], c["path"])
        self.assertNotIn("Personen/Alpha.md", [e["path"] for e in cases.orphans()])
        with self.assertRaises(vault.VaultError):
            cases.assign_entity("Personen/Alpha.md", "Cases/Nope.md")
        with self.assertRaises(vault.VaultError):
            cases.update("Personen/Alpha.md", lage="aktiv")


class RunCaseTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self._runs = runner.RUNS
        runner.RUNS = self.d
        (self.d / "r20261202-000000-abcd.json").write_text(json.dumps(
            {"id": "r20261202-000000-abcd", "tool": "nmap", "name": "nmap", "phase": "net", "target": "scanme.nmap.org",
             "started": "2026-12-02T20:00:00+01:00", "finished": "2026-12-02T20:01:00+01:00", "rc": 0, "rows": 1, "parser": "nmap"}))

    def tearDown(self):
        runner.RUNS = self._runs

    def test_assign_unsorted_and_discard(self):
        rid = "r20261202-000000-abcd"
        if not runner._RID.match(rid):
            self.skipTest("run id format differs")
        self.assertEqual(runner.assign(rid, None), {"id": rid, "case": None, "unsorted": True})
        self.assertTrue(json.loads((self.d / f"{rid}.json").read_text())["unsorted"])
        self.assertEqual(runner.assign(rid, "Cases/X.md")["case"], "Cases/X.md")
        self.assertEqual(runner.discard(rid), {"id": rid, "discarded": True})
        self.assertFalse((self.d / f"{rid}.json").exists())


if __name__ == "__main__":
    unittest.main()


class Gho33b(unittest.TestCase):
    def test_manifest_every_tool_is_a_form(self):
        import json
        m = json.loads((Path(__file__).resolve().parents[2] / "tools" / "manifest.json").read_text())
        for t in m["tools"]:
            self.assertNotEqual(t.get("runnable"), False, t["id"])
            self.assertTrue(t.get("argv") and t.get("inputs"), t["id"])
        ids = {t["id"] for t in m["tools"]}
        self.assertTrue({"ghunt", "yaseeker", "xingdumper", "recon-ng", "wafw00f", "nuclei", "nikto", "gobuster", "ffuf",
                         "masscan", "sqlmap", "shodan", "tshark", "john", "hashcat"} <= ids)
        for tid in ("masscan", "sqlmap", "shodan", "tshark", "john", "hashcat"):
            t = next(x for x in m["tools"] if x["id"] == tid)
            self.assertTrue(t.get("argv") and t.get("inputs"), tid)
        phases = {p["id"] for p in m["phases"]}
        self.assertTrue({t["phase"] for t in m["tools"]} <= phases)
