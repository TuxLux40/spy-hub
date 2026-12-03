#!/bin/sh
# Start God's Eye View from the production build (vite preview + API plugins).
# In Docker the process listens on 0.0.0.0; the compose file publishes only loopback.
set -e
ROOT="${GEV_ROOT:-/opt/gods-eye-view}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-4173}"
cd "$ROOT"
if [ ! -f dist/index.html ]; then
  echo "No production build (dist/index.html missing)." >&2
  exit 1
fi
exec npm run preview -- --host "$HOST" --port "$PORT" --strictPort
