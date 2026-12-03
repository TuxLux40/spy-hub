# Deployment — OPSAT // OSINT NODE

Target: a Debian 13 LXC or VM (other distros work through `../install.sh`).
Examples below use `<node>` for the node's hostname and `<node>.<tailnet>.ts.net`
for its Tailscale MagicDNS name. Replace them with your own values.

The steps below are for root on the node. A Docker Compose variant lives in
`../docker/`; use one or the other on a given host, not both.

## 1. Files and runtime (v2: FastAPI backend)

```bash
install -d -m 0755 /opt/osint/dashboard
tar -xzf opsat.tgz -C /opt/osint/dashboard      # working tree without .git/status.json
chown -R root:root /opt/osint/dashboard && chmod -R go-w /opt/osint/dashboard
python3 -m venv /opt/osint/dashboard-venv
/opt/osint/dashboard-venv/bin/pip install -r /opt/osint/dashboard/server/requirements.txt
install -m 0755 /opt/osint/dashboard/scripts/opsat-mcp /opt/osint/bin/opsat-mcp
```

Prefer `../install.sh`, which does the same work and is idempotent.

On LXC the backend runs as root (unit control, root-owned vault, updates via
`systemd-run`) but listens only on `127.0.0.1:8088`. Commands are always
started as argument lists without a shell; units, key stores, tools and
update jobs are allowlisted (`server/opsatd/config.py`, `system.py`).

Optional: Ollama for the assistant (`curl -fsSL https://ollama.com/install.sh | sh`,
then `ollama pull qwen2.5:1.5b`). Without a GPU you can delete
`/usr/local/lib/ollama/cuda_v12` and `cuda_v13` (≈2.5 GB). Ollama binds to
127.0.0.1:11434 by default.

xAI assistant (default): key in `/etc/opsat/xai.key` (directory 0700, file 0600,
root). The key is read on every request, never printed, and can be replaced
(masked) under SETTINGS > KEYS — including from a phone. Overrides in `/etc/default/opsat`:
`OPSAT_PROVIDER` (xai|ollama), `OPSAT_XAI_MODEL`, `OPSAT_XAI_KEY_FILE`,
`OPSAT_MODEL` (local model / fallback). Provider, Grok model and system
prompt can also be changed at runtime under SETTINGS > AI MODEL
(`/var/lib/opsat/settings.json`). xAI failures fall back to the local model.

## 2. Units

```bash
cp /opt/osint/dashboard/systemd/opsat-*.service /opt/osint/dashboard/systemd/opsat-status.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now opsat-dash.service opsat-status.timer
```

Check:

```bash
curl -s -H 'Host: 127.0.0.1:8088' http://127.0.0.1:8088/api/v1/health
systemctl status opsat-dash.service opsat-status.timer --no-pager
```

Overridable via `/etc/default/opsat` (`OPSAT_VAULT`, `OPSAT_MODEL`,
`OPSAT_ALLOWED_HOSTS`, …). The Host header must be listed in `OPSAT_ALLOWED_HOSTS`
(default: localhost only). Node identity and link targets: `OPSAT_NODE_NAME`,
`OPSAT_NODE_CT`, `OPSAT_NODE_HOST`, `OPSAT_PUBLIC_HOST`, `OPSAT_TAILNET_DNS`,
`OPSAT_TAILNET_IP`, `OPSAT_LAN_DNS`, `OPSAT_PUBLIC_ENTRY` (see the root README).

### API and MCP

- REST: `/api/v1`, OpenAPI at `/api/v1/openapi.json`, docs page `/api/docs`.
  Mutating calls need `X-OPSAT: 1` (CSRF protection); foreign `Origin` values are rejected.
- MCP (stdio): `tailscale ssh root@<node> /opt/osint/bin/opsat-mcp`.
  Covers status, dossiers (read/search/create/edit), graph, tools,
  assistant. No Tailscale disconnect, no updates, no keys.
  `OPSAT_MCP_ALLOW_ADMIN=1` additionally allows service restarts.

## 3. Tailscale Serve — proposed layout

**Do not** run `tailscale serve reset`: that would also drop other
mappings such as the ARTEX `tcp 8787` forward.

A port can carry either a web handler **or** a TCP forward, not both.
God's Eye View is an SPA without a `base` path — it therefore belongs on
its own HTTPS port, not under `/gev`.

