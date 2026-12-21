# spy-hub — OPSAT OSINT node

A self-hosted OSINT node with a Splinter Cell–style "OPSAT" dashboard:

- **Dashboard** (FastAPI + plain JS, no build step): node status, a GRID of web UIs,
  ARSENAL forms for command-line OSINT tools, run HISTORY, a git-backed dossier vault
  with cases and a knowledge graph, an assistant (xAI Grok or local Ollama), a web
  terminal, REST API and an MCP server.
- **Installer** (`install.sh`): distro-agnostic install on an LXC, VM or bare metal.
- **Proxmox helper** (`proxmox/`): create an unprivileged Debian 13 LXC and install the node.
- **Docker Compose stack** (`docker/`): the same node as containers.

The dashboard also serves the OPSAT Android app (same REST API).

## Contents

```
.
├── install.sh                 Distro-agnostic installer (sources scripts/lib)
├── scripts/lib/               Shared modules used by install.sh and the Dockerfiles
├── scripts/install-private-fonts.sh
├── dashboard/                 OPSAT dashboard (FastAPI, REST, MCP) + systemd units
│   └── fonts/                 Pixelify Sans (OFL) + Ghost Clan + CncRedAlert
├── deploy/                    opsat-update: git-based auto-update with rollback
├── docker/                    Compose stack, Dockerfiles, GEV overlay, .env.example
├── proxmox/
│   ├── helper.sh              Create a CT and run install.sh in it (PVE host)
│   ├── create-ct.sh           pct-create recipe
│   ├── build-template.sh      vzdump → new VMID → pct template (builder CT only)
│   └── osint-ct.conf.example
└── docs/
```

God's Eye View and ARTEX are not vendored; optional flags clone or download upstream.
Fonts: see [dashboard/fonts/README.md](dashboard/fonts/README.md). UI sounds are not
included; mount your own at runtime.

## Install with Docker Compose

```bash
cd docker
cp .env.example .env        # set ARTEX_PG_PASSWORD and, if needed, OPSAT_ALLOWED_HOSTS
docker compose up -d --build
# optional local assistant model:
docker compose --profile ollama up -d --build
# optional Tailscale sidecar (set TS_AUTHKEY in .env):
docker compose --profile tailscale up -d --build
```

The dashboard listens on `http://127.0.0.1:8088` (GEV `:4173`, ARTEX `:8787`, all
loopback only). Put Tailscale Serve or your reverse proxy in front and add that
host name to `OPSAT_ALLOWED_HOSTS`. Details: [docker/README.md](docker/README.md).

## Install on an LXC, VM or bare metal

Debian/Ubuntu (`apt`), Fedora/RHEL (`dnf`/`yum`), Arch (`pacman`) and Alpine (`apk`)
are supported where the package names exist. Re-runs are idempotent and do not delete
dossiers.

```bash
# as root, in the cloned repo
./install.sh
./install.sh --no-tools                      # dashboard + units only
./install.sh --with-gev --with-artex         # optional upstream web UIs
./install.sh --with-ollama --xai-key-file /path/to/xai.key
./install.sh --firecrawl-url http://firecrawl:3002
./install.sh --with-session-tools            # GHunt, YaSeeker, XingDumper
./install.sh --dry-run --prefix /opt/osint   # print actions, change nothing
```

API keys can also be set later under SETTINGS > KEYS (works from a phone).
Default paths: tools under `/opt/osint`, dashboard under `/opt/osint/dashboard`,
HTTP on `127.0.0.1:8088`. Serve layout and reverse-proxy notes:
[dashboard/DEPLOY.md](dashboard/DEPLOY.md). Never run `tailscale serve reset` on a
node that has other Serve mappings.

### New LXC on Proxmox

On the Proxmox VE host:

```bash
# one-shot helper: creates the CT and runs install.sh inside it
./proxmox/helper.sh --vmid <new-id> --hostname opsat \
  --storage local-lvm --ssh-key /root/.ssh/id_ed25519.pub --with-gev --with-artex

# create only:
./proxmox/create-ct.sh --vmid <new-id> --hostname opsat \
  --storage local-lvm --ssh-key /root/.ssh/id_ed25519.pub --start
```

`--vmid` has no default. Set `OPSAT_PROTECTED_VMIDS="<id> …"` to make the helper
refuse IDs of containers you must not touch. Details and the optional gold image:
[proxmox/README.md](proxmox/README.md).

## Configuration

Nothing about a specific network is hardcoded. The backend reads `OPSAT_*`
environment variables (LXC: `/etc/default/opsat`; Compose: `docker/.env`).

