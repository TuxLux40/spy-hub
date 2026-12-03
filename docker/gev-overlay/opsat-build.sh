#!/bin/sh
# Production SPA + MCP panel. Used by the daily app-update hook and for manual rebuilds.
set -e
cd /opt/gods-eye-view
export HOME=/var/lib/gev PUPPETEER_SKIP_DOWNLOAD=1 NODE_OPTIONS=--max-old-space-size=2048
npm run build
npm run build:panel
echo OPSAT_BUILD_OK
