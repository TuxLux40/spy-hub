#!/bin/bash
# Apply the OPSAT GEV performance overlay onto a clean origin/main checkout.
# New and edited source files only; systemd unit and start scripts live here,
# not in the upstream tree, so daily ff-only merges keep working.
set -euo pipefail
ROOT=/opt/gods-eye-view
HERE=$(cd "$(dirname "$0")" && pwd)
PATCH="$HERE/patches/perf.patch"

cd "$ROOT"
if [[ ! -f $PATCH ]]; then
  echo "apply-overlay: missing $PATCH" >&2
  exit 1
fi

already() {
  [[ -f src/viewRenderQuality.js ]] && \
    grep -q 'previewOptimizePlugin' build/vite.js && \
    grep -q 'createViewRenderQuality' src/app/controls.js && \
    grep -q 'publishRenderQuality' src/ui/stores/display.js && \
    grep -q 'render-quality-group' src/ui/views/panels/DisplayPanel.vue
}

if git apply --check "$PATCH" >/dev/null 2>&1; then
  git apply --whitespace=nowarn "$PATCH"
  echo "apply-overlay: applied $PATCH"
elif already; then
  echo "apply-overlay: already present, leaving tree as-is"
else
  echo "apply-overlay: $PATCH does not apply to $(git rev-parse --short HEAD)" >&2
  git apply --check "$PATCH" 2>&1 | tail -20 >&2 || true
  exit 1
fi
