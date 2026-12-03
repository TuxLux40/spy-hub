"""Host introspection and allowlisted control: units, tailscale, keys, jobs."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets as pysecrets
import shutil
import threading
import time
from pathlib import Path

from . import config
from .util import atomic_write, mask, run


class SysError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ---------- resources ----------
_cpu_last: dict = {}


def _cpu_percent() -> float | None:
    """CPU use of this container from cgroup v2 (falls back to /proc/stat)."""
    ncpu = os.cpu_count() or 1
    now = time.monotonic()
    usage = None
    try:
        for line in Path("/sys/fs/cgroup/cpu.stat").read_text().splitlines():
            if line.startswith("usage_usec"):
                usage = int(line.split()[1]) / 1e6
                break
    except OSError:
        pass
    if usage is None:
        return None
    last = _cpu_last.get("v")
    _cpu_last["v"] = (now, usage)
    if not last:
        time.sleep(0.25)
        return _cpu_percent()
    dt_wall = now - last[0]
    if dt_wall <= 0:
        return None
    return round(min(100.0, max(0.0, (usage - last[1]) / (dt_wall * ncpu) * 100)), 1)


def resources() -> dict:
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v = line.split(":", 1)
        mem[k] = int(v.strip().split()[0]) * 1024
    du = shutil.disk_usage("/")
    load = Path("/proc/loadavg").read_text().split()[:3]
    up = float(Path("/proc/uptime").read_text().split()[0])
    return {
        "cpu_percent": _cpu_percent(),
        "cpus": os.cpu_count(),
        "load": [float(x) for x in load],
        "mem_total": mem.get("MemTotal", 0),
        "mem_available": mem.get("MemAvailable", 0),
        "mem_used": mem.get("MemTotal", 0) - mem.get("MemAvailable", 0),
        "swap_total": mem.get("SwapTotal", 0),
        "swap_used": mem.get("SwapTotal", 0) - mem.get("SwapFree", 0),
        "disk_total": du.total, "disk_used": du.used, "disk_free": du.free,
        "uptime_s": int(up),
    }


# ---------- systemd ----------
def _check_unit(unit: str) -> str:
    if unit not in config.UNITS:
        raise SysError("Unit not allowlisted", 403)
    return unit


def unit_health(unit: str, active: str | None, sub: str | None, utype: str | None, result: str | None) -> str:
    """ok | failed | down. An idle oneshot (inactive/dead, last run successful) and a waiting timer are normal."""
    a = (active or "").lower(); sb = (sub or "").lower(); ty = (utype or "").lower(); rs = (result or "").lower()
    if a == "failed" or (rs and rs not in ("success", "")):
        return "failed"
    if a == "active" and sb in ("running", "waiting", "exited", "listening", "mounted", "plugged"):
        return "ok"
    if a == "activating" or a == "reloading":
        return "ok"
    if a == "inactive" and sb == "dead" and (ty == "oneshot" or unit.endswith(".service")) and rs in ("success", ""):
        # Only a oneshot is allowed to idle. A simple service that is dead is down.
        return "ok" if ty == "oneshot" else "down"
    return "down"


def units() -> list[dict]:
    props = "Id,Description,ActiveState,SubState,UnitFileState,MemoryCurrent,ActiveEnterTimestamp,Type,Result"
    rc, out, _ = run(["systemctl", "show", f"--property={props}", *config.UNITS])
    blocks = [b for b in out.strip().split("\n\n") if b.strip()]
    res = []
    for b in blocks:
        d = dict(line.split("=", 1) for line in b.splitlines() if "=" in line)
        memv = d.get("MemoryCurrent", "")
        res.append({
            "unit": d.get("Id"), "description": d.get("Description", ""),
            "active": d.get("ActiveState"), "sub": d.get("SubState"),
            "enabled": d.get("UnitFileState"),
            "memory": int(memv) if memv.isdigit() else None,
            "since": d.get("ActiveEnterTimestamp") or None,
            "type": d.get("Type") or None, "result": d.get("Result") or None,
            "health": unit_health(d.get("Id") or "", d.get("ActiveState"), d.get("SubState"), d.get("Type"), d.get("Result")),
            "self": d.get("Id") == config.SELF_UNIT,
        })
    return res


# ---- live log (read-only journald view) ----
_REDACT = [
    (re.compile(r"(?i)\b(authorization|bearer)[:=\s]+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [redacted]"),
    (re.compile(r"(?i)\b([a-z0-9_.-]*(?:api[_-]?key|token|secret|passw(?:or)?d|passwd|cookie|credential)[a-z0-9_.-]*)([=:]\s*)\S+"), r"\1\2[redacted]"),
    (re.compile(r"(?i)(https?|ssh|ftp|postgres(?:ql)?|redis|mongodb)://[^\s/@:]+:[^\s/@]+@"), r"\1://[redacted]@"),
    (re.compile(r"\b(?:github_pat_|ghp_|gho_|xai-|sk-|AKIA|glpat-|xox[bap]-)[A-Za-z0-9_-]{8,}"), "[redacted]"),
    (re.compile(r"\b[A-Fa-f0-9]{40,}\b"), "[redacted]"),
    (re.compile(r"\b[A-Za-z0-9+_-]{40,}={0,2}"), "[redacted]"),
]
LOG_UNITS = ("opsat", "gods-eye-view", "artex", "ollama", "cloudflared")


def redact(text: str) -> str:
    for rx, rep in _REDACT:
        text = rx.sub(rep, text)
    return text


def log_keep(entry: dict) -> bool:
    """Warnings and worse from anything, plus anything from the OPSAT/tool units."""
    try:
        prio = int(entry.get("PRIORITY", 6))
    except (TypeError, ValueError):
        prio = 6
    unit = str(entry.get("_SYSTEMD_UNIT") or entry.get("SYSLOG_IDENTIFIER") or "")
    return prio <= 4 or unit.startswith(LOG_UNITS)


def log_line(entry: dict) -> dict | None:
    msg = entry.get("MESSAGE")
    if isinstance(msg, list):          # journald encodes binary messages as byte arrays
        return None
    msg = redact(str(msg or "").replace("\n", " ").strip())
    if not msg:
        return None
    try:
        ts = dt.datetime.fromtimestamp(int(entry["__REALTIME_TIMESTAMP"]) / 1e6).astimezone()
        when, day = ts.strftime("%H:%M:%S"), ts.strftime("%m-%d")
    except (KeyError, ValueError, OSError):
        when, day = "--:--:--", ""
    unit = str(entry.get("_SYSTEMD_UNIT") or entry.get("SYSLOG_IDENTIFIER") or "system")
    unit = re.sub(r"\.(service|timer|socket)$", "", unit)
    try:
        prio = int(entry.get("PRIORITY", 6))
    except (TypeError, ValueError):
        prio = 6
    return {"t": when, "d": day, "unit": unit[:24], "p": prio, "msg": msg[:240]}


def syslog(lines: int = 10) -> dict:
    """Last [lines] journal entries of this container, filtered and redacted. Read-only, 1..200 lines."""
    lines = max(1, min(int(lines), 200))
    rc, out, err = run(["journalctl", "-o", "json", "--no-pager", "-n", str(min(2000, lines * 40)), "--output-fields=MESSAGE,PRIORITY,_SYSTEMD_UNIT,SYSLOG_IDENTIFIER,__REALTIME_TIMESTAMP"], timeout=10)
    if rc != 0:
        raise SysError("journalctl failed: " + (err or out).strip()[:120], 502)
    items = []
    for raw in out.splitlines():
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if not log_keep(e):
            continue
        item = log_line(e)
        if item:
            items.append(item)
    return {"lines": items[-lines:], "count": len(items[-lines:]), "filter": "priority<=warning or opsat/tool units"}


def tool_service(tid: str) -> dict | None:
    """Status of the service behind a user-facing tool (running | stopped | failed), or None if the tool has none."""
    unit = config.TOOL_SERVICES.get(tid)
    if not unit:
        return None
    rc, out, _ = run(["systemctl", "show", "--property=ActiveState,SubState,Result", unit])
    d = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    active = (d.get("ActiveState") or "").lower()
    if active == "failed" or (d.get("Result") or "success") not in ("success", ""):
        state = "failed"
    elif active in ("active", "activating", "reloading"):
        state = "running"
    else:
        state = "stopped"
    return {"unit": unit, "state": state, "active": active, "sub": d.get("SubState"),
            "can_start": state != "running", "can_stop": state == "running"}


def tool_service_action(tid: str, action: str) -> dict:
    """start/stop for a tool service. The tool id selects the unit from the allowlist; nothing else is accepted."""
    unit = config.TOOL_SERVICES.get(tid)
    if not unit:
        raise SysError("This tool has no service", 404)
    if action not in ("start", "stop"):
        raise SysError("Action not allowed", 403)
    rc, out, err = run(["systemctl", action, unit], timeout=60)
    st = tool_service(tid) or {}
    return {"tool": tid, "action": action, "ok": rc == 0, "detail": (err or out).strip(), **st}


def unit_action(unit: str, action: str) -> dict:
    _check_unit(unit)
    if action not in ("start", "stop", "restart"):
        raise SysError("Action not allowed", 403)
    if unit == config.SELF_UNIT:
        if action == "stop":
            raise SysError("The dashboard cannot stop itself", 403)
        # Answer first, restart a moment later.
        rc, out, err = run(["systemd-run", "--quiet", "--collect", "--on-active=2",
                            "--unit", f"opsat-selfrestart-{int(time.time())}",
                            "systemctl", "restart", unit])
        return {"unit": unit, "action": action, "ok": rc == 0, "scheduled": True,
                "detail": (err or out).strip()}
    rc, out, err = run(["systemctl", action, unit], timeout=60)
    return {"unit": unit, "action": action, "ok": rc == 0, "detail": (err or out).strip()}


# ---------- tailscale ----------
_NET_PREV: dict = {}
_EGRESS: dict = {"t": 0.0, "ip": None, "busy": False}


def _egress_refresh() -> None:
    """Public egress IPv4 via Cloudflare's plain-text trace (no account, no cookies)."""
    import urllib.request
    ip = None
    try:
        with urllib.request.urlopen("https://1.1.1.1/cdn-cgi/trace", timeout=3) as r:
            for line in r.read(2048).decode("ascii", "replace").splitlines():
                if line.startswith("ip="):
                    ip = line[3:].strip()[:64]
    except (OSError, ValueError):
        ip = None
    _EGRESS.update(t=time.monotonic(), ip=ip, busy=False)


