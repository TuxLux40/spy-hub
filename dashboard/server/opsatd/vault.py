"""Dossier vault access: path-guarded reads/writes, every write is a git commit."""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import stat
import threading
from pathlib import Path

from . import config
from .util import atomic_write, run

_lock = threading.Lock()
_NAME_RE = re.compile(r"^[^/\\\x00-\x1f<>:\"|?*]{1,120}$")


class VaultError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def _root() -> Path:
    return config.VAULT.resolve()


def safe_path(rel: str, *, dirs: set[str] | None = None, exts: set[str] | None = None,
              must_exist: bool = True) -> Path:
    """Resolve a vault-relative path; refuse traversal, symlinks out, hidden parts."""
    if not isinstance(rel, str) or not rel or len(rel) > 400:
        raise VaultError("Invalid path")
    if "\x00" in rel or "\\" in rel or rel.startswith("/"):
        raise VaultError("Invalid path")
    parts = rel.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        raise VaultError("Invalid path")
    allowed = dirs if dirs is not None else config.READ_DIRS
    if len(parts) != 2 or parts[0] not in allowed:
        raise VaultError("Path outside the allowed folders")
    if exts is not None and Path(parts[1]).suffix.lower() not in exts:
        raise VaultError("File type not allowed")
    root = _root()
    p = (root / rel)
    real = p.resolve()
    if os.path.commonpath([str(root), str(real)]) != str(root) or real == root:
        raise VaultError("Path outside the vault")
    if p.is_symlink():
        raise VaultError("Symlinks are not allowed")
    if must_exist and not real.is_file():
        raise VaultError("Nicht gefunden", 404)
    return real


def ensure_dir(directory: Path) -> Path:
    """Create a directory inside the vault root, including missing parents.

    Used before a note is created, saved, or replaced into place. New directories
    copy the vault root's mode and owner. Existing directories are not restated.
    Symlinks and any path that resolves outside the vault are refused. The vault
    root itself is never created.
    """
    root = _root()
    if not root.is_dir():
        raise VaultError("Vault root is missing", 500)
    directory = Path(directory)
    if not directory.is_absolute():
        directory = root / directory
    try:
        real = directory.resolve()
    except OSError as e:
        raise VaultError("Invalid path") from e
    try:
        inside = real == root or os.path.commonpath([str(root), str(real)]) == str(root)
    except ValueError:
        inside = False
    if not inside:
        raise VaultError("Path outside the vault")
    if real == root:
        return root
    meta = root.stat()
    mode = stat.S_IMODE(meta.st_mode)
    cur = root
    for part in real.relative_to(root).parts:
        if part in ("", ".", "..") or part.startswith("."):
            raise VaultError("Invalid path")
        nxt = cur / part
        if nxt.is_symlink():
            raise VaultError("Symlinks are not allowed")
        try:
            nxt.mkdir(mode=mode)
        except FileExistsError:
            if nxt.is_symlink() or not nxt.is_dir():
                raise VaultError("Symlinks are not allowed" if nxt.is_symlink() else "Not a directory")
            try:
                resolved = nxt.resolve()
                if os.path.commonpath([str(root), str(resolved)]) != str(root):
                    raise VaultError("Path outside the vault")
            except ValueError:
                raise VaultError("Path outside the vault") from None
        else:
            os.chmod(nxt, mode)
            try:
                os.chown(nxt, meta.st_uid, meta.st_gid)
            except PermissionError:
                pass
        cur = nxt
    return cur


def ensure_parent(path: Path) -> None:
    """Create missing parents of a vault file (create, save, and the replace into place)."""
    ensure_dir(Path(path).parent)


def ensure_type_folders() -> None:
    """Make the standard note folders exist. Git does not keep them once they are empty."""
    root = _root()
    if not root.is_dir():
        return
    names: list[str] = []
    for name in (*config.GROUPS.values(), "Cases", "Quellen", "Medien"):
        if name not in names:
            names.append(name)
    for name in names:
        ensure_dir(root / name)


def _write_dirs() -> set[str]:
    """Folders a full-note save may write. Cases use the same path as other notes."""
    return set(config.GROUPS.values()) | {"Quellen", "Cases"}


def etag(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Minimal YAML frontmatter reader (scalars and simple lists)."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    block = text[4:end]
    body = text[end + 4:].lstrip("\n")
    meta: dict = {}
    key = None
    for line in block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_\-äöüÄÖÜ]+):\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if val in ("", "[]"):
                meta[key] = [] if val == "[]" else ""
            elif val.startswith("[") and val.endswith("]"):
                meta[key] = [v.strip().strip("\"'") for v in val[1:-1].split(",") if v.strip()]
            else:
                meta[key] = val.strip("\"'")
        elif key and line.lstrip().startswith("- "):
            if not isinstance(meta.get(key), list):
                meta[key] = []
            meta[key].append(line.lstrip()[2:].strip().strip("\"'"))
    return meta, body


def _title(path: Path, meta: dict, body: str) -> str:
    m = re.search(r"^#\s+(.+)$", body, re.M)
    return (m.group(1).strip() if m else path.stem)