| Service           | Public URL                                         | Serve type                        | Local                 |
|-------------------|----------------------------------------------------|-----------------------------------|-----------------------|
| Dashboard         | `https://<node>.<tailnet>.ts.net/`                 | `--https=443` → 127.0.0.1:8088    | http://127.0.0.1:8088 |
| God's Eye View    | `https://<node>.<tailnet>.ts.net:4173/`            | `--https=4173` → 127.0.0.1:4173   | http://127.0.0.1:4173 |
| ARTEX v0.7.0      | `http://<node>.<tailnet>.ts.net:8787/`             | `--tcp=8787` (already active)     | http://127.0.0.1:8787 |

ARTEX stays **HTTP** (TCP forward, no TLS at the edge). On the LAN:
`http://<lan-name>:8787` and `http://<lan-name>:4173` (set `OPSAT_LAN_DNS`).

## Optional public entry (reverse proxy)

You can put the dashboard behind your own reverse proxy with an auth layer
(for example a tunnel → reverse proxy → forward-auth provider). Point the proxy
at the dashboard (`<node>.<tailnet>.ts.net:8088` over the tailnet, or
`127.0.0.1:8088` on the same host), add the public host name to
`OPSAT_ALLOWED_HOSTS`, and set `OPSAT_PUBLIC_ENTRY=<public-host>`. The write
guard `X-OPSAT: 1` remains.

The public host is only an entry. Tiles for God's Eye View, ARTEX and other
services keep opening the node URLs (`https://<node>.<tailnet>.ts.net:4173/`,
`http://<node>.<tailnet>.ts.net:8787/`, …) and are labelled “tailnet only”.
A path proxy `/gev/` is not viable: GEV is a Vite SPA without a `base` path
(assets, Vite client and APIs all live under `/`).

### Commands, in this order

```bash
# Inspect the current config — ARTEX TCP must stay visible
tailscale serve status

# Drop only the existing HTTPS-443 handler (typically GEV on /).
# The TCP mapping on 8787 is not affected.
tailscale serve --https=443 off

# Dashboard on the default HTTPS port
tailscale serve --bg --https=443 http://127.0.0.1:8088

# GEV on its own HTTPS port (no subpath, no base-path change)
tailscale serve --bg --https=4173 http://127.0.0.1:4173

# ARTEX: do nothing if already set. Only if it is missing:
# tailscale serve --bg --tcp=8787 tcp://127.0.0.1:8787
```

Check:

```bash
tailscale serve status
```

Expected, in substance:

```
https://<node>.<tailnet>.ts.net
|-- /    proxy http://127.0.0.1:8088

https://<node>.<tailnet>.ts.net:4173
|-- /    proxy http://127.0.0.1:4173

tcp://<node>.<tailnet>.ts.net:8787
|--> tcp://127.0.0.1:8787
```

**Do not** run `tailscale serve --https=8787 …` — the port is taken by
`--tcp 8787`, and Serve rejects a second handler on the same port.

### (v1) Alternative without the Python server — not usable with v2

```bash
# typically needs root, because Serve opens the files itself
tailscale serve --bg --https=443 /opt/osint/dashboard
```

Then do not start `opsat-dash.service`. `status.json` must still be written
into that same directory by the timer. The loopback server remains preferred
because it does not need file-serve rights.

## 4. Adding tiles

Add new services in `/opt/osint/dashboard/services.json`
(`kind`: `web`, `vault` or `command`). For `web` set `port`, `href`,
`local`, `probe` and optionally `lan`, `serve` (`tcp` or omitted),
`expected` (`live` or `pending`), `version`.
The timer picks up new `probe` URLs on the next run.

## 5. Putting GEV back on `/`

If the dashboard should step aside and GEV should return to `/`:

```bash
tailscale serve --https=443 off
tailscale serve --bg --https=443 http://127.0.0.1:4173
# 4173 handler optional:
# tailscale serve --https=4173 off
# Do not touch TCP 8787.
```

## 6. v6 additions

- **UI** is entirely English; the assistant name is configurable (SETTINGS > AI MODEL,
  placeholder `OVERWATCH`, substituted as `{name}` in the system prompt).
- **PWA**: `manifest.webmanifest`, `sw.js` (caches only the app shell, never `/api`, `/term`,
  `/sounds`; manifest uses `crossorigin="use-credentials"` for auth proxies).
