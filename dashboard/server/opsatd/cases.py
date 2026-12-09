"""GHO-33 cases: a case is a note in Cases/ (frontmatter type, lage, status, title).

The markdown body (`# title`, `## Overview`, `## Notes`) is read with the note and, when
edited, saved through the same vault write as other notes (etag, review reset, git commit).
Entities in Personen/Organisationen/Leads belong to a case through frontmatter
`case: Cases/<file>.md`. That link is not stored in the case body.
"""
from __future__ import annotations

import datetime as dt
import re

from . import config, vault
from .util import atomic_write

FOLDER = "Cases"
TYPES = ("person", "organisation", "lead", "other")
LAGES = ("aktiv", "ruhend", "geschlossen", "archiviert")
ENTITY_TYPES = {"personen": "Persons", "organisationen": "Organisations", "leads": "Leads"}
_FM = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def _root():
    return config.VAULT / FOLDER


def _set_fm(text: str, **kv) -> str:
    """Set top-level scalar frontmatter keys (creates the block when missing)."""
    m = _FM.match(text)
    lines = m.group(1).split("\n") if m else []
    body = text[m.end():] if m else text
    for k, v in kv.items():
        val = f'"{v}"' if v and re.search(r"[:#]", str(v)) else str(v)
        hit = [i for i, ln in enumerate(lines) if re.match(rf"^{re.escape(k)}:\s*", ln)]
        if v is None:
            lines = [ln for i, ln in enumerate(lines) if i not in hit]
        elif hit:
            lines[hit[0]] = f"{k}: {val}"
        else:
            lines.append(f"{k}: {val}")
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def _body_of(text: str) -> str:
    m = _FM.match(text)
    return text[m.end():] if m else text


def _replace_body(text: str, body: str) -> str:
    """Swap the markdown after the frontmatter. `body` is stored as given (newlines normalised)."""
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    m = _FM.match(text)
    if not m:
        return body
    return text[:m.end()] + body


def _write(path, text: str) -> None:
    vault.ensure_parent(path)
    atomic_write(path, text, mode=0o600, uid=0, gid=0)


def list_cases() -> list[dict]:
    d = _root()
    out = []
    if d.is_dir():
        for p in sorted(d.glob("*.md"), key=lambda x: x.name.lower()):
            meta, body = vault.parse_frontmatter(p.read_text("utf-8", errors="replace"))
            out.append({"path": f"{FOLDER}/{p.name}", "title": str(meta.get("title") or p.stem),
                        "type": str(meta.get("type") or "other"), "lage": str(meta.get("lage") or "aktiv"),
                        "status": str(meta.get("status") or "draft"),
                        "mtime": dt.datetime.fromtimestamp(p.stat().st_mtime).astimezone().isoformat(timespec="seconds")})
    return out


def _check_case(rel: str):
    if not rel.startswith(f"{FOLDER}/") or not rel.endswith(".md") or "/" in rel[len(FOLDER) + 1:] or ".." in rel:
        raise vault.VaultError("Not a case", 400)
    p = config.VAULT / rel
    if not p.exists():
        raise vault.VaultError("Case not found", 404)
    return p


def create(title: str, type_: str, lage: str) -> dict:
    title = (title or "").strip()
    if not vault._NAME_RE.match(title) or title.startswith("."):
        raise vault.VaultError("Invalid title (no / \\ : * ? \" < > |)")
    if type_ not in TYPES:
        raise vault.VaultError("Unknown case type")
    if lage not in LAGES:
        raise vault.VaultError("Unknown lage")
    rel = f"{FOLDER}/{title}.md"
    p = config.VAULT / rel
    if p.exists():
        raise vault.VaultError("A case with this title already exists", 409)
    today = dt.date.today().isoformat()
    text = (f"---\ntitle: {title}\ntype: {type_}\nlage: {lage}\nstatus: draft\ncreated: {today}\n---\n"
            f"# {title}\n\n## Overview\n\n## Notes\n")
    with vault._lock:
        _write(p, text)
        head = vault._commit(rel, f"OPSAT: case {rel} created")
    return {"path": rel, "title": title, "type": type_, "lage": lage, "status": "draft", "commit": head}


def update(rel: str, title: str | None = None, lage: str | None = None, status: str | None = None,
           body: str | None = None, base_etag: str | None = None, message: str | None = None) -> dict:
    """Update frontmatter and, when `body` is given, the markdown after it.

    A body save goes through `vault.update` (etag, review reset, backup, one git commit),
    the same write other notes use. Omitting `body` leaves the text in place.
    """
    _check_case(rel)
    if lage is not None and lage not in LAGES:
        raise vault.VaultError("Unknown lage")
    if status is not None and status not in ("draft", "reviewed"):
        raise vault.VaultError("Unknown status")
    if title is not None and not re.match(r"^[^\x00-\x1f\"]{1,120}$", title.strip()):
        raise vault.VaultError("Invalid title")
    kv = {k: v for k, v in (("title", title.strip() if title else None), ("lage", lage), ("status", status)) if v}
    if body is None:
        with vault._lock:
            p = _check_case(rel)
            text = _set_fm(p.read_text("utf-8"), **kv)
            _write(p, text)
            head = vault._commit(rel, f"OPSAT: case {rel} updated ({', '.join(kv)})")
        return {**next(c for c in list_cases() if c["path"] == rel), "commit": head, "etag": vault.etag(text)}
    current = _check_case(rel).read_text("utf-8", errors="replace")
    if base_etag and base_etag != vault.etag(current):
        raise vault.VaultError("The dossier was changed in the meantime. Reload.", 409)
    merged = _replace_body(_set_fm(current, **kv), body)
    saved = vault.update(rel, merged, vault.etag(current), message)
    info = next(c for c in list_cases() if c["path"] == rel)
    stored = _body_of(_check_case(rel).read_text("utf-8", errors="replace"))
    return {**info, "commit": saved["commit"], "etag": saved["etag"], "changed": saved["changed"], "body": stored}


def entities(case: str | None = None, group: str | None = None) -> list[dict]:
    out = []
    for key, label in ENTITY_TYPES.items():
        if group and key != group:
            continue
        for it in vault.list_group(key):
            meta, _ = vault.parse_frontmatter((config.VAULT / it["path"]).read_text("utf-8", errors="replace"))
            c = str(meta.get("case") or "")
            if case and c != case:
                continue
            out.append({**it, "group": key, "type": label, "case": c or None})
    return out


def assign_entity(path: str, case: str | None) -> dict:
    if case:
        _check_case(case)
    p = vault.safe_path(path, dirs=set(config.GROUPS.values()), exts={".md"})
    with vault._lock:
        text = _set_fm(p.read_text("utf-8"), case=case)
        _write(p, text)
        head = vault._commit(path, f"OPSAT: {path} assigned to {case or 'no case'}")
    return {"path": path, "case": case, "commit": head}


def orphans() -> list[dict]:
    """Entities that belong to no case (dry run; deletion needs the user's OK after a data backup)."""
    return [e for e in entities() if not e["case"]]


def subgraph(g: dict, case: str) -> dict:
    """Case node (if in the graph) + its entities + direct links between them."""
    ids = {e["path"].split("/")[-1][:-3] for e in entities(case)}
    nodes = [n for n in g["nodes"] if n["id"] in ids]
    return {**g, "nodes": nodes, "edges": [e for e in g["edges"] if e["source"] in ids and e["target"] in ids], "case": case}
