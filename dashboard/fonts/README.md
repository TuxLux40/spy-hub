# Fonts

## Pixelify Sans (SIL OFL 1.1) — in the repo

Files: `PixelifySans-*.woff2`, licence `OFL-PixelifySans.txt`.

Used as a fallback, especially for glyphs the other faces lack (for
example ß in `cnc.ttf`). The dashboard also runs entirely on Pixelify
Sans if the other files are missing.

## Ghost Clan and C&C Red Alert

Ghost Clan (Iconian Fonts, Daniel Zadorozny) is free for personal,
non-commercial use. `cnc.ttf` (C&C Red Alert [INET], author N3tRunn3r)
has no clear redistribution licence. Both are shipped in this
repository and in the dashboard image.

Files:

- `GhostClan-Regular.ttf` / `.woff2`
- `GhostClan-Condensed.ttf` / `.woff2`
- `CncRedAlert.ttf` / `.woff2` (`cnc.ttf` is expected under this name)
- `GhostClan-Iconian-license.txt`

`@font-face` rules in `css/opsat.css` already point at these filenames.
WOFF2 is optional; TTF is enough. To refresh the files from a local
font directory:

```bash
./scripts/install-private-fonts.sh --from /path/to/fonts
```
