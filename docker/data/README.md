# Runtime data (not committed)

Create these directories next to `compose.yml` (or let Compose create them):

- `vault/` — dossier git repository
- `runs/` — tool output and the ttyd working directory
- `sounds/` — optional UI sounds (`nav`, `confirm`, `error`, `open`, `close` as `.ogg`/`.mp3`/`.wav`). Do not put copyrighted game audio in git or in images.
- `keys/` — `xai.key`, `gev.env`, later Shodan; mode 0700. Never commit.
- `state/` — dashboard settings and jobs

See `keys/README.md` and `sounds/README.md`.
