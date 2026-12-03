# OPSAT Docker Compose stack

A multi-service pack of the same node that `install.sh` builds on a
Proxmox LXC. Use either this stack or the LXC install on a host, not both.

Services: `dashboard`, `tools` (CLI arsenal + ttyd), `gev`, `artex` +
`artex-db`. Optional profiles: `ollama`, `tailscale` (userspace).
Firecrawl is not vendored; set `OPSAT_FIRECRAWL_URL` at an existing
instance (for example `http://firecrawl:3002`).

Fonts (Ghost Clan, CncRedAlert, Pixelify Sans) ship in the dashboard
image. Secrets and UI sounds do **not**.

## Start

```bash
cd docker
cp .env.example .env   # set ARTEX_PG_PASSWORD; never commit .env
# optional: drop keys into data/keys/ and sounds into data/sounds/
docker compose up -d --build
# with a local assistant fallback:
docker compose --profile ollama up -d --build
```

The dashboard listens on `http://127.0.0.1:8088`. Put Tailscale Serve
or your reverse proxy in front. Never run `tailscale serve reset`.

Enter API keys under SETTINGS > KEYS (works from a phone).

## Layout

| Path | Role |
|---|---|
| `Dockerfile.dashboard` / `Dockerfile.tools` | Built with the same `scripts/lib` as `install.sh` |
| `Dockerfile.gev` | Clones upstream GEV, applies `gev-overlay/` |
| `Dockerfile.artex` | Official `v0.7.0` linux-amd64 release |
| `compose.yml` | Stack, loopback publish only |
| `data/` | Vault, runs, keys, sounds, state (not committed) |

RAW/SYN scans (`nmap -sS`) need `cap_add: [NET_RAW, NET_ADMIN]` on
`tools`, commented out by default — same posture as the LXC default.

Build context is the repository root (see the root `.dockerignore`).

## App store

The dashboard's ARSENAL > APP STORE runs installs as systemd jobs on an LXC/host
install. In this stack it is read-only for now: the catalog is shown, but installs
need systemd. Bake extra tools into `Dockerfile.tools` (or `scripts/lib/tools.sh`).

## Tool runs (ARSENAL > TOOLS)

Tool forms start runs with `systemd-run` as the `osintterm` user (see
`dashboard/docs/TOOLS-API.md`). In this stack there is no systemd, so START answers with an
error; the tool list, detail pages and API listing still work. Wiring runs into Compose
(e.g. a runner inside the tools container) is not done yet.
