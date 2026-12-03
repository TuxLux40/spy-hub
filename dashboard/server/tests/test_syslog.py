"""Live log: filter + redaction (no secrets in the journal view), bounded lines."""
import os, sys, tempfile, unittest, json
from pathlib import Path

os.environ.setdefault("OPSAT_VAULT", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_STATE", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opsatd import system  # noqa


def e(msg, prio=6, unit="opsat-dash.service", ts=1764695000000000):
    return {"MESSAGE": msg, "PRIORITY": str(prio), "_SYSTEMD_UNIT": unit, "__REALTIME_TIMESTAMP": str(ts)}


class SyslogTest(unittest.TestCase):
    def test_redacts_tokens_keys_and_url_credentials(self):
        cases = [
            "login with token=" + "abc" + "123def456ghi789",
            "XAI_API_KEY=" + "xai" + "-AbCdEfGh1234567890",
            "Authorization: Bearer " + "eyJhbGciOiJIUzI1NiJ9" + ".payload.sig",
            "clone https://user:" + "s3cret" + "@git.example/x.git ok",
            "key " + "github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnop used",
            "hash " + "a" * 64,
        ]
        for c in cases:
            r = system.redact(c)
            for leak in ("abc123def456", "xai-AbCd", "eyJhbGci", "s3cret", "github_pat_11", "a" * 40):
                self.assertNotIn(leak, r, c)
            self.assertIn("redacted", r)
        self.assertEqual(system.redact("service started on port 4173"), "service started on port 4173")

    def test_filter_keeps_warnings_and_opsat_or_tool_units_only(self):
        self.assertTrue(system.log_keep(e("x", 4, "cron.service")))
        self.assertTrue(system.log_keep(e("x", 6, "opsat-status.service")))
        self.assertTrue(system.log_keep(e("x", 6, "gods-eye-view.service")))
        self.assertFalse(system.log_keep(e("noise", 6, "cron.service")))

    def test_line_shape_and_binary_messages(self):
        l = system.log_line(e("hello\nworld", 4, "artex.service"))
        self.assertEqual((l["unit"], l["p"], l["msg"]), ("artex", 4, "hello world"))
        self.assertIsNone(system.log_line({"MESSAGE": [1, 2, 3]}))

    def test_bounded_and_read_only(self):
        seen = []
        run0 = system.run
        def fake(cmd, timeout=30):
            seen.append(cmd)
            return 0, "\n".join(json.dumps(e(f"m{i}", 4, "opsat-dash.service", 1764695000000000 + i)) for i in range(500)), ""
        system.run = fake
        try:
            self.assertEqual(len(system.syslog(10)["lines"]), 10)
            self.assertEqual(len(system.syslog(9999)["lines"]), 200)
            self.assertEqual(len(system.syslog(0)["lines"]), 1)
        finally:
            system.run = run0
        self.assertTrue(all(c[0] == "journalctl" for c in seen))


if __name__ == "__main__":
    unittest.main()