def groups() -> list[dict]:
    root = _root()
    out = []
    for key, folder in config.GROUPS.items():
        d = root / folder
        n = len([p for p in d.glob("*.md")]) if d.is_dir() else 0
        out.append({"key": key, "folder": folder, "label": folder.upper(), "count": n})
    return out


def list_group(group: str) -> list[dict]:
    folder = config.GROUPS.get(group)
    if not folder:
        raise VaultError("Unknown group", 404)
    d = _root() / folder
    items = []
    if not d.is_dir():
        return items
    for p in sorted(d.glob("*.md"), key=lambda x: x.name.lower()):
        if p.is_symlink():
            continue
        text = p.read_text("utf-8", errors="replace")
        meta, body = parse_frontmatter(text)
        st = p.stat()
        items.append({
            "path": f"{folder}/{p.name}",
            "name": p.stem,
            "title": _title(p, meta, body),
            "codename": meta.get("codename") or "",
            "status": meta.get("status") or "",
            # Format 2: status = review (draft|reviewed), lage = case state. Older notes: status = case state.
            "lage": meta.get("lage") or ("" if str(meta.get("status") or "") in ("draft", "reviewed") else (meta.get("status") or "")),
            "review": meta.get("status") if str(meta.get("status") or "") in ("draft", "reviewed") else "",
            "confidence": meta.get("confidence") or "",
            "tags": meta.get("tags") if isinstance(meta.get("tags"), list) else [],
            "mtime": dt.datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
            "size": st.st_size,
        })
    return items


