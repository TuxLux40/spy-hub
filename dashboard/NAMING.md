# Canonical screen names

These labels are stable. Do not rename the home screen (or any of these entries)
between iterations. The Android app uses the same list (see the app's NAMING.md).

| Label | Where it appears | Implementation notes |
|---|---|---|
| **DASHBOARD** | Home / start screen: left nav slot, lage tab, page lead | View id may stay `lage`. Never STATUS, OVERVIEW, SITUATION, or MAIN MENU as the home name. |
| **ARSENAL** | Tools catalogue | |
| **DOSSIERS** | Vault | |
| **ASSISTANT** | Chat | The Android CHAOS THEORY theme uses **COMMS** for the same screen. |
| **SETTINGS** | Uplink, display, keys | Never SETUP. **ARTEX SETUP TOKEN** is an ARTEX setting, not this screen. |
| **TERMINAL** | Web terminal launcher and overlay | |
| **GRAPH** | Relationship graph (Android top-level nav; web may keep it under a slot) | |

## Not screen names

- **STATUS** in the footer `#status-line` is a telemetry line (clock / node health), not the home screen.
- **OVERVIEW** as a dossier Markdown section heading is a document section, not the app home screen.

## GHO-33 labels

| Label | Meaning | Notes |
|---|---|---|
| **MORE** | 4th folded bottom tab | Opens COMMS/ASSISTANT, GRAPH, TERMINAL, SETTINGS. Folded bar = DASHBOARD · ARSENAL · DOSSIERS · MORE (both themes). |
| **GRID** | DASHBOARD tiles for web-UI tools | Name + icon + status dot only. Never START/STOP. GEV/ARTEX live here, never in ARSENAL. |
| **TARGET** | Target field (`TARGET:`) | On DASHBOARD and at the top of ARSENAL; drives tool suggestions. |
| **CASES** / **ENTITY TYPES** | The two sections of the DOSSIERS left column | Cases on top, entity types below. |
| **UNSORTED** | Runs kept without a case | Shown in DOSSIERS. |
| **OVERVIEW · ENTITIES · GRAPH · TOOL RUNS** | Case tabs | OVERVIEW here is a case tab, not the home screen. |
| **ANALYZE** | Button on a result | Opens a small popover in place (findings, risks, next steps, tools). |
| **ASSIGN TO CASE** / **NEW CASE FROM RESULT** | Result buttons | |
| **USEFUL · MAYBE · NOT USEFUL** | Traffic-light words (green/yellow/red) | Plus confidence HIGH/MEDIUM/LOW. |
| **SERVER · AI · NOTIFICATIONS · GRID · DISPLAY · KEYS · ABOUT** | SETTINGS categories | SERVER replaces the old UPLINK label. |
| **◐** | Theme toggle | Small icon top right in the header. |
| **HISTORY** | Own nav entry after ARSENAL (GHO-33b) | Every run kept on the node. Folded: under MORE. Not an ARSENAL tab any more. |
| **FLIPPER** | Own nav entry after HISTORY | Status and structured remote tools via the Android proxy. No live screen. Tabs: STATUS / TOOLS / CONSOLE. |
| **OPSAT // <HOSTNAME>** | Header title | Real hostname from `/overview`, upper case. |