def _egress_ip() -> str | None:
    """Cached 15 min, refreshed in the background so the overview never waits."""
    if not _EGRESS["busy"] and time.monotonic() - _EGRESS["t"] > 900:
        _EGRESS["busy"] = True
        threading.Thread(target=_egress_refresh, daemon=True).start()
    return _EGRESS["ip"]


def network() -> dict:
    """General network facts for the overview: interfaces, gateway, DNS, traffic, listeners."""
    import socket
    info: dict = {"hostname": socket.gethostname()}
    ifaces = []
    rc, out, _ = run(["ip", "-j", "addr"], timeout=5)
    if rc == 0:
        try:
            for i in json.loads(out):
                if i.get("ifname") == "lo":
                    continue
                addrs = [f'{a["local"]}/{a["prefixlen"]}' for a in i.get("addr_info", [])
                         if a.get("scope") == "global"]
                ifaces.append({"name": i.get("ifname"), "state": i.get("operstate"), "addrs": addrs})
        except (ValueError, KeyError, TypeError):
            pass
    info["interfaces"] = ifaces
    rc, out, _ = run(["ip", "-j", "route", "show", "default"], timeout=5)
    gw = None
    if rc == 0:
        try:
            r = (json.loads(out) or [{}])[0]
            gw = {"via": r.get("gateway"), "dev": r.get("dev")}
        except (ValueError, IndexError, TypeError):
            pass
    info["gateway"] = gw
    try:
        info["dns"] = [l.split()[1] for l in Path("/etc/resolv.conf").read_text().splitlines()
                       if l.startswith("nameserver") and len(l.split()) > 1][:4]
        info["search"] = next((l.split()[1:] for l in Path("/etc/resolv.conf").read_text().splitlines()
                               if l.startswith("search")), [])
    except OSError:
        info["dns"], info["search"] = [], []
    main = (gw or {}).get("dev") or (ifaces[0]["name"] if ifaces else None)
    traffic = None
    if main:
        try:
            for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
                name, data = line.split(":", 1)
                if name.strip().split("@")[0] == main.split("@")[0]:
                    f = data.split()
                    rx, tx, now = int(f[0]), int(f[8]), time.monotonic()
                    prev = _NET_PREV.get(main)
                    rate = None
                    if prev and now - prev[2] > 1:
                        dt_ = now - prev[2]
                        rate = {"rx": max(0, (rx - prev[0]) / dt_), "tx": max(0, (tx - prev[1]) / dt_)}
                    _NET_PREV[main] = (rx, tx, now)
                    traffic = {"dev": main, "rx_total": rx, "tx_total": tx, "rate": rate}
        except (OSError, ValueError, IndexError):
            pass
    info["traffic"] = traffic
    listen = {"public": set(), "local": set()}
    rc, out, _ = run(["ss", "-Hltn"], timeout=5)
    if rc == 0:
        for line in out.splitlines():
            parts = line.split()
            if len(parts) < 4:
                continue
            addr, _, port = parts[3].rpartition(":")
            if not port.isdigit():
                continue
            loop = addr.startswith("127.") or addr in ("[::1]",) or "%lo" in addr
            listen["local" if loop else "public"].add(int(port))
    info["listen"] = {k: sorted(v) for k, v in listen.items()}
    info["egress_ip"] = _egress_ip()
    return info


