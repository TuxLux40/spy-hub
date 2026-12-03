#!/usr/bin/env bash
# Optional components: Ollama, Firecrawl, upstream clones. Sourced after common.sh.

install_ollama() {
  if ! have ollama; then
    log "Installing Ollama (official script, binds to 127.0.0.1:11434)"
    if [[ "$DRY_RUN" -eq 1 ]]; then
      printf '[dry-run] curl -fsSL https://ollama.com/install.sh | sh\n'
    else
      local tmp
      tmp="$(mktemp)"
      curl -fsSL https://ollama.com/install.sh -o "$tmp"
      sh "$tmp"
      rm -f "$tmp"
    fi
  fi
  # No GPU in a typical LXC: the CUDA runtimes are ~2.5 GB of dead weight.
  if [[ ! -e /dev/nvidia0 && -d /usr/local/lib/ollama ]]; then
    run rm -rf /usr/local/lib/ollama/cuda_v12 /usr/local/lib/ollama/cuda_v13
  fi
  local avail_mb
  avail_mb="$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)"
  if [[ "$avail_mb" -lt 1800 ]]; then
    warn "Only ${avail_mb} MB RAM free. $OLLAMA_MODEL needs ~1.2 GB; consider qwen2.5:0.5b."
  fi
  log "Pulling model $OLLAMA_MODEL"
  run ollama pull "$OLLAMA_MODEL"
}

# Firecrawl: default scraper for ARSENAL > UTILITIES > SCRAPE.
# Self-hosted from upstream (docker compose, API on 127.0.0.1:3002) or an
# existing instance via --firecrawl-url. Never vendored.
install_firecrawl() {
  if [[ -n "${FIRECRAWL_URL:-}" ]]; then
    log "Firecrawl: existing instance $FIRECRAWL_URL"
    set_default_var OPSAT_FIRECRAWL_URL "$FIRECRAWL_URL"
    return 0
  fi
  [[ "${WITH_FIRECRAWL:-0}" -eq 1 ]] || return 0
  if ! have docker || ! docker compose version >/dev/null 2>&1; then
    warn "Firecrawl needs Docker with the compose plugin; skipped."
    warn "Alternative: --firecrawl-url http://<host>:3002 for an existing instance."
    return 0
  fi
  clone_upstream "https://github.com/firecrawl/firecrawl.git" "$FIRECRAWL_DIR" "Firecrawl"
  if [[ ! -e "$FIRECRAWL_DIR/.env" ]]; then
    log "Firecrawl: .env (local only, no auth, port 3002 on 127.0.0.1)"
    write_file "$FIRECRAWL_DIR/.env" 0600 <<'ENV'
# Minimal self-hosted Firecrawl config written by OPSAT install.sh
PORT=3002
HOST=0.0.0.0
USE_DB_AUTHENTICATION=false
BULL_AUTH_KEY=change-me-local-only
ENV
  fi
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] (cd %q && docker compose up -d --build)\n' "$FIRECRAWL_DIR"
  else
    (cd "$FIRECRAWL_DIR" && docker compose up -d --build) || warn "Firecrawl: docker compose up failed"
  fi
  set_default_var OPSAT_FIRECRAWL_URL "http://127.0.0.1:3002"
  warn "Do not expose the Firecrawl API to the internet (bind the compose port to 127.0.0.1:3002)."
}

clone_upstream() {
  local url="$1" dest="$2" label="$3"
  log "$label: $url -> $dest"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    if [[ -d "$dest/.git" ]]; then
      printf '[dry-run] git -C %q fetch\n' "$dest"
    else
      printf '[dry-run] git clone --depth 1 %q %q\n' "$url" "$dest"
    fi
    return 0
  fi
  if [[ -d "$dest/.git" ]]; then
    git -C "$dest" fetch --tags || warn "$label: git fetch failed"
  elif [[ -e "$dest" ]]; then
    warn "$label: $dest already exists and is not a git repo — skipped."
  else
    git clone --depth 1 "$url" "$dest"
  fi
}

maybe_install_fonts_from() {
  [[ -n "${FONTS_FROM:-}" ]] || return 0
  log "Installing fonts from $FONTS_FROM (override/update of the copies shipped in the repo)"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[dry-run] %q --from %q --dest %q\n' \
      "$REPO_ROOT/scripts/install-private-fonts.sh" "$FONTS_FROM" "$DASHBOARD_DIR/fonts"
  else
    "$REPO_ROOT/scripts/install-private-fonts.sh" \
      --from "$FONTS_FROM" --dest "$DASHBOARD_DIR/fonts"
  fi
}
