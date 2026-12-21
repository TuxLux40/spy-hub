"""Flipper MCP tool wrappers call the local OPSAT API and wait for proxy results.

Run from dashboard/server:
  python3 -m unittest tests.test_flipper_mcp
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("OPSAT_VAULT", tempfile.mkdtemp())
os.environ.setdefault("OPSAT_STATE", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from opsatd import mcp_server  # noqa: E402


class FlipperMcpTest(unittest.TestCase):
    def test_status_marks_proxy_online(self):
        with patch.object(mcp_server, "_call", return_value={
            "connected": True, "stale": False, "transport": "usb", "firmware_origin": "Momentum",
        }) as call:
            st = mcp_server.flipper_status()
        call.assert_called_once_with("GET", "/flipper/status")
        self.assertTrue(st["proxy_online"])
        self.assertEqual(st["transport"], "usb")

    def test_status_offline_when_stale(self):
        with patch.object(mcp_server, "_call", return_value={"connected": True, "stale": True}):
            st = mcp_server.flipper_status()
        self.assertFalse(st["proxy_online"])

    def test_list_files_waits_for_done(self):
        calls = []

        def fake(method, path, body=None, query=None, timeout=120):
            calls.append((method, path, body))
            if method == "POST":
                return {"id": "abc123", "action": "storage_list", "status": "queued"}
            return {"id": "abc123", "status": "done", "result": [{"name": "nfc", "type": "dir"}]}

        with patch.object(mcp_server, "_call", side_effect=fake):
            out = mcp_server.flipper_list_files("/ext")
        self.assertEqual(out["status"], "done")
        self.assertEqual(calls[0], ("POST", "/flipper/commands", {"action": "storage_list", "params": {"path": "/ext"}}))

    def test_pending_returns_command_id(self):
        def fake(method, path, body=None, query=None, timeout=120):
            if method == "POST":
                return {"id": "pending1", "status": "queued"}
            return {"id": "pending1", "status": "queued"}

        with patch.object(mcp_server, "_call", side_effect=fake), \
             patch.object(mcp_server.time, "sleep", return_value=None), \
             patch.object(mcp_server.time, "monotonic", side_effect=[0, 0, 20, 20]):
            out = mcp_server._flipper_wait("pending1", timeout=12)
        self.assertTrue(out["pending"])
        self.assertEqual(out["id"], "pending1")

    def test_read_file_rejects_other_extensions(self):
        with self.assertRaises(RuntimeError):
            mcp_server.flipper_read_file("/ext/apps/game.fap")

    def test_read_start_exit_cli_queue_expected_actions(self):
        seen = []

        def fake(method, path, body=None, query=None, timeout=120):
            seen.append((method, path, body))
            if method == "POST":
                return {"id": "c1", "status": "queued"}
            return {"id": "c1", "status": "done", "result": "ok"}

        with patch.object(mcp_server, "_call", side_effect=fake):
            mcp_server.flipper_read_file("/ext/nfc/card.nfc")
            mcp_server.flipper_start_app("NFC", "/ext/nfc/card.nfc")
            mcp_server.flipper_exit_app()
            mcp_server.flipper_cli("device_info")
        posts = [c[2] for c in seen if c[0] == "POST"]
        self.assertEqual(posts[0]["action"], "storage_read")
        self.assertEqual(posts[1], {"action": "app_start", "params": {"name": "NFC", "args": "/ext/nfc/card.nfc"}})
        self.assertEqual(posts[2]["action"], "app_exit")
        self.assertEqual(posts[3], {"action": "cli", "params": {"command": "device_info"}})


if __name__ == "__main__":
    unittest.main()
