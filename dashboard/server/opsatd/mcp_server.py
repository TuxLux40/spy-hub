"""OPSAT MCP server (stdio). Wraps the local OPSAT API on 127.0.0.1:8088.

Run on the CT:  /opt/osint/dashboard-venv/bin/python -m opsatd.mcp_server
From the tailnet: tailscale ssh root@<node> /opt/osint/bin/opsat-mcp

Read-only status, dossier ops, Werkzeuge and the assistant. Destructive settings
(tailscale down, system updates, service control, key changes) are NOT exposed.
Flipper tools queue work for the Android proxy; they never open BLE or USB here.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from mcp.server.fastmcp import FastMCP

BASE = os.environ.get("OPSAT_API", "http://127.0.0.1:8088/api/v1")
mcp = FastMCP("opsat")


def _call(method: str, path: str, body: dict | None = None, query: dict | None = None,
          timeout: float = 120):
    url = BASE + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json", "X-OPSAT": "1", "Host": "127.0.0.1:8088"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("detail", detail)
        except ValueError:
            pass
        raise RuntimeError(f"OPSAT API {e.code}: {detail}") from None


@mcp.tool()
def opsat_status() -> dict:
    """Situation picture of the osint container: services, CPU/RAM/disk, Tailscale, latest dossier changes, assistant."""
    return _call("GET", "/overview")


@mcp.tool()
def dossier_groups() -> list:
    """Dossier groups (personen, organisationen, leads) with counts."""
    return _call("GET", "/dossiers/groups")


@mcp.tool()
def dossier_list(group: str) -> list:
    """List the dossiers of a group. group: personen | organisationen | leads."""
    return _call("GET", "/dossiers", query={"group": group})


@mcp.tool()
def dossier_search(query: str, limit: int = 20) -> list:
    """Full-text search in the dossier vault (persons, organizations, leads, sources, media notes)."""
    return _call("GET", "/dossiers/search", query={"q": query, "limit": limit})


@mcp.tool()
def dossier_read(path: str) -> dict:
    """Read a dossier. path relative to the vault, e.g. 'Personen/Jane Doe.md'. Returns content and etag."""
    return _call("GET", "/dossiers/read", query={"path": path})


@mcp.tool()
def dossier_create(group: str, title: str, template: str | None = None) -> dict:
    """Create a new dossier from a template (git commit). group: personen | organisationen | leads."""
    return _call("POST", "/dossiers", {"group": group, "title": title, "template": template})


@mcp.tool()
def dossier_update(path: str, content: str, etag: str, message: str | None = None) -> dict:
    """Replace a dossier completely and commit. The etag from dossier_read prevents overwriting other changes."""
    return _call("PUT", "/dossiers", {"path": path, "content": content, "etag": etag, "message": message})


@mcp.tool()
def graph_search(query: str, limit: int = 20) -> list:
    """Search nodes in the knowledge graph (name, title, codename). Returns id, type, path, degree."""
    return _call("GET", "/graph/search", query={"q": query, "limit": limit})


@mcp.tool()
def graph_neighbors(node_id: str, depth: int = 1) -> dict:
    """Neighbours of a graph node (dossier) up to depth (1–4), incl. typed relations."""
    return _call("GET", f"/graph/node/{urllib.parse.quote(node_id, safe='')}", query={"depth": depth})


@mcp.tool()
def graph_path(a: str, b: str) -> dict:
    """Shortest connection path between two nodes in the knowledge graph."""
    return _call("GET", "/graph/path", query={"a": a, "b": b})


@mcp.tool()
def dns_lookup(name: str, type: str = "A", server: str | None = None) -> dict:
    """DNS lookup with dig. type: A, AAAA, MX, TXT, NS, CNAME, SOA, CAA, SRV, PTR. IP → PTR."""
    return _call("POST", "/tools/dns", {"name": name, "type": type, "server": server})


@mcp.tool()
def whois_lookup(query: str) -> dict:
    """Whois for domain or IP (public registration data)."""
    return _call("POST", "/tools/whois", {"query": query})


@mcp.tool()
def werkzeug(tool: str, args: dict) -> dict:
    """Lokale Werkzeuge. tool und args:
    encode {text, codec: base64|url|hex, direction: encode|decode};
    hashes {text}; jwt {token}; timestamp {value};
    usernames {first, last, extra}; emails {first, last, domains};
    cidr {value}; url {value}; defang {value}."""
    return _call("POST", "/tools/local", {"tool": tool, "args": args})


@mcp.tool()
def assistant_ask(prompt: str, mode: str = "chat", dossier: str | None = None,
                  selection: str | None = None) -> dict:
    """Ask the OPSAT assistant (answers in English by default). Provider per settings: Grok via xAI (default,
    content goes to api.x.ai) or local Ollama; on xAI errors the local model answers.
    mode: chat | explain | summarize | define. dossier: optional vault path as context."""
    return _call("POST", "/assistant/ask", {"prompt": prompt, "mode": mode, "dossier": dossier,
                                             "selection": selection, "stream": False}, timeout=300)


@mcp.tool()
def jobs_list() -> list:
    """Latest background jobs (updates, model pulls, search runs), without output."""
    return _call("GET", "/jobs")


def _flipper_wait(command_id: str, timeout: float = 12.0) -> dict:
    """Poll a queued Flipper command until it finishes or the wait expires."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = _call("GET", f"/flipper/commands/{command_id}")
        if last.get("status") in ("done", "error"):
            return last
        time.sleep(0.25)
    last = last or _call("GET", f"/flipper/commands/{command_id}")
    return {
        "id": command_id,
        "pending": True,
        "status": last.get("status"),
        "command": last,
        "detail": "Android proxy has not finished this command yet",
    }


