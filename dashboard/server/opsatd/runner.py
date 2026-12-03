"""Data-driven tool runs for GUI-less CLI tools (tools/manifest.json).

Inputs are validated per type, the argv comes from a fixed template (no shell),
each run is a transient systemd unit as the unprivileged terminal user with a
hard timeout. Runs (meta, log, parsed result) are kept as history.
"""
from __future__ import annotations

import base64
import csv
import datetime as dt
import glob
import io
import ipaddress
import json
import os
import pwd
import re
import secrets
import shutil
import socket
import threading
import time
from pathlib import Path

from . import config, store
from .util import run

MANIFEST = config.ROOT / "tools" / "manifest.json"
RUNS = Path(os.environ.get("OPSAT_RUNS", str(config.STATE / "runs")))          # meta/log/result, root 0700
WORK = Path(os.environ.get("OPSAT_RUN_WORK", "/var/lib/opsat-runs"))           # per-run work dir, run user
RUN_USER = os.environ.get("OPSAT_RUN_USER", "osintterm")
RUN_HOME = os.environ.get("OPSAT_RUN_HOME", "/var/lib/opsat-term")
PATHS = "/opt/osint/bin:/opt/osint/pipx/bin:/opt/osint/tools/go/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
MAX_PARALLEL = 3
MAX_UPLOAD = 25 * 1024 * 1024
MAX_ROWS = 2000
_EXIT = "__OPSAT_EXIT__"
_RID = re.compile(r"^r[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")
# Runs every step without a shell; prints the exit code of the first step.
_WRAPPER = ("import json,subprocess,sys\n"
            "steps=json.loads(sys.argv[1]);rc=None\n"
            "for s in steps:\n"
            "    r=subprocess.call(s)\n"
            "    rc=r if rc is None else rc\n"
            "print('\\n" + _EXIT + " %d'%rc,flush=True)\n")
_lock = threading.Lock()


class RunError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ---------------- manifest ----------------
_mcache: dict = {"mtime": None, "data": None}


def manifest() -> dict:
    m = MANIFEST.stat().st_mtime
    if _mcache["mtime"] != m:
        _mcache["data"] = json.loads(MANIFEST.read_text())
        _mcache["mtime"] = m
    return _mcache["data"]


def _which(b: str) -> str | None:
    return shutil.which(b, path=PATHS)


def _tool(tid: str) -> dict:
    t = next((x for x in manifest()["tools"] if x["id"] == tid), None)
    if not t:
        raise RunError("Unknown tool", 404)
    return t


# ---------------- versions (cached, computed in the background) ----------------
_VFILE = config.STATE / "tool-versions.json"
_vers: dict = {}
_vbusy = threading.Event()
_ROOTS = ["/opt/osint/venv", "/opt/osint/venvs/*", "/opt/osint/pipx/venvs/*"]


def _version(spec: dict | None) -> str | None:
    if not spec:
        return None
    if "pkg" in spec:
        want = re.sub(r"[-_.]+", "_", spec["pkg"]).lower()
        for root in _ROOTS:
            for d in glob.glob(f"{root}/lib/python3*/site-packages/*.dist-info"):
                name, _, ver = os.path.basename(d)[:-10].rpartition("-")
                if re.sub(r"[-_.]+", "_", name).lower() == want:
                    return ver
        return None
    if "deb" in spec:
        rc, out, _ = run(["dpkg-query", "-W", "-f=${Version}", spec["deb"]], timeout=5)
        return re.split(r"[-+~]", out.strip().split(":")[-1])[0] or None if rc == 0 else None
    if "git" in spec:
        g = Path(spec["git"]) / ".git"
        try:
            head = (g / "HEAD").read_text().strip()
            if head.startswith("ref: "):
                ref = g / head[5:]
                head = ref.read_text().strip() if ref.exists() else ""
            return f"git {head[:7]}" if head else None
        except OSError:
            return None
    if "cmd" in spec:
        exe = _which(spec["cmd"][0])
        if not exe:
            return None
        rc, out, err = run(["runuser", "-u", RUN_USER, "--", "env", f"HOME={RUN_HOME}", f"PATH={PATHS}",
                            exe, *spec["cmd"][1:]], timeout=12)
        m = re.search(spec.get("re", r"(\d+\.\d+[\w.]*)"), re.sub(r"\x1b\[[0-9;]*m", "", out + "\n" + err))
        return m.group(1) if m else None
    return None


def _refresh_versions() -> None:
    try:
        res = {}
        for t in manifest()["tools"]:
            if _which(t["bin"]):
                try:
                    res[t["id"]] = _version(t.get("version"))
                except Exception:  # noqa: BLE001
                    res[t["id"]] = None
        _vers.clear()
        _vers.update(res)
        _vers["_at"] = time.time()
        try:
            _VFILE.write_text(json.dumps(_vers))
        except OSError:
            pass
    finally:
        _vbusy.clear()