def tailscale() -> dict:
    rc, out, err = run(["tailscale", "status", "--json"], timeout=10)
    info: dict = {"ok": rc == 0, "error": err.strip() if rc else None}
    if rc == 0:
        s = json.loads(out)
        me = s.get("Self") or {}
        peers = list((s.get("Peer") or {}).values())
        info.update({
            "backend_state": s.get("BackendState"),
            "version": s.get("Version", "").split("-")[0],
            "hostname": me.get("HostName"),
            "dns_name": (me.get("DNSName") or "").rstrip("."),
            "ips": me.get("TailscaleIPs") or [],
            "tailnet": (s.get("CurrentTailnet") or {}).get("Name"),
            "magic_dns": (s.get("CurrentTailnet") or {}).get("MagicDNSEnabled"),
            "peers_total": len(peers),
            "peers_online": sum(1 for p in peers if p.get("Online")),
            "peers": sorted(
                [{"name": (p.get("DNSName") or p.get("HostName") or "").split(".")[0],
                  "os": p.get("OS"), "online": bool(p.get("Online")),
                  "ip": (p.get("TailscaleIPs") or [""])[0]} for p in peers],
                key=lambda p: (not p["online"], p["name"]))[:40],
        })
    rc, out, _ = run(["tailscale", "serve", "status"], timeout=10)
    info["serve_text"] = out.strip() if rc == 0 else ""
    rc, out, _ = run(["tailscale", "serve", "status", "--json"], timeout=10)
    serve = []
    if rc == 0 and out.strip():
        try:
            sj = json.loads(out)
            for port, v in (sj.get("TCP") or {}).items():
                kind = "https" if v.get("HTTPS") else ("tcp" if v.get("TCPForward") else "http")
                target = v.get("TCPForward") or ""
                if not target:
                    for hp, web in (sj.get("Web") or {}).items():
                        if hp.endswith(f":{port}"):
                            for path, h in (web.get("Handlers") or {}).items():
                                target = h.get("Proxy") or h.get("Path") or ""
                serve.append({"port": int(port), "kind": kind, "target": target})
        except (ValueError, AttributeError):
            pass
    info["serve"] = sorted(serve, key=lambda x: x["port"])
    rc, out, _ = run(["systemctl", "list-units", "--plain", "--no-legend", "opsat-ts-autoup*"])
    info["autoup_pending"] = bool(out.strip())
    return info


