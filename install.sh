#!/usr/bin/env bash
# shellcheck disable=SC2034 # globals are consumed by scripts/lib/*.sh
# Distro-agnostic installer for the OPSAT OSINT node:
#   dashboard (FastAPI backend + REST API + MCP) + status timer + basic OSINT tools.
#   Assistant: Grok via xAI API by default (key file 0600), local Ollama as
#   fallback (--with-ollama).
# Optional: clone God's Eye View and/or ARTEX (upstream only, not vendored).
#
# Safe to re-run. Does not delete dossiers, existing fonts, GEV or ARTEX
# working trees. Does not run anything on Proxmox.
# Shared logic lives in scripts/lib/ and is also used by the Docker images.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: install.sh [options]

  --prefix DIR          Root for tools and wrappers (default: /opt/osint)
  --dashboard-dir DIR   Dashboard destination (default: PREFIX/dashboard)
  --no-tools            Only install the dashboard and (if applicable) units
  --no-dashboard        Skip copying the dashboard tree
  --skip-systemd        Do not install or start systemd units
  --with-gev [DIR]      Clone God's Eye View (default: /opt/gods-eye-view)
  --with-artex [DIR]    Clone ARTEX upstream (default: /opt/artex-src)
  --with-session-tools  Also install GHunt, YaSeeker, XingDumper (need sessions)
  --with-ollama [MODEL] Install Ollama (127.0.0.1 only) and pull MODEL as the
                        local assistant / xAI fallback (default: qwen2.5:1.5b)
  --assistant-provider xai|ollama
                        Default assistant provider (default: xai)
  --xai-model NAME      Grok model for the xAI API (default: grok-4.20-non-reasoning)
  --xai-key-file FILE   Copy the xAI API key from FILE to /etc/opsat/xai.key (0600).
                        Alternatively set OPSAT_XAI_API_KEY in the environment.
                        Never printed, never written to the repo.
  --with-firecrawl [DIR] Self-host Firecrawl (default scraper) with Docker Compose
                        from upstream into DIR (default: /opt/firecrawl) and point
                        the dashboard at http://127.0.0.1:3002
  --firecrawl-url URL   Use an existing Firecrawl instance instead (no install)
  --no-web-terminal     Skip ttyd + tldr + man (web terminal and help in ARSENAL)
  --dashboard-venv DIR  Python venv for the backend (default: PREFIX/dashboard-venv)
  --vault DIR           Dossier vault (git repo) (default: PREFIX/dossiers)
  --fonts-from DIR      After the copy, refresh fonts from DIR (optional; the
                        repo already ships Ghost Clan, CncRedAlert and Pixelify Sans)
  --skip-packages       Do not detect or invoke a package manager
  --dry-run             Print actions, change nothing
  -h, --help            Show this help

Supported package managers: apt, dnf, yum, pacman, apk.
Python tools use pipx when available, otherwise PREFIX/venv.
Go tools (Investigo) are built with the system Go toolchain when present.
USAGE
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$SCRIPT_DIR"

PREFIX="/opt/osint"
DASHBOARD_DIR=""
WITH_TOOLS=1
WITH_DASHBOARD=1
WITH_SYSTEMD=1
WITH_GEV=0
WITH_ARTEX=0
WITH_SESSION_TOOLS=0
WITH_OLLAMA=0
OLLAMA_MODEL="qwen2.5:1.5b"
ASSIST_PROVIDER="xai"
XAI_MODEL="grok-4.20-non-reasoning"
XAI_KEY_SRC=""
XAI_KEY_DEST="/etc/opsat/xai.key"
WITH_FIRECRAWL=0
FIRECRAWL_DIR="/opt/firecrawl"
FIRECRAWL_URL=""
WITH_TERM=1
TTYD_VERSION="1.7.7"
TTYD_BIND="${TTYD_BIND:-lo}"
DASH_VENV=""
VAULT_DIR=""
GEV_DIR="/opt/gods-eye-view"
ARTEX_DIR="/opt/artex-src"
FONTS_FROM=""
SKIP_PACKAGES=0
DRY_RUN=0

# shellcheck source=scripts/lib/common.sh
source "$REPO_ROOT/scripts/lib/common.sh"
# shellcheck source=scripts/lib/dirs.sh
source "$REPO_ROOT/scripts/lib/dirs.sh"
# shellcheck source=scripts/lib/packages.sh
source "$REPO_ROOT/scripts/lib/packages.sh"
# shellcheck source=scripts/lib/dashboard.sh
source "$REPO_ROOT/scripts/lib/dashboard.sh"
# shellcheck source=scripts/lib/terminal.sh
source "$REPO_ROOT/scripts/lib/terminal.sh"
# shellcheck source=scripts/lib/tools.sh
source "$REPO_ROOT/scripts/lib/tools.sh"
# shellcheck source=scripts/lib/optional.sh
source "$REPO_ROOT/scripts/lib/optional.sh"
# shellcheck source=scripts/lib/systemd.sh
source "$REPO_ROOT/scripts/lib/systemd.sh"

