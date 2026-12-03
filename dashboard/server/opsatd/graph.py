"""Knowledge graph from the vault: [[wikilinks]] and typed frontmatter relations.

relations formats accepted in frontmatter:
  relations:
    - type: kennt
      target: "[[Name]]"
    - {type: arbeitet_bei, target: "[[Firma]]", note: "2019–2021"}
    - quelle: "[[Statement Source]]"
"""
from __future__ import annotations

import re
import threading
from collections import deque

from . import config, vault

FOLDER_TYPE = {"Personen": "person", "Organisationen": "organisation", "Leads": "lead",
               "Quellen": "quelle", "Medien": "medien"}
TAG_TYPE = {"typ/person": "person", "typ/organisation": "organisation", "typ/lead": "lead",
            "typ/quelle": "quelle", "typ/medien": "medien"}
WIKI = re.compile(r"!?\[\[([^\]|#^]+)(?:[#^][^\]|]*)?(?:\|[^\]]*)?\]\]")
_lock = threading.Lock()
_cache: dict = {"sig": None, "graph": None}


def _rel_type(s: str) -> str:
    s = re.sub(r"[^\wäöüß-]+", "_", (s or "").strip().lower()).strip("_")
    return s[:40] or "bezug"


def _target(s: str) -> str | None:
    m = WIKI.search(s or "")
    if m:
        return m.group(1).strip()
    s = (s or "").strip().strip("\"'")
    return s or None


def parse_relations(text: str) -> list[dict]:
    if not text.startswith("---\n"):
        return []
    end = text.find("\n---", 4)
    if end < 0:
        return []
    lines = text[4:end].splitlines()
    out, cur, inside = [], None, False
    for line in lines:
        if re.match(r"^relations:\s*(\[\])?\s*$", line):
            inside = True
            continue
        if inside and line and not line.startswith((" ", "\t", "-")):
            break
        if not inside or not line.strip() or line.strip().startswith("#"):
            continue
        s = line.strip()
        if s.startswith("- "):
            if cur:
                out.append(cur)
            cur = {}
            s = s[2:].strip()
            if s.startswith("{") and s.endswith("}"):
                for part in re.findall(r"(\w+)\s*:\s*(\"[^\"]*\"|'[^']*'|[^,}]+)", s):
                    cur[part[0]] = part[1].strip().strip("\"'")
                continue
        m = re.match(r"^(\w[\wäöüß-]*)\s*:\s*(.*)$", s)
        if m and cur is not None:
            cur[m.group(1)] = m.group(2).strip().strip("\"'")
    if cur:
        out.append(cur)
    rels = []
    for r in out:
        if "target" in r:
            t, typ = _target(r["target"]), r.get("type") or r.get("typ") or "bezug"
        elif len(r) >= 1:
            typ, val = next(iter(r.items()))
            t = _target(val)
        else:
            continue
        if t:
            rels.append({"type": _rel_type(typ), "target": t, "note": r.get("note", "")})
    return rels


def _files():
    root = config.VAULT
    for folder in FOLDER_TYPE:
        d = root / folder
        if d.is_dir():
            for p in d.glob("*.md"):
                if not p.is_symlink():
                    yield folder, p


def _signature():
    return tuple(sorted((str(p), p.stat().st_mtime_ns) for _, p in _files()))


