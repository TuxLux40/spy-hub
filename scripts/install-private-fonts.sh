#!/usr/bin/env bash
# Copy the OPSAT display fonts from a local directory into dashboard/fonts/.
# The repo already ships these files; this script is for refreshing them.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: install-private-fonts.sh --from DIR [--dest DIR]

  --from DIR   A directory that contains Ghost Clan / cnc.ttf files.
  --dest DIR   Target fonts directory (default: <repo>/dashboard/fonts)

Looks for Ghost Clan Regular/Condensed and cnc.ttf (or CncRedAlert.*) under
DIR, including common paths:

  reference/fonts/ghost-clan/
  reference/fonts/
  reference/
  fonts/

TTF is enough; WOFF2 is copied when present. If only TTF is found and the
'woff2' CLI exists, a WOFF2 companion is generated.
USAGE
}

FROM=""
DEST=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --from)
      FROM="${2:?}"
      shift 2
      ;;
    --dest)
      DEST="${2:?}"
      shift 2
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

if [[ -z "$FROM" ]]; then
  usage >&2
  exit 2
fi
if [[ ! -d "$FROM" ]]; then
  echo "Source does not exist: $FROM" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DEST="${DEST:-$REPO_ROOT/dashboard/fonts}"
mkdir -p "$DEST"

# Collect candidate files (regular files only).
mapfile -t CANDIDATES < <(find "$FROM" -type f \( \
  -iname '*ghost*clan*' -o \
  -iname 'cnc.ttf' -o \
  -iname 'cnc.woff2' -o \
  -iname '*cncredalert*' -o \
  -iname '*cnc*red*alert*' \
  \) 2>/dev/null || true)

if [[ ${#CANDIDATES[@]} -eq 0 ]]; then
  echo "No Ghost Clan or cnc font files found under $FROM." >&2
  exit 1
fi

copied=0

copy_as() {
  local src="$1" name="$2"
  local dest="$DEST/$name"
  if [[ -e "$dest" ]] && cmp -s "$src" "$dest"; then
    echo "unchanged: $name"
    return
  fi
  cp -f "$src" "$dest"
  echo "copied: $name  <-  $src"
  copied=$((copied + 1))
}

maybe_woff2() {
  local ttf="$1" woff="$2"
  if [[ -e "$DEST/$woff" ]]; then
    return
  fi
  if command -v woff2_compress >/dev/null 2>&1; then
    # woff2_compress writes next to the ttf; copy first if needed.
    local tmp
    tmp="$(mktemp -d)"
    cp "$DEST/$ttf" "$tmp/$ttf"
    if woff2_compress "$tmp/$ttf" >/dev/null 2>&1 && [[ -f "$tmp/$woff" ]]; then
      cp "$tmp/$woff" "$DEST/$woff"
      echo "generated: $woff"
      copied=$((copied + 1))
    fi
    rm -rf "$tmp"
  fi
}

# Prefer more specific paths by sorting shorter relative paths last, but
# simply iterate and let later equal names overwrite — we log each copy.
for f in "${CANDIDATES[@]}"; do
  base="$(basename "$f")"
  lower="$(printf '%s' "$base" | tr '[:upper:]' '[:lower:]')"
  case "$lower" in
    *ghost*clan*condensed*.woff2) copy_as "$f" "GhostClan-Condensed.woff2" ;;
    *ghost*clan*condensed*.ttf)   copy_as "$f" "GhostClan-Condensed.ttf" ;;
    *ghost*clan*condensed*.otf)   copy_as "$f" "GhostClan-Condensed.ttf" ;;
    *ghost*clan*regular*.woff2) copy_as "$f" "GhostClan-Regular.woff2" ;;
    *ghost*clan*regular*.ttf)   copy_as "$f" "GhostClan-Regular.ttf" ;;
    *ghost*clan*.woff2)
      # Unqualified "Ghost Clan" → Regular unless condensed already matched.
      if [[ "$lower" == *condensed* ]]; then
        copy_as "$f" "GhostClan-Condensed.woff2"
      else
        copy_as "$f" "GhostClan-Regular.woff2"
      fi
      ;;
    *ghost*clan*.ttf|*ghost*clan*.otf)
      if [[ "$lower" == *condensed* ]]; then
        copy_as "$f" "GhostClan-Condensed.ttf"
      else
        copy_as "$f" "GhostClan-Regular.ttf"
      fi
      ;;
    cnc.woff2|*cncredalert*.woff2) copy_as "$f" "CncRedAlert.woff2" ;;
    cnc.ttf|*cncredalert*.ttf)     copy_as "$f" "CncRedAlert.ttf" ;;
    *)
      echo "skipped (unknown pattern): $f"
      ;;
  esac
done

maybe_woff2 "GhostClan-Regular.ttf" "GhostClan-Regular.woff2"
maybe_woff2 "GhostClan-Condensed.ttf" "GhostClan-Condensed.woff2"
maybe_woff2 "CncRedAlert.ttf" "CncRedAlert.woff2"

echo "Destination: $DEST"
if [[ ! -f "$DEST/GhostClan-Regular.ttf" && ! -f "$DEST/GhostClan-Regular.woff2" ]]; then
  echo "Note: Ghost Clan Regular is still missing." >&2
fi
if [[ ! -f "$DEST/CncRedAlert.ttf" && ! -f "$DEST/CncRedAlert.woff2" ]]; then
  echo "Note: CncRedAlert / cnc.ttf is still missing." >&2
fi
echo "Done ($copied new or changed files). In this private repo the fonts are versioned."
