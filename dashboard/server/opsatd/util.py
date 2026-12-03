"""Small helpers: subprocess with arg lists only, atomic writes."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path


def run(args: list[str], timeout: float = 20, input: str | None = None,
        env: dict | None = None) -> tuple[int, str, str]:
    """Run a command without a shell. Returns (rc, stdout, stderr)."""
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ValueError("args must be a list of str")
    full_env = None
    if env:
        full_env = os.environ.copy()
        full_env.update(env)
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                           input=input, env=full_env, shell=False)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{args[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"Timed out after {timeout:.0f}s"


def atomic_write(path: Path, data: str | bytes, mode: int = 0o600,
                 uid: int | None = None, gid: int | None = None) -> None:
    path = Path(path)
    st = path.stat() if path.exists() else None
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".opsat-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data.encode("utf-8") if isinstance(data, str) else data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        if uid is None and st is not None:
            uid, gid = st.st_uid, st.st_gid
        if uid is not None:
            try:
                os.chown(tmp, uid, gid if gid is not None else -1)
            except PermissionError:
                pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def mask(value: str) -> str:
    """Never return a secret. Long values keep their last 4 chars as a hint."""
    if not value:
        return ""
    if len(value) >= 16:
        return "•" * 8 + value[-4:]
    return "•" * 8