def read(rel: str) -> dict:
    p = safe_path(rel, exts={".md"})
    text = p.read_text("utf-8", errors="replace")
    meta, body = parse_frontmatter(text)
    return {
        "path": rel, "name": p.stem, "title": _title(p, meta, body),
        "frontmatter": meta, "content": text, "etag": etag(text),
        "mtime": dt.datetime.fromtimestamp(p.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
    }


def media(rel: str) -> Path:
    return safe_path(rel, dirs={"Medien"}, exts=config.MEDIA_EXT)


def _git(*args: str, timeout: float = 20) -> tuple[int, str, str]:
    return run(["git", "-C", str(_root()), "-c", "user.name=OPSAT",
                "-c", "user.email=opsat@osint.local", "-c", "core.quotepath=false", *args],
               timeout=timeout)


def _commit(rel: str, message: str, remove: bool = False) -> str:
    if remove:
        rc, out, err = _git("rm", "-q", "--", rel)
    else:
        rc, out, err = _git("add", "--", rel)
    if rc != 0:
        raise VaultError(f"git: {err.strip() or out.strip()}", 500)
    rc, out, err = _git("commit", "-q", "-m", message, "--", rel)
    if rc != 0 and "nothing to commit" not in (out + err):
        raise VaultError(f"git commit: {err.strip() or out.strip()}", 500)
    rc, head, _ = _git("rev-parse", "--short", "HEAD")
    return head.strip()


def _clean_msg(msg: str | None, default: str) -> str:
    msg = (msg or "").strip().replace("\r", "")
    msg = re.sub(r"[\x00-\x09\x0b-\x1f]", "", msg)[:200]
    return msg or default


def update(rel: str, content: str, base_etag: str | None, message: str | None = None) -> dict:
    if len(content.encode("utf-8")) > 1_000_000:
        raise VaultError("Dossier too large (max. 1 MB)", 413)
    with _lock:
        p = safe_path(rel, dirs=_write_dirs(), exts={".md"})
        current = p.read_text("utf-8", errors="replace")
        if base_etag and base_etag != etag(current):
            raise VaultError("The dossier was changed in the meantime. Reload.", 409)
        if current == content:
            rc, head, _ = _git("rev-parse", "--short", "HEAD")
            return {"path": rel, "etag": etag(content), "commit": head.strip(), "changed": False}
        content = review_reset(current, content)
        _backup(rel, current)
        ensure_parent(p)
        atomic_write(p, content, mode=0o600, uid=0, gid=0)
        head = _commit(rel, _clean_msg(message, f"OPSAT: {rel} bearbeitet"))
    status = parse_frontmatter(content)[0].get("status") or ""
    return {"path": rel, "etag": etag(content), "commit": head, "changed": True, "status": status}


_FM_STATUS = re.compile(r"(?m)^(status:[ \t]*)[\"']?reviewed[\"']?[ \t]*$")


def review_reset(old: str, new: str) -> str:
    """Format 2: an edit of a reviewed dossier sets status back to draft.

    Only when the old version was already `reviewed` and the edit keeps `reviewed`: then the
    change was not a review. Setting `reviewed` in this edit (old draft) is the owner's review and stays.
    """
    old_st = str(parse_frontmatter(old)[0].get("status") or "").strip().lower()
    new_meta = parse_frontmatter(new)[0]
    if old_st != "reviewed" or str(new_meta.get("status") or "").strip().lower() != "reviewed":
        return new
    m = re.match(r"^---\n[\s\S]*?\n---", new)
    if not m:
        return new
    fm = _FM_STATUS.sub(r"\1draft", m.group(0), count=1)
    return fm + new[m.end():]


def _backup(rel: str, text: str) -> None:
    """Copy of the previous version before an overwrite (besides git history), under STATE/vault-backups."""
    try:
        d = config.STATE / "vault-backups"
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        name = rel.replace("/", "__")
        atomic_write(d / f"{stamp}__{name}", text, mode=0o600)
    except OSError:
        pass  # git history still has the old version


def append(rel: str, markdown: str, message: str | None = None) -> dict:
    """Append a markdown block (e.g. tool results) to an existing dossier and commit."""
    markdown = (markdown or "").replace("\r", "").strip()
    if not markdown:
        raise VaultError("Nothing to append")
    if len(markdown.encode("utf-8")) > 200_000:
        raise VaultError("Block too large (max. 200 kB)", 413)
    with _lock:
        p = safe_path(rel, dirs=set(config.GROUPS.values()) | {"Quellen"}, exts={".md"})
        current = p.read_text("utf-8", errors="replace")
        content = current.rstrip("\n") + "\n\n" + markdown + "\n"
        ensure_parent(p)
        atomic_write(p, content, mode=0o600, uid=0, gid=0)
        head = _commit(rel, _clean_msg(message, f"OPSAT: {rel} appended"))
    return {"path": rel, "etag": etag(content), "commit": head, "changed": True}


def all_items() -> list[dict]:
    """Every dossier of every group (for pickers)."""
    out = []
    for key in config.GROUPS:
        for it in list_group(key):
            out.append({**it, "group": key})
    return out


def templates() -> list[str]:
    d = _root() / "_templates"
    return sorted(p.name for p in d.glob("*.md")) if d.is_dir() else []


def create(group: str, title: str, template: str | None = None) -> dict:
    folder = config.GROUPS.get(group)
    if not folder:
        raise VaultError("Unknown group", 404)
    title = (title or "").strip()
    if not _NAME_RE.match(title) or title.startswith(".") or title.strip(". ") == "":
        raise VaultError("Invalid title (no / \\ : * ? \" < > |)")
    tpl_name = template or config.TEMPLATES.get(group)
    body = f"# {title}\n"
    if tpl_name:
        if tpl_name not in templates():
            raise VaultError("Unknown template", 404)
        tpl = (_root() / "_templates" / tpl_name).read_text("utf-8")
        today = dt.date.today().isoformat()
        body = tpl.replace("{{title}}", title).replace("{{date}}", today)
    rel = f"{folder}/{title}.md"
    with _lock:
        p = safe_path(rel, dirs=set(config.GROUPS.values()), exts={".md"}, must_exist=False)
        if p.exists():
            raise VaultError("A dossier with this title already exists", 409)
        ensure_parent(p)
        atomic_write(p, body, mode=0o600, uid=0, gid=0)
        head = _commit(rel, f"OPSAT: {rel} created")
    return {"path": rel, "etag": etag(body), "commit": head}


def delete(rel: str) -> dict:
    with _lock:
        safe_path(rel, dirs=set(config.GROUPS.values()), exts={".md"})
        head = _commit(rel, f"OPSAT: {rel} deleted", remove=True)
    return {"path": rel, "commit": head, "deleted": True}


def recent(limit: int = 8) -> list[dict]:
    rc, out, _ = _git("log", f"-n{int(limit)}", "--date=iso-strict",
                      "--format=\x1e%h\x1f%ad\x1f%s", "--name-only")
    if rc != 0:
        return []
    items = []
    for chunk in out.split("\x1e"):
        if not chunk.strip():
            continue
        head, *files = chunk.strip("\n").split("\n")
        h, date, subj = (head.split("\x1f") + ["", "", ""])[:3]
        items.append({"commit": h, "date": date, "subject": subj,
                      "files": [f for f in files if f.strip()][:6]})
    return items


def head() -> dict:
    rc, out, _ = _git("log", "-1", "--date=iso-strict", "--format=%h\x1f%ad\x1f%s")
    if rc != 0 or not out.strip():
        return {}
    h, date, subj = (out.strip().split("\x1f") + ["", "", ""])[:3]
    return {"commit": h, "date": date, "subject": subj}


def search(q: str, limit: int = 20) -> list[dict]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    terms = [t.lower() for t in q.split() if t][:6]
    root = _root()
    hits = []
    for folder in sorted(config.READ_DIRS - {"Medien"}) + ["Medien"]:
        d = root / folder
        if not d.is_dir():
            continue
        for p in d.glob("*.md"):
            if p.is_symlink():
                continue
            text = p.read_text("utf-8", errors="replace")
            low = text.lower()
            name = p.stem.lower()
            score = sum(low.count(t) for t in terms) + 5 * sum(t in name for t in terms)
            if not all(t in low or t in name for t in terms):
                continue
            idx = min([low.find(t) for t in terms if low.find(t) >= 0] or [0])
            start = max(0, idx - 80)
            snippet = re.sub(r"\s+", " ", text[start:start + 220]).strip()
            hits.append({"path": f"{folder}/{p.name}", "name": p.stem, "folder": folder,
                         "score": score, "snippet": snippet})
    hits.sort(key=lambda h: -h["score"])
    return hits[:limit]