def tailscale_down(minutes: int, confirm: str) -> dict:
    """Disconnect for a bounded time. A transient timer brings it back up."""
    if confirm not in ("DISCONNECT", "TRENNEN"):
        raise SysError("Confirmation missing: type DISCONNECT", 400)
    minutes = int(minutes)
    if not 1 <= minutes <= 60:
        raise SysError("Dauer 1–60 Minuten", 400)
    stamp = int(time.time())
    rc, out, err = run(["systemd-run", "--quiet", "--collect", f"--on-active={minutes}m",
                        "--unit", f"opsat-ts-autoup-{stamp}", "tailscale", "up"])
    if rc != 0:
        raise SysError(f"Auto-reconnect could not be scheduled: {err.strip()}", 500)
    rc, out, err = run(["systemd-run", "--quiet", "--collect", "--on-active=3",
                        "--unit", f"opsat-ts-down-{stamp}", "tailscale", "down"])
    return {"ok": rc == 0, "down_in_s": 3, "back_in_min": minutes,
            "detail": (err or out).strip()}


# ---------- API keys ----------
_VAR_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
KEYSTORES = [
    {"id": "gev", "label": "God's Eye View", "kind": "env",
     "file": "/opt/gods-eye-view/.env", "owner": "gev", "restart": "gods-eye-view.service",
     "note": "Stored locally. If you keep a copy in a secrets manager, update it there too."},
    {"id": "shodan", "label": "Shodan CLI", "kind": "raw", "var": "SHODAN_API_KEY",
     "file": "/root/.config/shodan/api_key", "owner": "root", "restart": None,
     "note": "Wird von `shodan` gelesen (wie `shodan init`)."},
    {"id": "xai", "label": "xAI (Grok) · assistant", "kind": "raw", "var": "XAI_API_KEY",
     "file": "/etc/opsat/xai.key", "owner": "root", "restart": None,
     "note": "Stored locally. Read fresh on every request, no restart needed."},
]


