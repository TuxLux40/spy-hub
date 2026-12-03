#!/bin/sh
# Start ttyd on all interfaces inside the compose network (not loopback).
set -eu
BIN="${OPSAT_TOOLS_BIN:-/opt/osint/bin}"
THEME='{"background":"#0b1500","foreground":"#d3e1ad","cursor":"#e6f1c8","selectionBackground":"#2a3a0c"}'
exec /usr/local/bin/ttyd -i 0.0.0.0 -p 7681 -b /term -a -W -m 3 \
  -t fontSize=14 -t rendererType=canvas -t disableLeaveAlert=true -t titleFixed=OPSAT \
  -t "theme=${THEME}" \
  "${BIN}/opsat-term"
