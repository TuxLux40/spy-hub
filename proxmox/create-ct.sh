#!/usr/bin/env bash
# Create an unprivileged Debian 13 LXC for an OPSAT OSINT node.
# Run this on a Proxmox VE host. Do not point --vmid at a live container
# without --force.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: create-ct.sh --vmid ID [options]

Required:
  --vmid ID               New container ID. There is no default.
                          Do not reuse the ID of a live container.

Optional:
  --hostname NAME         Default: opsat
  --cores N               Default: 2
  --memory MB             Default: 4096
  --swap MB               Default: 512
  --disk GB               Default: 20
  --storage NAME          Rootfs storage (e.g. local-lvm). Auto-detected when omitted.
  --template-storage NAME Storage that holds CT templates (default: local)
  --template FILE         Exact pveam template filename, or "auto" (default)
  --bridge NAME           Default: vmbr0
  --ip CIDR|dhcp          Default: dhcp
  --nameserver IP         Optional
  --searchdomain DOMAIN   Optional, e.g. lan
  --password-file FILE    Root password (file, not argv). Prompted if omitted and no SSH key.
  --ssh-key FILE          Install this public key for root
  --unprivileged 0|1      Default: 1
  --features STR          Default: nesting=1
  --onboot 0|1            Default: 0 (enable after you have verified the node)
  --timezone TZ           Default: host (same as the PVE host)
  --start                 Start the CT after create
  --print                 Only print the pct/pveam commands, change nothing
  --force                 Allow a VMID that already exists (destroys nothing by itself;
                          pct create will still fail if the ID is taken)
  -h, --help

After create, inside the CT:
  - Install Tailscale and set userspace mode (no /dev/net/tun needed):
      curl -fsSL https://tailscale.com/install.sh | sh
      echo 'FLAGS="--tun=userspace-networking"' >> /etc/default/tailscaled
      systemctl restart tailscaled
      tailscale up --ssh
  - Clone this repo and run ../install.sh
  - Expose the dashboard with tailscale serve. Never run: tailscale serve reset
USAGE
}

VMID=""
HOSTNAME="opsat"
CORES=2
MEMORY=4096
SWAP=512
DISK=20
STORAGE=""
TEMPLATE_STORAGE="local"
TEMPLATE="auto"
BRIDGE="vmbr0"
IP="dhcp"
NAMESERVER=""
SEARCHDOMAIN=""
PASSWORD_FILE=""
SSH_PUBKEY_FILE=""
UNPRIVILEGED=1
FEATURES="nesting=1"
ONBOOT=0
TIMEZONE="host"
START=0
PRINT_ONLY=0
FORCE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --vmid) VMID="${2:?}"; shift 2 ;;
    --hostname) HOSTNAME="${2:?}"; shift 2 ;;
    --cores) CORES="${2:?}"; shift 2 ;;
    --memory) MEMORY="${2:?}"; shift 2 ;;
    --swap) SWAP="${2:?}"; shift 2 ;;
    --disk) DISK="${2:?}"; shift 2 ;;
    --storage) STORAGE="${2:?}"; shift 2 ;;
    --template-storage) TEMPLATE_STORAGE="${2:?}"; shift 2 ;;
    --template) TEMPLATE="${2:?}"; shift 2 ;;
    --bridge) BRIDGE="${2:?}"; shift 2 ;;
    --ip) IP="${2:?}"; shift 2 ;;
    --nameserver) NAMESERVER="${2:?}"; shift 2 ;;
    --searchdomain) SEARCHDOMAIN="${2:?}"; shift 2 ;;
    --password-file) PASSWORD_FILE="${2:?}"; shift 2 ;;
    --ssh-key) SSH_PUBKEY_FILE="${2:?}"; shift 2 ;;
    --unprivileged) UNPRIVILEGED="${2:?}"; shift 2 ;;
    --features) FEATURES="${2:?}"; shift 2 ;;
    --onboot) ONBOOT="${2:?}"; shift 2 ;;
    --timezone) TIMEZONE="${2:?}"; shift 2 ;;
    --start) START=1; shift ;;
    --print) PRINT_ONLY=1; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "$VMID" ]]; then
  echo "ERROR: --vmid is required. There is no default." >&2
  usage >&2
  exit 2
fi

