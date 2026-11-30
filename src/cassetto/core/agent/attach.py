"""Files the person attaches to a message for the agent: photos, videos, any file.

A file picked in the system's own dialog is linked where it is (nothing is copied). One dropped on the panel,
pasted or picked in a plain browser comes without its path, so its bytes are kept in Cassetto's cache
(`upload_dir`) and that copy is linked. Each goes to the agent as an ACP content block: a picture as an image the
agent can look at (when it says it takes images and the picture isn't too big), anything else as a link to the
file (`resource_link`, which every agent takes), and a line naming the files, which agents that only read text
still understand. Nothing here assumes a kind of game or an engine.
"""
from __future__ import annotations

import base64
import mimetypes
import os
import re
import secrets
import shutil
import time
from pathlib import Path

MAX_FILES = 12                          # attached to one message
MAX_UPLOAD = 512 * 1024 * 1024          # a file dropped or pasted (its bytes come with it)
IMAGE_INLINE_MAX = 5 * 1024 * 1024      # a picture bigger than this goes as a link, not as an image
UPLOADS_KEPT_DAYS = 14
IMAGE_MIMES = {"image/png", "image/jpeg", "image/gif", "image/webp"}   # what agents take as images
_ATTACHED_RE = re.compile(r"\n?\[Attached: ([^\n]*)\]\s*$")
_SEP = " ; "


def upload_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "cassetto" / "agent-uploads"


def mime_of(path: str) -> str:
    m, _ = mimetypes.guess_type(path)
    if not m and path.lower().endswith(".webp"):
        m = "image/webp"
    return m or "application/octet-stream"


def kind_of(mime: str) -> str:
    top = mime.split("/", 1)[0]
    return top if top in ("image", "video", "audio") else "file"


def describe(paths, limit: int = MAX_FILES) -> list[dict]:
    """The files at these paths, checked: each must be a file that is there and can be read. All or nothing: one
    wrong path refuses them all, saying which and why."""
    if not isinstance(paths, (list, tuple)):
        raise ValueError("files must be a list of paths.")
    if len(paths) > limit:
        raise ValueError(f"Too many files for one message ({len(paths)}; up to {limit}).")
    out, seen = [], set()
    for raw in paths:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("A file's path is empty.")
        p = Path(raw.strip()).expanduser()
        if not p.is_absolute():
            raise ValueError(f"{raw}: give the whole path to the file.")
        try:
            p = p.resolve()
            st = p.stat()
        except OSError:
            raise ValueError(f"{raw}: there is no such file.") from None
        if not p.is_file():
            raise ValueError(f"{raw}: that is a folder, not a file.")
        if not os.access(p, os.R_OK):
            raise ValueError(f"{raw}: Cassetto can't read it.")
        if str(p) in seen:
            continue
        seen.add(str(p))
        mime = mime_of(str(p))
        out.append({"path": str(p), "name": p.name, "size": st.st_size, "mime": mime, "kind": kind_of(mime)})
    return out


def _clean_name(name: str) -> str:
    name = Path(str(name or "").replace("\\", "/")).name.strip()
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", name).strip(". ")
    return name[:180] or "file"


def save_upload(name: str, data: bytes) -> dict:
    """Keeps the bytes of a file dropped or pasted (it has no path of its own) and describes the copy."""
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > MAX_UPLOAD:
        raise ValueError(f"That file is too big ({len(data) // (1024 * 1024)} MB; up to {MAX_UPLOAD // (1024 * 1024)} MB).")
    prune_uploads()
    folder = upload_dir() / f"{time.strftime('%Y%m%d')}-{secrets.token_hex(4)}"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / _clean_name(name)
    f.write_bytes(data)
    return describe([str(f)])[0]


def prune_uploads(days: int = UPLOADS_KEPT_DAYS) -> None:
    """Copies older than `days` go: the conversation that needed them is long done."""
    root = upload_dir()
    if not root.is_dir():
        return
    cut = time.time() - days * 86400
    for d in root.iterdir():
        try:
            if d.is_dir() and d.stat().st_mtime < cut:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def blocks(files: list[dict], caps: dict | None) -> list[dict]:
    """The ACP content blocks for the attached files: a line naming them, then a picture as an image (if the agent
    takes images) or a link to the file."""
    if not files:
        return []
    prompt_caps = ((caps or {}).get("promptCapabilities") or {}) if isinstance(caps, dict) else {}
    out = [{"type": "text", "text": attached_line(files)}]
    for f in files:
        p = Path(f["path"])
        if f["kind"] == "image" and prompt_caps.get("image") and f["mime"] in IMAGE_MIMES and f["size"] <= IMAGE_INLINE_MAX:
            try:
                out.append({"type": "image", "mimeType": f["mime"], "data": base64.b64encode(p.read_bytes()).decode("ascii"),
                            "uri": p.as_uri()})
                continue
            except OSError:
                pass
        out.append({"type": "resource_link", "uri": p.as_uri(), "name": f["name"], "mimeType": f["mime"], "size": f["size"]})
    return out


def attached_line(files: list[dict]) -> str:
    return "[Attached: " + _SEP.join(f["path"] for f in files) + "]"


def split_attached(text: str) -> tuple[str, list[dict]]:
    """A message as the agent tells it back (loading a conversation): what was written, and the files that went
    with it (from the line `attached_line` wrote), described as far as they are still there."""
    m = _ATTACHED_RE.search(text or "")
    if not m:
        return text, []
    files = []
    for path in m.group(1).split(_SEP):
        path = path.strip()
        if not path:
            continue
        mime = mime_of(path)
        try:
            size = Path(path).stat().st_size
        except OSError:
            size = None
        files.append({"path": path, "name": Path(path).name, "size": size, "mime": mime, "kind": kind_of(mime)})
    return (text[:m.start()] + text[m.end():]).strip(), files
