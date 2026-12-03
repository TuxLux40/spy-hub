# OPSAT tools API (for the web UI and the Android app)

Base: `https://<host>/api/v1` (for example the node's tailnet name, or a public entry behind
your auth proxy). No login of its own; state-changing calls (POST) need the header `X-OPSAT: 1`
and, if an `Origin` header is sent, it must match the host. JSON in, JSON out. Times are ISO 8601
with offset (node local time). OpenAPI: `/api/v1/openapi.json` (tag `runs`).

Source of truth for tools: `tools/manifest.json` (phase, description, docs, usage, version
source, inputs, argv template, timeout, parser). Only installed binaries are returned.
Forms exist only for GUI-less CLI tools; web UIs are listed with their address only.

## GET /tools

```json
{
  "schema": 1,
  "phases": [{"id": "people", "label": "People", "desc": "…"}, …],
  "tools": [{
    "id": "sherlock", "name": "Sherlock", "bin": "sherlock", "phase": "social", "kind": "cli",
    "desc": "…", "docs": "https://…", "usage": "sherlock <username>", "version": "0.16.2",
    "runnable": true, "reason": null, "parsed": true, "timeout": 600,
    "inputs": [{"name": "username", "label": "Username", "type": "username", "required": true, "placeholder": "exampleuser"}]
  }, …],
  "web": [{"id": "gev", "title": "God's Eye View", "subtitle": "…", "href": "https://…:4173/", "kind": "web", …}]
}
```

`runnable: false` tools carry a `reason` (third-party login, active scanning, no API key, …)
and no inputs. `version` may be `null` until the background version scan has finished.

Input types: `username` (`[A-Za-z0-9][A-Za-z0-9._-]{0,39}`), `email`, `email_or_username`,
`domain` (lowercase FQDN), `domain_or_ip`, `company` (2–80 chars, letters, digits, `.,&'()/+-`),
`public_target` (host, IP or http(s) URL that resolves only to public addresses), `own_host` (scan target: hostname, IPv4/IPv6, or a small CIDR — IPv4 /24 or smaller, IPv6 /120 or smaller; public and private; flags and shell metacharacters are rejected), `ports` (e.g. `22,80,1000-2000`, 1–65535), `int`
(`min`/`max`), `choice` (`options: [{value, label}]`, `default`), `file` (upload).

## GET /tools/{id}

Same object as in the list plus `recent` (last 8 runs of this tool). For a web UI id
(`gev`, `artex`, store web apps) the web entry is returned (`kind: "web"`).

## POST /tools/{id}/run

```json
{"inputs": {"username": "exampleuser"}}
```

File tools (`exiftool`): add `"file": {"filename": "photo.jpg", "data_b64": "<base64>"}` (max. 25 MB).
Returns the run object (see below) with `state: "running"`.
Errors: `400` invalid input, `404` unknown/not installed tool, `409` tool has no form,
`429` three runs already active, `503` run user missing.

## GET /runs?limit=50&tool=sherlock

History, newest first: `[{id, tool, name, phase, target, started, finished, rc, rows, running, state}]`.
`state`: `running`, `done`, `failed` (exit code ≠ 0), `timeout`, `killed`.

## GET /runs/{id}

```json
{
  "id": "r20261201-140456-f0b4", "tool": "sherlock", "name": "Sherlock", "target": "example",
  "inputs": {"username": "example"}, "started": "2026-12-01T14:04:56+01:00", "timeout": 600,
  "command": ["/opt/osint/bin/sherlock --print-found … -- example"],
  "running": false, "rc": 0, "state": "done", "rows": 146,
  "output": "cleaned output (ANSI and progress bars removed, last 150 kB)", "truncated": false,
  "result": {"summary": "146 profiles found …",
             "sections": [{"title": "PROFILES", "columns": ["Platform", "URL"], "rows": [["GitHub", "https://…"]]}]}
}
```

Poll every 1–2 s while `running`. `result` is present once the run ended; `sections` is empty
for raw-output tools (show `output`). Sections are capped at 2000 rows (`total` holds the full count).

## POST /runs/{id}/save

```json
{"path": "Personen/Max Mustermann.md"}
```

Appends the result (tables as Markdown, raw output for raw tools) to an existing dossier and
commits it in the vault. Returns `{path, etag, commit, changed}`. Dossier paths come from
`GET /dossiers/all`. `409` while the run is still running.

## How runs are executed

Fixed argv from the manifest, inputs substituted as single arguments (no shell), binary
resolved from the node's tool paths. Transient unit `opsat-run-<id>` as user `osintterm` with
`RuntimeMaxSec`, `MemoryMax=1536M`, `CPUQuota=150%`, `NoNewPrivileges`, `PrivateTmp`,
`ProtectSystem=strict`; work dir `/var/lib/opsat-runs/<id>`, meta/log/result in
`/var/lib/opsat/runs/`. At most three runs in parallel.

## Guidance fields (2.0.9)

Manifest entries may carry `when` (when to use the tool) and `results` (what the results mean); `/tools` and `/tools/{id}` return them.
A choice option may carry `argv_ports` (flag used instead of `argv` when the `ports` input is set) and the argv template may contain
`{@ports}`, which expands to `-p <ports>` only when the input is given. nmap is runnable with target (`own_host`: public or private host, IP, or small CIDR), profile
(quick / default / service versions) and optional ports; it connects with `-sT -Pn --open` and lists only open ports.
