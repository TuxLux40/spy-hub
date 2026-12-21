"""In-memory Flipper Zero bridge: Android proxy heartbeats and a command queue.

The OPSAT Android app is the BLE/USB host. This module never talks to the
Flipper itself; it stores the latest status and hands queued commands to the
proxy. State is process-local and resets on restart.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

STATUS_STALE_S = 60
COMMAND_TIMEOUT_S = 60
COMMAND_KEEP = 50

ALLOWED_ACTIONS = (
    "ping",
    "app_start",
    "app_exit",
    "storage_list",
    "storage_read",
    "cli",
    "reboot",
)
ALLOWED_TRANSPORTS = ("ble", "usb", "none")

_lock = threading.Lock()
_status: Optional[dict] = None
_commands: list[dict] = []


class FlipperError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def reset() -> None:
    """Clear in-memory state. Used by tests."""
    global _status
    with _lock:
        _status = None
        _commands.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime] = None) -> str:
    return (dt or _now()).isoformat()


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _empty_status() -> dict:
    return {
        "connected": False,
        "transport": "none",
        "device_name": None,
        "firmware_origin": None,
        "firmware_version": None,
        "battery_percent": None,
        "battery_charging": None,
        "storage_ext_free_kb": None,
        "storage_ext_total_kb": None,
        "active_app": None,
        "locked": None,
        "proxy_client": None,
        "updated_at": None,
        "stale": True,
    }


def _is_stale(updated_at: Optional[str]) -> bool:
    ts = _parse_iso(updated_at)
    if ts is None:
        return True
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (_now() - ts).total_seconds() > STATUS_STALE_S


def put_status(payload: dict) -> dict:
    """Store a heartbeat from the Android proxy and return the public status."""
    transport = payload.get("transport") or "none"
    if transport not in ALLOWED_TRANSPORTS:
        raise FlipperError("transport must be ble, usb, or none")
    battery = payload.get("battery_percent")
    if battery is not None:
        try:
            battery = int(battery)
        except (TypeError, ValueError) as e:
            raise FlipperError("battery_percent must be an integer") from e
        if battery < 0 or battery > 100:
            raise FlipperError("battery_percent must be between 0 and 100")
    stored = {
        "connected": bool(payload.get("connected")),
        "transport": transport,
        "device_name": payload.get("device_name"),
        "firmware_origin": payload.get("firmware_origin"),
        "firmware_version": payload.get("firmware_version"),
        "battery_percent": battery,
        "battery_charging": payload.get("battery_charging"),
        "storage_ext_free_kb": payload.get("storage_ext_free_kb"),
        "storage_ext_total_kb": payload.get("storage_ext_total_kb"),
        "active_app": payload.get("active_app"),
        "locked": payload.get("locked"),
        "proxy_client": payload.get("proxy_client"),
        "updated_at": _iso(),
    }
    global _status
    with _lock:
        _status = stored
        return _public_status_unlocked()


def get_status() -> dict:
    with _lock:
        return _public_status_unlocked()


def _public_status_unlocked() -> dict:
    if _status is None:
        return _empty_status()
    out = dict(_status)
    out["stale"] = _is_stale(out.get("updated_at"))
    return out


def _require_path(params: dict, key: str = "path") -> str:
    path = params.get(key)
    if not isinstance(path, str) or not path.strip():
        raise FlipperError(f"{key} is required")
    path = path.strip()
    if not path.startswith("/"):
        raise FlipperError(f"{key} must be an absolute Flipper path")
    parts = [p for p in path.split("/") if p]
    if any(p in (".", "..") for p in parts):
        raise FlipperError(f"{key} must not contain . or ..")
    if path != "/ext" and not path.startswith("/ext/"):
        raise FlipperError(f"{key} must be under /ext")
    return path


def _normalize_params(action: str, params: Any) -> dict:
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise FlipperError("params must be an object")
    params = dict(params)
    if action == "ping" or action == "app_exit" or action == "reboot":
        return params
    if action == "app_start":
        name = params.get("name")
        if not isinstance(name, str) or not name.strip():
            raise FlipperError("app_start requires params.name")
        args = params.get("args", "")
        if args is None:
            args = ""
        if not isinstance(args, str):
            raise FlipperError("app_start params.args must be a string")
        return {"name": name.strip(), "args": args}
    if action == "storage_list":
        return {"path": _require_path(params)}
    if action == "storage_read":
        return {"path": _require_path(params)}
    if action == "cli":
        command = params.get("command")
        if not isinstance(command, str) or not command.strip():
            raise FlipperError("cli requires params.command")
        command = command.strip()
        if len(command) > 500:
            raise FlipperError("cli command is too long")
        return {"command": command}
    raise FlipperError(f"Unknown action: {action}")


def _public_command(cmd: dict) -> dict:
    return {
        "id": cmd["id"],
        "action": cmd["action"],
        "params": dict(cmd["params"]),
        "status": cmd["status"],
        "created_at": cmd["created_at"],
        "started_at": cmd.get("started_at"),
        "finished_at": cmd.get("finished_at"),
        "result": cmd.get("result"),
        "error": cmd.get("error"),
    }


def _expire_unlocked() -> None:
    now = _now()
    for cmd in _commands:
        if cmd["status"] != "running":
            continue
        started = _parse_iso(cmd.get("started_at"))
        if started is None:
            continue
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if (now - started).total_seconds() > COMMAND_TIMEOUT_S:
            cmd["status"] = "error"
            cmd["error"] = "timeout"
            cmd["finished_at"] = _iso(now)
            cmd["result"] = None


def _trim_unlocked() -> None:
    overflow = len(_commands) - COMMAND_KEEP
    if overflow <= 0:
        return
    # Drop oldest finished commands first so queued/running work is kept.
    finished_idx = [i for i, c in enumerate(_commands) if c["status"] in ("done", "error")]
    drop = set(finished_idx[:overflow])
    if len(drop) < overflow:
        extra = overflow - len(drop)
        for i, cmd in enumerate(_commands):
            if i in drop:
                continue
            drop.add(i)
            extra -= 1
            if extra <= 0:
                break
    _commands[:] = [c for i, c in enumerate(_commands) if i not in drop]


def queue_command(action: str, params: Any = None) -> dict:
    if action not in ALLOWED_ACTIONS:
        raise FlipperError(f"Unknown action: {action}")
    clean = _normalize_params(action, params)
    cmd = {
        "id": uuid.uuid4().hex,
        "action": action,
        "params": clean,
        "status": "queued",
        "created_at": _iso(),
        "started_at": None,
        "finished_at": None,
        "result": None,
        "error": None,
    }
    with _lock:
        _expire_unlocked()
        _commands.append(cmd)
        _trim_unlocked()
        return {
            "id": cmd["id"],
            "action": cmd["action"],
            "params": dict(cmd["params"]),
            "status": "queued",
            "created_at": cmd["created_at"],
        }


def claim_next() -> Optional[dict]:
    """Mark the oldest queued command as running and return it, or None."""
    with _lock:
        _expire_unlocked()
        for cmd in _commands:
            if cmd["status"] == "queued":
                cmd["status"] = "running"
                cmd["started_at"] = _iso()
                return _public_command(cmd)
        return None


def set_result(command_id: str, status: str, result: Any = None, error: Optional[str] = None) -> dict:
    if status not in ("done", "error"):
        raise FlipperError("status must be done or error")
    with _lock:
        _expire_unlocked()
        cmd = next((c for c in _commands if c["id"] == command_id), None)
        if cmd is None:
            raise FlipperError("Command not found", 404)
        if cmd["status"] != "running":
            raise FlipperError(f"Command is {cmd['status']}, not running", 409)
        cmd["status"] = status
        cmd["result"] = result
        cmd["error"] = error if status == "error" else None
        cmd["finished_at"] = _iso()
        return _public_command(cmd)


def list_commands(limit: int = COMMAND_KEEP) -> list[dict]:
    limit = max(1, min(int(limit), COMMAND_KEEP))
    with _lock:
        _expire_unlocked()
        newest = list(reversed(_commands[-COMMAND_KEEP:]))
        return [_public_command(c) for c in newest[:limit]]


def get_command(command_id: str) -> dict:
    with _lock:
        _expire_unlocked()
        cmd = next((c for c in _commands if c["id"] == command_id), None)
        if cmd is None:
            raise FlipperError("Command not found", 404)
        return _public_command(cmd)