| Variable | Default | Purpose |
|---|---|---|
| `OPSAT_ALLOWED_HOSTS` | `127.0.0.1:8088,localhost:8088,127.0.0.1,localhost` | Host headers the dashboard answers to. Add your tailnet name, LAN name and proxy host. The installer adds the Tailscale name automatically. |
| `OPSAT_BIND` / `OPSAT_PORT` | `127.0.0.1` / `8088` | Listen address |
| `OPSAT_NODE_NAME` | machine hostname | Name shown in the header |
| `OPSAT_NODE_CT` / `OPSAT_NODE_HOST` / `OPSAT_NODE_DISTRO` | empty / empty / `/etc/os-release` | Optional node details on the INFO page |
| `OPSAT_PUBLIC_HOST` | tailnet name, else the browser's host | Host the GRID tiles link to (`{host}` in `services.json`) |
| `OPSAT_TAILNET_DNS` / `OPSAT_TAILNET_IP` | from `tailscale status` | Shown on the INFO page |
| `OPSAT_LAN_DNS` | empty | Comma list of LAN names (entries starting with `.` match a domain suffix); the first plain name fills `{lan_host}` |
| `OPSAT_PUBLIC_ENTRY` | empty | Optional reverse-proxy entry; tiles then mark tailnet links "Tailnet only" |
| `OPSAT_CLASSIFICATION` | from `services.json` | Header banner text |
| `OPSAT_ARTEX_SETUP_URL` | `http://<public host or localhost>:8787/setup` | ARTEX first-run link |
| `OPSAT_PROVIDER` / `OPSAT_XAI_MODEL` / `OPSAT_MODEL` | `xai` / `grok-4.20-non-reasoning` / `qwen2.5:1.5b` | Assistant |
| `OPSAT_XAI_KEY_FILE` | `/etc/opsat/xai.key` | xAI key file (0600, never in git) |
| `OPSAT_OLLAMA` | `http://127.0.0.1:11434` | Ollama endpoint |
| `OPSAT_FIRECRAWL_URL` / `OPSAT_FIRECRAWL_KEY` | empty | Optional Firecrawl instance |
| `OPSAT_VAULT` / `OPSAT_STATE` / `OPSAT_SOUNDS` | `/opt/osint/dossiers` / `/var/lib/opsat` / `/opt/osint/sounds` | Data paths |
| `OPSAT_PROTECTED_VMIDS` | empty | Proxmox helper: IDs it refuses without `--force` |

`dashboard/services.json` lists tiles and the arsenal. Its links use the
placeholders `{host}`, `{lan_host}` and `{node}`, filled in from the variables above.
The full list of backend variables is in `dashboard/server/opsatd/config.py`.

## Auto-update (bare-metal / LXC)

`deploy/opsat-update` deploys `dashboard/` from a git branch onto an installed node:
fetch → if the branch HEAD changed: tar backup of the dashboard dir → rsync →
restart `opsat-dash` → health check → rollback from the backup if anything fails.
Runtime files (`status.json`, `data/**`) are never deleted. Output goes to the journal.

```bash
install -m 0755 deploy/opsat-update /usr/local/sbin/opsat-update
install -m 0644 deploy/opsat-update.service deploy/opsat-update.timer /etc/systemd/system/
install -m 0600 deploy/opsat-update.env.example /etc/default/opsat-update   # then edit
# private repo: read-only deploy key, kept on the node only
install -d -m 0700 /etc/opsat
ssh-keygen -t ed25519 -N '' -C opsat-update -f /etc/opsat/deploy_key
#   add /etc/opsat/deploy_key.pub to the repo as a read-only deploy key
ssh-keyscan -t ed25519 github.com > /etc/opsat/known_hosts   # compare with the published fingerprint
opsat-update --check          # show deployed vs. remote revision
opsat-update --force          # first deploy
opsat-update --local          # deploy a branch pushed into /var/lib/opsat-update/repo.git (no fetch)
systemctl daemon-reload && systemctl enable --now opsat-update.timer   # every 10 min
journalctl -u opsat-update -n 50
```

Node-specific values stay in `/etc/default/opsat`, so an update never changes them.
Rollback backups are named `dashboard-pre-update-<time>-<old rev>.tgz` in `OPSAT_BACKUP_DIR`;
the newest `OPSAT_UPDATE_KEEP_BACKUPS` (default 10) are kept.

## API and MCP

- REST: `/api/v1`, OpenAPI at `/api/v1/openapi.json`, docs at `/api/docs`. Mutating
  calls need the header `X-OPSAT: 1`; foreign `Origin` values are rejected.
- Flipper bridge: `/api/v1/flipper/*` stores Android-proxy heartbeats and a command
  queue. The dashboard **FLIPPER** page shows status and structured tools; there is
  no live screen stream.
- MCP (stdio): `/opt/osint/bin/opsat-mcp` on the node, e.g. over `ssh`.
  Flipper tools: `flipper_status`, `flipper_list_files`, `flipper_read_file`,
  `flipper_start_app`, `flipper_exit_app`, `flipper_cli`.
- Tools API for the Android app: [dashboard/docs/TOOLS-API.md](dashboard/docs/TOOLS-API.md).

The dashboard has no login of its own. Keep it on loopback and put a tailnet or an
authenticating reverse proxy in front.

## Use

The bundled tools are for teaching and ethical research on public sources and on
systems you own or are allowed to test. Do not use holehe, GHunt, YaSeeker or
XingDumper against other people's accounts without consent.

## License

Original material is MIT ([LICENSE](LICENSE)). Pixelify Sans is SIL OFL 1.1. Other
fonts carry their own terms; see [dashboard/fonts/README.md](dashboard/fonts/README.md).
