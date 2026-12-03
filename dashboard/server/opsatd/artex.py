"""ARTEX first-run setup token (read-only, shown until ARTEX reports initialized).

The token file is written by ARTEX's installer (root, 0600). Its value is never
logged; it is only returned to the dashboard UI on an explicit request.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

TOKEN_FILE = Path("/etc/opsat/artex-setup.token")
STATUS_URL = "http://127.0.0.1:8787/api/auth/status"
from . import config

SETUP_URL = config.ARTEX_SETUP_URL or f"http://{config.PUBLIC_HOST or config.TAILNET_DNS or 'localhost'}:8787/setup"


def initialized() -> bool | None:
    try:
        with urllib.request.urlopen(STATUS_URL, timeout=3) as r:
            return bool(json.loads(r.read().decode() or "{}").get("initialized"))
    except (OSError, ValueError):
        return None


def info() -> dict:
    init = initialized()
    present = TOKEN_FILE.is_file()
    return {"initialized": init, "present": present, "visible": present and init is not True,
            "setup_url": SETUP_URL}


def token() -> str | None:
    if initialized() is True or not TOKEN_FILE.is_file():
        return None
    return TOKEN_FILE.read_text().strip() or None
