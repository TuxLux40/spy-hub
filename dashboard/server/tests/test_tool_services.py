"""Tool services: only allowlisted user-facing units can be started/stopped, selected by tool id.
Run from dashboard/server: OPSAT_VAULT=<tmp> python3 -m unittest discover -s tests"""
import os, sys, tempfile, unittest
from pathlib import Path

os.environ.setdefault("OPSAT_VAULT", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_STATE", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from opsatd import config, system  # noqa


class ToolServiceTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._run = system.run
        def fake(cmd, timeout=30):
            self.calls.append(cmd)
            if cmd[:2] == ["systemctl", "show"]:
                return 0, "ActiveState=inactive\nSubState=dead\nResult=success\n", ""
            return 0, "", ""
        system.run = fake

    def tearDown(self):
        system.run = self._run

    def test_allowlist_is_only_user_facing_tools(self):
        self.assertEqual(set(config.TOOL_SERVICES), {"gev", "artex"})
        for hidden in ("opsat-dash.service", "opsat-status.service", "opsat-status.timer", "opsat-term.service", "ollama.service"):
            self.assertNotIn(hidden, config.TOOL_SERVICES.values())

    def test_start_uses_the_unit_of_the_tool(self):
        r = system.tool_service_action("gev", "start")
        self.assertTrue(r["ok"])
        self.assertIn(["systemctl", "start", "gods-eye-view.service"], self.calls)

    def test_unknown_tool_or_unit_name_is_rejected(self):
        for tid in ("opsat-dash", "opsat-dash.service", "../x", "sherlock", ""):
            with self.assertRaises(system.SysError):
                system.tool_service_action(tid, "stop")
        self.assertEqual([c for c in self.calls if c[:2] != ["systemctl", "show"]], [])

    def test_only_start_and_stop(self):
        for act in ("restart", "disable", "kill", "mask"):
            with self.assertRaises(system.SysError):
                system.tool_service_action("artex", act)

    def test_state_mapping(self):
        self.assertEqual(system.tool_service("gev")["state"], "stopped")
        self.assertIsNone(system.tool_service("sherlock"))
        def failed(cmd, timeout=30):
            return 0, "ActiveState=failed\nSubState=failed\nResult=exit-code\n", ""
        system.run = failed
        self.assertEqual(system.tool_service("artex")["state"], "failed")
        def running(cmd, timeout=30):
            return 0, "ActiveState=active\nSubState=running\nResult=success\n", ""
        system.run = running
        s = system.tool_service("artex")
        self.assertEqual((s["state"], s["can_stop"], s["can_start"]), ("running", True, False))


if __name__ == "__main__":
    unittest.main()
