"""Pure helper tools, mirrored from the client-side WERKZEUGE (for API and MCP)."""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import ipaddress
import json
import re
import unicodedata
import urllib.parse


def _b64url_decode(s: str) -> bytes:
    s = s.strip()
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def encode(text: str, codec: str, direction: str = "encode") -> str:
    if codec == "base64":
        return (base64.b64encode(text.encode()).decode() if direction == "encode"
                else base64.b64decode(text.strip() + "=" * (-len(text.strip()) % 4)).decode("utf-8", "replace"))
    if codec == "url":
        return urllib.parse.quote(text, safe="") if direction == "encode" else urllib.parse.unquote(text)
    if codec == "hex":
        return (text.encode().hex() if direction == "encode"
                else binascii.unhexlify(re.sub(r"[^0-9a-fA-F]", "", text)).decode("utf-8", "replace"))
    raise ValueError("codec: base64 | url | hex")


def hashes(text: str) -> dict:
    b = text.encode()
    return {n: hashlib.new(n, b).hexdigest() for n in ("md5", "sha1", "sha256", "sha512")}


def jwt_decode(token: str) -> dict:
    parts = token.strip().split(".")
    if len(parts) < 2:
        raise ValueError("Kein JWT (header.payload.signature)")
    header = json.loads(_b64url_decode(parts[0]))
    payload = json.loads(_b64url_decode(parts[1]))
    times = {}
    for k in ("iat", "nbf", "exp"):
        if isinstance(payload.get(k), (int, float)):
            times[k] = dt.datetime.fromtimestamp(payload[k], dt.timezone.utc).astimezone().isoformat()
    return {"header": header, "payload": payload, "times": times,
            "signature_present": len(parts) > 2 and bool(parts[2]),
            "note": "Signature is not verified."}


def timestamp(value: str) -> dict:
    v = value.strip()
    if re.fullmatch(r"-?\d{1,16}(\.\d+)?", v):
        n = float(v)
        if abs(n) > 1e11:
            n /= 1000
        d = dt.datetime.fromtimestamp(n, dt.timezone.utc)
    else:
        d = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.astimezone()
    return {"epoch": int(d.timestamp()), "epoch_ms": int(d.timestamp() * 1000),
            "utc": d.astimezone(dt.timezone.utc).isoformat(),
            "local": d.astimezone().isoformat()}


def _ascii(s: str) -> str:
    s = s.replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    s = s.replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def username_variants(first: str, last: str = "", extra: str = "") -> list[str]:
    f, l = _ascii(first).lower().strip(), _ascii(last).lower().strip()
    out = []
    seps = ["", ".", "_", "-"]
    if f and l:
        for s in seps:
            out += [f"{f}{s}{l}", f"{l}{s}{f}", f"{f[0]}{s}{l}", f"{f}{s}{l[0]}", f"{l}{s}{f[0]}"]
    elif f:
        out.append(f)
    for e in [x.strip() for x in re.split(r"[,\s]+", extra or "") if x.strip()]:
        out += [v + e for v in list(out)[:10]]
    seen, res = set(), []
    for v in out:
        if v and v not in seen:
            seen.add(v)
            res.append(v)
    return res[:200]


def email_permutations(first: str, last: str, domains: str) -> list[str]:
    users = username_variants(first, last)[:20]
    doms = [d.strip().lower() for d in re.split(r"[,\s]+", domains or "") if d.strip()]
    return [f"{u}@{d}" for d in doms for u in users][:400]


def cidr(value: str) -> dict:
    net = ipaddress.ip_network(value.strip(), strict=False)
    hosts = net.num_addresses - (2 if net.version == 4 and net.prefixlen < 31 else 0)
    return {"network": str(net.network_address), "prefix": net.prefixlen,
            "netmask": str(net.netmask), "broadcast": str(net.broadcast_address) if net.version == 4 else None,
            "first": str(next(net.hosts(), net.network_address)) if net.num_addresses > 1 else str(net.network_address),
            "last": str(list(net.hosts())[-1]) if 1 < net.num_addresses <= 65536 else str(net.broadcast_address),
            "addresses": net.num_addresses, "hosts": max(hosts, 0),
            "private": net.is_private, "version": net.version}


def url_parse(value: str) -> dict:
    u = urllib.parse.urlsplit(value.strip())
    return {"scheme": u.scheme, "host": u.hostname, "port": u.port, "path": u.path,
            "query": urllib.parse.parse_qs(u.query), "fragment": u.fragment,
            "defanged": defang(value)}


def defang(value: str) -> str:
    v = value.strip()
    v = re.sub(r"^http", "hxxp", v, flags=re.I)
    return v.replace(".", "[.]").replace("://", "[://]").replace("@", "[@]")


TOOLS = {
    "encode": encode, "hashes": hashes, "jwt": jwt_decode, "timestamp": timestamp,
    "usernames": username_variants, "emails": email_permutations, "cidr": cidr,
    "url": url_parse, "defang": defang,
}
