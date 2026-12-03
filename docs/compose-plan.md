# OPSAT Compose stack and LXC helper — as built

Status: implemented in this repository.

Decisions: Docker Compose is an alternative to the LXC install; the LXC
install stays the primary path. Fonts (Ghost Clan, CncRedAlert) are committed and baked
into the dashboard image. Secrets and copyrighted sounds stay out of git
and images; sounds are a runtime mount.

## Shared codebase

`install.sh` is a thin driver. Shared modules live in `scripts/lib/`
(`common`, `dirs`, `packages`, `dashboard`, `terminal`, `tools`,
`optional`, `systemd`) and are used by the LXC installer and the
Dockerfiles.

## Compose (`docker/`)

Services: `dashboard`, `tools` (CLI + ttyd on `0.0.0.0:7681`), `gev`
(upstream clone + `gev-overlay`), `artex` (official v0.7.0 binary) +
`artex-db` (`postgres:17`). Profiles: `ollama`, `tailscale` (userspace).
Firecrawl is not vendored; set `OPSAT_FIRECRAWL_URL`.

Host publish is loopback only (`8088`, `4173`, `8787`). Keys go in
`docker/data/keys/` or SETTINGS > KEYS (phone-friendly). Optional RAW
caps for `nmap -sS` are commented out (same as the LXC default).

## LXC

Preferred path: `proxmox/helper.sh` (community-scripts style) on a PVE
host. It refuses IDs in `OPSAT_PROTECTED_VMIDS` unless `--force` is set. `create-ct.sh` and
`build-template.sh` remain for lower-level work; gold images should be
built from a disposable builder CT, never from a live node.

## Start

```bash
# LXC, on the PVE host
./proxmox/helper.sh --vmid 2xx --hostname opsat --storage local-lvm --with-gev --with-artex

# Compose, on a Docker host
cd docker && cp .env.example .env && docker compose up -d --build
```

Never run `tailscale serve reset`. See the root README and `docker/README.md`.