def _parse_env(text: str) -> list[tuple[str, str]]:
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if m:
            v = m.group(2).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            out.append((m.group(1), v))
    return out


def keys() -> list[dict]:
    res = []
    for ks in KEYSTORES:
        p = Path(ks["file"])
        entry = {k: ks[k] for k in ("id", "label", "kind", "file", "restart", "note")}
        entry["exists"] = p.exists()
        items = []
        if ks["kind"] == "env":
            if p.exists():
                for name, val in _parse_env(p.read_text("utf-8", errors="replace")):
                    items.append({"name": name, "set": bool(val), "masked": mask(val),
                                  "length": len(val)})
        else:
            val = p.read_text("utf-8").strip() if p.exists() else ""
            items.append({"name": ks["var"], "set": bool(val), "masked": mask(val),
                          "length": len(val)})
        entry["items"] = items
        res.append(entry)
    return res


def set_key(store: str, name: str, value: str, restart: bool = False) -> dict:
    ks = next((k for k in KEYSTORES if k["id"] == store), None)
    if not ks:
        raise SysError("Unknown key store", 404)
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise SysError("Value empty or too long", 400)
    if any(c in value for c in "\r\n\x00") or value != value.strip():
        raise SysError("Value must not contain line breaks or leading/trailing spaces", 400)
    import pwd
    pw = pwd.getpwnam(ks["owner"])
    p = Path(ks["file"])
    if ks["kind"] == "raw":
        if name != ks["var"]:
            raise SysError("Unknown key", 404)
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_write(p, value + "\n", mode=0o600, uid=pw.pw_uid, gid=pw.pw_gid)
    else:
        if not _VAR_RE.match(name or ""):
            raise SysError("Variablenname: GROSSBUCHSTABEN, Ziffern, _", 400)
        if any(c in value for c in "\"$`\\"):
            raise SysError("Value contains disallowed characters (\" $ ` \\)", 400)
        text = p.read_text("utf-8") if p.exists() else ""
        lines = text.splitlines()
        done = False
        for i, line in enumerate(lines):
            if re.match(rf"^\s*(?:export\s+)?{name}=", line):
                lines[i] = f"{name}={value}"
                done = True
        if not done:
            lines.append(f"{name}={value}")
        atomic_write(p, "\n".join(lines) + "\n", mode=0o600, uid=pw.pw_uid, gid=pw.pw_gid)
    restarted = None
    if restart and ks.get("restart"):
        restarted = unit_action(ks["restart"], "restart")
    return {"store": store, "name": name, "masked": mask(value), "restarted": restarted}


