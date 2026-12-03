"""Runtime configuration. Everything can be overridden with OPSAT_* env vars."""
from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


ROOT = Path(_env("OPSAT_ROOT", "/opt/osint/dashboard"))
VAULT = Path(_env("OPSAT_VAULT", "/opt/osint/dossiers"))
STATE = Path(_env("OPSAT_STATE", "/var/lib/opsat"))
OLLAMA = _env("OPSAT_OLLAMA", "http://127.0.0.1:11434")
DEFAULT_MODEL = _env("OPSAT_MODEL", "qwen2.5:1.5b")  # local Ollama model (fallback)
DEFAULT_PROVIDER = _env("OPSAT_PROVIDER", "xai")      # "xai" (remote Grok) or "ollama"
XAI_BASE = _env("OPSAT_XAI_BASE", "https://api.x.ai/v1")
XAI_MODEL = _env("OPSAT_XAI_MODEL", "grok-4.20-non-reasoning")
XAI_KEY_FILE = _env("OPSAT_XAI_KEY_FILE", "/etc/opsat/xai.key")  # 0600 root, never in git
TOOLS_MD = _env("OPSAT_TOOLS_MD", "/opt/osint/TOOLS.md")
# Firecrawl scraper: empty = not configured. Local install via install.sh --with-firecrawl,
# or point at an existing instance (e.g. OPSAT_FIRECRAWL_URL=http://firecrawl:3002).
FIRECRAWL_URL = _env("OPSAT_FIRECRAWL_URL", "")
FIRECRAWL_KEY = _env("OPSAT_FIRECRAWL_KEY", "")
# Web terminal (ttyd on loopback, unprivileged user) and tldr cache.
TTYD = _env("OPSAT_TTYD", "http://127.0.0.1:7681")
TLDR_CACHE = _env("OPSAT_TLDR_CACHE", "/var/cache/tealdeer")
# Exchangeable UI sounds (not in git): <event>.(ogg|mp3|wav)
SOUNDS = Path(_env("OPSAT_SOUNDS", "/opt/osint/sounds"))
BIND = _env("OPSAT_BIND", "127.0.0.1")
PORT = int(_env("OPSAT_PORT", "8088"))
# Host headers we answer to (comma separated). Add your tailnet name, LAN name and
# public entry here, e.g. OPSAT_ALLOWED_HOSTS=opsat.example.ts.net,opsat.lan,localhost
ALLOWED_HOSTS = {
    h.strip().lower()
    for h in _env(
        "OPSAT_ALLOWED_HOSTS",
        "127.0.0.1:8088,localhost:8088,127.0.0.1,localhost",
    ).split(",")
    if h.strip()
}

# Node identity shown in the header and INFO page. Empty values are hidden.
# services.json may use the placeholders {host} (OPSAT_PUBLIC_HOST, else the browser's
# current host), {lan_host} (OPSAT_LAN_DNS, else {host}) and {node} (OPSAT_NODE_NAME).
NODE_NAME = _env("OPSAT_NODE_NAME", "")          # default: the machine's hostname
NODE_CT = _env("OPSAT_NODE_CT", "")              # e.g. Proxmox CT id, optional
NODE_HOST = _env("OPSAT_NODE_HOST", "")          # e.g. hypervisor name, optional
NODE_DISTRO = _env("OPSAT_NODE_DISTRO", "")      # default: /etc/os-release PRETTY_NAME
TAILNET_DNS = _env("OPSAT_TAILNET_DNS", "")      # default: read from `tailscale status`
TAILNET_IP = _env("OPSAT_TAILNET_IP", "")
LAN_DNS = _env("OPSAT_LAN_DNS", "")              # comma list; ".lan" style entries match a suffix
CLASSIFICATION = _env("OPSAT_CLASSIFICATION", "")  # header banner text, default from services.json
PUBLIC_HOST = _env("OPSAT_PUBLIC_HOST", "")      # host the service links should use
PUBLIC_ENTRY = _env("OPSAT_PUBLIC_ENTRY", "")    # optional reverse-proxy entry host (links then say "tailnet only")
ARTEX_SETUP_URL = _env("OPSAT_ARTEX_SETUP_URL", "")
TOOLS_BIN = _env("OPSAT_TOOLS_BIN", "/opt/osint/bin")

# Dossier groups shown as top tabs. key -> vault folder.
GROUPS = {
    "personen": "Personen",
    "organisationen": "Organisationen",
    "leads": "Leads",
}
# Folders that may be read (for wikilinks and search) but are not tabs.
READ_DIRS = set(GROUPS.values()) | {"Quellen", "Medien", "Cases"}
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
TEMPLATES = {
    "personen": "Person-Dossier.md",
    "organisationen": "Organisation.md",
    "leads": "Lead.md",
}

# systemd units the settings page may control.
UNITS = [
    "gods-eye-view.service",
    "artex.service",
    "ollama.service",
    "opsat-dash.service",
    "opsat-term.service",
    "opsat-status.service",
    "opsat-status.timer",
]
SELF_UNIT = "opsat-dash.service"

# User-facing tool services: tool id -> systemd unit. Only these can be started/stopped from the tool view.
# The unit is never taken from the client; internal units (dashboard, status probe + timer, terminal,
# ollama) are not listed here on purpose.
TOOL_SERVICES = {
    "gev": "gods-eye-view.service",
    "artex": "artex.service",
}

SUGGESTED_MODELS = [
    {"name": "qwen2.5:1.5b", "size": "≈1,0 GB", "note": "Local default and fallback for xAI. Good quality for its size."},
    {"name": "qwen2.5:0.5b", "size": "≈0,4 GB", "note": "Very fast, clearly weaker."},
    {"name": "gemma3:1b", "size": "≈0,8 GB", "note": "Alternative, kurze Antworten."},
    {"name": "llama3.2:1b", "size": "≈1,3 GB", "note": "Englischlastig."},
]
