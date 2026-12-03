#!/usr/bin/env bash
# Web terminal (ttyd behind /term, unprivileged user osintterm) + tldr + man.
# TTYD_BIND defaults to lo (LXC). Docker sets TTYD_BIND=0.0.0.0 so the
# dashboard container can reach tools:7681 on the compose network.

install_web_terminal() {
  [[ "${WITH_TERM:-1}" -eq 1 ]] || return 0
  log "Web terminal: ttyd $TTYD_VERSION, tldr (tealdeer), man (bind=$TTYD_BIND)"
  [[ "${SKIP_PACKAGES:-0}" -eq 1 ]] || pkg_install man-db tealdeer
  if ! have ttyd; then
    local arch asset base tmp
    case "$(uname -m)" in
      x86_64) arch=x86_64 ;; aarch64|arm64) arch=aarch64 ;; armv7l) arch=armhf ;;
      *) warn "ttyd: architecture $(uname -m) is not supported; skipping the web terminal."; return 0 ;;
    esac
    asset="ttyd.${arch}"
    base="https://github.com/tsl0922/ttyd/releases/download/${TTYD_VERSION}"
    if [[ "$DRY_RUN" -eq 1 ]]; then
      printf '[dry-run] download %s/%s (+SHA256SUMS) -> /usr/local/bin/ttyd\n' "$base" "$asset"
    else
      tmp="$(mktemp -d)"
      curl -fsSL -o "$tmp/$asset" "$base/$asset"
      curl -fsSL -o "$tmp/SHA256SUMS" "$base/SHA256SUMS"
      if (cd "$tmp" && grep " ${asset}\$" SHA256SUMS | sha256sum -c - >/dev/null); then
        install -m 0755 "$tmp/$asset" /usr/local/bin/ttyd
      else
        warn "ttyd: checksum mismatch; not installed."
      fi
      rm -rf "$tmp"
    fi
  fi
  if ! id osintterm >/dev/null 2>&1; then
    run useradd --system --home-dir /var/lib/opsat-term --create-home --shell /bin/bash osintterm
  fi
  run install -d -m 0750 -o osintterm -g osintterm /var/lib/opsat-term
  run install -d -m 0755 "$PREFIX/runs"
  run install -d -m 0750 -o osintterm -g osintterm "$PREFIX/runs/term"
  run install -d -m 0755 /var/cache/tealdeer
  if have tldr; then
    run env TEALDEER_CACHE_DIR=/var/cache/tealdeer tldr --update || warn "tldr --update failed (offline?)"
    run chmod -R a+rX /var/cache/tealdeer
  fi
  local launcher
  launcher="$(cat "$REPO_ROOT/dashboard/scripts/opsat-term")"
  launcher="${launcher//\/opt\/osint\/dashboard/$DASHBOARD_DIR}"
  launcher="${launcher//\/opt\/osint\/bin/$BIN_DIR}"
  printf '%s\n' "$launcher" | write_file "$BIN_DIR/opsat-term" 0755
  if [[ ! -d "$SOUNDS_DIR" ]]; then
    run install -d -m 0755 "$SOUNDS_DIR"
  fi
}

# Command used by the tools container entrypoint (not systemd).
ttyd_command() {
  local bind="${TTYD_BIND:-lo}"
  printf '%s' "/usr/local/bin/ttyd -i ${bind} -p 7681 -b /term -a -W -m 3 -O"
  printf '%s' " -t fontSize=14 -t rendererType=canvas -t disableLeaveAlert=true -t titleFixed=OPSAT"
  printf '%s' " -t 'theme={\"background\":\"#0b1500\",\"foreground\":\"#d3e1ad\",\"cursor\":\"#e6f1c8\",\"selectionBackground\":\"#2a3a0c\"}'"
  printf ' %s\n' "${BIN_DIR:-/opt/osint/bin}/opsat-term"
}
