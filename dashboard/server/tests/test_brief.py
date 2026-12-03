"""Briefing: the model request must contain the real dossier text; no content, no model call.
Run: OPSAT_VAULT=<tmp> python3 -m unittest discover -s tests   (from dashboard/server)"""
import os, sys, tempfile, unittest
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ["OPSAT_VAULT"] = _tmp
os.environ["OPSAT_STATE"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from opsatd import ai, vault  # noqa

DOC = """---
codename: ALPHA
status: draft
lage: aktiv
---
# Subject Alpha (synthetic)
## Aussagen
| Aussage | Quelle | Quellendatum | Abrufdatum | Konfidenz |
| --- | --- | --- | --- | --- |
| Konto alpha_ex existiert | https://example.org/alpha_ex | 2026-11-30 | 2026-11-30 | hoch |
| Wohnt in Beispielstadt |  |  | 2026-11-30 | niedrig |
## Lücken & Grenzen
- Geburtsdatum unbekannt
"""


class BriefTest(unittest.TestCase):
    def setUp(self):
        root = Path(_tmp); (root / "Personen").mkdir(exist_ok=True)
        (root / "Personen" / "Alpha.md").write_text(DOC, "utf-8")
        (root / "Personen" / "Leer.md").write_text("---\nstatus: draft\n---\n", "utf-8")
        (root / "Personen" / "Lang.md").write_text("---\nstatus: draft\n---\n" + "x" * (ai.BRIEF_MAX_CHARS + 10), "utf-8")

    def test_request_contains_dossier_verbatim_and_strict_prompt(self):
        msgs = ai.build_brief_messages("Personen/Alpha.md")
        self.assertEqual([m["role"] for m in msgs], ["system", "user"])
        user = msgs[1]["content"]
        for part in ("lage: aktiv", "Konto alpha_ex existiert | https://example.org/alpha_ex | 2026-11-30 | 2026-11-30 | hoch",
                     "Geburtsdatum unbekannt", "<<<DOSSIER", "DOSSIER>>>"):
            self.assertIn(part, user)
        sysm = msgs[0]["content"]
        for part in ("ONLY that text", "nicht in der Akte", "Never invent", "German if the dossier is German",
                     "ONE Markdown bullet per claim", "8–12 lines", "bottom line", "at most 5"):
            self.assertIn(part, sysm)

    def test_missing_or_empty_content_blocks_the_call(self):
        for path, status in (("Personen/Gibtsnicht.md", 404), ("Personen/Leer.md", 422), (None, 422), ("", 422), ("Personen/Lang.md", 413)):
            with self.assertRaises(ai.BriefError, msg=str(path)) as cm:
                ai.build_brief_messages(path)
            self.assertEqual(cm.exception.status, status, path)

    def test_low_temperature_and_no_fallback(self):
        calls = []
        ai._xai_stream = lambda m, t=0.3, n=700: calls.append((t, n)) or iter(["ok"])
        ai._xai_key = lambda: "k"; ai.provider = lambda: "xai"
        self.assertEqual("".join(ai.chat_stream([], brief=True)), "ok")
        self.assertEqual(calls, [(0.1, 600)])
        import urllib.error
        def boom(m, t=0.3, n=700):
            raise urllib.error.URLError("down")
            yield  # generator, like the real _xai_stream: raises on the first next()
        ai._xai_stream = boom
        ai._ollama_stream = lambda *a, **k: (_ for _ in ()).throw(AssertionError("local fallback must not run"))
        out = "".join(ai.chat_stream([], brief=True))
        self.assertTrue(out.startswith("[ERROR] Briefing not generated"), out)

    def test_global_prompt_grounds_every_request(self):
        msgs = ai.build_messages("Wer ist Max Beispiel?", "chat", None, None)
        sysm = " ".join(m["content"] for m in msgs if m["role"] == "system")
        self.assertIn("GROUNDING", sysm)
        self.assertIn("A dossier path or file name alone is NOT content", sysm)
        for part in ("OSINT METHOD", "facial recognition", "paid people-search", "Public sources only", "Confidence".lower() if False else "confidence"):
            self.assertIn(part, sysm)
        self.assertIn("none supplied", sysm)       # no context -> the model is told so explicitly
        self.assertIn("Bottom line first", sysm)
        self.assertIn("At most 5 short bullets", sysm)
        self.assertIn("3–5 lines", sysm)

    def test_explain_requires_tool_text_and_is_compact(self):
        with self.assertRaises(ai.BriefError) as cm:
            ai.build_explain_messages("   ")
        self.assertEqual(cm.exception.status, 422)
        msgs = ai.build_explain_messages("Name: Sherlock\nUsage: sherlock <username>\nFinds public profiles.")
        sysm = msgs[0]["content"]
        for part in ("ONLY that text", "3–5 lines", "<<<TOOL", "Never invent"):
            self.assertIn(part, sysm + msgs[1]["content"])
        calls = []
        ai._xai_stream = lambda m, t=0.3, n=700: calls.append((t, n)) or iter(["ok"])
        ai._xai_key = lambda: "k"; ai.provider = lambda: "xai"
        self.assertEqual("".join(ai.chat_stream([], compact=True)), "ok")
        self.assertEqual(calls, [(0.1, 250)])


if __name__ == "__main__":
    unittest.main()


class UnitHealthTest(unittest.TestCase):
    def test_idle_oneshot_and_waiting_timer_are_not_alerts(self):
        from opsatd.system import unit_health
        self.assertEqual(unit_health("opsat-status.service", "inactive", "dead", "oneshot", "success"), "ok")
        self.assertEqual(unit_health("opsat-status.timer", "active", "waiting", "notify", "success"), "ok")
        self.assertEqual(unit_health("opsat-dash.service", "active", "running", "simple", "success"), "ok")

    def test_failed_or_dead_simple_service_is_an_alert(self):
        from opsatd.system import unit_health
        self.assertEqual(unit_health("x.service", "failed", "failed", "simple", "exit-code"), "failed")
        self.assertEqual(unit_health("opsat-term.service", "inactive", "dead", "simple", "success"), "down")
        self.assertEqual(unit_health("opsat-status.service", "inactive", "dead", "oneshot", "exit-code"), "failed")