# --with-gev / --with-artex may take an optional directory argument.
while [[ $# -gt 0 ]]; do
  case "$1" in
    --prefix)
      PREFIX="${2:?}"
      shift 2
      ;;
    --dashboard-dir)
      DASHBOARD_DIR="${2:?}"
      shift 2
      ;;
    --no-tools)
      WITH_TOOLS=0
      shift
      ;;
    --no-dashboard)
      WITH_DASHBOARD=0
      shift
      ;;
    --skip-systemd)
      WITH_SYSTEMD=0
      shift
      ;;
    --with-gev)
      WITH_GEV=1
      if [[ $# -ge 2 && "$2" != -* ]]; then
        GEV_DIR="$2"
        shift 2
      else
        shift
      fi
      ;;
    --with-artex)
      WITH_ARTEX=1
      if [[ $# -ge 2 && "$2" != -* ]]; then
        ARTEX_DIR="$2"
        shift 2
      else
        shift
      fi
      ;;
    --with-session-tools)
      WITH_SESSION_TOOLS=1
      shift
      ;;
    --with-ollama)
      WITH_OLLAMA=1
      if [[ $# -ge 2 && "$2" != -* ]]; then
        OLLAMA_MODEL="$2"
        shift 2
      else
        shift
      fi
      ;;
    --assistant-provider)
      ASSIST_PROVIDER="${2:?}"
      [[ "$ASSIST_PROVIDER" == xai || "$ASSIST_PROVIDER" == ollama ]] || { echo "--assistant-provider: xai or ollama" >&2; exit 2; }
      shift 2
      ;;
    --xai-model)
      XAI_MODEL="${2:?}"
      shift 2
      ;;
    --xai-key-file)
      XAI_KEY_SRC="${2:?}"
      shift 2
      ;;
    --with-firecrawl)
      WITH_FIRECRAWL=1
      if [[ $# -ge 2 && "$2" != -* ]]; then
        FIRECRAWL_DIR="$2"
        shift 2
      else
        shift
      fi
      ;;
    --firecrawl-url)
      FIRECRAWL_URL="${2:?}"
      shift 2
      ;;
    --no-web-terminal)
      WITH_TERM=0
      shift
      ;;
    --dashboard-venv)
      DASH_VENV="${2:?}"
      shift 2
      ;;
    --vault)
      VAULT_DIR="${2:?}"
      shift 2
      ;;
    --fonts-from)
      FONTS_FROM="${2:?}"
      shift 2
      ;;
    --skip-packages)
      SKIP_PACKAGES=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

opsat_apply_paths

main() {
  log "Repo: $REPO_ROOT"
  log "Prefix: $PREFIX"
  log "Dashboard: $DASHBOARD_DIR"
  [[ "$DRY_RUN" -eq 1 ]] && log "Dry-run — nothing will be changed."

  if [[ "$DRY_RUN" -eq 0 && "$(id -u)" -ne 0 ]]; then
    if [[ "$WITH_SYSTEMD" -eq 1 || "$PREFIX" == /opt/* || "$DASHBOARD_DIR" == /opt/* ]]; then
      warn "Without root, installs into /opt or /etc/systemd typically fail."
    fi
  fi

  install_system_packages
  ensure_dirs
  ensure_key_layout

  if [[ "$WITH_DASHBOARD" -eq 1 ]]; then
    install_dashboard
    install_backend
  fi

  if [[ "$WITH_OLLAMA" -eq 1 ]]; then
    install_ollama
  elif [[ "$ASSIST_PROVIDER" == xai ]] && ! have ollama; then
    warn "Without --with-ollama there is no local fallback if xAI is unavailable."
  fi

  if [[ "$WITH_DASHBOARD" -eq 1 ]]; then
    install_web_terminal
    install_firecrawl
  fi

  maybe_install_fonts_from

  if [[ "$WITH_TOOLS" -eq 1 ]]; then
    install_python_tools
    install_investigo
    write_activate
  fi

  if [[ "$WITH_SYSTEMD" -eq 1 ]]; then
    install_systemd
  fi

  if [[ "$WITH_GEV" -eq 1 ]]; then
    clone_upstream "https://github.com/bilawalsidhu/gods-eye-view.git" "$GEV_DIR" "God's Eye View"
    log "GEV was only cloned. Continue with the upstream README in $GEV_DIR (not vendored)."
  fi
  if [[ "$WITH_ARTEX" -eq 1 ]]; then
    clone_upstream "https://github.com/BaaRai/ARTEX.git" "$ARTEX_DIR" "ARTEX"
    log "ARTEX was only cloned. Native installation (binary, PostgreSQL, systemd)"
    log "is documented in the upstream README. On the existing opsat CT the running"
    log "install lives under /opt/artex — this script does not overwrite it."
  fi

  log "Done."
  log "Dashboard sources: $DASHBOARD_DIR"
  log "Tool wrappers:     $BIN_DIR  (PATH: source $BIN_DIR/activate-osint)"
  if [[ "$WITH_SYSTEMD" -eq 1 ]]; then
    log "Units: opsat-dash.service (FastAPI, 127.0.0.1:8088), opsat-status.timer, opsat-term.service (ttyd, 127.0.0.1:7681)"
    log "API docs: /api/docs · MCP: tailscale ssh root@<host> $BIN_DIR/opsat-mcp"
  fi
  log "Fonts (Ghost Clan, CncRedAlert, Pixelify Sans) ship in dashboard/fonts/."
  log "UI sounds are not in the repo; drop files into $SOUNDS_DIR at runtime."
  log "Do not run 'tailscale serve reset'; see dashboard/DEPLOY.md"
}

main
