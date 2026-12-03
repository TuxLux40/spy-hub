#!/usr/bin/env bash
# Community-scripts-style helper: create an unprivileged Debian 13 LXC and
# run install.sh inside it. Execute on a Proxmox VE host only.
# VMIDs listed in OPSAT_PROTECTED_VMIDS (space or comma separated, e.g. your
# live node) are refused unless you pass --force and really intend to replace it.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: helper.sh --vmid ID [options]

Creates a new unprivileged Debian 13 container (via create-ct.sh) and
installs the OPSAT OSINT node with install.sh.

Required:
  --vmid ID               New container ID. There is no default.
                          IDs in OPSAT_PROTECTED_VMIDS are refused unless --force.

Optional (passed to create-ct.sh):
  --hostname NAME         Default: opsat
  --cores N --memory MB --swap MB --disk GB
  --storage NAME --template-storage NAME --template FILE
  --bridge NAME --ip CIDR|dhcp --nameserver IP --searchdomain DOMAIN
  --ssh-key FILE --password-file FILE
  --unprivileged 0|1      Default: 1
  --features STR          Default: nesting=1
  --onboot 0|1            Default: 0
  --timezone TZ           Default: host (same as the PVE host)
  --start is implied (the helper must enter the CT)

Installer flags (subset):
  --with-gev --with-artex --with-session-tools --with-ollama [MODEL]
  --with-firecrawl [DIR] --firecrawl-url URL --no-web-terminal --no-tools
  --repo-url URL          Git clone URL used inside the CT
                          (default: push this working tree instead)

  --print                 Print commands, change nothing
  --force                 Allow a protected VMID (dangerous)
  -h, --help
USAGE
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

VMID=""
HOSTNAME="opsat"
PRINT_ONLY=0
FORCE=0
REPO_URL=""
INSTALL_ARGS=()
CREATE_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --vmid) VMID="${2:?}"; CREATE_ARGS+=(--vmid "$2"); shift 2 ;;
    --hostname) HOSTNAME="${2:?}"; CREATE_ARGS+=(--hostname "$2"); shift 2 ;;
    --cores|--memory|--swap|--disk|--storage|--template-storage|--template|--bridge|--ip|--nameserver|--searchdomain|--ssh-key|--password-file|--unprivileged|--features|--onboot|--timezone)
      CREATE_ARGS+=("$1" "${2:?}"); shift 2 ;;
    --with-gev|--with-artex|--with-session-tools|--no-web-terminal|--no-tools)
      INSTALL_ARGS+=("$1"); shift ;;
    --with-ollama|--with-firecrawl)
      INSTALL_ARGS+=("$1")
      if [[ $# -ge 2 && "$2" != -* ]]; then
        INSTALL_ARGS+=("$2"); shift 2
      else
        shift
      fi
      ;;
    --firecrawl-url) INSTALL_ARGS+=("$1" "${2:?}"); shift 2 ;;
    --repo-url) REPO_URL="${2:?}"; shift 2 ;;
    --print) PRINT_ONLY=1; CREATE_ARGS+=(--print); shift ;;
    --force) FORCE=1; CREATE_ARGS+=(--force); shift ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "$VMID" ]]; then
  echo "ERROR: --vmid is required. There is no default." >&2
  usage >&2
  exit 2
fi
for p in ${OPSAT_PROTECTED_VMIDS//,/ }; do
  if [[ "$VMID" == "$p" && "$FORCE" -ne 1 ]]; then
    echo "ERROR: VMID $VMID is listed in OPSAT_PROTECTED_VMIDS. Refusing to continue." >&2
    echo "Pass --force only if you genuinely intend to replace it." >&2
    exit 2
  fi
done

run() {
  if [[ "$PRINT_ONLY" -eq 1 ]]; then
    printf '+'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

if [[ "$PRINT_ONLY" -eq 0 ]]; then
  if ! command -v pct >/dev/null 2>&1; then
    echo "ERROR: this script must run on a Proxmox VE host (pct is missing)." >&2
    exit 1
  fi
fi

echo "Creating CT $VMID ($HOSTNAME) and installing the OPSAT node."
run "$SCRIPT_DIR/create-ct.sh" "${CREATE_ARGS[@]}" --start

DEST=/opt/osint/opsat-osint-node
if [[ "$PRINT_ONLY" -eq 1 ]]; then
  if [[ -n "$REPO_URL" ]]; then
    echo "+ pct exec $VMID -- git clone $REPO_URL $DEST"
  else
    echo "+ tar -C $REPO_ROOT -cf - --exclude .git . | pct exec $VMID -- tar -C $DEST -xf -"
  fi
  echo "+ pct exec $VMID -- $DEST/install.sh ${INSTALL_ARGS[*]}"
else
  # create-ct.sh --start already started the CT. Wait until the network is up.
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    if pct exec "$VMID" -- true >/dev/null 2>&1; then
      break
    fi
    sleep 2
  done
  pct exec "$VMID" -- apt-get update -y
  pct exec "$VMID" -- env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates curl git
  pct exec "$VMID" -- mkdir -p "$DEST"
  if [[ -n "$REPO_URL" ]]; then
    pct exec "$VMID" -- git clone "$REPO_URL" "$DEST"
  else
    tar -C "$REPO_ROOT" --exclude '.git' -cf - . | pct exec "$VMID" -- tar -C "$DEST" -xf -
  fi
  pct exec "$VMID" -- chmod +x "$DEST/install.sh"
  pct exec "$VMID" -- "$DEST/install.sh" "${INSTALL_ARGS[@]}"
fi

cat <<HINT

CT $VMID is ready. Next steps (inside the CT, e.g. pct enter $VMID):

  # Userspace Tailscale (no /dev/net/tun needed):
  curl -fsSL https://tailscale.com/install.sh | sh
  echo 'FLAGS="--tun=userspace-networking"' >> /etc/default/tailscaled
  systemctl restart tailscaled
  tailscale up --ssh

  # Dashboard is on 127.0.0.1:8088. Set Serve as in dashboard/DEPLOY.md.
  # Never run: tailscale serve reset

  # Fonts already ship in the repo. Drop optional UI sounds into /opt/osint/sounds
  # (do not commit copyrighted game audio). Enter API keys under SETTINGS > KEYS.

HINT
