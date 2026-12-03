"""Web terminal (ttyd on loopback) proxy and command help (tldr / man).

ttyd runs as the unprivileged user `osintterm` (opsat-term.service) and only
listens on 127.0.0.1:7681 under /term. The dashboard proxies HTTP and the
WebSocket so the terminal shares the dashboard's origin (tailnet or reverse proxy).
"""
from __future__ import annotations

import asyncio
import os
import re
import urllib.error
import urllib.request

from . import config
from .util import run

TOOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+\-]{0,40}$")


class HelpError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def _env() -> dict:
    env = dict(os.environ)
    env.update(TEALDEER_CACHE_DIR=config.TLDR_CACHE, MANPAGER="cat", PAGER="cat", MANWIDTH="100",
               TERM="dumb", NO_COLOR="1", PATH="/opt/osint/bin:/usr/local/bin:/usr/bin:/bin")
    return env


def tldr(tool: str) -> dict:
    if not TOOL_RE.match(tool or ""):
        raise HelpError("Invalid command name")
    rc, out, err = run(["tldr", "--raw", tool], timeout=10, env=_env())
    if rc != 0 or not out.strip():
        return {"tool": tool, "found": False, "text": "", "hint": f"No tldr page. Try MAN PAGE or `{tool} --help`."}
    return {"tool": tool, "found": True, "text": out.strip()[:20000]}


def man(tool: str) -> dict:
    if not TOOL_RE.match(tool or ""):
        raise HelpError("Invalid command name")
    rc, out, err = run(["man", "-P", "cat", tool], timeout=15, env=_env())
    if rc != 0 or not out.strip():
        rc2, out2, err2 = (run(["runuser", "-u", "osintterm", "--", tool, "--help"], timeout=10, env=_env())
                             if _which(tool) else (1, "", ""))
        text = (out2 or err2).strip()
        if not text:
            return {"tool": tool, "found": False, "text": "", "source": None}
        return {"tool": tool, "found": True, "text": text[:60000], "source": f"{tool} --help"}
    text = re.sub(r".\x08", "", out)  # strip overstrike
    return {"tool": tool, "found": True, "text": text[:120000], "source": "man"}


def _which(tool: str) -> bool:
    for d in ("/opt/osint/bin", "/usr/local/bin", "/usr/bin", "/bin"):
        if os.access(os.path.join(d, tool), os.X_OK):
            return True
    return False


def status() -> dict:
    try:
        with urllib.request.urlopen(config.TTYD + "/term/", timeout=2) as r:
            return {"available": r.status == 200}
    except (urllib.error.URLError, OSError):
        return {"available": False}


def http_get(path: str, query: str) -> tuple[int, bytes, str]:
    url = f"{config.TTYD}/term/{path}" + (f"?{query}" if query else "")
    req = urllib.request.Request(url, headers={"Host": "127.0.0.1:7681"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "application/octet-stream")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type", "text/plain")
    except (urllib.error.URLError, OSError):
        return 502, b"Web terminal (ttyd) unreachable", "text/plain; charset=utf-8"


async def pump_ws(ws, query: str) -> None:
    """Bridge a client WebSocket (FastAPI) to ttyd's /term/ws (subprotocol 'tty')."""
    import websockets
    from starlette.websockets import WebSocketDisconnect

    target = config.TTYD.replace("http://", "ws://") + "/term/ws" + (f"?{query}" if query else "")
    try:
        upstream = await websockets.connect(target, subprotocols=["tty"], origin="http://127.0.0.1:7681",
                                            max_size=2**22, open_timeout=5)
    except Exception:  # noqa: BLE001
        await ws.close(code=1011)
        return

    async def c2u():
        try:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    await upstream.send(msg["bytes"])
                elif msg.get("text") is not None:
                    await upstream.send(msg["text"])
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            await upstream.close()

    async def u2c():
        try:
            async for data in upstream:
                if isinstance(data, bytes):
                    await ws.send_bytes(data)
                else:
                    await ws.send_text(data)
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                await ws.close()
            except (RuntimeError, WebSocketDisconnect):
                pass  # client already gone

    await asyncio.gather(c2u(), u2c())
