#!/usr/bin/env bash
# Dashboard tree + backend venv. Sourced after common.sh and dirs.sh.
# Fonts shipped in dashboard/fonts/ (including Ghost Clan and CncRedAlert)
# are copied with the tree. Operator-supplied sounds are not.

install_dashboard() {
  local src="$REPO_ROOT/dashboard"
  [[ -d "$src" ]] || die "Dashboard sources missing: $src"
  log "Dashboard -> $DASHBOARD_DIR"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] copy dashboard -> %q\n' "$DASHBOARD_DIR"
    return 0
  fi
  mkdir -p "$DASHBOARD_DIR"
  # Preserve live status.json. Fonts now ship in the repo and are copied.
  if have rsync; then
    rsync -a \
      --exclude '.git/' \
      --exclude 'status.json' \
      --exclude 'status.json.tmp' \
      "$src/" "$DASHBOARD_DIR/"
  else
    tar -C "$src" \
      --exclude='.git' \
      --exclude='status.json' \
      --exclude='status.json.tmp' \
      -cf - . | tar -C "$DASHBOARD_DIR" -xf -
  fi
  chmod 0755 "$DASHBOARD_DIR/scripts/opsat-status.sh"
  # The backend may run as root on LXC: code must not be writable by others.
  if [[ "$(id -u)" -eq 0 ]]; then
    chown -R root:root "$DASHBOARD_DIR"
    chmod -R go-w "$DASHBOARD_DIR"
  fi
}

install_backend() {
  local py
  py="$(python_bin)" || die "python3 is required for the backend"
  log "Backend venv $DASH_VENV"
  if [[ ! -x "$DASH_VENV/bin/python" ]]; then
    run "$py" -m venv "$DASH_VENV"
  fi
  run "$DASH_VENV/bin/pip" install -q --upgrade pip
  run "$DASH_VENV/bin/pip" install -q -r "$REPO_ROOT/dashboard/server/requirements.txt"

  log "MCP wrapper $BIN_DIR/opsat-mcp"
  local wrapper
  wrapper="$(cat "$REPO_ROOT/dashboard/scripts/opsat-mcp")"
  wrapper="${wrapper//\/opt\/osint\/dashboard-venv/@@VENV@@}"
  wrapper="${wrapper//\/opt\/osint\/dashboard/$DASHBOARD_DIR}"
  wrapper="${wrapper//@@VENV@@/$DASH_VENV}"
  printf '%s\n' "$wrapper" | write_file "$BIN_DIR/opsat-mcp" 0755

  # /etc/default/opsat: only created once; never overwritten.
  if [[ ! -e /etc/default/opsat ]]; then
    local hosts="127.0.0.1:8088,localhost:8088,127.0.0.1,localhost" ts_name=""
    if have tailscale && have jq; then
      ts_name="$(tailscale status --json 2>/dev/null | jq -r '.Self.DNSName // empty' | sed 's/\.$//')" || true
    fi
    [[ -n "$ts_name" ]] && hosts="$ts_name,$hosts"
    log "/etc/default/opsat (allowed hosts: $hosts)"
    write_file /etc/default/opsat 0644 <<CONF
# OPSAT backend overrides (read by opsat-dash.service)
OPSAT_ALLOWED_HOSTS=$hosts
OPSAT_VAULT=$VAULT_DIR
OPSAT_MODEL=$OLLAMA_MODEL
OPSAT_PROVIDER=$ASSIST_PROVIDER
OPSAT_XAI_MODEL=$XAI_MODEL
OPSAT_XAI_KEY_FILE=$XAI_KEY_DEST
# Optional node identity and link targets (see README "Configuration"):
#OPSAT_NODE_NAME=
#OPSAT_NODE_CT=
#OPSAT_NODE_HOST=
#OPSAT_PUBLIC_HOST=
#OPSAT_TAILNET_DNS=
#OPSAT_TAILNET_IP=
#OPSAT_LAN_DNS=
#OPSAT_PUBLIC_ENTRY=
#OPSAT_ARTEX_SETUP_URL=
#OPSAT_CLASSIFICATION=
CONF
  fi
  install_xai_key
  if [[ ! -d "$VAULT_DIR/.git" ]]; then
    warn "No dossier vault at $VAULT_DIR (git repo with Personen/, Organisationen/, Leads/, _templates/)."
    warn "The dashboard still starts; DOSSIERS stays empty until the vault exists."
  fi
}

# xAI key for the assistant: copied from a file or OPSAT_XAI_API_KEY, 0600 root.
# The value is never echoed (also not in --dry-run).
install_xai_key() {
  local src_desc="" key=""
  if [[ -n "${XAI_KEY_SRC:-}" ]]; then
    [[ -r "$XAI_KEY_SRC" ]] || die "--xai-key-file is not readable: $XAI_KEY_SRC"
    key="$(tr -d '\r\n' <"$XAI_KEY_SRC")"; src_desc="$XAI_KEY_SRC"
  elif [[ -n "${OPSAT_XAI_API_KEY:-}" ]]; then
    key="$OPSAT_XAI_API_KEY"; src_desc="OPSAT_XAI_API_KEY"
  fi
  if [[ -z "$key" ]]; then
    if [[ ! -s "$XAI_KEY_DEST" && "${ASSIST_PROVIDER:-xai}" == xai ]]; then
      warn "No xAI key ($XAI_KEY_DEST). The assistant will use the local model if present;"
      warn "set the key later under SETTINGS > KEYS or pass --xai-key-file."
    fi
    return 0
  fi
  log "xAI key from $src_desc -> $XAI_KEY_DEST (0600)"
  run mkdir -p "$(dirname "$XAI_KEY_DEST")"
  run chmod 0700 "$(dirname "$XAI_KEY_DEST")"
  printf '%s\n' "$key" | write_file "$XAI_KEY_DEST" 0600
  key=""
}

# Set KEY=VALUE in /etc/default/opsat (created once by install_backend; this
# only touches the one key, so operator edits elsewhere survive).
set_default_var() {
  local key="$1" val="$2" f=/etc/default/opsat
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] %s=%s in %s\n' "$key" "$val" "$f"
    return 0
  fi
  touch "$f"
  if grep -q "^${key}=" "$f"; then
    sed -i "s|^${key}=.*|${key}=${val}|" "$f"
  else
    printf '%s=%s\n' "$key" "$val" >>"$f"
  fi
}
