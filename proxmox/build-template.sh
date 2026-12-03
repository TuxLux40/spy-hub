#!/usr/bin/env bash
# Build a reusable Proxmox LXC template from a configured OSINT node.
# Preferred path: vzdump the source CT, restore into a NEW vmid, then
# `pct template` that copy. This does not convert the source CT
# into a template.
#
# Run on the Proxmox host only.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: build-template.sh --source-vmid ID --template-vmid ID [options]

  --source-vmid ID      Running (or stopped) CT to image (prefer a disposable builder CT)
  --template-vmid ID    Free VMID that will become the template
  --storage NAME        Dump/restore storage (must accept vztmpl/backup + rootdir)
  --mode snapshot|stop|suspend   vzdump mode (default: snapshot)
  --compress zstd|gzip|lzo       Default: zstd
  --keep-dump           Do not delete the vzdump archive afterwards
  --print               Only print commands
  -h, --help

The source CT is not converted in place. After restore, this script:
  - drops machine-specific state where it is safe (SSH host keys are removed
    so the first boot of a clone regenerates them; Tailscale state is wiped
    so a clone gets its own identity)
  - sets hostname to opsat-template
  - marks the new VMID as a template (`pct template`)

Cloning later:
  pct clone <template-vmid> <new-vmid> --hostname opsat-xyz
  pct start <new-vmid>
USAGE
}

SOURCE=""
TARGET=""
STORAGE=""
MODE="snapshot"
COMPRESS="zstd"
KEEP_DUMP=0
PRINT_ONLY=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --source-vmid) SOURCE="${2:?}"; shift 2 ;;
    --template-vmid) TARGET="${2:?}"; shift 2 ;;
    --storage) STORAGE="${2:?}"; shift 2 ;;
    --mode) MODE="${2:?}"; shift 2 ;;
    --compress) COMPRESS="${2:?}"; shift 2 ;;
    --keep-dump) KEEP_DUMP=1; shift ;;
    --print) PRINT_ONLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ -z "$SOURCE" || -z "$TARGET" ]]; then
  echo "ERROR: --source-vmid and --template-vmid are required." >&2
  usage >&2
  exit 2
fi
if [[ "$SOURCE" == "$TARGET" ]]; then
  echo "ERROR: source and target VMIDs must differ (no in-place template)." >&2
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

if ! command -v vzdump >/dev/null 2>&1 || ! command -v pct >/dev/null 2>&1; then
  echo "Dieses Skript muss auf einem Proxmox-VE-Host laufen (vzdump/pct fehlen)." >&2
  if [[ "$PRINT_ONLY" -ne 1 ]]; then
    exit 1
  fi
fi

if [[ -z "$STORAGE" ]]; then
  if command -v pvesm >/dev/null 2>&1; then
    STORAGE="$(pvesm status --content backup 2>/dev/null | awk 'NR>1 && $3=="active" {print $1; exit}')" || true
  fi
  if [[ -z "$STORAGE" ]]; then
    STORAGE="local"
    echo "Note: --storage not set, using '$STORAGE'." >&2
  fi
fi

echo "Source: $SOURCE  →  template VMID: $TARGET  storage=$STORAGE mode=$MODE"

run vzdump "$SOURCE" --mode "$MODE" --compress "$COMPRESS" --storage "$STORAGE" --remove 0

# Locate the newest dump for this VMID on that storage. In --print mode we
# just show a placeholder path.
DUMP_PATH=""
if [[ "$PRINT_ONLY" -eq 1 ]]; then
  DUMP_PATH="/var/lib/vz/dump/vzdump-lxc-${SOURCE}-*.tar.zst"
else
  DUMP_PATH="$(find /var/lib/vz/dump -maxdepth 1 -type f -name "vzdump-lxc-${SOURCE}-*.tar*" -printf '%T@ %p\n' 2>/dev/null | sort -nr | awk '{print $2; exit}')"
  if [[ -z "$DUMP_PATH" ]]; then
    # Storage path may not be /var/lib/vz/dump; try to parse vzdump output is
    # hard after the fact. Ask the operator.
    echo "Could not find the vzdump archive under /var/lib/vz/dump." >&2
    echo "Set the path manually and restore with:" >&2
    echo "  pct restore $TARGET <archiv> --storage $STORAGE" >&2
    exit 1
  fi
fi

run pct restore "$TARGET" "$DUMP_PATH" --storage "$STORAGE"
run pct set "$TARGET" --hostname opsat-template --onboot 0

# Scrub clone-unfriendly state. Restore leaves the target stopped.
# Mountpoint after `pct mount` is typically /var/lib/lxc/<vmid>/rootfs.
scrub_template_rootfs() {
  if [[ "$PRINT_ONLY" -eq 1 ]]; then
    cat <<EOF
+ pct mount $TARGET
+ # in /var/lib/lxc/$TARGET/rootfs:
+ rm -f etc/ssh/ssh_host_*
+ rm -rf var/lib/tailscale/*
+ rm -f opt/osint/dashboard/status.json opt/osint/dashboard/status.json.tmp
+ pct unmount $TARGET
EOF
    return 0
  fi
  pct mount "$TARGET" >/dev/null
  local rootfs="/var/lib/lxc/${TARGET}/rootfs"
  if [[ ! -d "$rootfs" ]]; then
    echo "rootfs not under $rootfs, skipping scrub." >&2
    pct unmount "$TARGET" || true
    return 0
  fi
  rm -f "$rootfs"/etc/ssh/ssh_host_*
  rm -rf "$rootfs"/var/lib/tailscale/*
  rm -f "$rootfs"/opt/osint/dashboard/status.json         "$rootfs"/opt/osint/dashboard/status.json.tmp
  pct unmount "$TARGET"
}

scrub_template_rootfs

run pct template "$TARGET"

if [[ "$KEEP_DUMP" -eq 0 && "$PRINT_ONLY" -eq 0 && -n "$DUMP_PATH" && -f "$DUMP_PATH" ]]; then
  rm -f "$DUMP_PATH"
  echo "Dump deleted: $DUMP_PATH"
elif [[ "$KEEP_DUMP" -eq 1 ]]; then
  echo "Dump kept: $DUMP_PATH"
fi

echo "Template ready: VMID $TARGET"
echo "  pct clone $TARGET <neu> --hostname opsat-xyz && pct start <neu>"
echo "After first boot: tailscale up --ssh (new identity) and set Serve again if needed."
