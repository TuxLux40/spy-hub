"""Backend halves of the Werkzeuge (dig, whois, exiftool) and the custom TUIs."""
from __future__ import annotations

import ipaddress
import json
import os
import re
import tempfile

from . import config, system
from .util import run

_HOST_RE = re.compile(r"^(?=.{1,253}$)(?!-)[A-Za-z0-9_\-]{1,63}(?:\.[A-Za-z0-9_\-]{1,63})*\.?$")
DNS_TYPES = {"A", "AAAA", "MX", "TXT", "NS", "CNAME", "SOA", "CAA", "SRV", "PTR", "ANY"}


class ToolError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def _is_ip(s: str) -> bool:
    try:
        ipaddress.ip_address(s)
        return True
    except ValueError:
        return False


def _target(s: str) -> str:
    s = (s or "").strip()
    if s.startswith("-") or not (_is_ip(s) or _HOST_RE.match(s)):
        raise ToolError("Invalid hostname or IP")
    return s


def dns(name: str, rtype: str = "A", server: str | None = None) -> dict:
    name = _target(name)
    rtype = (rtype or "A").upper()
    if rtype not in DNS_TYPES:
        raise ToolError("Unbekannter Record-Typ")
    args = ["dig", "+nocmd", "+noall", "+answer", "+comments", "+time=3", "+tries=2"]
    if server:
        server = server.strip()
        if not _is_ip(server):
            raise ToolError("DNS-Server muss eine IP sein")
        args.append(f"@{server}")
    if _is_ip(name):
        args += ["-x", name]
    else:
        args += [name, rtype]
    rc, out, err = run(args, timeout=12)
    answers = []
    for line in out.splitlines():
        if not line or line.startswith(";"):
            continue
        parts = line.split(None, 4)
        if len(parts) == 5:
            answers.append({"name": parts[0], "ttl": parts[1], "type": parts[3], "data": parts[4]})
    status = re.search(r"status: (\w+)", out)
    return {"query": name, "type": "PTR" if _is_ip(name) else rtype,
            "status": status.group(1) if status else ("FEHLER" if rc else "?"),
            "answers": answers, "raw": out.strip() or err.strip()}


def whois(query: str) -> dict:
    q = _target(query)
    rc, out, err = run(["whois", "--", q], timeout=25)
    text = out.strip() or err.strip()
    return {"query": q, "ok": rc == 0 and bool(out.strip()), "text": text[:60_000]}


def exif(data: bytes, filename: str = "upload") -> dict:
    if not data:
        raise ToolError("Empty file")
    if len(data) > 30 * 1024 * 1024:
        raise ToolError("File too large (max. 30 MB)", 413)
    suffix = os.path.splitext(re.sub(r"[^A-Za-z0-9._-]", "", filename or ""))[1][:10]
    with tempfile.NamedTemporaryFile(prefix="opsat-exif-", suffix=suffix) as f:
        f.write(data)
        f.flush()
        rc, out, err = run(["exiftool", "-json", "-G1", "-a", "-n", "-api", "largefilesupport=1", f.name], timeout=30)
    if rc not in (0, 1) or not out.strip():
        raise ToolError(f"exiftool: {err.strip() or 'no output'}", 500)
    meta = json.loads(out)[0]
    for k in ("SourceFile", "System:FileName", "System:Directory", "System:FilePermissions",
              "System:FileAccessDate", "System:FileInodeChangeDate", "System:FileModifyDate"):
        meta.pop(k, None)
    gps = None
    lat, lon = meta.get("Composite:GPSLatitude"), meta.get("Composite:GPSLongitude")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        gps = {"lat": lat, "lon": lon}
    return {"filename": filename, "size": len(data), "gps": gps, "tags": meta}


# ---------- custom TUIs (forms that run a fixed tool as a job) ----------
_USER_RE = re.compile(r"^[A-Za-z0-9._\-]{2,40}$")
_MAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")
TUIS = {
    "sherlock": {
        "label": "USERNAME SWEEP", "tool": "sherlock",
        "desc": "Checks a username on public platforms (hits only).",
        "field": "Username", "pattern": _USER_RE,
        "argv": lambda v: [f"{config.TOOLS_BIN}/sherlock", "--print-found", "--no-color",
                           "--timeout", "15", "--output", f"/opt/osint/runs/sherlock/{v}.txt", "--", v],
    },
    "holehe": {
        "label": "E-MAIL CHECK", "tool": "holehe",
        "desc": "Which services is an e-mail address registered with? (hits only)",
        "field": "E-Mail", "pattern": _MAIL_RE,
        "argv": lambda v: [f"{config.TOOLS_BIN}/holehe", "--only-used", "--no-color", "--no-clear", v],
    },
}


