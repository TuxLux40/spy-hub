# OPSAT UI spec (GHO-33)

Status: accepted by the owner. It applies to the Android app (both themes) and the web dashboard.
The interview answers (Q1–Q58) are summarised per section below. Labels follow NAMING.md.

## HARD RULES

> **ARSENAL = CLI tools with forms ONLY. Every ARSENAL entry is a form; a tool that cannot have a form is not listed. Web-UI programs (GEV, ARTEX, any future one) live ONLY in the DASHBOARD GRID. No start/stop anywhere.**

1. **ARSENAL contains ONLY CLI tools with forms that have no UI of their own.**
   Programs with their own web UI (God's Eye View, ARTEX, and any future one) **never** appear in ARSENAL.
   They exist only as tiles in the DASHBOARD GRID.
2. **Never remove an existing feature without the owner's explicit instruction.** (Removing GEV/ARTEX and their
   start/stop from ARSENAL is such an explicit instruction, GHO-33.)
3. **Home is DASHBOARD.** Labels are fixed in NAMING.md and stay stable.
4. English UI, Splinter Cell terms and fonts. CHAOS THEORY and OPSAT CLASSIC stay visually distinct
   (CT = SC:CT menu look; Classic = SC1 OPSAT bezel/LCD). No secrets in the UI, logs or repo.
   Mutating API calls carry `X-OPSAT: 1`. nmap may scan public targets.

## Navigation

- Unfolded: rail on the left: DASHBOARD, ARSENAL, DOSSIERS, COMMS/ASSISTANT, GRAPH, TERMINAL; LIVE LOG fills the
  free rail space; SETTINGS at the bottom.
- Folded: bottom bar **DASHBOARD · ARSENAL · DOSSIERS · MORE**. MORE opens COMMS/ASSISTANT, GRAPH, TERMINAL, SETTINGS.
- Header: theme toggle icon top right (switches CHAOS THEORY ↔ OPSAT CLASSIC at once), next to link state.

## DASHBOARD

- **GRID** of web-UI tools only (GEV, ARTEX, future ones). Tile = name + icon + status dot (green running,
  red down, grey unknown). Tap = open (in-app or browser, per tile, see SETTINGS › GRID).
- No START/STOP on tiles, no restart or push on red. Services always run; the dot comes from a read-only
  status endpoint (`GET /api/v1/grid`).
- **TARGET** field with tool suggestions (type detection: IP, CIDR, domain, URL, e-mail, username, company).
  Tapping a suggestion opens that tool in ARSENAL with the target prefilled.
- **RECENT RUNS** (tap opens the run).
- **LIVE LOG** (rail widget unfolded, collapsible section folded).

## ARSENAL

- Only CLI tools with forms (hard rule 1). Grouped by phase.
- **TARGET** field at the top with tool suggestions for that target.
- Tapping a tool opens its inline form; focus goes to the target input (prefilled from the TARGET field).
- Description always visible, COMMANDS collapsed, result inline (no separate run page).

## Results

- Human-readable, ADHD-friendly.
- **Traffic light** on top: usefulness (green/yellow/red) and confidence (high/medium/low), from fixed per-tool
  rules (`assess` in runner.py), plus one summary line.
- Findings either as **coloured cards with icons** (OSINT tools) or a **compact table** (nmap, DNS, subdomains),
  chosen per tool. Weak findings are collapsed. Raw output is collapsible.
- **ANALYZE** opens a small popover in place (no page change): findings in plain words, risks/anomalies,
  next steps + tool suggestions. Tapping a suggested tool opens its form with the target prefilled.
  Rule-based content always; AI text added when the assistant is reachable (ANALYZE prompt in SETTINGS › AI).
- **ASSIGN TO CASE** and **NEW CASE FROM RESULT**.
- Runs without a case stay in RECENT RUNS. On close: ask ASSIGN or DISCARD. Kept without a case → **UNSORTED**.

## Push

- When a run finishes: notification with tool, target and one result line; tap opens the run.
- On/off in SETTINGS › NOTIFICATIONS (default on).

## DOSSIERS

- Left column, two sections: **CASES** (case titles), then **ENTITY TYPES** (Persons, Organisations, Leads).
  Tapping a type lists all entities of that type with their case. UNSORTED runs are listed too.
- **NEW CASE**: title, type, lage at creation.
- Case view tabs: **OVERVIEW** (status, lage, title editable, recent changes), **ENTITIES**, **GRAPH**
  (mini graph of the case), **TOOL RUNS**.
- ASSISTANT button in every case (opens the assistant with the case as context).
- Old entities that belong to no case are deleted only after a backup of the node data
  (e.g. a `.tgz` of the vault and state) and only after the owner has seen the list (it would currently be every entity,
  because no case exists yet).

Data model: a case is a Markdown note in `Cases/` with frontmatter `type`, `lage`, `status`.
An entity (Personen/, Organisationen/, Leads/) belongs to a case through frontmatter `case: Cases/<title>.md`.
A run belongs to a case through its meta field `case`; `unsorted: true` marks kept runs without a case.