run() {
  if [[ "$PRINT_ONLY" -eq 1 ]]; then
    printf '+'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

need_pve() {
  if ! command -v pct >/dev/null 2>&1 || ! command -v pveam >/dev/null 2>&1; then
    echo "Dieses Skript muss auf einem Proxmox-VE-Host laufen (pct/pveam fehlen)." >&2
    echo "Nutze --print, um die Befehle nur anzuzeigen." >&2
    if [[ "$PRINT_ONLY" -eq 1 ]]; then
      return 0
    fi
    exit 1
  fi
}

pick_storage() {
  if [[ -n "$STORAGE" ]]; then
    return 0
  fi
  if [[ "$PRINT_ONLY" -eq 1 ]] && ! command -v pvesm >/dev/null 2>&1; then
    STORAGE="STORAGE"
    echo "# --storage not set; put the rootfs storage name for the target host here." >&2
    return 0
  fi
  # Prefer a storage that advertises content types including rootdir.
  local line
  if line="$(pvesm status --content rootdir 2>/dev/null | awk 'NR>1 && $3=="active" {print $1; exit}')"; then
    STORAGE="$line"
  fi
  if [[ -z "$STORAGE" ]]; then
    echo "Keine aktive Storage mit content=rootdir gefunden. Setze --storage." >&2
    exit 1
  fi
  echo "Storage (auto): $STORAGE" >&2
}

pick_template() {
  if [[ "$TEMPLATE" != "auto" ]]; then
    return 0
  fi
  if [[ "$PRINT_ONLY" -eq 1 ]] && ! command -v pveam >/dev/null 2>&1; then
    TEMPLATE="debian-13-standard_13_amd64.tar.zst"
    echo "# --template auto: typical Debian 13 name; confirm with pveam on the host." >&2
    return 0
  fi
  run pveam update >/dev/null
  # Prefer already downloaded templates.
  local found=""
  found="$(pveam list "$TEMPLATE_STORAGE" 2>/dev/null | awk '/debian-13.*std|debian-13-standard/ {print $2; exit}')" || true
  if [[ -z "$found" ]]; then
    found="$(pveam available --section system 2>/dev/null | awk '/debian-13-standard/ {print $2; exit}')" || true
    if [[ -z "$found" ]]; then
      echo "Kein debian-13-standard Template gefunden. Lade manuell mit pveam und setze --template." >&2
      exit 1
    fi
    echo "Lade Template $found nach $TEMPLATE_STORAGE …" >&2
    run pveam download "$TEMPLATE_STORAGE" "$found"
  fi
  TEMPLATE="$found"
}

need_pve
pick_storage
pick_template

if command -v pct >/dev/null 2>&1 && pct config "$VMID" >/dev/null 2>&1; then
  echo "VMID $VMID already exists." >&2
  if [[ "$FORCE" -ne 1 ]]; then
    echo "Aborted. Pick a free ID, or pass --force only if you really mean it." >&2
    exit 1
  fi
fi

TEMPLATE_PATH="$TEMPLATE"
if [[ "$TEMPLATE" != /* ]]; then
  TEMPLATE_PATH="$TEMPLATE_STORAGE:vztmpl/$TEMPLATE"
fi

NET0="name=eth0,bridge=${BRIDGE},type=veth"
if [[ "$IP" == "dhcp" ]]; then
  NET0="${NET0},ip=dhcp"
else
  NET0="${NET0},ip=${IP}"
fi

ARGS=(
  pct create "$VMID" "$TEMPLATE_PATH"
  --hostname "$HOSTNAME"
  --arch amd64
  --ostype debian
  --cores "$CORES"
  --memory "$MEMORY"
  --swap "$SWAP"
  --rootfs "${STORAGE}:${DISK}"
  --unprivileged "$UNPRIVILEGED"
  --features "$FEATURES"
  --net0 "$NET0"
  --onboot "$ONBOOT"
  --timezone "$TIMEZONE"
)

if [[ -n "$NAMESERVER" ]]; then
  ARGS+=(--nameserver "$NAMESERVER")
fi
if [[ -n "$SEARCHDOMAIN" ]]; then
  ARGS+=(--searchdomain "$SEARCHDOMAIN")
fi
if [[ -n "$SSH_PUBKEY_FILE" ]]; then
  ARGS+=(--ssh-public-keys "$SSH_PUBKEY_FILE")
fi
if [[ -n "$PASSWORD_FILE" ]]; then
  if [[ ! -f "$PASSWORD_FILE" ]]; then
    echo "password file missing: $PASSWORD_FILE" >&2
    exit 1
  fi
  ARGS+=(--password "$(cat "$PASSWORD_FILE")")
fi

echo "Planned:"
echo "  vmid=$VMID hostname=$HOSTNAME cores=$CORES memory=${MEMORY}MB disk=${DISK}G"
echo "  storage=$STORAGE template=$TEMPLATE_PATH"
echo "  unprivileged=$UNPRIVILEGED features=$FEATURES net0=$NET0"
echo "  timezone=$TIMEZONE onboot=$ONBOOT"

if [[ "$PRINT_ONLY" -eq 1 ]]; then
  printf '+'
  printf ' %q' "${ARGS[@]}"
  printf '\n'
  if [[ "$START" -eq 1 ]]; then
    printf '+ %q %q %q\n' pct start "$VMID"
  fi
  exit 0
fi

"${ARGS[@]}"

# Userspace Tailscale does not need /dev/net/tun. Do not add the tun cgroup
# bind here; that typically requires a privileged or specially configured CT
# (root@pam). Nesting is already enabled for things like sidecar runtimes.

if [[ "$START" -eq 1 ]]; then
  pct start "$VMID"
fi

cat <<HINT

CT $VMID has been created. Next steps (inside the CT, e.g. pct enter $VMID):

  apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git
  curl -fsSL https://tailscale.com/install.sh | sh
  echo 'FLAGS="--tun=userspace-networking"' >> /etc/default/tailscaled
  systemctl restart tailscaled
  tailscale up --ssh

  git clone <this-repo> /opt/osint/opsat-osint-node
  /opt/osint/opsat-osint-node/install.sh

Tailscale Serve: see dashboard/DEPLOY.md. Never run: tailscale serve reset
HINT
