#!/bin/sh
# Wait for Postgres and write artex.env from environment if it is missing.
# Never prints the password or DSN.
set -eu
ENVFILE="${ARTEX_ENV_FILE:-/opt/artex/data/artex.env}"
HOST="${ARTEX_PG_HOST:-artex-db}"
PORT="${ARTEX_PG_PORT:-5432}"
USER="${ARTEX_PG_USER:-artex}"
DB="${ARTEX_PG_DB:-artex}"

i=0
while [ "$i" -lt 60 ]; do
  if curl -sS --max-time 1 "http://${HOST}:${PORT}/" >/dev/null 2>&1; then
    break
  fi
  # Postgres does not speak HTTP; treat "connection refused" vs "reset" via nc if present.
  if command -v bash >/dev/null 2>&1; then
    bash -c "echo >/dev/tcp/${HOST}/${PORT}" 2>/dev/null && break
  fi
  i=$((i + 1))
  sleep 1
done

if [ ! -s "$ENVFILE" ]; then
  if [ -z "${ARTEX_PG_PASSWORD:-}" ]; then
    echo "ARTEX_PG_PASSWORD is not set and $ENVFILE is missing." >&2
    echo "Put a password in docker/.env (never commit it) or mount $ENVFILE." >&2
    exit 1
  fi
  umask 077
  # DSN is written to a 0600 file; not echoed.
  printf 'ARTEX_PG_DSN=postgres://%s:%s@%s:%s/%s?sslmode=disable\n' \
    "$USER" "$ARTEX_PG_PASSWORD" "$HOST" "$PORT" "$DB" > "$ENVFILE"
  printf 'ARTEX_JWT_KEY_DIR=%s\n' "${ARTEX_JWT_KEY_DIR:-/opt/artex/keys}" >> "$ENVFILE"
  printf 'ARTEX_SKILL_DIR=%s\n' "${ARTEX_SKILL_DIR:-/opt/artex/skills}" >> "$ENVFILE"
fi

set -a
# shellcheck disable=SC1090
. "$ENVFILE"
set +a
# Drop the password from the environment after loading the file.
unset ARTEX_PG_PASSWORD || true

exec /opt/artex/artex -addr 0.0.0.0:8787 -proxy 127.0.0.1:8788
