"""GHO-33 results: traffic light, findings (cards or table), ANALYZE, target type and tool suggestions.

Fixed per-tool rules only; no model call here (ANALYZE may add an AI paragraph in app.py when the assistant is up).
"""
from __future__ import annotations

import ipaddress
import re

# ---------------- target type -> tools ----------------
_MAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")
_DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9\-]{0,23}[a-z0-9]$", re.I)
_USER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,39}$")
_URL = re.compile(r"^https?://", re.I)

# which manifest input types accept which target kinds
ACCEPTS = {
    "ip": {"own_host", "domain_or_ip", "public_target"},
    "cidr": {"own_host"},
    "domain": {"domain", "domain_or_ip", "own_host", "public_target"},
    "url": {"public_target"},
    "email": {"email", "email_or_username"},
    "username": {"username", "email_or_username"},
    "company": {"company"},
}


def target_kind(t: str) -> str | None:
    t = (t or "").strip()
    if not t:
        return None
    if _URL.match(t):
        return "url"
    if _MAIL.match(t):
        return "email"
    try:
        ipaddress.ip_address(t)
        return "ip"
    except ValueError:
        pass
    if "/" in t:
        try:
            ipaddress.ip_network(t, strict=False)
            return "cidr"
        except ValueError:
            pass
    if _DOMAIN.match(t):
        return "domain"
    if _USER.match(t):
        return "username"
    if re.match(r"^[\w][\w .,&'()/+\-]{1,79}$", t, re.U):
        return "company"
    return None


def suggest(target: str, tools: list[dict]) -> dict:
    """Runnable CLI tools whose first (target) input accepts this target. Web UIs are never suggested."""
    kind = target_kind(target)
    out = []
    if kind:
        ok = ACCEPTS.get(kind, set())
        for t in tools:
            if t.get("kind") == "web" or not t.get("runnable"):
                continue
            ins = t.get("inputs") or []
            if ins and ins[0].get("type") in ok:
                out.append({"id": t["id"], "name": t.get("name", t["id"]), "phase": t.get("phase"), "input": ins[0]["name"]})
    return {"target": target, "kind": kind, "tools": out}


# ---------------- traffic light + findings ----------------
TABLE_PARSERS = {"nmap", "dig", "dnsrecon", "subfinder", "amass", "whois", "httpx", "whatweb", "exiftool", "theharvester"}
WELL_KNOWN = {s.lower() for s in (
    "GitHub", "GitLab", "Twitter", "X", "Instagram", "Reddit", "YouTube", "TikTok", "LinkedIn", "Facebook", "Twitch",
    "Steam", "Telegram", "Mastodon", "Medium", "Pinterest", "SoundCloud", "Spotify", "Patreon", "Keybase",
    "HackerNews", "Docker Hub", "DockerHub", "npm", "PyPI", "Flickr", "Vimeo", "Tumblr", "Discord", "Snapchat")}
EXIF_STRONG = re.compile(r"gps|author|artist|creator|make|model|software|owner|serial|create ?date|date/time original", re.I)
RISKY_PORTS = {"21": "FTP", "23": "Telnet", "25": "SMTP", "445": "SMB", "1433": "MSSQL", "3306": "MySQL",
               "3389": "RDP", "5432": "PostgreSQL", "5900": "VNC", "6379": "Redis", "9200": "Elasticsearch",
               "11211": "Memcached", "27017": "MongoDB", "2375": "Docker API"}
ICON = {"nmap": "port", "dig": "dns", "dnsrecon": "dns", "subfinder": "host", "amass": "host", "whois": "doc",
        "httpx": "web", "whatweb": "web", "exiftool": "image", "theharvester": "host", "holehe": "mail",
        "socialscan": "user", "maigret": "user", "plus_links": "user", "instaloader": "user", "crosslinked": "person"}


def _rows(parsed: dict) -> list[tuple[str, list[str], list]]:
    return [(s.get("title", ""), s.get("columns", []), r) for s in parsed.get("sections", []) for r in s.get("rows", [])]


def findings(parser: str, parsed: dict) -> list[dict]:
    out = []
    icon = ICON.get(parser, "dot")
    for title, cols, r in _rows(parsed):
        r = [str(c) for c in r]
        strong = True
        if parser in ("plus_links", "maigret"):
            strong = r[0].lower() in WELL_KNOWN
        elif parser == "socialscan":
            strong = "avail" not in (r[2] if len(r) > 2 else "").lower()
        elif parser == "crosslinked":
            strong = "GENERATED" not in title
        elif parser == "theharvester":
            strong = title.upper() != "IPS"
        elif parser == "exiftool":
            strong = bool(EXIF_STRONG.search(r[0]))
        url = next((c for c in r if c.startswith("http")), None)
        detail = " · ".join(c for c in r[1:] if c and c != url)[:200]
        out.append({"title": r[0][:120], "detail": detail, "url": url, "section": title, "icon": icon,
                    "strength": "strong" if strong else "weak"})
    return out


