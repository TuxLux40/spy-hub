# OPSAT overlay for God's Eye View

Kept next to the Compose stack, not inside the upstream GEV git tree, so
a rebuild can clone `origin/main`, apply `patches/perf.patch` (production
preview settings + Performance render mode), and start `opsat-preview.sh`.

On a native LXC the same files live under `/var/lib/gev/opsat` and are
re-applied by the daily app-update hook. This copy is for container builds.

`opsat-preview.sh` listens on `0.0.0.0` inside the compose network; publish
only `127.0.0.1:4173` on the host. Provider keys come from a mounted
`/data/keys/gev.env` — never from the image.
