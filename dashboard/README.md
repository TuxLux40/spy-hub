# OPSAT // OSINT NODE

Dashboard, REST API and MCP server for an OPSAT OSINT node (LXC, VM or
Docker), in an olive LCD look inspired by the Splinter Cell OPSAT.

- Left nav: DASHBOARD, ARSENAL, HISTORY, FLIPPER, DOSSIERS, ASSISTANT, SETTINGS. Labels are fixed in NAMING.md.
- Context tabs at the top (for example DOSSIERS: PERSONS / ORGANISATIONS / LEADS / GRAPH).
- Backend: FastAPI under `server/opsatd` (127.0.0.1:8088 only, Tailscale Serve on 443).
- Assistant: Grok via the xAI API (default `grok-4.20-non-reasoning`), local
  Ollama model `qwen2.5:1.5b` as fallback, switchable under SETTINGS > AI MODEL
  (system prompt too). Key `/`, selected text → EXPLAIN / SUMMARISE.
  Privacy: with provider xAI the question, selected text and dossier context go to api.x.ai.
- Dossiers: vault `/opt/osint/dossiers`, every save is a git commit.
  Knowledge graph from `[[wikilinks]]` and typed `relations` in the frontmatter.
- API docs: `/api/docs`. MCP: `tailscale ssh root@<node> /opt/osint/bin/opsat-mcp`.

Pixelify Sans (SIL OFL 1.1), Ghost Clan and CncRedAlert ship in
[fonts/](fonts/README.md).

Installation, LXC helper and Compose stack: [README at the repo root](../README.md).
Deployment: [DEPLOY.md](DEPLOY.md). Design: [DESIGN.md](DESIGN.md).