def tui_list() -> list[dict]:
    return [{"id": k, "label": t["label"], "tool": t["tool"], "desc": t["desc"],
             "field": t["field"]} for k, t in TUIS.items()]


_HIT_RE = re.compile(r"^\[\+\]\s*([^:]{1,80}):\s*(https?://\S+)\s*$")


def parse_hits(tid: str, text: str) -> list[dict]:
    """Structured results from a TUI job log.
    sherlock: "[+] Site: URL"; holehe (--only-used): "[+] domain.tld"."""
    hits = []
    seen = set()
    for raw in text.splitlines():
        line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]|\x1b\]8;;[^\x1b]*\x1b\\", "", raw).strip()
        if tid == "sherlock":
            m = _HIT_RE.match(line)
            if m and m.group(2) not in seen:
                seen.add(m.group(2))
                hits.append({"site": m.group(1).strip(), "url": m.group(2)})
        elif tid == "holehe":
            m = re.match(r"^\[\+\]\s+([a-z0-9.\-]+\.[a-z]{2,})\s*$", line, re.I)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                hits.append({"site": m.group(1), "url": f"https://{m.group(1)}"})
    return hits


def tui_result(tid: str, jid: str) -> dict:
    if tid not in TUIS:
        raise ToolError("Unknown tool", 404)
    j = system.job(jid)
    if j.get("kind") != f"tui-{tid}":
        raise ToolError("Job does not belong to this tool", 400)
    value = j.get("label", "").split(": ", 1)[-1]
    hits = parse_hits(tid, j.get("output", ""))
    return {"tool": tid, "job": jid, "query": value, "running": j.get("running"), "rc": j.get("rc"),
            "started": j.get("started"), "hits": hits}


def hits_markdown(tid: str, query: str, hits: list[dict], started: str | None = None) -> str:
    t = TUIS.get(tid) or {"tool": tid}
    when = (started or "")[:16].replace("T", " ")
    lines = [f"## {t['tool']}: {query} ({when})", "",
             f"Added automatically by the OPSAT dashboard ({len(hits)} hits, unverified).", "",
             "| Platform | Link |", "|---|---|"]
    for h in hits:
        site = h["site"].replace("|", "\\|")
        lines.append(f"| {site} | [{h['url']}]({h['url']}) |")
    return "\n".join(lines)


# ---------- Firecrawl (scraper) ----------
def scrape(url: str, only_main: bool = True) -> dict:
    import json as _json
    import urllib.request
    base = (config.FIRECRAWL_URL or "").rstrip("/")
    if not base:
        raise ToolError("No Firecrawl configured (OPSAT_FIRECRAWL_URL)", 503)
    if not re.match(r"^https?://[^\s/$.?#].[^\s]{0,2000}$", url or ""):
        raise ToolError("Invalid URL")
    body = {"url": url, "formats": ["markdown"], "onlyMainContent": bool(only_main)}
    headers = {"Content-Type": "application/json"}
    if config.FIRECRAWL_KEY:
        headers["Authorization"] = "Bearer " + config.FIRECRAWL_KEY
    req = urllib.request.Request(base + "/v1/scrape", _json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            d = _json.load(r)
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Firecrawl: {str(e)[:200]}", 502)
    data = d.get("data") or {}
    md = (data.get("markdown") or "")[:200_000]
    meta = data.get("metadata") or {}
    return {"url": url, "title": meta.get("title"), "status": meta.get("statusCode"),
            "markdown": md, "length": len(md), "source": base}


def tui_run(tid: str, value: str) -> dict:
    t = TUIS.get(tid)
    if not t:
        raise ToolError("Unknown tool", 404)
    value = (value or "").strip()
    if not t["pattern"].match(value):
        raise ToolError(f"Invalid input for {t['field']}")
    os.makedirs("/opt/osint/runs/sherlock", exist_ok=True)
    return system.start_job(f"tui-{tid}", t["argv"](value), f"{t['label']}: {value}")