def _flipper_run(action: str, params: dict | None = None, timeout: float = 12.0) -> dict:
    queued = _call("POST", "/flipper/commands", {"action": action, "params": params or {}})
    return _flipper_wait(queued["id"], timeout=timeout)


@mcp.tool()
def flipper_status() -> dict:
    """Current Flipper status from the Android proxy, including whether that proxy is online (not stale)."""
    st = _call("GET", "/flipper/status")
    st["proxy_online"] = bool(st.get("connected")) and not st.get("stale")
    return st


@mcp.tool()
def flipper_list_files(path: str = "/ext") -> dict:
    """List files and directories on the Flipper SD card via the Android proxy. Returns the command id if still pending."""
    return _flipper_run("storage_list", {"path": path})


@mcp.tool()
def flipper_read_file(path: str) -> dict:
    """Read a .sub / .nfc / .ir / .rfid / .txt file from the Flipper via the Android proxy."""
    lower = (path or "").lower()
    if not any(lower.endswith(ext) for ext in (".sub", ".nfc", ".ir", ".rfid", ".txt")):
        raise RuntimeError("flipper_read_file only reads .sub, .nfc, .ir, .rfid, or .txt files")
    return _flipper_run("storage_read", {"path": path})


@mcp.tool()
def flipper_start_app(name: str, args: str = "") -> dict:
    """Start a Flipper app or tool remotely. args is optional (for example a file path)."""
    return _flipper_run("app_start", {"name": name, "args": args or ""})


@mcp.tool()
def flipper_exit_app() -> dict:
    """Stop the currently running Flipper app via the Android proxy."""
    return _flipper_run("app_exit", {})


@mcp.tool()
def flipper_cli(command: str) -> dict:
    """Send a Flipper CLI command through the Android proxy and return the output."""
    return _flipper_run("cli", {"command": command})


if os.environ.get("OPSAT_MCP_ALLOW_ADMIN") == "1":
    @mcp.tool()
    def service_restart(unit: str) -> dict:
        """(Only with OPSAT_MCP_ALLOW_ADMIN=1) Restart an allowlisted service."""
        return _call("POST", "/settings/units", {"unit": unit, "action": "restart"})


def main():
    mcp.run()


if __name__ == "__main__":
    main()
