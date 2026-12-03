# Proxmox LXC for the OSINT node

Run these scripts **only on a Proxmox VE host**. They create an
unprivileged Debian 13 container or build a reusable template from a
*builder* CT.

Default target values:

| Resource        | Value                                     |
|-----------------|-------------------------------------------|
| OS              | Debian 13 (trixie)                        |
| CPU             | 2 cores                                   |
| RAM             | 4096 MiB (+ 512 MiB swap)                 |
| Disk            | 20 GiB (32 GiB if GEV + Ollama are included) |
| Type            | unprivileged                              |
| Features        | `nesting=1`                               |
| Network         | `vmbr0`, DHCP (or a static IPv4)          |
| Timezone        | `host` (same as the PVE host)             |
| Tailscale       | Userspace (`--tun=userspace-networking`)  |

`/dev/net/tun` is intentionally not mounted. Userspace Tailscale does not
need TUN; exposing the device in an unprivileged CT needs `root@pam`.

## Preferred: helper (community-scripts style)

```bash
# On the PVE host, from a copy of this repo:
./proxmox/helper.sh --vmid 2xx --hostname opsat \
  --storage local-lvm --ssh-key /root/.ssh/id_ed25519.pub \
  --with-gev --with-artex
```

`--vmid` is required and has **no default**. To protect existing
containers, list their IDs in `OPSAT_PROTECTED_VMIDS` (e.g.
`OPSAT_PROTECTED_VMIDS="100 101"`); the helper refuses them unless you
also pass `--force`.

`--print` shows the commands only. After install: Tailscale in userspace,
SETTINGS > KEYS for API keys, Serve as in `dashboard/DEPLOY.md`.
Never run `tailscale serve reset`.

## Create only

```bash
./proxmox/create-ct.sh --vmid 2xx --hostname opsat \
  --storage local-lvm --ssh-key /root/.ssh/id_ed25519.pub --start
# then inside the CT: clone this repo and run ../install.sh
```

## Optional gold image (vzdump, not in-place)

```bash
./proxmox/build-template.sh --source-vmid <builder> --template-vmid 216 --storage local
```

Flow: dump the source → restore onto a **new** VMID → scrub (SSH host
keys, Tailscale state, `status.json`, and you must also wipe keys, vault
data, fonts you do not want cloned, sounds) → `pct template`. Never
convert a live CT into a template; prefer a disposable builder CT over
imaging a production node.

Clone later:

```bash
pct clone 216 2xx --hostname opsat-xyz
pct start 2xx
# Inside the CT: new Tailscale identity, Serve from scratch.
```

## Serve layout (do not clear it with `tailscale serve reset`)

| Service          | Public URL                                  | Local             |
|------------------|---------------------------------------------|-------------------|
| Dashboard        | `https://<node>.<tailnet>.ts.net/`          | `127.0.0.1:8088`  |
| God's Eye View   | `https://<node>.<tailnet>.ts.net:4173/`     | `127.0.0.1:4173`  |
| ARTEX            | `http://<node>.<tailnet>.ts.net:8787/`      | `127.0.0.1:8787`  |

Details: [`../dashboard/DEPLOY.md`](../dashboard/DEPLOY.md).