- **Web terminal**: `opsat-term.service` (ttyd 1.7.7, `-i lo -p 7681 -b /term`, user
  `osintterm`, no root), proxied by the dashboard under `/term/` including WebSocket.
  The help bar uses `tldr` (cache `/var/cache/tealdeer`) and `man`.
- **Tool output**: Sherlock also writes to `/opt/osint/runs/sherlock/<name>.txt`;
  hits appear as a table in the popup and can be appended to a dossier or saved as a
  new vault entry.
- **Firecrawl**: URL from `/etc/default/opsat` (`OPSAT_FIRECRAWL_URL`, optional
  `OPSAT_FIRECRAWL_KEY`); without an entry the scrape tool is hidden.
- **Sounds**: place your own `nav|confirm|error|open|close` files (`.ogg`, `.mp3`, `.wav`) in
  `/opt/osint/sounds/` — not in the repo, and not copyrighted game audio. Without files the
  UI uses synthetic placeholders (off by default).

## Reverse proxy for GEV / ARTEX under the dashboard origin — evaluated, not built

Goal was one entrypoint (also via a public entry) for GEV, ARTEX and store web apps.
Checked on the node:

- **GEV** (Vite build in `/opt/gods-eye-view/dist`): absolute root paths everywhere —
  `/cesium/…` (Cesium base URL), `/assets/…`, and ~100 API calls like `/api/cctv/…`,
  `/api/air-quality/…`. `/api` collides with the dashboard API. A sub-path
  (`/apps/gev/`) needs a GEV rebuild with a base path *and* code changes for the API
  prefix. Not viable as a proxy-only change.
- **ARTEX** (Next.js UI embedded in the Go binary): `/_next/static/…`, `/api/auth/…`
  at the root; Next `basePath` would need a rebuild of the embedded UI. Not viable.
- **SpiderFoot** (store app): web root is hard-coded `'root': '/'` in `sf.py`; it would
  work under a sub-path with a one-line patch, but see the security point below.
- **Security**: any app proxied *on the dashboard origin* runs its JavaScript with the
  dashboard's origin, so it can send `X-OPSAT: 1` requests to `/api/…` (jobs, settings,
  keys). A bug/XSS in a third-party app would become full dashboard control. Separate
  origins are the safe boundary.
- **Caddy vs. FastAPI-internal proxy**: same result. Both can only do path- or host-based
  routing; path-based fails for GEV/ARTEX and shares the origin, host-based needs extra
  hostnames.

Decision: no proxy routes. Launcher tiles and service links keep the Tailnet URLs
(`https://<node>.<tailnet>.ts.net:4173/`, `http://<node>.<tailnet>.ts.net:8787/`,
store web apps on their own Tailscale HTTPS port). The web terminal stays proxied under
`/term/` (ttyd supports a base path and is first-party).

If GEV/ARTEX should work through the public entry as well, the clean option is
host-based routing at the edge: e.g. `gev.<domain>` and `artex.<domain>` in DNS →
reverse proxy → forward auth (same provider as the dashboard entry) → origins
`<node>.<tailnet>.ts.net:4173` / `:8787`. ARTEX keeps its own
login behind that. This adds public hostnames, which so far were intentionally avoided.

## v8: TOOLS by phase, forms for GUI-less CLI tools, run history

- Scope: `.specify/memory/constitution.md` (dashboard/launcher, not an OSINT/pentest platform)
  and `specs/001-tool-runs/spec.md`.
- ARSENAL › TOOLS lists every installed tool by phase (People, Social, Domains, Network,
  Images, Other) plus the web UIs; every row opens a detail page. ARSENAL › HISTORY lists runs.
  The old CLI TOOLS tab (and `#arsenal/tuis` links) now point to TOOLS.
- Data: `tools/manifest.json`; backend `server/opsatd/runner.py`; API in `docs/TOOLS-API.md`.
- Deploy: copy `tools/`, `server/opsatd/runner.py`, `server/opsatd/app.py`, `js/`, `css/`, `sw.js`;
  restart only `opsat-dash`. Runs need the `osintterm` user (web terminal). Work dirs
  `/var/lib/opsat-runs/<id>` and `/var/lib/opsat/runs/` are created on the first run; old
  runs are not pruned automatically (delete both entries of a run id to remove it).