def versions() -> dict:
    if not _vers:
        try:
            _vers.update(json.loads(_VFILE.read_text()))
        except (OSError, ValueError):
            pass
    stale = time.time() - _vers.get("_at", 0) > 86400 or (_vers.get("_mtime") != _mcache["mtime"])
    if stale and not _vbusy.is_set():
        _vbusy.set()
        _vers["_mtime"] = _mcache["mtime"]
        threading.Thread(target=_refresh_versions, daemon=True).start()
    return _vers


# ---------------- listing ----------------
_STORE_PHASE = {"username": "social", "email": "people", "domain": "domains", "web": "network",
                "files": "images", "framework": "other"}


def _public(t: dict, vers: dict) -> dict:
    inputs = []
    for i in t.get("inputs", []):
        inputs.append({k: (v if k != "options" else [{"value": o["value"], "label": o["label"]} for o in v])
                       for k, v in i.items()})
    runnable = t.get("runnable", True) and bool(inputs)
    return {"id": t["id"], "name": t["name"], "bin": t["bin"], "phase": t["phase"], "kind": "cli",
            "desc": t["desc"], "docs": t.get("docs"), "usage": t.get("usage"),
            "version": vers.get(t["id"]), "runnable": runnable,
            "reason": None if runnable else t.get("reason", "No form defined."),
            "inputs": inputs if runnable else [], "timeout": t.get("timeout", 300),
            "parsed": t.get("parser", "raw") != "raw",
            "when": t.get("when"), "results": t.get("results")}


def listing() -> dict:
    m = manifest()
    vers = versions()
    tools = [_public(t, vers) for t in m["tools"] if _which(t["bin"])]
    known = {t["bin"] for t in m["tools"]} | {t["id"] for t in m["tools"]}
    for a in store.listing(False):     # store-installed CLI tools without a manifest entry
        if a["installed"] and a["kind"] != "web" and not (set(a["bins"]) & known) and a["id"] not in known:
            tools.append({"id": a["id"], "name": a["title"], "bin": (a["bins"] or [a["id"]])[0],
                          "phase": _STORE_PHASE.get(a["category"], "other"), "kind": "cli", "desc": a["desc"],
                          "docs": None, "usage": a["example"], "version": None, "runnable": False,
                          "reason": "Installed from the app store; no form defined yet. Use it in the TERMINAL.",
                          "inputs": [], "timeout": None, "parsed": False})
    used = {t["phase"] for t in tools}
    return {"schema": m.get("schema", 1),
            "phases": [p for p in m["phases"] if p["id"] in used], "tools": tools}


def detail(tid: str) -> dict:
    t = _tool(tid)
    if not _which(t["bin"]):
        raise RunError("Tool is not installed on this node", 404)
    vers = versions()
    if t["id"] not in vers:
        vers[t["id"]] = _version(t.get("version"))
    d = _public(t, vers)
    d["recent"] = history(8, tid)
    return d


# ---------------- input validation ----------------
_USER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,39}$")
_MAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$")
_DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9\-]{0,23}[a-z0-9]$")
_COMPANY = re.compile(r"^[\w][\w .,&'()/+\-]{1,79}$", re.U)
_URL = re.compile(r"^https?://([A-Za-z0-9.\-]{1,253}|\[[0-9a-fA-F:]+\])(:\d{1,5})?(/[A-Za-z0-9._~%!$&'()*+,;=:@/\-?#]*)?$")


def _ip(s: str):
    try:
        return ipaddress.ip_address(s)
    except ValueError:
        return None


def _public_host(host: str) -> None:
    """No probes of loopback, LAN, Tailnet or other non-global addresses."""
    ip = _ip(host)
    addrs = [ip] if ip else []
    if not ip:
        try:
            addrs = [ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None)]
        except (socket.gaierror, UnicodeError):
            raise RunError(f"{host} does not resolve")
    if not addrs or any(not a.is_global for a in addrs):
        raise RunError("Only public targets: the host resolves to a private, local or Tailnet address")


# Hostnames (no underscores, no leading hyphen). IPs and CIDR are handled separately.
_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)*$")
# Anything that could start a shell or an nmap flag if the value were ever interpolated unsafely.
_UNSAFE = re.compile(r"""[\s;|&$`<>(){}\\'"\n\r]|--|\A-""")