def build() -> dict:
    sig = _signature()
    with _lock:
        if _cache["sig"] == sig:
            return _cache["graph"]
        nodes: dict[str, dict] = {}
        texts = {}
        for folder, p in _files():
            text = p.read_text("utf-8", errors="replace")
            meta, body = vault.parse_frontmatter(text)
            tags = meta.get("tags") if isinstance(meta.get("tags"), list) else []
            ntype = next((TAG_TYPE[t] for t in tags if t in TAG_TYPE), None) or FOLDER_TYPE[folder]
            if isinstance(meta.get("typ") or meta.get("type"), str) and (meta.get("typ") or meta.get("type")):
                ntype = (meta.get("typ") or meta.get("type")).lower()
            m = re.search(r"^#\s+(.+)$", body, re.M)
            nodes[p.stem] = {"id": p.stem, "label": m.group(1).strip() if m else p.stem, "type": ntype,
                             "path": f"{folder}/{p.name}", "codename": meta.get("codename") or "",
                             "status": meta.get("status") or "", "confidence": meta.get("confidence") or ""}
            texts[p.stem] = text
        lower = {k.lower(): k for k in nodes}
        edges, seen = [], set()

        def resolve(name: str) -> str:
            name = name.split("/")[-1]
            name = re.sub(r"\.md$", "", name)
            if name in nodes:
                return name
            if name.lower() in lower:
                return lower[name.lower()]
            if not re.search(r"\.(png|jpe?g|gif|webp|svg|pdf)$", name, re.I):
                nodes.setdefault(name, {"id": name, "label": name, "type": "offen", "path": None,
                                        "codename": "", "status": "", "confidence": ""})
                return name
            nodes.setdefault(name, {"id": name, "label": name, "type": "datei",
                                    "path": f"Medien/{name}", "codename": "", "status": "", "confidence": ""})
            return name

        for src, text in texts.items():
            for r in parse_relations(text):
                tgt = resolve(r["target"])
                key = (src, tgt, r["type"])
                if tgt != src and key not in seen:
                    seen.add(key)
                    edges.append({"source": src, "target": tgt, "type": r["type"], "typed": True, "note": r["note"]})
            for m in WIKI.finditer(text):
                tgt = resolve(m.group(1).strip())
                if tgt == src or (src, tgt, "link") in seen:
                    continue
                if any(e["source"] == src and e["target"] == tgt and e["typed"] for e in edges):
                    continue
                seen.add((src, tgt, "link"))
                edges.append({"source": src, "target": tgt, "type": "link", "typed": False, "note": ""})
        deg: dict[str, int] = {}
        for e in edges:
            deg[e["source"]] = deg.get(e["source"], 0) + 1
            deg[e["target"]] = deg.get(e["target"], 0) + 1
        for n in nodes.values():
            n["degree"] = deg.get(n["id"], 0)
        g = {"nodes": list(nodes.values()), "edges": edges,
             "types": sorted({n["type"] for n in nodes.values()}),
             "relation_types": sorted({e["type"] for e in edges})}
        _cache.update(sig=sig, graph=g)
        return g


def _adj(g):
    adj: dict[str, list] = {}
    for e in g["edges"]:
        adj.setdefault(e["source"], []).append((e["target"], e))
        adj.setdefault(e["target"], []).append((e["source"], e))
    return adj


def neighbors(node_id: str, depth: int = 1) -> dict:
    g = build()
    ids = {n["id"]: n for n in g["nodes"]}
    if node_id not in ids:
        low = {k.lower(): k for k in ids}
        node_id = low.get(node_id.lower(), node_id)
    if node_id not in ids:
        raise KeyError(node_id)
    depth = max(1, min(int(depth), 4))
    adj = _adj(g)
    seen, q = {node_id: 0}, deque([node_id])
    while q:
        cur = q.popleft()
        if seen[cur] >= depth:
            continue
        for nb, _ in adj.get(cur, []):
            if nb not in seen:
                seen[nb] = seen[cur] + 1
                q.append(nb)
    edges = [e for e in g["edges"] if e["source"] in seen and e["target"] in seen]
    return {"center": ids[node_id], "depth": depth,
            "nodes": [{**ids[i], "distance": d} for i, d in seen.items()], "edges": edges}


def search(q: str, limit: int = 20) -> list[dict]:
    ql = (q or "").lower().strip()
    if not ql:
        return []
    g = build()
    hits = [n for n in g["nodes"] if ql in n["id"].lower() or ql in n["label"].lower() or ql in (n["codename"] or "").lower()]
    hits.sort(key=lambda n: (not n["id"].lower().startswith(ql), -n["degree"]))
    return hits[:limit]


def path(a: str, b: str) -> dict:
    g = build()
    ids = {n["id"]: n for n in g["nodes"]}
    low = {k.lower(): k for k in ids}
    a, b = low.get(a.lower(), a), low.get(b.lower(), b)
    if a not in ids or b not in ids:
        raise KeyError(a if a not in ids else b)
    adj = _adj(g)
    prev = {a: None}
    q = deque([a])
    while q:
        cur = q.popleft()
        if cur == b:
            break
        for nb, e in adj.get(cur, []):
            if nb not in prev:
                prev[nb] = (cur, e)
                q.append(nb)
    if b not in prev:
        return {"found": False, "nodes": [], "edges": []}
    nodes, edges, cur = [b], [], b
    while prev[cur]:
        cur, e = prev[cur][0], prev[cur][1]
        nodes.append(cur)
        edges.append(e)
    nodes.reverse()
    edges.reverse()
    return {"found": True, "length": len(edges), "nodes": [ids[n] for n in nodes], "edges": edges}
