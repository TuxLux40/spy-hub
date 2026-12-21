"""Flipper bridge: status staleness, command lifecycle, validation, timeouts.

Run from dashboard/server:
  python3 -m unittest tests.test_flipper
"""
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("OPSAT_VAULT", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_STATE", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_ROOT", str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from opsatd import app as appmod, flipper  # noqa: E402

HDR = {"X-OPSAT": "1"}
STATUS = {
    "connected": True,
    "transport": "ble",
    "device_name": "Flipper Oliver",
    "firmware_origin": "Momentum",
    "firmware_version": "mntm-012",
    "battery_percent": 87,
    "battery_charging": False,
    "storage_ext_free_kb": 12000,
    "storage_ext_total_kb": 32000,
    "active_app": None,
    "locked": False,
    "proxy_client": "opsat-android",
}


class FlipperApiTest(unittest.TestCase):
    def setUp(self):
        flipper.reset()
        self._stale = flipper.STATUS_STALE_S
        self._timeout = flipper.COMMAND_TIMEOUT_S
        self.client = TestClient(appmod.app, base_url="http://localhost")
        self.client.__enter__()

    def tearDown(self):
        flipper.STATUS_STALE_S = self._stale
        flipper.COMMAND_TIMEOUT_S = self._timeout
        flipper.reset()
        self.client.__exit__(None, None, None)

    def test_status_never_reported_is_stale(self):
        r = self.client.get("/api/v1/flipper/status")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["stale"])
        self.assertFalse(body["connected"])
        self.assertIsNone(body["updated_at"])

    def test_status_heartbeat_round_trip_and_stale_flag(self):
        missing = self.client.post("/api/v1/flipper/status", json=STATUS)
        self.assertEqual(missing.status_code, 403)

        posted = self.client.post("/api/v1/flipper/status", headers=HDR, json=STATUS)
        self.assertEqual(posted.status_code, 200, posted.text)
        body = posted.json()
        self.assertEqual(body["device_name"], "Flipper Oliver")
        self.assertEqual(body["firmware_version"], "mntm-012")
        self.assertFalse(body["stale"])
        self.assertTrue(body["updated_at"])
        datetime.fromisoformat(body["updated_at"])

        got = self.client.get("/api/v1/flipper/status").json()
        self.assertEqual(got["transport"], "ble")
        self.assertEqual(got["battery_percent"], 87)
        self.assertFalse(got["stale"])

        flipper._status["updated_at"] = (datetime.now(timezone.utc) - timedelta(seconds=61)).isoformat()
        stale = self.client.get("/api/v1/flipper/status").json()
        self.assertTrue(stale["stale"])
        self.assertTrue(stale["connected"])

    def test_unknown_action_is_rejected(self):
        r = self.client.post("/api/v1/flipper/commands", headers=HDR,
                             json={"action": "screen_stream", "params": {}})
        self.assertEqual(r.status_code, 400, r.text)
        self.assertIn("Unknown action", r.json()["detail"])

    def test_command_lifecycle_queued_running_done(self):
        queued = self.client.post("/api/v1/flipper/commands", headers=HDR,
                                  json={"action": "ping", "params": {}})
        self.assertEqual(queued.status_code, 200, queued.text)
        cmd = queued.json()
        self.assertEqual(cmd["status"], "queued")
        self.assertEqual(cmd["action"], "ping")
        self.assertTrue(cmd["id"])
        self.assertTrue(cmd["created_at"])

        empty = self.client.get("/api/v1/flipper/commands/next")
        self.assertEqual(empty.status_code, 200, empty.text)
        claimed = empty.json()
        self.assertEqual(claimed["id"], cmd["id"])
        self.assertEqual(claimed["status"], "running")
        self.assertTrue(claimed["started_at"])

        none = self.client.get("/api/v1/flipper/commands/next").json()
        self.assertIsNone(none["command"])

        done = self.client.post(f"/api/v1/flipper/commands/{cmd['id']}/result", headers=HDR,
                                json={"status": "done", "result": {"pong": True}, "error": None})
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json()["status"], "done")
        self.assertEqual(done.json()["result"], {"pong": True})
        self.assertTrue(done.json()["finished_at"])

        one = self.client.get(f"/api/v1/flipper/commands/{cmd['id']}").json()
        self.assertEqual(one["status"], "done")
        listed = self.client.get("/api/v1/flipper/commands").json()
        self.assertEqual(listed[0]["id"], cmd["id"])

    def test_command_error_result(self):
        cmd = self.client.post("/api/v1/flipper/commands", headers=HDR,
                               json={"action": "cli", "params": {"command": "device_info"}}).json()
        self.client.get("/api/v1/flipper/commands/next")
        err = self.client.post(f"/api/v1/flipper/commands/{cmd['id']}/result", headers=HDR,
                               json={"status": "error", "result": None, "error": "rpc failed"})
        self.assertEqual(err.status_code, 200, err.text)
        self.assertEqual(err.json()["status"], "error")
        self.assertEqual(err.json()["error"], "rpc failed")

    def test_running_command_times_out(self):
        flipper.COMMAND_TIMEOUT_S = 0.05
        cmd = self.client.post("/api/v1/flipper/commands", headers=HDR,
                               json={"action": "storage_list", "params": {"path": "/ext"}}).json()
        claimed = self.client.get("/api/v1/flipper/commands/next").json()
        self.assertEqual(claimed["status"], "running")
        time.sleep(0.08)
        expired = self.client.get(f"/api/v1/flipper/commands/{cmd['id']}").json()
        self.assertEqual(expired["status"], "error")
        self.assertEqual(expired["error"], "timeout")
        nxt = self.client.get("/api/v1/flipper/commands/next").json()
        self.assertIsNone(nxt["command"])

    def test_storage_path_must_stay_under_ext(self):
        bad = self.client.post("/api/v1/flipper/commands", headers=HDR,
                               json={"action": "storage_read", "params": {"path": "/int/secret"}})
        self.assertEqual(bad.status_code, 400)
        trav = self.client.post("/api/v1/flipper/commands", headers=HDR,
                                json={"action": "storage_list", "params": {"path": "/ext/../int"}})
        self.assertEqual(trav.status_code, 400)

    def test_missing_command_is_404(self):
        r = self.client.get("/api/v1/flipper/commands/does-not-exist")
        self.assertEqual(r.status_code, 404)

    def test_result_requires_running_command(self):
        cmd = self.client.post("/api/v1/flipper/commands", headers=HDR,
                               json={"action": "app_exit", "params": {}}).json()
        r = self.client.post(f"/api/v1/flipper/commands/{cmd['id']}/result", headers=HDR,
                             json={"status": "done", "result": "ok", "error": None})
        self.assertEqual(r.status_code, 409)


if __name__ == "__main__":
    unittest.main()
