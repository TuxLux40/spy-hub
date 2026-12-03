"""OPSAT app store: curated catalog, install state, allowlisted install/uninstall jobs."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

from . import config, system

CATALOG = config.ROOT / "store" / "catalog.json"
RUNNER = config.ROOT / "scripts" / "opsat-store"
STATE_DIR = Path(os.environ.get("OPSAT_STORE_STATE", str(config.STATE / "store")))
SERVICES_D = STATE_DIR / "services.d"
_PATH = "/opt/osint/bin:/opt/osint/pipx/bin:/opt/osint/tools/go/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


class StoreError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def catalog() -> list[dict]:
    try:
        return json.loads(CATALOG.read_text()).get("apps", [])
    except (OSError, ValueError):
        return []


def _state() -> dict:
    try:
        return json.loads((STATE_DIR / "installed.json").read_text())
    except (OSError, ValueError):
        return {}


def _bins(app: dict) -> list[str]:
    return [b if isinstance(b, str) else b["name"] for b in app.get("recipe", {}).get("bins", [])]


def _running_jobs() -> dict:
    out = {}
    for j in system.jobs(30):
        if j["kind"].startswith("store-") and j["running"]:
            out[j["kind"][6:]] = j["id"]
    return out


def listing(with_jobs: bool = True) -> list[dict]:
    st, running = _state(), (_running_jobs() if with_jobs else {})
    items = []
    for a in catalog():
        bins = _bins(a)
        present = bool(bins) and all(shutil.which(b, path=_PATH) for b in bins)
        source = "store" if a["id"] in st else ("system" if present else None)
        items.append({"id": a["id"], "title": a["title"], "category": a.get("category", ""), "desc": a.get("desc", ""),
                      "example": a.get("example", ""), "kind": a.get("kind", "cli"), "type": a["recipe"]["type"],
                      "bins": bins, "installed": source is not None, "source": source,
                      "installed_at": (st.get(a["id"]) or {}).get("installed"), "job": running.get(a["id"])})
    return items


def start(aid: str, action: str) -> dict:
    if action not in ("install", "uninstall") or not _ID.match(aid or ""):
        raise StoreError("Unknown action or app", 404)
    app = next((a for a in catalog() if a["id"] == aid), None)
    if not app:
        raise StoreError("Not in the curated catalog", 404)
    if action == "uninstall" and aid not in _state():
        raise StoreError("Only apps installed by the store can be removed here", 409)
    argv = ["/usr/bin/python3", str(RUNNER), action, aid]
    try:
        return system.start_job(f"store-{aid}", argv, f"STORE {action.upper()} {app['title']}")
    except system.SysError as e:
        raise StoreError(str(e), getattr(e, "status", 400))


def extra_services() -> list[dict]:
    out = []
    if SERVICES_D.is_dir():
        for p in sorted(SERVICES_D.glob("*.json")):
            try:
                e = json.loads(p.read_text())
                if _ID.match(e.get("id", "")) and e.get("kind") == "web":
                    out.append(e)
            except (OSError, ValueError):
                pass
    return out


def extra_arsenal(existing: set[str]) -> list[dict]:
    out = []
    for a in listing(False):
        if not a["installed"]:
            continue
        for b in a["bins"]:
            if b not in existing:
                out.append({"name": b, "desc": a["desc"], "example": a["example"], "needs_session": False, "source": "store"})
                existing.add(b)
    return out


def probe(services: list[dict]) -> dict:
    res = {}
    for s in services:
        url = s.get("probe") or ""
        if not url.startswith("http://127.0.0.1:"):
            continue
        try:
            with urllib.request.urlopen(url, timeout=1.5) as r:
                res[s["id"]] = {"state": "live" if r.status < 500 else "down"}
        except urllib.error.HTTPError as e:
            res[s["id"]] = {"state": "live" if e.code < 500 else "down"}
        except (OSError, ValueError):
            res[s["id"]] = {"state": "down"}
    return res
