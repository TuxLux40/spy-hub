# Feature Specification: Tool runs for GUI-less CLI tools

**Feature**: `001-tool-runs` · **Created**: 2026-12-01 · **Status**: Implemented (v8)
**Input**: Owner request: every installed tool gets an entry by OSINT phase with a detail page; CLI
tools without a GUI get a form, a run history and "save to dossier"; web UIs only an OPEN link.

## User scenarios

1. **Browse tools.** Under ARSENAL › TOOLS I see every tool installed on the node, grouped by
   phase (People, Social, Domains, Network, Images, Other) plus the web UIs. Every entry is
   clickable.
2. **Tool detail.** A tool page shows a short description, docs link, usage, installed version
   and (for GUI-less CLI tools with a form) a START form with fields that fit the tool
   (e-mail for holehe, username for Sherlock/Maigret, domain for theHarvester/subfinder, …).
   Web UIs show their address and an OPEN button, nothing else.
3. **Run.** START runs the tool on the node; I see live output and, when it ends, a parsed
   table where easy or clean raw output. No terminal needed.
4. **History.** Every run is kept and listed under ARSENAL › HISTORY.
5. **Save.** A finished run can be appended to an existing dossier (git commit in the vault).

## Requirements

- FR-1 Tools come from `tools/manifest.json` (phase, description, docs, usage, version
  source, inputs, argv template, timeout, parser). Only installed binaries are listed.
- FR-2 Forms only for GUI-less CLI tools that are public OSINT. Tools that need a third-party
  login, active scanners, exploitation and cracking tools are listed with the reason and
  stay manual (HELP / TERMINAL).
- FR-3 Inputs are validated by type (username, email, domain, domain_or_ip, company,
  public_target, choice, int, file). Network targets must resolve to public addresses.
- FR-4 Runs use a fixed argv (no shell) in a transient systemd unit as `osintterm`, with
  `RuntimeMaxSec`, memory/CPU limits, `ProtectSystem=strict`, own work dir; max. 3 parallel.
- FR-5 Run meta, log and parsed result are stored under `/var/lib/opsat/runs`, work files
  under `/var/lib/opsat-runs/<run>`.
- FR-6 API for the web UI and the Android app: `GET /api/v1/tools`, `GET /api/v1/tools/{id}`,
  `POST /api/v1/tools/{id}/run`, `GET /api/v1/runs`, `GET /api/v1/runs/{id}`,
  `POST /api/v1/runs/{id}/save` (documented in `docs/TOOLS-API.md`).

## Non-goals

- No scheduling, chaining, correlation or reporting beyond "append to dossier".
- No re-implementation of SpiderFoot, ARTEX or GEV features.
- No new dossier creation from a run (append to an existing dossier only).

## Success criteria

- Every installed tool is listed and has a detail page.
- Every form tool can be started with a harmless self-target and shows a result.
- Runs appear in the history and can be saved to a dossier.
