#!/usr/bin/env bash
# Directory and empty key-layout helpers. Sourced after common.sh.

ensure_dirs() {
  run mkdir -p "$PREFIX" "$BIN_DIR" "$TOOLS_DIR" "$RUNS_DIR" "$PREFIX/secrets" "$SOUNDS_DIR"
  if [[ "$DRY_RUN" -eq 0 ]]; then
    chmod 0700 "$PREFIX/secrets" 2>/dev/null || true
    chmod 0755 "$SOUNDS_DIR" 2>/dev/null || true
  fi
  if [[ ! -e "$SOUNDS_DIR/README.txt" ]]; then
    write_file "$SOUNDS_DIR/README.txt" 0644 <<'TXT'
Place optional UI sounds here as nav, confirm, error, open or close
with a .ogg, .mp3 or .wav extension. Do not put copyrighted game audio
in the git repository or in container images; mount this directory at
runtime. Without files the dashboard uses synthetic placeholders.
TXT
  fi
}

# Create the key directory with tight permissions. Never write key values here.
ensure_key_layout() {
  local dir="${KEYS_DIR:-/etc/opsat}"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] mkdir -p %q (0700)\n' "$dir"
    return 0
  fi
  if [[ "$(id -u)" -eq 0 ]]; then
    install -d -m 0700 "$dir"
  else
    mkdir -p "$dir" 2>/dev/null || true
    chmod 0700 "$dir" 2>/dev/null || true
  fi
}
