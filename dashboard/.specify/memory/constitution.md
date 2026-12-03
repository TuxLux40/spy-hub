# OPSAT Dashboard Constitution

Spec Kit constitution for the OPSAT dashboard (`/opt/osint/dashboard` on the node).
Every spec under `specs/` must respect these principles.

## Purpose

OPSAT is a **lightweight dashboard and launcher for the OPSAT OSINT node**: node status,
services and web UIs, the dossier vault, a small assistant and simple forms for the
command-line tools installed on the node.

## Non-goals

- OPSAT is **not** an OSINT platform and **not** a pentest platform.
- It does not duplicate SpiderFoot, ARTEX, God's Eye View or other tools that have their
  own web UI; those are launched (OPEN link), not re-implemented.
- No scan orchestration, scheduling, correlation engines, multi-tool pipelines, reporting
  suites or user management.

## Principles

1. **Lean.** Prefer a small change to the existing pages over a new subsystem. No new
   framework, no build step, no extra services when the FastAPI app can do it.
2. **Launcher first.** Tools with a web UI get a detail page with an OPEN link only.
   Input forms, run history and "save to dossier" exist **only for GUI-less CLI tools**.
3. **Data-driven.** Tool descriptions, phases, inputs and argv templates live in
   `tools/manifest.json`, so the web UI and the Android app use the same API.
4. **Safe by construction.** Tools run from fixed argv templates without a shell, with
   validated inputs, as the unprivileged `osintterm` user, with timeouts and resource
   limits. No arbitrary commands. Secrets are never returned or logged.
5. **Public OSINT only.** No tools that log into third-party accounts, no active scanning,
   exploitation or password cracking from forms (those stay manual in the terminal).
6. **Access stays outside.** Tailnet or an auth proxy in front; the app adds no login of its own,
   state-changing API calls need `X-OPSAT: 1`.
7. **Readable everywhere.** English UI, Splinter Cell style, works on phone and Fold,
   versioned assets and `no-store` for the shell so updates arrive immediately.

## Governance

Changes to these principles are made in this file and noted in the commit message.
Version: 1.0.0 · Ratified: 2026-12-01