def _scan_target(v: str) -> str:
    """Hostname, IP, or a small CIDR. Public and private are both allowed.
    Values are later passed as a single argv element (no shell). Reject flags and metacharacters.
    IPv4 ranges larger than /24 and IPv6 ranges larger than /120 are refused.
    """
    if not v or _UNSAFE.search(v) or v.startswith("-"):
        raise RunError("Invalid target")
    if "/" in v:
        try:
            net = ipaddress.ip_network(v, strict=False)
        except ValueError:
            raise RunError("Invalid target")
        min_pfx = 24 if net.version == 4 else 120
        if net.prefixlen < min_pfx:
            kind = "IPv4" if net.version == 4 else "IPv6"
            raise RunError(f"{kind} ranges larger than /{min_pfx} are not allowed")
        return str(net)
    raw = v[1:-1] if v.startswith("[") and v.endswith("]") else v
    ip = _ip(raw)
    if ip:
        return ip.compressed if ip.version == 6 else v
    if _HOST.match(v):
        return v.lower()
    raise RunError("Invalid target")


def _ports(v: str) -> str:
    if len(v) > 60 or not re.match(r"^\d{1,5}(-\d{1,5})?(,\d{1,5}(-\d{1,5})?)*$", v):
        raise RunError("Ports: e.g. 22,80,443 or 1-1024")
    for part in v.split(","):
        a, _, b = part.partition("-")
        lo, hi = int(a), int(b or a)
        if not (1 <= lo <= hi <= 65535):
            raise RunError("Ports: 1–65535")
    return v


def _check(inp: dict, raw) -> str:
    typ, label = inp["type"], inp.get("label", inp["name"])
    if typ == "int":
        try:
            v = int(raw)
        except (TypeError, ValueError):
            raise RunError(f"{label}: number expected")
        if not inp.get("min", v) <= v <= inp.get("max", v):
            raise RunError(f"{label}: {inp.get('min')}–{inp.get('max')}")
        return str(v)
    v = str(raw if raw is not None else "").strip()
    if typ == "choice":
        if v not in {o["value"] for o in inp["options"]}:
            raise RunError(f"{label}: invalid choice")
        return v
    if typ == "username" and _USER.match(v):
        return v
    if typ == "email" and _MAIL.match(v):
        return v
    if typ == "email_or_username" and (_MAIL.match(v) or _USER.match(v)):
        return v
    if typ == "domain" and _DOMAIN.match(v.lower()):
        return v.lower()
    if typ == "domain_or_ip" and (_DOMAIN.match(v.lower()) or _ip(v)):
        return v.lower() if not _ip(v) else v
    if typ == "company" and _COMPANY.match(v):
        return v
    if typ == "own_host":  # scan target: public or private host, IP, or small CIDR
        return _scan_target(v)
    if typ == "ports" and v:
        return _ports(v)
    if typ == "public_target":
        if _URL.match(v):
            host = re.match(r"^https?://\[?([^\]/:]+)", v).group(1)
            _public_host(host.lower())
            return v
        if _DOMAIN.match(v.lower()) or _ip(v):
            _public_host(v.lower())
            return v.lower()
    if typ == "own_url":  # full http(s) URL, public or private host (sqlmap and similar, own apps only)
        if _URL.match(v) and "?" in v:
            return v
        raise RunError(f"{label}: http(s) URL with a query parameter, e.g. https://app.local/?id=1")
    raise RunError(f"Invalid {label.lower()}")


def _validate(t: dict, values: dict) -> dict:
    out = {}
    for inp in t.get("inputs", []):
        raw = values.get(inp["name"], inp.get("default"))
        if inp["type"] == "file":
            continue
        if raw in (None, "") and not inp.get("required"):
            continue
        if raw in (None, ""):
            raise RunError(f"{inp.get('label', inp['name'])} is required")
        out[inp["name"]] = _check(inp, raw)
    return out


def _subst(token: str, vals: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: vals.get(m.group(1), m.group(0)), token)


def _argv(t: dict, vals: dict, workdir: str) -> list[list[str]]:
    sub = {"workdir": workdir}
    for inp in t.get("inputs", []):
        n = inp["name"]
        if n in vals:
            sub[n] = vals[n]
            if inp["type"] == "choice":
                opt = next(o for o in inp["options"] if o["value"] == vals[n])
                key = "argv_ports" if vals.get("ports") and opt.get("argv_ports") else "argv"
                if opt.get(key):
                    sub[n] = _subst(opt[key][0], {"workdir": workdir})
    if "file" in vals:
        sub["file"] = vals["file"]
    tpl = t["argv"]
    if t.get("argv_ip") and any(_ip(v) for k, v in vals.items() if k in ("name", "query")):
        tpl = t["argv_ip"]
    steps = [tpl] + ([t["then"]] if t.get("then") else [])
    out = []
    for s in steps:
        exe = _which(s[0])
        if not exe:
            raise RunError(f"{s[0]} is not installed", 409)
        args: list[str] = []
        for x in s[1:]:
            if x == "{@ports}":           # optional flag pair, only when the input was given
                if vals.get("ports"):
                    args += ["-p", vals["ports"]]
                continue
            args.append(_subst(x, sub))
        out.append([exe] + args)
    return out


