"""The linked game's files, for the shell's Files panel: read only, whatever the engine.

Cassetto lists the game's folder one folder at a time, finds files by name, and opens a file with the computer's
own program or shows it in the system's file manager. It never creates, renames, moves or deletes a file of the
game: moving a file by hand breaks what refers to it, and only a connector knows how to change those references.

Paths in and out are relative to the game's folder, with "/" between the parts ("art/hero.png"). Nothing outside
that folder is listed or opened.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import game as game_link

MAX_ENTRIES = 2000      # listed in one folder; the rest are counted, so a huge folder stays quick
FIND_MAX = 200          # names Find returns
FIND_LOOK = 100_000     # entries Find looks at before it stops and says so

# The kind of a file, from its extension, for its icon. Engines' own formats sit next to the common ones.
KINDS: dict[str, tuple[str, ...]] = {
    "image": ("png", "jpg", "jpeg", "webp", "gif", "bmp", "tga", "svg", "psd", "ase", "aseprite", "kra", "xcf",
              "exr", "hdr", "dds", "ktx", "ktx2", "tif", "tiff", "ico"),
    "audio": ("wav", "ogg", "mp3", "flac", "opus", "aif", "aiff", "m4a", "mid", "midi", "it", "xm", "mod", "s3m"),
    "video": ("mp4", "webm", "ogv", "mov", "avi", "mkv"),
    "model": ("glb", "gltf", "fbx", "obj", "blend", "dae", "3ds", "ply", "stl", "vox", "usd", "usdz"),
    "font": ("ttf", "otf", "woff", "woff2", "fnt"),
    "scene": ("tscn", "scn", "unity", "prefab", "umap", "uasset", "tmx", "tsx", "ldtk", "rpy", "ink", "yarn", "dialogue"),
    "script": ("gd", "cs", "py", "lua", "js", "mjs", "ts", "c", "h", "cpp", "hpp", "cc", "rs", "go", "hx", "rb",
               "java", "kt", "swift", "gdshader", "shader", "glsl", "hlsl", "wgsl", "sh", "ps1", "bat"),
    "data": ("json", "xml", "yaml", "yml", "toml", "csv", "tsv", "ini", "cfg", "godot", "tres", "res", "asset",
             "meta", "po", "pot", "sqlite", "db"),
    "text": ("txt", "md", "rst", "pdf", "rtf", "doc", "docx", "odt", "html", "htm"),
    "archive": ("zip", "7z", "rar", "tar", "gz", "pck", "pak"),
}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts}

# Opening these with the computer's own program would run them: they can only be shown in their folder.
RUNNABLE = frozenset({
    "exe", "com", "bat", "cmd", "msi", "msc", "ps1", "psm1", "vbs", "vbe", "js", "jse", "wsf", "wsh", "hta", "scr",
    "cpl", "lnk", "url", "reg", "jar", "py", "pyw", "sh", "bash", "zsh", "command", "app", "pkg", "run", "appimage",
    "desktop", "x86_64", "apk",
})


class GameFilesError(ValueError):
    """A request about the game's files that can't be answered, with a message for the person using the app."""


def kind_of(name: str, is_dir: bool = False) -> str:
    if is_dir:
        return "folder"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name.lstrip(".") else ""
    return KIND_OF.get(ext, "file")


def _key(name: str) -> str:
    # macOS keeps names decomposed (e + ´): compare them composed, without case, in every script
    return unicodedata.normalize("NFC", name).casefold()


def folder(core) -> tuple[Path | None, dict]:
    """(the game's folder, or None) and {linked, found, name, why} to show when there isn't one."""
    st = game_link.status(core)
    info = {"linked": bool(st.get("linked")), "found": False, "name": st.get("name") or "", "root": st.get("path") or "",
            "why": ""}
    if not info["linked"]:
        info["why"] = "This project isn't linked to a game."
        return None, info
    p = Path(info["root"]).expanduser()
    if not p.is_dir():
        info["why"] = f"The linked game isn't at {info['root']} any more."
        return None, info
    info["found"] = True
    info["name"] = info["name"] or p.name
    return p.resolve(), info


def _inside(root: Path, rel: str) -> Path:
    """The file or folder `rel` names inside `root`; refuses a path that leads out of it."""
    if not isinstance(rel, str):
        raise GameFilesError("A path in the game is text, such as art/hero.png.")
    raw = rel.replace("\\", "/")
    rel = raw.strip("/")
    parts = PurePosixPath(rel).parts if rel else ()
    if ".." in parts or raw.startswith("/") or (os.name == "nt" and PureWindowsPath(raw).drive):
        raise GameFilesError(f"“{rel}” isn't a path inside the game's folder.")
    p = root.joinpath(*parts).resolve() if parts else root
    if not p.is_relative_to(root):
        raise GameFilesError(f"“{rel}” leads outside the game's folder.")
    return p


def _entry(root: Path, e: os.DirEntry) -> dict:
    try:
        is_dir = e.is_dir()
        st = e.stat()
        size, modified = (0 if is_dir else st.st_size), int(st.st_mtime)
    except OSError:
        is_dir, size, modified = False, 0, 0
    rel = Path(e.path).relative_to(root).as_posix()
    return {"name": e.name, "path": rel, "dir": is_dir, "kind": kind_of(e.name, is_dir), "size": size, "modified": modified}


def _order(x: dict) -> tuple:
    return (not x["dir"], _key(x["name"]), x["name"])


def list_folder(core, rel: str = "") -> dict:
    """{linked, found, name, why, path, entries: [{name, path, dir, kind, size, modified}], more, hidden}: one folder
    of the game, its folders first. Names starting with a dot (the engine's caches, version control) are hidden and
    counted; past MAX_ENTRIES the rest are counted in `more`."""
    root, info = folder(core)
    out = {**info, "path": "", "entries": [], "more": 0, "hidden": 0}
    if root is None:
        return out
    p = _inside(root, rel)
    if not p.is_dir():
        raise GameFilesError(f"There is no folder “{rel}” in the game any more." if not p.exists()
                             else f"“{rel}” is a file, not a folder.")
    out["path"] = p.relative_to(root).as_posix() if p != root else ""
    entries, hidden = [], 0
    try:
        with os.scandir(p) as it:
            for e in it:
                if e.name.startswith("."):
                    hidden += 1
                else:
                    entries.append(_entry(root, e))
    except PermissionError as e:
        raise GameFilesError(f"Cassetto isn't allowed to read “{out['path'] or info['name']}”.") from e
    entries.sort(key=_order)
    out["entries"], out["more"], out["hidden"] = entries[:MAX_ENTRIES], max(0, len(entries) - MAX_ENTRIES), hidden
    return out


def find(core, q: str) -> dict:
    """{linked, found, name, why, q, hits: [entry...], more, stopped}: the files and folders whose name holds `q`
    (any case, any script), anywhere in the game, hidden ones left out. At most FIND_MAX hits; it stops looking after
    FIND_LOOK entries and says so (`stopped`)."""
    root, info = folder(core)
    q = q.strip() if isinstance(q, str) else ""
    out = {**info, "q": q, "hits": [], "more": False, "stopped": False}
    if root is None or not q:
        return out
    want, hits, looked, todo = _key(q), [], 0, [root]
    while todo and not out["more"]:
        d = todo.pop()
        try:
            with os.scandir(d) as it:
                kids = sorted(it, key=lambda e: _key(e.name), reverse=True)
        except OSError:
            continue
        for e in kids:
            if e.name.startswith("."):
                continue
            looked += 1
            if looked > FIND_LOOK:
                out["stopped"] = True
                todo = []
                break
            if want in _key(e.name):
                if len(hits) == FIND_MAX:
                    out["more"] = True
                    break
                hits.append(_entry(root, e))
            try:
                if e.is_dir(follow_symlinks=False):
                    todo.append(Path(e.path))
            except OSError:
                pass
    hits.sort(key=lambda x: (x["path"].count("/"), _key(x["path"])))
    out["hits"] = hits
    return out


def command(path: Path, how: str, platform: str = sys.platform) -> list[str] | None:
    """The command that opens `path` ("open") or shows it in the file manager ("show") on `platform`. None means
    os.startfile, Windows' own way of opening a file with its program."""
    if how == "open":
        if platform == "win32":
            return None
        return ["open", str(path)] if platform == "darwin" else ["xdg-open", str(path)]
    if platform == "win32":
        return ["explorer", "/select,", str(path)]
    if platform == "darwin":
        return ["open", "-R", str(path)]
    if shutil.which("dbus-send"):     # the file managers of GNOME, KDE and others select the file when asked this way
        return ["dbus-send", "--session", "--dest=org.freedesktop.FileManager1", "--type=method_call",
                "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems",
                f"array:string:{path.as_uri()}", "string:"]
    return ["xdg-open", str(path.parent)]


def _launch(cmd: list[str] | None, path: Path) -> None:
    """Starts the program and leaves it running on its own (tests replace this)."""
    if cmd is None:
        os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606 - Windows only
        return
    if not shutil.which(cmd[0]):
        raise GameFilesError(f"This computer has no {cmd[0]} command to open files with.")
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def open_path(core, rel: str, how: str = "open") -> dict:
    """Opens a file of the game with the computer's program (how="open"), or shows it in the file manager
    (how="show"). A folder, or a file that would run as a program, is only shown. Says what it did."""
    if how not in ("open", "show"):
        raise GameFilesError("how is “open” or “show”.")
    root, info = folder(core)
    if root is None:
        raise GameFilesError(info["why"])
    p = _inside(root, rel)
    if not p.exists():
        raise GameFilesError(f"There is no “{rel}” in the game any more.")
    name = p.relative_to(root).as_posix() if p != root else info["name"]
    if how == "open" and p.is_dir():
        raise GameFilesError(f"“{name}” is a folder: show it in the file manager instead.")
    if how == "open" and p.suffix.lower().lstrip(".") in RUNNABLE:
        raise GameFilesError(f"“{name}” would run as a program: Cassetto only shows it in its folder.")
    try:
        _launch(command(p, how), p)
    except OSError as e:
        raise GameFilesError(f"Couldn't {'open' if how == 'open' else 'show'} “{name}”: {e.strerror or e}.") from e
    return {"done": how, "path": p.relative_to(root).as_posix() if p != root else "",
            "text": f"Opened “{name}”." if how == "open" else f"Showed “{name}” in the file manager."}