# ---------- jobs (systemd-run, survive dashboard restarts) ----------
JOBS = config.STATE / "jobs"
_EXIT = "__OPSAT_EXIT__"
JOB_KINDS = {
    "apt": ["/bin/sh", "-c",
            "export DEBIAN_FRONTEND=noninteractive; apt-get update && "
            "apt-get -y -o Dpkg::Options::=--force-confold upgrade"],
    "pipx": ["/bin/sh", "-c",
             "PIPX_HOME=/opt/osint/pipx PIPX_BIN_DIR=/opt/osint/pipx/bin pipx upgrade-all; "
             "pipx upgrade-all"],
    "nuclei-templates": ["/bin/sh", "-c",
                         "nuclei -update-templates -ud /opt/osint/nuclei-templates"],
}
_job_lock = threading.Lock()


def _job_meta(jid: str) -> dict:
    p = JOBS / f"{jid}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def start_job(kind: str, argv: list[str], label: str) -> dict:
    JOBS.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _job_lock:
        for j in jobs():
            if j["kind"] == kind and j["running"]:
                raise SysError("This job is already running", 409)
        jid = dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + pysecrets.token_hex(2)
        log = JOBS / f"{jid}.log"
        log.touch(mode=0o600)
        # Command is a fixed argv; the wrapper only appends the exit code.
        wrapped = ["/bin/sh", "-c", f'"$@"; echo "{_EXIT} $?"', "opsat-job", *argv]
        rc, out, err = run([
            "systemd-run", "--quiet", "--collect", "--unit", f"opsat-job-{jid}",
            "--property", f"StandardOutput=append:{log}",
            "--property", f"StandardError=append:{log}",
            "--setenv", "PATH=/opt/osint/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "--setenv", "HOME=/root", "--setenv", "TERM=dumb", "--setenv", "NO_COLOR=1",
            *wrapped])
        if rc != 0:
            raise SysError(f"Job could not be started: {err.strip()}", 500)
        meta = {"id": jid, "kind": kind, "label": label,
                "started": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
        (JOBS / f"{jid}.json").write_text(json.dumps(meta))
    return job(jid)


def job(jid: str, offset: int = 0) -> dict:
    if not re.match(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$", jid or ""):
        raise SysError("Unknown job", 404)
    meta = _job_meta(jid)
    if not meta:
        raise SysError("Unknown job", 404)
    log = JOBS / f"{jid}.log"
    data = log.read_bytes() if log.exists() else b""
    text = data.decode("utf-8", errors="replace")
    rc = None
    m = re.search(rf"{_EXIT} (\d+)\s*$", text)
    if m:
        rc = int(m.group(1))
        text = text[:m.start()]
    rcu, out, _ = run(["systemctl", "is-active", f"opsat-job-{jid}.service"])
    running = out.strip() in ("active", "activating")
    if rc is None and not running:
        rc = -1
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    return {**meta, "running": running, "rc": rc, "size": len(text),
            "output": text[offset:][-200_000:], "offset": len(text)}


def jobs(limit: int = 15) -> list[dict]:
    if not JOBS.exists():
        return []
    out = []
    for p in sorted(JOBS.glob("*.json"), reverse=True)[:limit]:
        j = job(p.stem)
        j.pop("output", None)
        out.append(j)
    return out