# ---------------- runs ----------------
def _meta(rid: str) -> dict:
    if not _RID.match(rid or ""):
        raise RunError("Unknown run", 404)
    p = RUNS / f"{rid}.json"
    if not p.exists():
        raise RunError("Unknown run", 404)
    return json.loads(p.read_text())


def _active(rid: str) -> bool:
    rc, out, _ = run(["systemctl", "is-active", f"opsat-run-{rid}.service"], timeout=5)
    return out.strip() in ("active", "activating")


def _running_count() -> int:
    n = 0
    for p in RUNS.glob("r*.json") if RUNS.exists() else []:
        if p.name.endswith(".result.json"):
            continue
        try:
            m = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if not m.get("finished") and _active(m["id"]):
            n += 1
    return n


def start(tid: str, values: dict, upload: dict | None = None) -> dict:
    t = _tool(tid)
    if not t.get("runnable", True) or not t.get("inputs"):
        raise RunError(t.get("reason", "This tool has no form"), 409)
    vals = _validate(t, values or {})
    needs_file = any(i["type"] == "file" for i in t["inputs"])
    data = None
    if needs_file:
        if not upload or not upload.get("data_b64"):
            raise RunError("File is required")
        try:
            data = base64.b64decode(upload["data_b64"], validate=True)
        except (ValueError, TypeError):
            raise RunError("File: invalid base64")
        if not data or len(data) > MAX_UPLOAD:
            raise RunError("File: empty or larger than 25 MB", 413)
    with _lock:
        RUNS.mkdir(parents=True, exist_ok=True, mode=0o700)
        if _running_count() >= MAX_PARALLEL:
            raise RunError(f"{MAX_PARALLEL} runs are already active; wait for one to finish", 429)
        rid = "r" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        try:
            pw = pwd.getpwnam(RUN_USER)
        except KeyError:
            raise RunError(f"Run user {RUN_USER} is missing (installed with the web terminal)", 503)
        WORK.mkdir(parents=True, exist_ok=True, mode=0o711)
        work = WORK / rid
        work.mkdir(mode=0o700)
        for name, content in (t.get("prepare") or {}).items():
            (work / os.path.basename(name)).write_text(content)
        fname = None
        if data is not None:
            fname = re.sub(r"[^A-Za-z0-9._ -]", "", os.path.basename(upload.get("filename") or "upload"))[:80] or "upload"
            ext = os.path.splitext(fname)[1].lower()
            ext = ext if re.match(r"^\.[a-z0-9]{1,8}$", ext) else ""
            (work / f"upload{ext}").write_bytes(data)
            vals["file"] = str(work / f"upload{ext}")
        for p in [work, *work.iterdir()]:
            os.chown(p, pw.pw_uid, pw.pw_gid)
        steps = _argv(t, vals, str(work))
        log = RUNS / f"{rid}.log"
        log.touch(mode=0o600)
        timeout = int(t.get("timeout", 300))
        rc, _, err = run([
            "systemd-run", "--quiet", "--collect", "--unit", f"opsat-run-{rid}",
            f"--uid={RUN_USER}", f"--gid={pw.pw_gid}",
            "-p", f"WorkingDirectory={work}", "-p", f"RuntimeMaxSec={timeout}",
            "-p", "NoNewPrivileges=yes", "-p", "PrivateTmp=yes", "-p", "ProtectSystem=strict",
            "-p", f"ReadWritePaths={RUN_HOME} {work}", "-p", "MemoryMax=1536M", "-p", "CPUQuota=150%",
            "-p", f"StandardOutput=append:{log}", "-p", f"StandardError=append:{log}",
            "--setenv", f"HOME={RUN_HOME}", "--setenv", f"PATH={PATHS}", "--setenv", "TERM=dumb",
            "--setenv", "NO_COLOR=1", "--setenv", "PYTHONUNBUFFERED=1", "--setenv", "PYTHONIOENCODING=utf-8",
            "/usr/bin/python3", "-c", _WRAPPER, json.dumps(steps)], timeout=15)
        if rc != 0:
            raise RunError(f"Run could not be started: {err.strip()[:200]}", 500)
        shown = dict(vals)
        if fname:
            shown["file"] = fname
        target = " · ".join(v for k, v in shown.items()
                            if next((i for i in t["inputs"] if i["name"] == k), {}).get("type") != "choice") or tid
        meta = {"id": rid, "tool": tid, "name": t["name"], "phase": t["phase"], "inputs": shown,
                "target": target, "started": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "timeout": timeout, "command": [" ".join(s) for s in steps], "parser": t.get("parser", "raw")}
        (RUNS / f"{rid}.json").write_text(json.dumps(meta))
    return status(rid)


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)")
_PROGRESS = re.compile(r"^\s*(\d+%\||\d+\s*/\s*\d+\s*\[|\d+/\d+\s*\[)|it/s\]\s*$|\[\d+\.\d+s\]\s*$")


