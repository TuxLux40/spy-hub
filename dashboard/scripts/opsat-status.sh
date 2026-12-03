#!/bin/bash
# Probe local web services from services.json and write status.json atomically.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONF="${OPSAT_SERVICES:-$ROOT/services.json}"
OUT="${OPSAT_STATUS_OUT:-$ROOT/status.json}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 fehlt" >&2
  exit 1
fi

export OPSAT_SERVICES="$CONF"
export OPSAT_STATUS_OUT="$OUT"
exec python3 - "$CONF" "$OUT" << 'PY'
import json, os, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone, timedelta

conf_path, out_path = sys.argv[1], sys.argv[2]
with open(conf_path, encoding="utf-8") as f:
    cfg = json.load(f)

# Use the local offset from the system clock.
now = datetime.now().astimezone()
generated = now.isoformat(timespec="seconds")

def probe(url, timeout=2.5):
    t0 = time.monotonic()
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "opsat-status/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            code = getattr(res, "status", 200) or 200
            # drain a little so keep-alives stay happy, ignore body
            res.read(256)
        ms = int((time.monotonic() - t0) * 1000)
        return code, ms, None
    except urllib.error.HTTPError as e:
        ms = int((time.monotonic() - t0) * 1000)
        return e.code, ms, str(e.reason)
    except Exception as e:
        ms = int((time.monotonic() - t0) * 1000)
        return 0, ms, str(e)

services = {}
live = down = pending = total = 0

for svc in cfg.get("services", []):
    if svc.get("kind") != "web":
        continue
    total += 1
    url = svc.get("probe") or svc.get("local")
    expected = svc.get("expected") or "live"
    code, ms, detail = probe(url) if url else (0, 0, "kein probe-URL")
    ok = 200 <= code < 400
    if ok:
        state = "live"
        live += 1
    elif expected == "pending":
        state = "pending"
        pending += 1
    else:
        state = "down"
        down += 1
    entry = {"state": state, "code": code, "ms": ms}
    if detail and not ok:
        entry["detail"] = detail
    if svc.get("version"):
        entry["version"] = svc["version"]
    services[svc["id"]] = entry

vault_info = {
    "path": None,
    "exists": False,
    "git_head": None,
    "git_subject": None,
    "git_time": None,
}
for svc in cfg.get("services", []):
    if svc.get("kind") == "vault":
        path = svc.get("path") or (cfg.get("node", {}).get("paths") or {}).get("dossiers")
        vault_info["path"] = path
        if path and os.path.isdir(path):
            vault_info["exists"] = True
            git_dir = os.path.join(path, ".git")
            if os.path.exists(git_dir):
                def git(*args):
                    return subprocess.run(
                        ["git", "-C", path, *args],
                        check=False, capture_output=True, text=True
                    )
                head = git("rev-parse", "--short", "HEAD")
                if head.returncode == 0:
                    vault_info["git_head"] = head.stdout.strip()
                subj = git("log", "-1", "--format=%s")
                if subj.returncode == 0:
                    vault_info["git_subject"] = subj.stdout.strip()
                when = git("log", "-1", "--format=%cI")
                if when.returncode == 0:
                    vault_info["git_time"] = when.stdout.strip()
            else:
                vault_info["detail"] = "Verzeichnis vorhanden, kein Git-Repository"
        else:
            vault_info["detail"] = "Pfad noch nicht auf diesem Knoten"
        break

status = {
    "generated_at": generated,
    "ok": down == 0,
    "services": services,
    "vault": vault_info,
    "summary": {
        "web_live": live,
        "web_total": total,
        "web_down": down,
        "pending": pending,
    },
}

tmp = out_path + ".tmp"
os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(status, f, ensure_ascii=False, indent=2)
    f.write("\n")
os.replace(tmp, out_path)
PY