## GRAPH

- Pick a case first, then its graph. Node tap = small popover with details + tool suggestions.
- Cross-case view: later, not now.

## Assistant (COMMS / ASSISTANT)

- Full read access to cases, entities and runs.
- It may only **propose** changes. Each proposal is shown with a button; nothing changes until the owner confirms.

## SETTINGS

- Unfolded: categories left, options right. Folded: category list, each opens a submenu.
- **SERVER**: address, connection test, logout/re-pair.
- **AI**: model, system prompt, ANALYZE prompt, answer language.
- **NOTIFICATIONS**: run-finished push on/off.
- **GRID**: per tile in-app vs browser; tile order.
- **DISPLAY**: theme, font size, animations on/off, live log size.
- Theme toggle also as a small icon top right in the header.

## Q-list check (the owner's answers, verified 2026-12-02)

- **Q1/Q2 first glance:** mostly used folded, on the go. DASHBOARD answers "is everything running?" (GRID dots,
  system meters) and "any alerts?" first, then quick launch (GRID, TARGET field, QUICK OPS).
- **Q12 TERMINAL:** a plain shell on the OSINT container, kept as a fallback (rail under GRAPH; MORE when folded).
- **RECENT RUNS** on DASHBOARD lists only runs without a case. **Q36:** old results are shown only inside their
  case, under TOOL RUNS. **Q37:** closing a run without a case asks: ASSIGN TO CASE / NEW CASE / KEEP (→ UNSORTED)
  / DISCARD.
- **Q23 push content:** title `TOOL · TARGET`, body = one result line (traffic-light line); tap opens the run.
  Only runs started from the app; nothing else pushes (Q4).
- **Q28 ANALYZE popover:** plain findings, risks, next steps + suggested tools. **No learning tip.**
- **Q20 entity types:** tapping a type lists all entities of that type, each with its case (or NO CASE).
- **Q40/Q49 GRID settings:** per tile IN-APP or BROWSER, and tile order (▲/▼).
- **SETTINGS extra categories:** KEYS and ABOUT stay (existing features), after SERVER, AI, NOTIFICATIONS, GRID,
  DISPLAY. When the server asks for a login, SETTINGS opens on SERVER so LOGIN is never hidden.
- **Kept existing features:** LIVE LOG, RECENT RUNS, QUICK OPS, TERMINAL, SAVE TO DOSSIER (collapsed under a
  result), RAW OUTPUT (collapsed), KEYS, ABOUT, run STATE line.

## Known gaps (GHO-33 first cut)

- Web dashboard has no CHAOS THEORY theme, hence no theme toggle there.
- Push only for runs started in the current app session (no server push).
- No cross-case graph; GRAPH needs a case first (web keeps "ALL" = full vault graph).
- Case OVERVIEW on Android shows status, lage, title, entity count, recent changes; the involved-entities list
  and mini graph are on the ENTITIES and GRAPH tabs, not yet repeated on OVERVIEW.
- Orphan entities (no case) are not deleted; see the dry-run list. Every existing entity is an orphan today.

## GHO-33b (the owner's review of the unfolded ARSENAL screen, 2026-12-02)

1. **ARSENAL has no TARGET box.** The TARGET field with suggestions lives on DASHBOARD only; a suggestion (DASHBOARD,
   ANALYZE, graph node) still opens the tool form with the target prefilled.
2. **Every ARSENAL entry is a form** (rule). No FORM/MANUAL badges. Forms: GHunt, YaSeeker, XingDumper (need a
   logged-in session on the node; the run says so if missing), recon-ng (recon-cli, keyless modules), and, for OWN
   targets only (`own_host` / `own_url`): wafw00f, nuclei, nikto, gobuster, ffuf, masscan (needs CAP_NET_RAW),
   sqlmap (URL with a parameter). Also: shodan (needs API key on the node), tshark (local capture), john and
   hashcat (own hashes; hashcat forces CPU and may fail without a backend). The server lists only runnable tools
   (`GET /tools`). Hard rule unchanged: no web-UI programs in ARSENAL.
3. **HISTORY is its own nav entry** right after ARSENAL (rail); folded it sits under MORE. ARSENAL has no tab bar on
   Android. The web keeps UTILITIES and APP STORE as ARSENAL tabs (existing features), only HISTORY moved out.
4. **Header:** no TERM button and no link-status text (`● TAILNET ›`); SYNC time and the ◐ theme icon stay. CLASSIC
   keeps its SETTINGS button.
5. **Header shows the real hostname:** `OPSAT // <HOSTNAME>` from `GET /api/v1/overview` → `hostname`. Never hardcoded.
6. **Run result:** no second heading (`TOOL · TARGET` + date); target and time sit in the STATE row.
7. **Nav rail:** labels about 30 % larger (game font kept); the selected item has fine CRT scanlines with a subtle,
   steady, fast brightness shimmer (low amplitude, regular). Static when DISPLAY › animations is off.
8. **No ellipsis:** text that does not fit scrolls horizontally (marquee); with animations off it wraps instead.