def clean(text: str) -> str:
    text = _ANSI.sub("", text).replace("\x1b", "")
    lines = []
    for line in text.split("\n"):
        parts = [p for p in line.split("\r") if p.strip()]
        line = parts[-1] if parts else ""
        if _PROGRESS.search(line):
            continue
        lines.append(line.rstrip())
    out = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", out).strip("\n")


def _finish(meta: dict, text: str, rc: int | None) -> dict:
    """Parse once after the run ended; cache the result next to the meta."""
    res_p = RUNS / f"{meta['id']}.result.json"
    if res_p.exists():
        return json.loads(res_p.read_text())
    work = WORK / meta["id"]
    try:
        parsed = PARSERS.get(meta.get("parser", "raw"), _p_raw)(text, work)
    except Exception as e:  # noqa: BLE001  parser bugs must not hide the raw output
        parsed = {"summary": f"Parser failed ({type(e).__name__}); raw output below.", "sections": []}
    parsed = parsed or {"summary": "", "sections": []}
    for sec in parsed.get("sections", []):          # keep results small for phones and the vault
        if len(sec["rows"]) > MAX_ROWS:
            sec["total"] = len(sec["rows"])
            sec["rows"] = sec["rows"][:MAX_ROWS]
            parsed["summary"] = (parsed.get("summary", "") + f" Showing the first {MAX_ROWS} of {sec['total']} rows in {sec['title']}.").strip()
    res_p.write_text(json.dumps(parsed))
    meta["finished"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    meta["rc"] = rc
    meta["rows"] = sum(len(s.get("rows", [])) for s in parsed.get("sections", []))
    (RUNS / f"{meta['id']}.json").write_text(json.dumps(meta))
    return parsed


def _state(meta: dict, rc: int | None, running: bool) -> str:
    if running:
        return "running"
    if rc is None:
        try:
            el = (dt.datetime.now().astimezone() - dt.datetime.fromisoformat(meta["started"])).total_seconds()
        except (KeyError, ValueError):
            el = 0
        return "timeout" if el >= meta.get("timeout", 0) - 5 else "killed"
    return "done" if rc == 0 else "failed"


def status(rid: str) -> dict:
    meta = _meta(rid)
    log = RUNS / f"{rid}.log"
    text = log.read_bytes().decode("utf-8", errors="replace") if log.exists() else ""
    rc = meta.get("rc")
    m = re.search(rf"\n?{_EXIT} (-?\d+)\s*$", text)
    if m:
        rc = int(m.group(1))
        text = text[:m.start()]
    running = False if meta.get("finished") else _active(rid)
    out = clean(text)
    res = {**meta, "running": running, "rc": rc, "state": _state(meta, rc, running),
           "output": out[-150_000:], "truncated": len(out) > 150_000}
    if not running:
        res["result"] = _finish(meta, out, rc)
        res["rows"] = meta.get("rows", 0)
        res["state"] = _state(meta, rc, False)
        from . import insight   # local import: insight has no runner dependency
        res["assessment"] = insight.assess(meta.get("parser", "raw"), res["result"], res["state"])
    return res


def _save_meta(meta: dict) -> None:
    (RUNS / f"{meta['id']}.json").write_text(json.dumps(meta))


def assign(rid: str, case: str | None) -> dict:
    """GHO-33: a run belongs to a case (meta `case`), or is kept without one (`unsorted`)."""
    meta = _meta(rid)
    meta["case"] = case or None
    meta["unsorted"] = not case
    _save_meta(meta)
    return {"id": rid, "case": meta["case"], "unsorted": meta["unsorted"]}


def discard(rid: str) -> dict:
    """GHO-33: drop a run that nobody wants (meta, log, result). Running runs cannot be discarded."""
    meta = _meta(rid)
    if not meta.get("finished") and _active(rid):
        raise RunError("Run is still running", 409)
    for suf in (".json", ".log", ".result.json"):
        (RUNS / f"{rid}{suf}").unlink(missing_ok=True)
    return {"id": rid, "discarded": True}


def history(limit: int = 50, tool: str | None = None) -> list[dict]:
    if not RUNS.exists():
        return []
    out = []
    for p in sorted(RUNS.glob("r*.json"), reverse=True):
        if p.name.endswith(".result.json"):
            continue
        try:
            m = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if tool and m.get("tool") != tool:
            continue
        running = False if m.get("finished") else _active(m["id"])
        if not running and not m.get("finished"):
            st = status(m["id"])            # finalize runs that ended while nobody watched
            m = {**m, "finished": True, "rc": st["rc"], "rows": st.get("rows", 0)}
        out.append({k: m.get(k) for k in ("id", "tool", "name", "phase", "target", "started", "finished", "rc", "rows", "case", "unsorted")}
                   | {"running": running, "state": _state(m, m.get("rc"), running)})
        if len(out) >= limit:
            break
    return out


def markdown(rid: str) -> tuple[str, dict]:
    st = status(rid)
    if st["running"]:
        raise RunError("Run has not finished yet", 409)
    r = st["result"]
    when = st["started"][:16].replace("T", " ")
    lines = [f"## {st['name']}: {st['target']} ({when})", "",
             f"Run `{rid}` from the OPSAT dashboard, state {st['state']}. Unverified tool output.", ""]
    if r.get("summary"):
        lines += [r["summary"], ""]
    esc = lambda v: str(v).replace("|", "\\|").replace("\n", " ")[:300]  # noqa: E731
    for s in r.get("sections", []):
        rows = s.get("rows", [])[:300]
        if s.get("title"):
            lines += [f"### {s['title']}", ""]
        lines += ["| " + " | ".join(esc(c) for c in s["columns"]) + " |", "|" + "---|" * len(s["columns"])]
        lines += ["| " + " | ".join(esc(c) for c in row) + " |" for row in rows]
        if len(s.get("rows", [])) > 300:
            lines.append(f"\n… {len(s['rows']) - 300} more rows in run {rid}.")
        lines.append("")
    if not r.get("sections"):
        raw = st["output"][-20_000:].replace("```", "``\u200b`")
        lines += ["```text", raw, "```"]
    return "\n".join(lines).strip() + "\n", st


# ---------------- parsers: text (cleaned output), work dir -> {summary, sections} ----------------
def _sec(title, columns, rows):
    return {"title": title, "columns": columns, "rows": rows}


_NMAP_ROW = re.compile(r"^(\d{1,5})/(tcp|udp)\s+(\S+)\s+(\S+)\s*(.*)$")


def _p_nmap(text, work):
    rows = []
    for ln in text.splitlines():
        m = _NMAP_ROW.match(ln.strip())
        if m and m.group(3).startswith("open"):
            rows.append([f"{m.group(1)}/{m.group(2)}", m.group(4), m.group(5).strip()])
    if not rows:
        return {"summary": "No open ports found among the scanned ports.", "sections": []}
    return {"summary": f"{len(rows)} open port(s).", "sections": [_sec("Open ports", ["Port", "Service", "Version"], rows)]}


def _p_raw(text, work):
    return {"summary": "", "sections": []}


def _p_plus_links(text, work):
    rows, seen = [], set()
    for line in text.splitlines():
        m = re.match(r"^\[\+\]\s*([^:]{1,80}):\s*(https?://\S+)\s*$", line.strip())
        if m and m.group(2) not in seen:
            seen.add(m.group(2))
            rows.append([m.group(1).strip(), m.group(2)])
    return {"summary": f"{len(rows)} profiles found (unverified, check false positives).",
            "sections": [_sec("PROFILES", ["Platform", "URL"], rows)] if rows else []}


def _p_holehe(text, work):
    rows = []
    for line in text.splitlines():
        m = re.match(r"^\[\+\]\s+([a-z0-9.\-]+\.[a-z]{2,})\s*$", line.strip(), re.I)
        if m and [m.group(1)] not in rows:
            rows.append([m.group(1)])
    return {"summary": f"Registered on {len(rows)} services (unverified).",
            "sections": [_sec("SERVICES", ["Service"], rows)] if rows else []}


def _p_socialscan(text, work):
    try:
        d = json.loads((work / "socialscan.json").read_text())
    except (OSError, ValueError):
        return None
    rows = []
    for q, items in d.items():
        for i in items:
            ok = str(i.get("success")) == "True"
            avail = str(i.get("available")) == "True"
            state = ("available" if avail else "in use") if ok else "error"
            rows.append([i.get("platform"), q, state, "" if ok and not i.get("message") else (i.get("message") or "")[:160]])
    used = sum(1 for r in rows if r[2] == "in use")
    return {"summary": f"In use on {used} of {len(rows)} platforms.",
            "sections": [_sec("PLATFORMS", ["Platform", "Query", "State", "Note"], rows)]}


def _p_maigret(text, work):
    rows = []
    for f in sorted(work.glob("report_*_simple.json")):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        for site, e in d.items():
            st = e.get("status") or {}
            ids = st.get("ids") or {}
            info = ", ".join(f"{k}: {v}" for k, v in list(ids.items())[:4] if isinstance(v, (str, int)))
            rows.append([site, e.get("url_user") or "", ", ".join((st.get("tags") or [])[:4]), info[:200]])
    if not rows:
        return _p_plus_links(text, work)
    return {"summary": f"{len(rows)} profiles found (unverified).",
            "sections": [_sec("PROFILES", ["Platform", "URL", "Tags", "Details"], rows)]}


def _p_instaloader(text, work):
    files = sorted(work.glob("*_*.json")) or sorted(work.glob("*/*.json"))
    if not files:
        return None
    d = json.loads(files[0].read_text())
    n = d.get("node", d)
    cnt = lambda k: (n.get(k) or {}).get("count") if isinstance(n.get(k), dict) else n.get(k)  # noqa: E731
    links = ", ".join(b.get("url", "") for b in n.get("bio_links") or [] if isinstance(b, dict)) or n.get("external_url") or ""
    rows = [["Username", n.get("username")], ["Full name", n.get("full_name")], ["ID", n.get("id")],
            ["Biography", n.get("biography")], ["Followers", cnt("edge_followed_by") or n.get("follower_count")],
            ["Following", cnt("edge_follow") or n.get("following_count")],
            ["Posts", (n.get("edge_owner_to_timeline_media") or {}).get("count") or n.get("all_media_count")],
            ["Private", n.get("is_private")], ["Verified", n.get("is_verified")], ["Links", links],
            ["Profile URL", f"https://www.instagram.com/{n.get('username')}/"]]
    rows = [[k, "" if v is None else str(v)] for k, v in rows]
    return {"summary": "Public profile metadata.", "sections": [_sec("PROFILE", ["Field", "Value"], rows)]}


def _p_crosslinked(text, work):
    rows = []
    for f in sorted(work.glob("*.csv")):
        for r in csv.DictReader(io.StringIO(f.read_text(errors="replace"))):
            rows.append([r.get("Name", ""), r.get("Title", ""), r.get("URL", "")])
    mails = []
    for f in sorted(work.glob("*.txt")):
        mails += [x.strip() for x in f.read_text(errors="replace").splitlines() if "@" in x]
    secs = []
    if rows:
        secs.append(_sec("EMPLOYEES", ["Name", "Title", "URL"], rows))
    if mails:
        secs.append(_sec("ADDRESSES (GENERATED, UNVERIFIED)", ["E-mail"], [[m] for m in mails]))
    return {"summary": f"{len(rows)} names found." + ("" if rows else " Search engines may have blocked the query."),
            "sections": secs}


def _p_theharvester(text, work):
    try:
        d = json.loads((work / "harvest.json").read_text())
    except (OSError, ValueError):
        return None
    secs = []
    hosts = [h.split(":", 1) + ([""] if ":" not in h else []) for h in d.get("hosts", [])]
    if hosts:
        secs.append(_sec("HOSTS", ["Host", "IP"], [[h[0], h[1]] for h in hosts]))
    for key, title in (("emails", "E-MAILS"), ("ips", "IPS"), ("asns", "ASNS"), ("interesting_urls", "URLS"),
                       ("people", "PEOPLE"), ("linkedin_people", "LINKEDIN PEOPLE")):
        v = d.get(key) or []
        if v:
            secs.append(_sec(title, [title.title()[:-1] if title.endswith("S") else title.title()],
                             [[x if isinstance(x, str) else json.dumps(x)] for x in v]))
    return {"summary": ", ".join(f"{len(d.get(k) or [])} {k}" for k in ("hosts", "emails", "ips")) + ".", "sections": secs}


def _jsonl(text):
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                yield json.loads(line)
            except ValueError:
                pass


def _p_subfinder(text, work):
    agg: dict = {}
    for o in _jsonl(text):
        if o.get("host"):
            agg.setdefault(o["host"], set()).add(o.get("source", ""))
    rows = [[h, ", ".join(sorted(s))] for h, s in sorted(agg.items())]
    return {"summary": f"{len(rows)} subdomains.", "sections": [_sec("SUBDOMAINS", ["Host", "Sources"], rows)] if rows else []}


def _p_amass(text, work):
    rows = sorted({l.strip().lower() for l in text.splitlines()
                   if re.match(r"^(?:[a-z0-9_](?:[a-z0-9_\-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$", l.strip(), re.I)})
    return {"summary": f"{len(rows)} names.", "sections": [_sec("NAMES", ["Host"], [[r] for r in rows])] if rows else []}


def _p_dnsrecon(text, work):
    try:
        d = json.loads((work / "dnsrecon.json").read_text())
    except (OSError, ValueError):
        return None
    rows = []
    for e in d:
        if e.get("type") in (None, "ScanInfo"):
            continue
        name = e.get("name") or e.get("domain") or ""
        val = e.get("address") or e.get("target") or e.get("strings") or e.get("exchange") or e.get("mname") or ""
        extra = e.get("mname") if e.get("type") == "SOA" else e.get("exchange") or e.get("target") or ""
        rows.append([e["type"], name, val if val != extra else "", extra if val != extra else ""])
    return {"summary": f"{len(rows)} records.", "sections": [_sec("RECORDS", ["Type", "Name", "Value", "Host"], rows)]}


def _p_dig(text, work):
    rows = []
    for line in text.splitlines():
        if not line or line.startswith(";"):
            continue
        p = line.split(None, 4)
        if len(p) == 5:
            rows.append([p[0], p[3], p[1], p[4]])
    return {"summary": f"{len(rows)} answers.", "sections": [_sec("ANSWERS", ["Name", "Type", "TTL", "Data"], rows)] if rows else []}


_WHOIS_KEYS = re.compile(r"^\s*(Domain Name|Registrar|Registrar URL|Creation Date|Created|Updated Date|Changed|Registry Expiry Date|"
                         r"Expiration Date|Name Server|Nserver|Domain Status|Status|Registrant Organization|Registrant Country|"
                         r"DNSSEC|OrgName|org-name|NetRange|inetnum|CIDR|NetName|netname|Country|country|OriginAS|origin|descr)\s*:\s*(.+)$", re.I)


def _p_whois(text, work):
    rows, seen = [], set()
    for line in text.splitlines():
        m = _WHOIS_KEYS.match(line)
        if m and (m.group(1).lower(), m.group(2).strip().lower()) not in seen:
            seen.add((m.group(1).lower(), m.group(2).strip().lower()))
            rows.append([m.group(1), m.group(2).strip()])
    return {"summary": "Key fields; full record below.", "sections": [_sec("KEY FIELDS", ["Field", "Value"], rows[:60])] if rows else []}


def _p_httpx(text, work):
    rows = []
    for o in _jsonl(text):
        rows.append([o.get("url"), o.get("status_code"), o.get("title") or "", o.get("webserver") or "",
                     ", ".join(o.get("tech") or []), ", ".join((o.get("a") or [])[:4]), o.get("cdn_name") or ""])
    return {"summary": f"{len(rows)} responses.",
            "sections": [_sec("HTTP", ["URL", "Status", "Title", "Server", "Tech", "IPs", "CDN"], rows)] if rows else []}


def _p_whatweb(text, work):
    try:
        d = json.loads((work / "whatweb.json").read_text() or "[]")
    except (OSError, ValueError):
        return None
    rows = []
    for e in d:
        for plug, v in (e.get("plugins") or {}).items():
            vals = [str(x) for k in ("string", "version", "module", "os", "account") for x in (v.get(k) or [])]
            rows.append([e.get("target"), e.get("http_status"), plug, ", ".join(vals)[:200]])
    return {"summary": f"{len(rows)} findings.", "sections": [_sec("FINGERPRINT", ["Target", "Status", "Plugin", "Value"], rows)]}


def _p_exiftool(text, work):
    try:
        d = json.loads(text[text.index("["):])[0]
    except (ValueError, IndexError):
        return None
    for k in [k for k in d if k.startswith("System:") or k == "SourceFile" or k.startswith("ExifTool:")]:
        d.pop(k, None)
    rows = [[k, str(v)[:300]] for k, v in d.items()]
    lat, lon = d.get("Composite:GPSLatitude"), d.get("Composite:GPSLongitude")
    summ = f"{len(rows)} tags." + (f" GPS {lat}, {lon}: https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=16/{lat}/{lon}"
                                    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) else " No GPS position.")
    return {"summary": summ, "sections": [_sec("METADATA", ["Tag", "Value"], rows)]}


PARSERS = {"raw": _p_raw, "nmap": _p_nmap, "plus_links": _p_plus_links, "holehe": _p_holehe, "socialscan": _p_socialscan,
           "maigret": _p_maigret, "instaloader": _p_instaloader, "crosslinked": _p_crosslinked,
           "theharvester": _p_theharvester, "subfinder": _p_subfinder, "amass": _p_amass,
           "dnsrecon": _p_dnsrecon, "dig": _p_dig, "whois": _p_whois, "httpx": _p_httpx,
           "whatweb": _p_whatweb, "exiftool": _p_exiftool}
