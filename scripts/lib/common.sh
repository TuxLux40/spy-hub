#!/usr/bin/env bash
# Shared helpers for install.sh and Docker/LXC image builds. Source only.
# Requires: REPO_ROOT. Optional: DRY_RUN (default 0).

if [[ -z "${REPO_ROOT:-}" ]]; then
  echo "ERROR: REPO_ROOT must be set before sourcing scripts/lib/common.sh" >&2
  return 1 2>/dev/null || exit 1
fi

: "${DRY_RUN:=0}"
: "${PREFIX:=/opt/osint}"
: "${TTYD_VERSION:=1.7.7}"
: "${TTYD_BIND:=lo}"
: "${XAI_KEY_DEST:=/etc/opsat/xai.key}"

log()  { printf '==> %s\n' "$*"; }
warn() { printf '!!  %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

run() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run]'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

# Write stdin to a file unless this is a dry-run.
write_file() {
  local dest="$1" mode="${2:-0644}"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] write %s (mode %s)\n' "$dest" "$mode"
    cat >/dev/null
    return 0
  fi
  local tmp
  tmp="$(mktemp)"
  cat >"$tmp"
  install -D -m "$mode" "$tmp" "$dest"
  rm -f "$tmp"
}

have() { command -v "$1" >/dev/null 2>&1; }

python_bin() {
  if have python3; then
    command -v python3
  else
    command -v python
  fi
}

# Apply default paths once PREFIX (and overrides) are known.
opsat_apply_paths() {
  DASHBOARD_DIR="${DASHBOARD_DIR:-$PREFIX/dashboard}"
  DASH_VENV="${DASH_VENV:-$PREFIX/dashboard-venv}"
  VAULT_DIR="${VAULT_DIR:-$PREFIX/dossiers}"
  BIN_DIR="$PREFIX/bin"
  VENV_DIR="$PREFIX/venv"
  TOOLS_DIR="$PREFIX/tools"
  RUNS_DIR="$PREFIX/runs"
  SOUNDS_DIR="${SOUNDS_DIR:-$PREFIX/sounds}"
  KEYS_DIR="${KEYS_DIR:-/etc/opsat}"
}