def assess(parser: str, parsed: dict, state: str) -> dict:
    """Traffic light (usefulness green|yellow|red, confidence high|medium|low), one line, layout, findings."""
    f = findings(parser, parsed)
    n = len(f)
    strong = sum(1 for x in f if x["strength"] == "strong")
    layout = "table" if parser in TABLE_PARSERS else "cards"
    if state in ("failed", "timeout", "killed") and n == 0:
        u, c, line = "red", "low", f"Run {state}; nothing usable."
    elif parser == "nmap":
        u, c = ("green", "high") if n else ("yellow", "high")
        line = f"{n} open port(s)." if n else "No open ports among the scanned ports (filtered or down)."
    elif parser == "holehe":
        u, c = ("green", "medium") if n else ("yellow", "medium")
        line = f"Address registered on {n} service(s)." if n else "No registrations found."
    elif parser in ("plus_links", "maigret"):
        u, c = ("green", "medium") if strong else (("yellow", "low") if n else ("red", "medium"))
        line = f"{strong} likely profile(s) on well-known sites, {n - strong} weak hit(s)." if n else "No profiles found."
    elif parser == "socialscan":
        u, c = ("green", "high") if strong else ("yellow", "high")
        line = f"In use on {strong} platform(s)." if strong else "Not in use on the checked platforms."
    elif parser in ("subfinder", "amass", "dnsrecon", "dig", "theharvester", "httpx", "whatweb"):
        u, c = ("green", "high") if n else ("red", "medium")
        line = parsed.get("summary") or f"{n} result(s)."
    elif parser == "whois":
        u, c = ("green", "high") if n else ("red", "low")
        line = "Registration data found." if n else "No registration data."
    elif parser == "exiftool":
        u, c = ("green", "high") if strong else (("yellow", "high") if n else ("red", "high"))
        line = f"{strong} revealing tag(s) of {n}." if n else "No metadata."
    elif parser == "crosslinked":
        u, c = ("green", "medium") if strong else ("red", "low")
        line = parsed.get("summary") or ""
    elif parser == "instaloader":
        u, c = ("green", "high") if n else ("red", "medium")
        line = "Public profile metadata." if n else "Profile not found or private."
    else:
        u, c = ("yellow", "low") if n else ("yellow", "low")
        line = parsed.get("summary") or "Raw output only; read it below."
    return {"usefulness": u, "confidence": c, "line": line, "layout": layout, "findings": f,
            "strong": strong, "weak": n - strong}


# ---------------- ANALYZE (rule-based part) ----------------
def analyze(run: dict, tools: list[dict]) -> dict:
    """Plain words, risks/anomalies, next steps with tool suggestions (target prefilled)."""
    parser = run.get("parser") or "raw"
    a = run.get("assessment") or assess(parser, run.get("result") or {}, run.get("state", "done"))
    f = a["findings"]
    strong = [x for x in f if x["strength"] == "strong"]
    plain = [a["line"]]
    plain += [f"{x['title']}{(': ' + x['detail']) if x['detail'] else ''}" for x in strong[:5]]
    risks, steps = [], []
    target = run.get("target") or ""
    if parser == "nmap":
        for x in f:
            port = x["title"].split("/")[0]
            if port in RISKY_PORTS:
                risks.append(f"{RISKY_PORTS[port]} ({x['title']}) is reachable; usually it should not be exposed.")
        if any(x["title"].split("/")[0] in ("80", "443", "8080", "8443") for x in f):
            steps += [("httpx", target, "Web server found: fetch title, status and tech."),
                      ("whatweb", target, "Fingerprint the web stack.")]
    if parser in ("plus_links", "maigret") and a["weak"]:
        risks.append(f"{a['weak']} hit(s) are on sites with many false positives; open them before you trust them.")
    if parser == "holehe" and len(f) > 10:
        risks.append("The address is reused on many services (higher exposure in leaks).")
    if parser == "exiftool" and any("gps" in x["title"].lower() for x in f):
        risks.append("The file carries GPS coordinates (location exposure).")
    if parser in ("subfinder", "amass") and f:
        steps.append(("httpx", f[0]["title"], "Probe the first subdomain over HTTP."))
        steps.append(("nmap", f[0]["title"], "Quick port scan of the first subdomain."))
    if parser == "theharvester":
        mail = next((x["title"] for x in f if "@" in x["title"]), None)
        if mail:
            steps.append(("holehe", mail, "Check where this address is registered."))
    if parser in ("whois", "dig", "dnsrecon") and target:
        steps.append(("subfinder", target, "Enumerate subdomains of this domain."))
    if parser in ("holehe", "socialscan") and "@" in target:
        steps.append(("sherlock", target.split("@")[0], "Search the local part as a username."))
    if parser in ("plus_links", "maigret", "socialscan") and "@" not in target and target:
        steps.append(("maigret" if parser != "maigret" else "socialscan", target, "Cross-check with a second username tool."))
    if not f and run.get("state") in ("failed", "timeout"):
        risks.append("The run did not finish cleanly; check the raw output for the error.")
    names = {t["id"]: t.get("name", t["id"]) for t in tools if t.get("runnable") and t.get("kind") != "web"}
    seen, sugg = set(), []
    for tid, tgt, why in steps:
        if tid in names and (tid, tgt) not in seen:
            seen.add((tid, tgt))
            sugg.append({"tool": tid, "name": names[tid], "target": tgt, "why": why})
    if not risks:
        risks.append("No anomalies by the fixed rules.")
    next_steps = [s["why"] for s in sugg] or ["Assign the run to a case or discard it."]
    return {"plain": plain, "risks": risks, "next": next_steps, "suggestions": sugg,
            "usefulness": a["usefulness"], "confidence": a["confidence"]}
