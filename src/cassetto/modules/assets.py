"""Assets as a Cassetto module: every file the game is made of, sorted by kind, with what uses what, where each one
is in the world, how far along it is, and where it came from.

Two places hold assets:
  - the linked game's folder ("game"), read through the game's connector (plastico.connectors): which folders and
    files are the engine's own, what each text file names (its scenes, resources, code), and, only when the
    connector knows how its engine refers to files, writing (a new file or a new version of one, moving and
    renaming with every reference following, deleting), each change backed up and undoable;
  - the project's own library ("library", assets/library/): concept art, references, sketches, sounds to try, which
    aren't in the game. Cassetto owns it: anything can be added, moved or deleted there, with the same undo.

A file's kind is its extension (pictures, 3D models, sound, video, fonts, data...), plus the engine's own kinds the
connector names (scenes, code, shaders, resources). What the person writes about a file is kept here, by its key
("game/<path>" or "library/<path>"): a status (placeholder, draft, final), tags, notes, who works on it, where it
came from (own work, third party, generated), its author and licence, and links to the rest of the project
(scenes, characters, items, acts, charts). Planned assets are the ones not made yet: a name, a kind, a status, links,
and later the file that is it.

Data:   <project>/assets/assets.json   what is written about the files and the planned assets ("v": 1)
        <project>/assets/library/      the project's own files
        <project>/backups/assets/<time>/, backups/assets-library/<time>/   what each change replaced (undo)
        <project>/backups/assets-redo/<time>/, backups/assets-library-redo/<time>/   what each undo replaced (redo)
Offers: assets.summary     how many assets of each kind, planned, problems: for the project tree
        assets.for_refs    the assets of scenes, characters, items, acts: for Plastico, Characters, Puzzle Charts
        assets.rename_ref  a scene's or character's id changed: the links follow
        assets.named       which of these keys are there, with their names
        assets.find        the files whose path has some words
        assets.checks      what is worth a look (missing, unused, duplicates, too big, no licence)
Uses:   world.game_files, world.catalog, world.game_characters, characters.cast, puzzles.charts
Tools:  assets_* and asset_* for AI agents (see tools())
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from plastico.files import FileBusy, read_json, save_file

from ..core.modules import Interface, Module, Tool, schema, titled, with_suite_look
from ..integrations import game as game_link
from ..paths import ASSETS_WEB

META_VERSION = 1
MAX_FILES = 60000
MAX_TEXT = 2 * 1024 * 1024            # text files bigger than this aren't read for references
MAX_UPLOAD = 512 * 1024 * 1024
MAX_META = 8 * 1024 * 1024
SOURCES = ("game", "library")
LIB = "library"

# what a file is, by its extension: the same for every engine (a connector adds its engine's own kinds)
KINDS = ["image", "model", "audio", "video", "font", "scene", "script", "shader", "resource", "data", "other"]
KIND_LABEL = {"image": "Pictures", "model": "3D models", "audio": "Sound", "video": "Video", "font": "Fonts",
              "scene": "Scenes", "script": "Code", "shader": "Shaders", "resource": "Resources", "data": "Data and text",
              "other": "Other"}
EXT_KIND = {}
for _k, _exts in {
    "image": "png jpg jpeg webp gif bmp tga svg psd tif tiff dds ktx ktx2 exr hdr ico kra ase aseprite xcf",
    "model": "glb gltf obj fbx blend dae 3ds stl ply vox usd usda usdz abc",
    "audio": "ogg wav mp3 flac opus aif aiff m4a mid midi xm mod it s3m",
    "video": "ogv webm mp4 mov avi mkv m4v",
    "font": "ttf otf woff woff2 fnt pfb",
    "scene": "tmx ldtk unity umap",
    "script": "py lua js mjs ts cs cpp cc c h hpp rs go rb java kt swift hx rpy",
    "shader": "glsl hlsl frag vert shader wgsl fx",
    "data": "json yaml yml toml csv tsv xml ini cfg txt md po pot",
}.items():
    for _e in _exts.split():
        EXT_KIND["." + _e] = _k
BROWSER_IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico"}
PIL_IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tga", ".psd", ".tif", ".tiff", ".dds", ".ico"}
CTYPE = {".ogg": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".flac": "audio/flac",
         ".m4a": "audio/mp4", ".ogv": "video/ogg", ".webm": "video/webm", ".mp4": "video/mp4", ".m4v": "video/mp4",
         ".mov": "video/quicktime", ".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2",
         ".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".obj": "text/plain", ".svg": "image/svg+xml",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
         ".bmp": "image/bmp", ".ico": "image/x-icon"}

STATUSES = ("placeholder", "draft", "final")                 # a file's; a planned asset also has "todo"
PLAN_STATUSES = ("todo",) + STATUSES
STATUS_LABEL = {"": "Not set", "todo": "To do", "placeholder": "Placeholder", "draft": "Draft", "final": "Final"}
ORIGINS = ("own", "third", "generated")                       # own work, from someone else, made by a tool (AI)
REF_KINDS = ("scene", "character", "item", "act", "chart")
TEXT_FIELDS = {"notes": 4000, "owner": 120, "author": 200, "licence": 120, "url": 500}
BIG_PX = 4096
BIG_WAV = 8 * 1024 * 1024
ID_RE = re.compile(r"^[a-z0-9_]{1,64}$")
_BAD_NAME = re.compile(r'[<>:"|?*\x00-\x1f\\]')
THUMBS = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "cassetto" / "thumbs"


def kind_of(rel: str, engine_kinds: dict | None = None) -> str:
    ext = os.path.splitext(rel)[1].lower()
    return (engine_kinds or {}).get(ext) or EXT_KIND.get(ext) or "other"


def check_rel(rel: str, what: str = "path") -> str:
    """A path inside a source, as the person or an agent gives it: refused, never changed, when it can't be one."""
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError(f"A {what} is needed.")
    if rel != rel.strip() or rel.startswith("/") or "//" in rel or len(rel) > 240:
        raise ValueError(f"{rel!r} isn't a path inside the folder (like art/kitchen/table.png).")
    parts = rel.split("/")
    if any(p in ("", ".", "..") or p.startswith(".") or p != p.strip() for p in parts):
        raise ValueError(f"{rel!r} isn't a path inside the folder: no '..', no parts starting with '.', no spaces around a part.")
    if _BAD_NAME.search(rel):
        raise ValueError(f"{rel!r} has a character file names can't have on every system (< > : \" | ? * \\).")
    if "." not in parts[-1]:
        raise ValueError(f"{rel!r} has no extension (.png, .ogg…): Cassetto can't tell what kind of file it is.")
    return rel


def key_of(src: str, rel: str) -> str:
    return f"{src}/{rel}"


def split_key(key: str) -> tuple[str, str]:
    src, _, rel = str(key or "").partition("/")
    if src not in SOURCES or not rel:
        raise ValueError(f"{key!r} isn't an asset's key (game/<path> or library/<path>; assets_list lists them).")
    return src, rel


def _walk(root: Path, skip_dirs: set, sidecars: tuple, limit: int = MAX_FILES) -> tuple[dict, bool]:
    """{rel: (size, mtime_ns)} of a folder's files, and whether it stopped at `limit`."""
    out: dict[str, tuple[int, int]] = {}
    root = Path(root)
    if not root.is_dir():
        return out, False
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            it = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            continue
        for e in it:
            if e.name.startswith("."):
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    if e.name not in skip_dirs:
                        stack.append(Path(e.path))
                    continue
                if not e.is_file(follow_symlinks=False) or (sidecars and e.name.endswith(sidecars)) or e.name.endswith(".cassetto-tmp"):
                    continue
                st = e.stat()
            except OSError:
                continue
            out[Path(e.path).relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns)
            if len(out) >= limit:
                return out, True
    return out, False


def _image_info(f: Path) -> dict:
    from PIL import Image
    try:
        with Image.open(f) as im:
            info = {"w": im.width, "h": im.height, "alpha": im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)}
            n = getattr(im, "n_frames", 1)
            if n and n > 1:
                info["frames"] = n
            return info
    except Exception:  # noqa: BLE001 - whatever Pillow can't read: no size, nothing else
        return {}


def _svg_info(f: Path) -> dict:
    try:
        head = f.read_bytes()[:4000].decode("utf-8", "replace")
    except OSError:
        return {}
    m = re.search(r'<svg[^>]*?\bwidth="([\d.]+)(?:px)?"[^>]*?\bheight="([\d.]+)(?:px)?"', head, re.S) or \
        re.search(r'<svg[^>]*?\bviewBox="[\d.\-]+[ ,]+[\d.\-]+[ ,]+([\d.]+)[ ,]+([\d.]+)"', head, re.S)
    return {"w": round(float(m.group(1))), "h": round(float(m.group(2))), "alpha": True} if m else {}


def _hash(f: Path) -> str:
    h = hashlib.blake2b(digest_size=16)
    with open(f, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class AssetsModule(Module):
    id = "assets"
    title = "Assets"
    data_version = 1
    web_dir = ASSETS_WEB
    api_prefixes = ("assets",)

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.RLock()
        self._info: dict[str, tuple] = {}        # abs path -> (size, mtime, info): what reading a file found
        self._graph: dict | None = None          # the last index of the files, and the stamp it was made for

    # --- storage ---
    @property
    def lib_dir(self) -> Path:
        d = self.ctx.data_dir / LIB
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def meta_file(self) -> Path:
        return self.ctx.data_dir / "assets.json"

    def open(self, ctx) -> None:
        super().open(ctx)
        self._graph = None
        self.lib_dir
        if self.meta_file.exists():
            try:
                d = read_json(self.meta_file)
            except ValueError:
                d = None
            if isinstance(d, dict) and int(d.get("v", 1)) > META_VERSION:
                from ..core.project import ProjectError
                raise ProjectError("This project's assets.json was saved by a newer Cassetto. Update Cassetto to open it.")

    def meta(self) -> dict:
        try:
            d = read_json(self.meta_file)
        except FileBusy:
            raise            # not "nothing written yet": a save would write over all of it
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict):
            d = {}
        files = d.get("files") if isinstance(d.get("files"), dict) else {}
        planned = d.get("planned") if isinstance(d.get("planned"), dict) else {}
        return {"v": META_VERSION, "files": {k: v for k, v in files.items() if isinstance(v, dict)},
                "planned": {k: v for k, v in planned.items() if isinstance(v, dict) and ID_RE.match(k)}}

    def problems(self) -> list[str]:
        if not self.meta_file.exists():
            return []
        try:
            d = read_json(self.meta_file)
            return [] if isinstance(d, dict) else ["assets/assets.json isn't an object: what was written about the assets isn't shown."]
        except (OSError, ValueError) as e:
            return [f"assets/assets.json can't be read ({e}): what was written about the assets isn't shown. Fix or remove it."]

    def save_meta(self, d: dict) -> None:
        if self.problems():
            raise ValueError(self.problems()[0] + " Nothing was saved, so it isn't overwritten.")
        files = {k: v for k, v in d["files"].items() if any(v.get(f) for f in ("status", "tags", "links", "origin", *TEXT_FIELDS))}
        raw = json.dumps({"v": META_VERSION, "files": files, "planned": d["planned"]}, ensure_ascii=False, indent=1) + "\n"
        if len(raw) > MAX_META:
            raise ValueError("What is written about the assets is too big to save.")
        save_file(self.meta_file, raw)

    # --- the game ---
    def _game(self):
        """(connector, game folder, world.game_files) or (None, None, files)."""
        return game_link.connector(self.ctx.core)

    def _rules(self, con) -> dict:
        from plastico.connectors.base import ASSET_SKIP_DIRS, ASSET_TEXT
        return con.asset_rules() if con else {"skip_dirs": set(ASSET_SKIP_DIRS), "sidecars": (), "kinds": {}, "text": set(ASSET_TEXT), "roots": []}

    def _file_info(self, f: Path, rel: str, size: int, mtime: int, kind: str, con, rules: dict) -> dict:
        k = str(f)
        hit = self._info.get(k)
        if hit and hit[0] == size and hit[1] == mtime:
            return hit[2]
        info: dict = {}
        ext = os.path.splitext(rel)[1].lower()
        if ext == ".svg":
            info.update(_svg_info(f))
        elif kind == "image" and ext in PIL_IMAGE and size < 200 * 1024 * 1024:
            info.update(_image_info(f))
        if con is not None and ext in rules["text"] and size <= MAX_TEXT:
            try:
                t = f.read_text(encoding="utf-8", errors="replace")
                info["scan"] = con.asset_scan(rel, t)
            except OSError:
                pass
        elif con is None and ext in rules["text"] and size <= MAX_TEXT:
            from plastico.connectors.base import Connector
            try:
                info["scan"] = Connector.asset_scan(Connector(), rel, f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
        self._info[k] = (size, mtime, info)
        if len(self._info) > 4 * MAX_FILES:
            self._info.clear()
        return info

    def graph(self) -> dict:
        """The files of both places with what reading them found, the uses between them, the world's scenes they are
        in, and what is missing. Made again only when a file appears, goes or changes (its size or time)."""
        with self._lock:
            con, root, files = self._game()
            rules = self._rules(con)
            game_files, stopped = _walk(root, rules["skip_dirs"], tuple(rules["sidecars"])) if root else ({}, False)
            lib_files, _ = _walk(self.lib_dir, set(), ())
            scenes = dict(files.get("scenes") or {})
            stamp = hashlib.blake2b(json.dumps([str(root), con.id if con else "", sorted(game_files.items()),
                                                sorted(lib_files.items()), sorted(scenes.items())]).encode(), digest_size=16).hexdigest()
            if self._graph and self._graph["stamp"] == stamp:
                return self._graph
            t0 = time.monotonic()
            entries: dict[str, dict] = {}
            for src, base, fl in (("game", root, game_files), (LIB, self.lib_dir, lib_files)):
                for rel, (size, mtime) in fl.items():
                    kind = kind_of(rel, rules["kinds"] if src == "game" else None)
                    info = self._file_info(Path(base) / rel, rel, size, mtime, kind, con if src == "game" else None, rules)
                    e = {"key": key_of(src, rel), "src": src, "path": rel, "name": rel.rsplit("/", 1)[-1], "kind": kind,
                         "ext": os.path.splitext(rel)[1].lower(), "size": size, "mtime": mtime // 1_000_000}
                    for x in ("w", "h", "alpha", "frames"):
                        if x in info:
                            e[x] = info[x]
                    e["_scan"] = info.get("scan")
                    entries[e["key"]] = e
            # what uses what, inside each place
            uses: dict[str, list[str]] = {}
            missing: list[dict] = []
            for src in SOURCES:
                rels = {e["path"] for e in entries.values() if e["src"] == src}
                names: dict[str, list[str]] = {}
                for r in rels:
                    names.setdefault(r.rsplit("/", 1)[-1].lower(), []).append(r)
                uids = {}
                if src == "game" and con is not None:
                    for e in entries.values():
                        if e["src"] == "game" and (e["_scan"] or {}).get("uid"):
                            uids[e["_scan"]["uid"]] = e["path"]
                    uids.update(con.asset_uids(root, sorted(rels)))
                ctx = {"files": rels, "uids": uids, "names": names}
                resolver = con if (src == "game" and con is not None) else None
                for e in [x for x in entries.values() if x["src"] == src and x["_scan"]]:
                    out = []
                    for tok in e["_scan"].get("refs") or []:
                        if resolver is not None:
                            hit, miss = resolver.asset_resolve(tok, e["path"], ctx)
                        else:
                            from plastico.connectors.base import Connector
                            hit, miss = Connector.asset_resolve(Connector(), tok, e["path"], ctx)
                        if hit and hit != e["path"]:
                            out.append(key_of(src, hit))
                        elif miss:
                            missing.append({"from": e["key"], "name": tok})
                    if out:
                        uses[e["key"]] = list(dict.fromkeys(out))
            used_by: dict[str, list[str]] = {}
            for a, bs in uses.items():
                for b in bs:
                    used_by.setdefault(b, []).append(a)
            # the world's scenes: each scene's file, and every file it uses, down through what those use, but not
            # into another scene of the world (a door to the next room isn't the next room's art)
            scene_of = {key_of("game", rel): sid for sid, rel in scenes.items() if key_of("game", rel) in entries}
            in_scenes: dict[str, list[str]] = {}
            scene_assets: dict[str, list[str]] = {}
            for k, sid in scene_of.items():
                seen = {k}
                todo = [k]
                while todo:
                    x = todo.pop()
                    for y in uses.get(x, []):
                        if y in seen:
                            continue
                        seen.add(y)
                        if y not in scene_of:
                            todo.append(y)
                scene_assets[sid] = sorted(seen)
                for y in seen:
                    in_scenes.setdefault(y, []).append(sid)
            for e in entries.values():
                e.pop("_scan", None)
            roots = {key_of("game", r) for r in rules.get("roots") or []}
            if files.get("start"):
                roots |= {k for k, sid in scene_of.items() if sid == files["start"]}
            self._graph = {"stamp": stamp, "entries": entries, "uses": uses, "used_by": used_by, "missing": missing,
                           "scene_of": scene_of, "scene_assets": scene_assets, "in_scenes": in_scenes, "roots": sorted(roots),
                           "root": str(root) if root else "", "connector": con.info() if con else None,
                           "left_out": rules.get("left_out", ""), "stopped": stopped, "items": list(files.get("items") or []),
                           "linked": bool(files.get("path")), "ms": round((time.monotonic() - t0) * 1000)}
            return self._graph

    # --- what each asset is, with what is written about it ---
    def _merge(self, e: dict, g: dict, m: dict) -> dict:
        x = dict(e)
        meta = m["files"].get(e["key"]) or {}
        x["status"] = meta.get("status", "") if meta.get("status") in STATUSES else ""
        x["tags"] = [t for t in meta.get("tags") or [] if isinstance(t, str)]
        x["links"] = [r for r in meta.get("links") or [] if isinstance(r, str)]
        x["origin"] = meta.get("origin", "") if meta.get("origin") in ORIGINS else ""
        for f in TEXT_FIELDS:
            x[f] = meta.get(f, "") if isinstance(meta.get(f), str) else ""
        x["uses"] = g["uses"].get(e["key"], [])
        x["used_by"] = g["used_by"].get(e["key"], [])
        x["scenes"] = g["in_scenes"].get(e["key"], [])
        if e["key"] in g["scene_of"]:
            x["scene"] = g["scene_of"][e["key"]]
        return x

    def assets(self) -> list[dict]:
        g, m = self.graph(), self.meta()
        return [self._merge(e, g, m) for e in g["entries"].values()]

    def planned(self) -> list[dict]:
        out = []
        for pid, p in self.meta()["planned"].items():
            out.append({"id": pid, "name": str(p.get("name") or ""), "kind": p.get("kind") if p.get("kind") in KINDS else "other",
                        "status": p.get("status") if p.get("status") in PLAN_STATUSES else "todo",
                        "owner": str(p.get("owner") or ""), "notes": str(p.get("notes") or ""),
                        "links": [r for r in p.get("links") or [] if isinstance(r, str)], "file": str(p.get("file") or ""),
                        "created": p.get("created", 0) if isinstance(p.get("created"), int) else 0})
        return sorted(out, key=lambda p: (p["status"] == "final", p["created"]))

    # --- the rest of the project, for links and checks ---
    def _project(self) -> dict:
        cat = self.ctx.optional("world.catalog") or {}
        cast = (self.ctx.optional("characters.cast") or {}).get("characters")
        if cast is None:
            cast = [{"id": "player", "name": "The player"}] + [{"id": p, "name": n} for p, n in cat.get("people") or [] if p != "player"]
        charts = (self.ctx.optional("puzzles.charts") or {}).get("charts", [])
        items: dict[str, str] = {i: i for i in self.graph()["items"]}
        for c in charts:
            for n in c.get("nodes", []):
                if n.get("kind") in ("item", "combo") and n.get("gid"):
                    items.setdefault(n["gid"], n.get("title") or n["gid"])
        return {"scenes": [[h["id"], h["name"], h["act"]] for h in cat.get("hierarchy") or [] if not h.get("delete")],
                "acts": cat.get("acts") or [], "cast": [[c["id"], c["name"]] for c in cast],
                "charts": [[c["id"], c.get("name") or "Untitled chart", str(c.get("act", ""))] for c in charts],
                "items": sorted(([i, t] for i, t in items.items()), key=lambda x: x[0])}

    def check_links(self, links, proj: dict | None = None) -> list[str]:
        if not isinstance(links, list) or not all(isinstance(r, str) for r in links):
            raise ValueError("links is a list like [\"scene:kitchen\", \"character:elda\", \"item:key\", \"act:1\", \"chart:act_1\"].")
        proj = proj or self._project()
        known = {"scene": {s[0] for s in proj["scenes"]}, "character": {c[0] for c in proj["cast"]},
                 "item": {i[0] for i in proj["items"]}, "act": {a[0] for a in proj["acts"]}, "chart": {c[0] for c in proj["charts"]}}
        for r in links:
            kind, _, rid = r.partition(":")
            if kind not in REF_KINDS or not rid:
                raise ValueError(f"{r!r} isn't a link: it is kind:id, the kinds {', '.join(REF_KINDS)}.")
            if rid not in known[kind]:
                some = ", ".join(sorted(known[kind])[:12]) or "none"
                raise ValueError(f"No {kind} {rid!r} in the project to link to (some there are: {some}).")
        return list(dict.fromkeys(links))

    def for_refs(self, refs: list[str]) -> dict:
        """The interface: {ref: [{key, name, kind, status, by}]} for scenes, characters, items, acts, charts. `by`:
        "linked" (by hand), "game" (the scene's file uses it, or the game keeps it with the character)."""
        if not isinstance(refs, list):
            raise ValueError("refs is a list of kind:id")
        g, m = self.graph(), self.meta()
        out: dict[str, list] = {r: [] for r in refs if isinstance(r, str)}
        seen: set[tuple[str, str]] = set()

        def add(r, key, by):
            e = g["entries"].get(key)
            if e is None or r not in out or (r, key) in seen:
                return
            seen.add((r, key))
            meta = m["files"].get(key) or {}
            out[r].append({"key": key, "name": e["name"], "path": e["path"], "kind": e["kind"], "w": e.get("w"), "h": e.get("h"),
                           "status": meta.get("status", ""), "by": by})
        for key, meta in m["files"].items():
            for r in meta.get("links") or []:
                add(r, key, "linked")
        for r in list(out):
            kind, _, rid = r.partition(":")
            if kind == "scene":
                for key in g["scene_assets"].get(rid, []):
                    add(r, key, "game")
        chars = [r for r in out if r.startswith("character:")]
        if chars:
            gc = self.ctx.optional("world.game_characters") or {}
            for r in chars:
                c = gc.get(r.split(":", 1)[1]) or {}
                d = str(c.get("portrait_dir") or "").removeprefix("res://").strip("/")
                for p in c.get("portraits") or []:
                    add(r, key_of("game", f"{d}/{p}" if d else p), "game")
        kinds = {k: i for i, k in enumerate(KINDS)}
        for r in out:
            # what was linked by hand first, then by kind, the biggest pictures first (a backdrop before an animation's frames)
            out[r].sort(key=lambda x: (x["by"] != "linked", kinds.get(x["kind"], 99), -((x["w"] or 0) * (x["h"] or 0)), x["path"]))
            if len(out[r]) > 200:
                out[r] = out[r][:200]
        return out

    def named(self, keys: list) -> dict:
        """The interface: the assets of these keys that are there, {key: {name, kind}}."""
        entries = self.graph()["entries"]
        return {k: {"name": entries[k]["name"], "kind": entries[k]["kind"]} for k in keys if k in entries}

    def find(self, query: str, limit: int = 40) -> list[dict]:
        """The interface: the first assets, by path, whose path has every word of `query`."""
        words = str(query).lower().split()
        entries = self.graph()["entries"]
        hits = sorted(k for k, e in entries.items() if all(w in e["path"].lower() for w in words))
        return [{"key": k, "name": entries[k]["name"], "kind": entries[k]["kind"]} for k in hits[:max(0, int(limit))]]

    def rename_ref(self, kind: str, old: str, new: str) -> dict:
        """The interface: a scene's or character's id changed; the links naming it follow. {assets: how many changed}."""
        if kind not in REF_KINDS or not old or not new or old == new:
            return {"assets": 0}
        with self._lock:
            d = self.meta()
            n = 0
            for x in list(d["files"].values()) + list(d["planned"].values()):
                links = x.get("links") or []
                if f"{kind}:{old}" in links:
                    x["links"] = list(dict.fromkeys(f"{kind}:{new}" if r == f"{kind}:{old}" else r for r in links))
                    n += 1
            if n:
                self.save_meta(d)
                self.ctx.core.settle(self.id, reason="rename_ref", kind=kind, old=old, new=new)
        return {"assets": n}

    # --- what is worth a look ---
    def checks(self, assets: list[dict] | None = None) -> list[dict]:
        """[{level, id, head, text, keys}] worst first, one per kind of problem (each lists its files)."""
        g = self.graph()
        assets = assets if assets is not None else self.assets()
        by = {a["key"]: a for a in assets}
        out = []
        if g["missing"]:
            names = list(dict.fromkeys(x["name"] for x in g["missing"]))
            out.append({"level": "warn", "id": "missing", "head": f"{len(names)} file{'s' if len(names) != 1 else ''} named but not there",
                        "text": "Files of the game name these, and the game's folder doesn't have them: " + ", ".join(names[:8]) + ("…" if len(names) > 8 else "") + ".",
                        "keys": list(dict.fromkeys(x["from"] for x in g["missing"]))[:500], "names": names[:500],
                        "detail": g["missing"][:500]})
        if g["connector"]:
            roots = set(g["roots"]) | set(g["scene_of"])
            unused = [a["key"] for a in assets if a["src"] == "game" and a["kind"] in ("image", "model", "audio", "video", "font", "scene", "resource", "shader")
                      and not a["used_by"] and a["key"] not in roots and not a["links"]]
            if unused:
                out.append({"level": "info", "id": "unused", "head": f"{len(unused)} unused",
                            "text": "Nothing in the game names them, and they aren't linked to anything in the project. They may be left over, "
                                    "or loaded by a name made in code, which Cassetto can't follow.", "keys": unused[:2000]})
        big = [a["key"] for a in assets if a["kind"] == "image" and max(a.get("w") or 0, a.get("h") or 0) > BIG_PX]
        if big:
            out.append({"level": "warn", "id": "big", "head": f"{len(big)} picture{'s' if len(big) != 1 else ''} bigger than {BIG_PX} px",
                        "text": f"Many graphics cards and phones can't load a picture wider or taller than {BIG_PX} px in one piece.", "keys": big})
        wav = [a["key"] for a in assets if a["ext"] in (".wav", ".aif", ".aiff") and a["size"] > BIG_WAV]
        if wav:
            out.append({"level": "info", "id": "wav", "head": f"{len(wav)} big uncompressed sound{'s' if len(wav) != 1 else ''}",
                        "text": "Over 8 MB each. Compressed (Ogg Vorbis, Opus, MP3) they would take about a tenth of the room; fine for short effects, heavy for music.", "keys": wav})
        dups = self.duplicates(assets)
        if dups:
            out.append({"level": "info", "id": "duplicates", "head": f"{len(dups)} file{'s' if len(dups) != 1 else ''} there twice or more",
                        "text": "The same content under different names: one copy could do.", "keys": [k for grp in dups for k in grp], "groups": dups})
        third = [a["key"] for a in assets if a["origin"] == "third" and not a["licence"]]
        if third:
            out.append({"level": "warn", "id": "licence", "head": f"{len(third)} from someone else, with no licence",
                        "text": "Marked as made by someone else, with no licence written: check you may use them, and how they want to be credited.", "keys": third})
        miss_plan = [p["id"] for p in self.planned() if p["file"] and p["file"] not in by]
        if miss_plan:
            out.append({"level": "warn", "id": "planned-file", "head": f"{len(miss_plan)} planned asset{'s' if len(miss_plan) != 1 else ''} whose file is gone",
                        "text": "The file they were done with was moved or deleted outside Cassetto.", "keys": [], "planned": miss_plan})
        return out

    def duplicates(self, assets: list[dict]) -> list[list[str]]:
        """Groups of files with the same content (media only, from 1 KB): sizes first, then a hash of the ones that match."""
        g = self.graph()
        same: dict[int, list[dict]] = {}
        for a in assets:
            if a["kind"] in ("image", "model", "audio", "video", "font") and a["size"] >= 1024:
                same.setdefault(a["size"], []).append(a)
        out = []
        con, root, _ = self._game()
        for lst in same.values():
            if len(lst) < 2:
                continue
            by: dict[str, list[str]] = {}
            for a in lst:
                f = (Path(root) if a["src"] == "game" and root else self.lib_dir) / a["path"]
                k = str(f)
                hit = self._info.get(k)
                info = hit[2] if hit else {}
                if "hash" not in info:
                    try:
                        info["hash"] = _hash(f)
                    except OSError:
                        continue
                by.setdefault(info["hash"], []).append(a["key"])
            out.extend(sorted(v) for v in by.values() if len(v) > 1)
        return sorted(out)[:500] if g else []

    def suggestions(self, assets: list[dict], proj: dict) -> list[dict]:
        """What the project may still need: scenes with no picture or model, characters with no picture, items with
        no picture. Each says why; planning it is one click (asset_plan)."""
        g = self.graph()
        visual = {a["key"] for a in assets if a["kind"] in ("image", "model")}
        linked: dict[str, set] = {}
        for a in assets:
            for r in a["links"]:
                linked.setdefault(r, set()).add(a["key"])
        planned = {r for p in self.planned() for r in p["links"]}
        out = []
        for sid, name, act in proj["scenes"]:
            r = f"scene:{sid}"
            if r in planned or (linked.get(r, set()) | set(g["scene_assets"].get(sid, []))) & visual:
                continue
            out.append({"ref": r, "name": name, "kind": "image", "act": act,
                        "why": "No picture or 3D model is linked to it" + (", and its file in the game uses none." if sid in g["scene_assets"] else ".")})
        pics = self.ctx.optional("characters.pictures") or {}
        gc = self.ctx.optional("world.game_characters") or {}
        for cid, name in proj["cast"]:
            r = f"character:{cid}"
            if r in planned or linked.get(r, set()) & visual or (gc.get(cid) or {}).get("portraits") or pics.get(cid):
                continue
            out.append({"ref": r, "name": name, "kind": "image", "why": "No picture of them: none on their sheet, in the game, or linked."})
        stems: dict[str, list[str]] = {}
        for a in assets:
            if a["kind"] == "image":
                stems.setdefault(os.path.splitext(a["name"])[0].lower(), []).append(a["key"])
        for iid, title in proj["items"]:
            r = f"item:{iid}"
            if r in planned or linked.get(r, set()) & visual:
                continue
            look = stems.get(iid.lower(), [])
            out.append({"ref": r, "name": title, "kind": "image",
                        "why": "No picture is linked to this item." + (f" {look[0].split('/', 1)[1]} has its name: link it if that is its picture." if look else ""),
                        **({"maybe": look[0]} if look else {})})
        return out

    # --- the whole index, for the page ---
    def index(self) -> dict:
        g = self.graph()
        assets = self.assets()
        proj = self._project()
        con, root, _ = self._game()
        on, why = (con.asset_write_check(root) if con else (False, "No game is linked: the project's library still takes files."
                   if not g["linked"] else "The linked game can't be read, so Assets leaves its files alone."))
        if on and con and not con.asset_ops:
            on, why = False, f"{con.name} doesn't write files."
        counts = {k: 0 for k in KINDS}
        for a in assets:
            counts[a["kind"]] += 1
        return {"root": g["root"], "linked": g["linked"], "connector": g["connector"], "left_out": g["left_out"], "stopped": g["stopped"],
                "write": {"game": {"on": on, "why": why}, "library": {"on": True, "why": ""}}, "library": str(self.lib_dir),
                "kinds": [[k, KIND_LABEL[k], counts[k]] for k in KINDS], "assets": assets, "planned": self.planned(),
                "checks": self.checks(assets), "suggestions": self.suggestions(assets, proj), **proj,
                "statuses": [[s, STATUS_LABEL[s]] for s in ("",) + PLAN_STATUSES], "last": self.last_change(), "next": self.next_redo(),
                "problems": self.problems(), "ms": g["ms"]}

    def summary(self) -> dict:
        g = self.graph()
        counts: dict[str, int] = {}
        for e in g["entries"].values():
            counts[e["kind"]] = counts.get(e["kind"], 0) + 1
        pl = self.planned()
        return {"assets": len(g["entries"]), "game": sum(1 for e in g["entries"].values() if e["src"] == "game"),
                "library": sum(1 for e in g["entries"].values() if e["src"] == LIB), "kinds": counts,
                "planned": len(pl), "todo": sum(1 for p in pl if p["status"] != "final"),
                "missing": len({x["name"] for x in g["missing"]}), "problems": self.problems()}

    def summary_iface(self) -> dict:
        s = self.summary()
        s["kinds"] = [[k, KIND_LABEL[k], s["kinds"].get(k, 0)] for k in KINDS if s["kinds"].get(k)]
        return s

    # --- writing what is said about the files ---
    def check_fields(self, f: dict, plan: bool = False) -> dict:
        allowed = {"status", "tags", "links", "origin", *TEXT_FIELDS} | ({"name", "kind", "file"} if plan else set())
        if not isinstance(f, dict):
            raise ValueError("fields is an object.")
        bad = [k for k in f if k not in allowed]
        if bad:
            raise ValueError(f"Unknown fields {', '.join(bad)}: {'a planned asset' if plan else 'an asset'} has {', '.join(sorted(allowed))}.")
        out = {}
        if "status" in f:
            ok = PLAN_STATUSES if plan else ("",) + STATUSES
            if f["status"] not in ok:
                raise ValueError(f"status is {', '.join(repr(s) for s in ok)} ({', '.join(STATUS_LABEL[s] for s in ok)}).")
            out["status"] = f["status"]
        if "origin" in f:
            if f["origin"] not in ("",) + ORIGINS:
                raise ValueError("origin is own (your own work), third (made by someone else), generated (made by a tool) or \"\".")
            out["origin"] = f["origin"]
        for k, n in TEXT_FIELDS.items():
            if k in f:
                if not isinstance(f[k], str) or len(f[k]) > n:
                    raise ValueError(f"{k} is text of up to {n} characters.")
                out[k] = f[k]
        if "tags" in f:
            v = f["tags"]
            if not isinstance(v, list) or len(v) > 40 or not all(isinstance(t, str) and t.strip() and t == t.strip() and len(t) <= 60 for t in v):
                raise ValueError("tags is a list of up to 40 short words (no spaces around them).")
            out["tags"] = list(dict.fromkeys(v))
        if "links" in f:
            out["links"] = self.check_links(f["links"])
        if plan and "name" in f:
            if not isinstance(f["name"], str) or not f["name"].strip() or len(f["name"]) > 200:
                raise ValueError("A planned asset's name is text (1 to 200 characters).")
            out["name"] = " ".join(f["name"].split())
        if plan and "kind" in f:
            if f["kind"] not in KINDS:
                raise ValueError(f"kind is one of {', '.join(KINDS)}.")
            out["kind"] = f["kind"]
        if plan and "file" in f:
            if f["file"]:
                split_key(f["file"])
                if f["file"] not in self.graph()["entries"]:
                    raise ValueError(f"No asset {f['file']} (assets_list lists them).")
            out["file"] = f["file"]
        return out

    def set_meta(self, keys: list[str], fields: dict, add_tags: list | None = None, remove_tags: list | None = None) -> dict:
        """Writes fields on one or many files at once (all checked first: nothing changes if one is wrong)."""
        if not isinstance(keys, list) or not keys:
            raise ValueError("keys is a list of asset keys.")
        g = self.graph()
        missing = [k for k in keys if k not in g["entries"]]
        if missing:
            raise ValueError(f"No asset {', '.join(missing[:5])} (assets_list lists them).")
        f = self.check_fields(fields)
        for lst, nm in ((add_tags, "add_tags"), (remove_tags, "remove_tags")):
            if lst is not None and (not isinstance(lst, list) or not all(isinstance(t, str) and t.strip() for t in lst)):
                raise ValueError(f"{nm} is a list of tags.")
        with self._lock:
            d = self.meta()
            for k in keys:
                cur = dict(d["files"].get(k) or {})
                cur.update(f)
                if add_tags:
                    cur["tags"] = list(dict.fromkeys((cur.get("tags") or []) + [t.strip() for t in add_tags]))[:40]
                if remove_tags:
                    cur["tags"] = [t for t in cur.get("tags") or [] if t not in remove_tags]
                d["files"][k] = cur
            self.save_meta(d)
        return {"changed": len(keys), "fields": sorted(f) + (["tags"] if add_tags or remove_tags else [])}

    def plan(self, pid: str = "", fields: dict | None = None, remove: bool = False) -> dict:
        with self._lock:
            d = self.meta()
            if remove:
                if pid not in d["planned"]:
                    raise ValueError(f"No planned asset {pid!r} (assets_list with planned lists them).")
                gone = d["planned"].pop(pid)
                self.save_meta(d)
                return {"removed": pid, "name": gone.get("name", "")}
            f = self.check_fields(fields or {}, plan=True)
            if pid:
                if pid not in d["planned"]:
                    raise ValueError(f"No planned asset {pid!r}: leave id out to plan a new one.")
                d["planned"][pid].update(f)
            else:
                if not f.get("name"):
                    raise ValueError("A planned asset needs a name (\"Kitchen backdrop, night\").")
                pid = "p" + secrets.token_hex(4)
                d["planned"][pid] = {"name": f["name"], "kind": f.get("kind", "image"), "status": f.get("status", "todo"),
                                     "owner": f.get("owner", ""), "notes": f.get("notes", ""), "links": f.get("links", []),
                                     "file": f.get("file", ""), "created": int(time.time() * 1000)}
            self.save_meta(d)
            return {"id": pid, "planned": d["planned"][pid]}

    # --- writing files: the game through its connector, the library ourselves, both with backups and undo ---
    def _place(self, src: str):
        """(folder, connector or None, backup name) for writing into a place; refused with the reason when it can't be."""
        if src == LIB:
            return self.lib_dir, None, "assets-library"
        if src != "game":
            raise ValueError("src is game or library.")
        con, root, _ = self._game()
        if con is None:
            raise ValueError("No game is linked (or it can't be read): put the file in the project's library instead.")
        if "move" not in con.asset_ops:
            raise ValueError(con.asset_write_check(root)[1])
        on, why = con.asset_write_check(root)
        if not on:
            raise ValueError(why)
        return root, con, "assets"

    def _backup(self, root: Path, name: str):
        from plastico.apply import Backup
        return Backup(root, name, root=self.ctx.project.backups_dir)

    def _finish(self, bk, report: dict) -> None:
        """Records a change to the files (its backup is what undo reads). A new change means the changes undone
        before it can't be redone any more: they would undo it."""
        if bk.finish(report):
            self._forget_redo(bk.dir.parent.name)

    def _forget_redo(self, name: str) -> None:
        d = self.ctx.project.backups_dir / f"{name}-redo"
        if not d.is_dir():
            return
        for b in d.iterdir():
            if (b / "manifest.json").exists() and not (b / "undone").exists():
                (b / "undone").write_text(str(int(time.time())), encoding="utf-8")

    def _scene_file(self, src: str, rel: str) -> str:
        return self.graph()["scene_of"].get(key_of(src, rel), "") if src == "game" else ""

    def put(self, src: str, rel: str, data: bytes, replace: bool = False) -> dict:
        """A new file, or a new version of one (`replace`), in the game or the library."""
        check_rel(rel)
        root, con, bname = self._place(src)
        skip = self._rules(con)["skip_dirs"] if con else set()
        if any(p in skip for p in rel.split("/")[:-1]):
            raise ValueError(f"{rel} is in a folder that isn't the game's assets ({', '.join(sorted(skip & set(rel.split('/'))))}).")
        if con and rel.endswith(tuple(self._rules(con)["sidecars"])):
            raise ValueError(f"{rel} would be one of the engine's own files beside another one.")
        f = root / rel
        if f.is_dir():
            raise ValueError(f"{rel} is a folder.")
        if f.exists() and not replace:
            raise ValueError(f"There is a file {rel} already: replace it (a new version), or give another name.")
        if replace and not f.exists():
            raise ValueError(f"There is no {rel} to replace.")
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise ValueError("The file is empty.")
        with self._lock:
            bk = self._backup(root, bname)
            if con:
                written = con.asset_put(root, rel, bytes(data), bk)
            else:
                bk.touch(f)
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_name(f.name + ".cassetto-tmp")
                tmp.write_bytes(data)
                tmp.replace(f)
                written = [rel]
            self._finish(bk, {"op": "replace" if replace else "put", "src": src, "path": rel, "files": written,
                       "text": f"{'Replaced' if replace else 'Added'} {rel} in the {'game' if src == 'game' else 'library'}"})
            self._graph = None
        return {"key": key_of(src, rel), "written": written, "replaced": replace}

    def move(self, src: str, moves: list) -> dict:
        """Moves or renames files; in the game every reference follows (the connector's business). All checked first."""
        if not isinstance(moves, list) or not moves or not all(isinstance(m, (list, tuple)) and len(m) == 2 for m in moves):
            raise ValueError("moves is a list of [from, to] paths.")
        moves = [(check_rel(a, "path to move"), check_rel(b, "new path")) for a, b in moves]
        root, con, bname = self._place(src)
        g = self.graph()
        froms = [a for a, _ in moves]
        tos = [b for _, b in moves]
        if len(set(froms)) != len(froms) or len(set(tos)) != len(tos):
            raise ValueError("A file is moved twice, or two files to one place.")
        for a, b in moves:
            if key_of(src, a) not in g["entries"]:
                raise ValueError(f"There is no {a} in the {'game' if src == 'game' else 'library'}.")
            if a == b:
                raise ValueError(f"{a} is already there.")
            if os.path.splitext(a)[1].lower() != os.path.splitext(b)[1].lower():
                raise ValueError(f"{a} → {b}: a file keeps its extension (it says what kind of file it is).")
            if (root / b).exists() and b not in froms:
                raise ValueError(f"There is a file {b} already.")
            sid = self._scene_file(src, a)
            if sid:
                raise ValueError(f"{a} is the scene {sid} of the world: its connector names the scene from its file, so Assets "
                                 "doesn't move it (that would make it another scene).")
            if con:
                skip = self._rules(con)["skip_dirs"]
                if any(p in skip for p in b.split("/")[:-1]):
                    raise ValueError(f"{b} is in a folder that isn't the game's assets.")
        with self._lock:
            bk = self._backup(root, bname)
            if con:
                users = {a: [split_key(k)[1] for k in g["used_by"].get(key_of(src, a), [])] for a in froms}
                changed = con.asset_move(root, moves, users, bk)
            else:
                import shutil
                changed = []
                for a, b in moves:
                    bk.touch(root / a)
                    bk.touch(root / b)
                    (root / b).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(root / a, root / b)
                    (root / a).unlink()
                    changed.append(b)
            report = {"op": "move", "src": src, "moves": [list(m) for m in moves], "files": changed,
                      "text": f"Moved {moves[0][0]} to {moves[0][1]}" + (f" and {len(moves) - 1} more" if len(moves) > 1 else "")}
            self._finish(bk, report)
            self._rekey(src, moves)
            self._graph = None
        follow = [c for c in changed if c not in tos and not c.endswith((".import", ".uid"))]
        return {"moved": [{"from": a, "to": b} for a, b in moves], "references_changed": follow}

    def _rekey(self, src: str, moves) -> None:
        d = self.meta()
        ch = False
        for a, b in moves:
            ka, kb = key_of(src, a), key_of(src, b)
            if ka in d["files"]:
                d["files"][kb] = d["files"].pop(ka)
                ch = True
            for p in d["planned"].values():
                if p.get("file") == ka:
                    p["file"] = kb
                    ch = True
        if ch:
            self.save_meta(d)
        for a, b in moves:          # the board's cards linked to the files follow them
            self.ctx.optional("production.rename_ref", "asset", key_of(src, a), key_of(src, b))

    def delete(self, src: str, paths: list, force: bool = False) -> dict:
        """Deletes files (kept in the backup, so undo brings them back). A file something uses is refused unless `force`."""
        if not isinstance(paths, list) or not paths:
            raise ValueError("paths is a list of the files to delete.")
        paths = [check_rel(p) for p in paths]
        root, con, bname = self._place(src)
        g = self.graph()
        for p in paths:
            if key_of(src, p) not in g["entries"]:
                raise ValueError(f"There is no {p} in the {'game' if src == 'game' else 'library'}.")
            sid = self._scene_file(src, p)
            if sid:
                raise ValueError(f"{p} is the scene {sid} of the world: delete the scene in Plastico (mark it to delete, then build).")
        users = {p: [u for u in g["used_by"].get(key_of(src, p), []) if split_key(u)[1] not in paths] for p in paths}
        used = {p: u for p, u in users.items() if u}
        if used and not force:
            p, u = next(iter(used.items()))
            raise ValueError(f"{p} is used by {', '.join(split_key(x)[1] for x in u[:5])}{'…' if len(u) > 5 else ''}: deleting it would "
                             f"leave {'them' if len(u) > 1 else 'it'} pointing at nothing. Delete anyway with force"
                             + (f" ({len(used)} of the files are used)." if len(used) > 1 else "."))
        with self._lock:
            bk = self._backup(root, bname)
            if con:
                gone = con.asset_delete(root, paths, bk)
            else:
                gone = []
                for p in paths:
                    bk.touch(root / p)
                    (root / p).unlink()
                    gone.append(p)
            self._finish(bk, {"op": "delete", "src": src, "paths": paths, "files": gone,
                       "text": f"Deleted {paths[0]}" + (f" and {len(paths) - 1} more" if len(paths) > 1 else "")})
            self._graph = None
        return {"deleted": paths, "files": gone, **({"left_broken": {p: [split_key(x)[1] for x in u] for p, u in used.items()}} if used else {})}

    def last_change(self) -> dict | None:
        from plastico.apply import last_backup
        best = None
        for name in ("assets", "assets-library"):
            try:
                b = last_backup(name, self.ctx.project.backups_dir)
            except (OSError, ValueError):
                b = None
            if b and (best is None or b["time"] > best["time"]):
                best = {**b, "name": name}
        if not best:
            return None
        r = best.get("report") or {}
        return {"text": r.get("text", ""), "time": best["time"], "op": r.get("op", ""), "src": r.get("src", "")}

    def undo(self) -> dict:
        """Undoes the last change to the files (in the game or the library), if nobody changed them since."""
        from plastico.apply import BuildError, last_backup, undo_last
        bests = []
        for name in ("assets", "assets-library"):
            b = last_backup(name, self.ctx.project.backups_dir)
            if b:
                bests.append((b["time"], name, b))
        if not bests:
            raise ValueError("There is no change to the files to undo.")
        _, name, b = max(bests)
        r = b.get("report") or {}
        if name == "assets":
            con, root, _ = self._game()
            if con:
                on, why = con.asset_write_check(root)
                if not on:
                    raise ValueError(why)
        with self._lock:
            # what the undo replaces is kept too, so redo can bring the change back
            project = Path(b["project"])
            again = self._backup(project, f"{name}-redo")
            try:
                for e in b.get("entries") or []:
                    if e.get("kind") == "file":
                        again.touch(project / e["path"])
                out = undo_last(name, self.ctx.project.backups_dir)
            except (BuildError, OSError) as e:
                shutil.rmtree(again.dir, ignore_errors=True)
                raise ValueError(str(e)) from None
            again.finish({**r, "redo_of": b["dir"]})
            if r.get("op") == "move":
                self._rekey(r.get("src", "game"), [(b2, a2) for a2, b2 in r.get("moves") or []])
            self._graph = None
        return {"undone": r.get("text", ""), "restored": out["restored"]}

    def next_redo(self) -> dict | None:
        """The change undone last, which redo brings back: {text, time}, or None."""
        from plastico.apply import last_backup
        best = None
        for name in ("assets", "assets-library"):
            try:
                b = last_backup(f"{name}-redo", self.ctx.project.backups_dir)
            except (OSError, ValueError):
                b = None
            if b and (best is None or b["time"] > best["time"]):
                best = b
        if not best:
            return None
        r = best.get("report") or {}
        return {"text": r.get("text", ""), "time": best["time"]}

    def redo(self) -> dict:
        """Does again the change to the files undone last, if nobody changed them since and no other change came after."""
        from plastico.apply import BuildError, last_backup, undo_last
        bests = []
        for name in ("assets", "assets-library"):
            b = last_backup(f"{name}-redo", self.ctx.project.backups_dir)
            if b:
                bests.append((b["time"], name, b))
        if not bests:
            raise ValueError("There is no change to the files to redo.")
        _, name, b = max(bests)
        r = b.get("report") or {}
        if name == "assets":
            con, root, _ = self._game()
            if con:
                on, why = con.asset_write_check(root)
                if not on:
                    raise ValueError(why)
        with self._lock:
            try:
                out = undo_last(f"{name}-redo", self.ctx.project.backups_dir)
            except BuildError as e:
                raise ValueError(str(e)) from None
            done = Path(r.get("redo_of") or "") / "undone"      # the change is there again: undo can take it back
            if r.get("redo_of") and done.exists():
                done.unlink()
            if r.get("op") == "move":
                self._rekey(r.get("src", "game"), [(a2, b2) for a2, b2 in r.get("moves") or []])
            self._graph = None
        return {"redone": r.get("text", ""), "restored": out["restored"]}

    def open_file(self, key: str, folder: bool = False) -> dict:
        """Opens a file in the program this computer opens it with (or its folder in the file manager)."""
        src, rel = split_key(key)
        g = self.graph()
        if key not in g["entries"]:
            raise ValueError(f"No asset {key}.")
        base = Path(g["root"]) if src == "game" else self.lib_dir
        f = base / rel
        target = f.parent if folder else f
        if sys.platform.startswith("win"):
            os.startfile(str(target))  # noqa: S606 - the person's own file, in their own program
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(target)],  # noqa: S603
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"opened": str(target)}

    def _path(self, key: str) -> Path:
        src, rel = split_key(key)
        g = self.graph()
        if key not in g["entries"]:
            raise ValueError(f"No asset {key}.")
        return (Path(g["root"]) if src == "game" else self.lib_dir) / rel

    def credits(self) -> str:
        """The credits of the assets someone else made (or a tool), grouped by licence, as Markdown."""
        assets = [a for a in self.assets() if a["author"] or a["licence"] or a["origin"] in ("third", "generated")]
        by: dict[str, list[dict]] = {}
        for a in assets:
            by.setdefault(a["licence"] or ("Made with a tool" if a["origin"] == "generated" else "Licence not written"), []).append(a)
        lines = ["# Credits", ""]
        for lic in sorted(by):
            lines += [f"## {lic}", ""]
            for a in sorted(by[lic], key=lambda x: (x["author"], x["path"])):
                who = a["author"] or ("unknown author" if a["origin"] == "third" else "")
                lines.append(f"- {a['path']}" + (f" by {who}" if who else "") + (f" ({a['url']})" if a["url"] else ""))
            lines.append("")
        return "\n".join(lines) if assets else "# Credits\n\nNo asset says who made it yet.\n"

    # --- the interfaces ---
    def provides(self) -> list[Interface]:
        return [
            Interface("assets.summary", self.summary_iface,
                      "() -> {assets, game, library, kinds: [[kind, label, count]], planned, todo, missing, problems}: how many "
                      "assets of each kind, the planned ones and the files named but not there."),
            Interface("assets.for_refs", self.for_refs,
                      "([\"scene:id\", \"character:id\", \"item:id\", \"act:id\", \"chart:id\"]) -> {ref: [{key, name, path, kind, "
                      "w, h, status, by}]}: the assets of each (by: linked by hand, or game: what the game uses there)."),
            Interface("assets.rename_ref", self.rename_ref,
                      "(kind, old id, new id) -> {assets}: a scene's or character's id changed; the links naming it follow."),
            Interface("assets.named", self.named,
                      "([key]) -> {key: {name, kind}}: which of these assets are there."),
            Interface("assets.find", self.find,
                      "(words, limit) -> [{key, name, kind}]: the assets whose path has every word."),
            Interface("assets.checks", lambda: self.checks(),
                      "() -> [{level, id, head, text, keys}]: files named but not there, unused, too big, duplicates, no licence."),
        ]

    # --- tools for AI agents ---
    def _t_list(self, a: dict) -> dict:
        xs = self.assets()
        if a.get("planned"):
            ps = self.planned()
            return {"planned": ps, "total": len(ps)}
        if a.get("kind"):
            if a["kind"] not in KINDS:
                raise ValueError(f"kind is one of {', '.join(KINDS)}.")
            xs = [x for x in xs if x["kind"] == a["kind"]]
        if a.get("src"):
            if a["src"] not in SOURCES:
                raise ValueError("src is game or library.")
            xs = [x for x in xs if x["src"] == a["src"]]
        if "status" in a and a["status"] is not None:
            if a["status"] not in ("",) + STATUSES:
                raise ValueError(f"status is one of {', '.join(repr(s) for s in ('',) + STATUSES)}.")
            xs = [x for x in xs if x["status"] == a["status"]]
        if a.get("tag"):
            xs = [x for x in xs if a["tag"] in x["tags"]]
        if a.get("ref"):
            self.check_links([a["ref"]])
            keys = {x["key"] for x in self.for_refs([a["ref"]])[a["ref"]]}
            xs = [x for x in xs if x["key"] in keys]
        if a.get("unused"):
            un = set(next((c["keys"] for c in self.checks() if c["id"] == "unused"), []))
            xs = [x for x in xs if x["key"] in un]
        q = " ".join(str(a.get("query") or "").lower().split())
        if q:
            xs = [x for x in xs if all(w in " ".join([x["path"], " ".join(x["tags"]), x["notes"], x["author"]]).lower() for w in q.split())]
        total = len(xs)
        limit = max(1, min(1000, int(a.get("limit") or 100)))
        offset = max(0, int(a.get("offset") or 0))
        xs = xs[offset:offset + limit]
        if a.get("compact", True):
            xs = [{k: x[k] for k in ("key", "kind", "size", "status") if x.get(k) not in ("", None)}
                  | ({"wh": f"{x['w']}x{x['h']}"} if x.get("w") else {}) | ({"used_by": len(x["used_by"])} if x["used_by"] else {})
                  | ({"scenes": x["scenes"][:5]} if x["scenes"] else {}) | ({"tags": x["tags"]} if x["tags"] else {}) for x in xs]
        return {"assets": xs, "total": total, **({"next_offset": offset + limit} if offset + limit < total else {})}

    def _t_get(self, a: dict) -> dict:
        split_key(a["key"])
        x = next((x for x in self.assets() if x["key"] == a["key"]), None)
        if x is None:
            raise ValueError(f"No asset {a['key']} (assets_list lists them).")
        x = dict(x)
        for k in ("uses", "used_by"):
            if len(x[k]) > 100:
                x[k + "_more"] = len(x[k]) - 100
                x[k] = x[k][:100]
        x["planned_as"] = [p["id"] for p in self.planned() if p["file"] == a["key"]]
        return x

    def _t_update(self, a: dict) -> dict:
        keys = a.get("keys") or ([a["key"]] if a.get("key") else [])
        if not keys:
            raise ValueError("Give key (one asset) or keys (several).")
        return self.set_meta(keys, dict(a.get("fields") or {}), a.get("add_tags"), a.get("remove_tags"))

    def _t_plan(self, a: dict) -> dict:
        return self.plan(a.get("id") or "", a.get("fields") or {}, bool(a.get("remove")))

    def _t_move(self, a: dict) -> dict:
        ms = a.get("moves")
        if not isinstance(ms, list) or not all(isinstance(m, dict) and set(m) == {"from", "to"} for m in ms):
            raise ValueError("moves is a list of {from, to} paths.")
        return self.move(a["src"], [(m["from"], m["to"]) for m in ms])

    def _t_delete(self, a: dict) -> dict:
        return self.delete(a["src"], a.get("paths") or [], bool(a.get("force")))

    def _t_import(self, a: dict) -> dict:
        f = Path(str(a["file"])).expanduser()
        if not f.is_file():
            raise ValueError(f"There is no file {a['file']} on this computer.")
        if f.stat().st_size > MAX_UPLOAD:
            raise ValueError("That file is too big (over 512 MB).")
        return self.put(a["src"], a["path"], f.read_bytes(), bool(a.get("replace")))

    def _t_checks(self, a: dict) -> dict:
        assets = self.assets()
        cs = self.checks(assets)
        for c in cs:
            if len(c.get("keys") or []) > 50:
                c["keys_more"] = len(c["keys"]) - 50
                c["keys"] = c["keys"][:50]
            c.pop("detail", None)
        sg = self.suggestions(assets, self._project())
        return {"checks": cs, "suggestions": sg[:100], **({"suggestions_more": len(sg) - 100} if len(sg) > 100 else {})}

    def _t_for(self, a: dict) -> dict:
        self.check_links(a["refs"])
        return self.for_refs(a["refs"])

    def _t_undo(self, a: dict) -> dict:
        return self.undo()

    def _t_redo(self, a: dict) -> dict:
        return self.redo()

    def _t_credits(self, a: dict) -> dict:
        return {"markdown": self.credits()}

    def tools(self) -> list[Tool]:
        S = {"type": "string"}
        fields = {"type": "object", "description": "What to write about a file (the others stay): status " + "|".join(("",) + STATUSES)
                  + "; tags [words]; links [kind:id] to scene, character, item, act or chart (the whole list); origin own|third|generated|\"\"; "
                  "notes, owner (who works on it), author, licence (\"CC0\", \"CC-BY 4.0\", \"Bought\"…), url (where it came from). "
                  "Everything is checked first: nothing is set if one field is wrong."}
        pfields = {"type": "object", "description": "A planned asset: name, kind (" + ", ".join(KINDS) + "), status "
                   + "|".join(PLAN_STATUSES) + ", owner, notes, links [kind:id], file (the asset key that is it, once made)."}
        src = {"type": "string", "enum": list(SOURCES), "description": "game: the linked game's folder (through its connector); library: the project's own files"}
        return titled([
            Tool("assets_list", "The project's assets: the linked game's files and the project's library, each with its key (game/<path> or "
                 "library/<path>), kind (" + ", ".join(KINDS) + "), size, picture size, status, how many files use it and the world's scenes "
                 "it is in. Filter by kind, src, status, tag, ref (a scene:id, character:id, item:id… : its assets), unused, or query (path, "
                 "tags, notes); planned: the planned assets instead. limit/offset for big games; compact (default true) for fewer fields.",
                 schema({"kind": S, "src": S, "status": S, "tag": S, "ref": S, "unused": {"type": "boolean"}, "query": S,
                         "planned": {"type": "boolean"}, "compact": {"type": "boolean"}, "limit": {"type": "integer"}, "offset": {"type": "integer"}}),
                 self._t_list, read_only=True),
            Tool("asset_get", "One asset in full: what it is, the files it uses and that use it, the world's scenes it is in, and what is "
                 "written about it (status, tags, links, origin, author, licence, notes).", schema({"key": S}, ("key",)), self._t_get, read_only=True),
            Tool("asset_update", "Writes about one asset (key) or several at once (keys): status, tags, links, origin, author, licence, notes. "
                 "add_tags / remove_tags change the tags without giving the whole list. Doesn't touch the file.",
                 schema({"key": S, "keys": {"type": "array", "items": S}, "fields": fields, "add_tags": {"type": "array", "items": S},
                         "remove_tags": {"type": "array", "items": S}}), self._t_update),
            Tool("asset_plan", "Plans an asset not made yet (no id: a new one, with fields.name), changes one (id), or removes one (id, remove). "
                 "Link it to what it is for (links: scene:id…), and to its file once made (fields.file).",
                 schema({"id": S, "fields": pfields, "remove": {"type": "boolean"}}), self._t_plan),
            Tool("asset_import", "Copies a file from this computer into the game (src game, through its connector; refused while the game's "
                 "editor has it open) or the project's library, at path. replace: a new version of a file that is there. Undo with assets_undo.",
                 schema({"src": src, "path": S, "file": {"type": "string", "description": "the file on this computer"},
                         "replace": {"type": "boolean"}}, ("src", "path", "file")), self._t_import),
            Tool("asset_move", "Moves or renames files ({from, to} paths, the same extension). In the game, every file that names one is "
                 "changed to name its new place (the connector's business); scenes of the world are refused. Undo with assets_undo.",
                 schema({"src": src, "moves": {"type": "array", "items": {"type": "object"}}}, ("src", "moves")), self._t_move),
            Tool("asset_delete", "Deletes files (kept in the project's backups: assets_undo brings them back). A file something uses is "
                 "refused unless force (it says what uses it).",
                 schema({"src": src, "paths": {"type": "array", "items": S}, "force": {"type": "boolean"}}, ("src", "paths")),
                 self._t_delete, destructive=True),
            Tool("assets_undo", "Undoes the last change to the files (import, move or delete), if nobody changed them since.",
                 schema(), self._t_undo),
            Tool("assets_redo", "Does again the change to the files undone last (assets_undo), if nobody changed them since "
                 "and no other change came after.", schema(), self._t_redo),
            Tool("assets_checks", "What is worth a look in the assets: files named but not there, unused ones, pictures too big, big "
                 "uncompressed sounds, duplicates, someone else's with no licence; and suggestions: scenes, characters and items with no "
                 "picture yet.", schema(), self._t_checks, read_only=True),
            Tool("assets_for", "The assets of scenes, characters, items, acts or charts (refs: [kind:id]): linked by hand, and what the "
                 "game uses there (a scene's file and what it uses; a character's figures).",
                 schema({"refs": {"type": "array", "items": S}}, ("refs",)), self._t_for, read_only=True),
            Tool("assets_credits", "The credits of the assets someone else made, by licence, as Markdown (for a CREDITS file).",
                 schema(), self._t_credits, read_only=True),
        ], {"assets_list": ("Read the assets", ""), "asset_get": ("Read an asset", "key"), "asset_update": ("Changed an asset", "key"),
            "asset_plan": ("Planned an asset", "id"), "asset_import": ("Added a file", "path"), "asset_move": ("Moved files", ""),
            "asset_delete": ("Deleted files", ""), "assets_undo": ("Undid a change to the files", ""), "assets_redo": ("Redid a change to the files", ""),
            "assets_checks": ("Checked the assets", ""), "assets_for": ("Read the assets of", ""), "assets_credits": ("Wrote the credits", "")})

    # --- HTTP ---
    def handle(self, h, method: str, parts: list[str], q: dict):
        rest = parts[1:]
        one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
        if rest == ["index"] and method == "GET":
            return h._json(self.index())
        if rest == ["file"] and method == "GET":
            return self._serve(h, one("key"), int(one("w") or 0), one("as") == "png")
        if rest == ["text"] and method == "GET":
            f = self._path(one("key"))
            raw = f.read_bytes()[:65536]
            return h._json({"text": raw.decode("utf-8", "replace"), "more": f.stat().st_size > 65536})
        if rest == ["meta"] and method == "PUT":
            b = h._jbody()
            out = self.set_meta(b.get("keys") or [], b.get("fields") or {}, b.get("add_tags"), b.get("remove_tags"))
            self.ctx.core.settle(self.id, reason="meta")
            return h._json(out)
        if rest == ["planned"] and method == "POST":
            b = h._jbody()
            out = self.plan(str(b.get("id") or ""), b.get("fields") or {}, bool(b.get("remove")))
            self.ctx.core.settle(self.id, reason="planned")
            return h._json(out)
        if rest == ["put"] and method == "POST":
            out = self.put(one("src"), one("path"), h._body(MAX_UPLOAD), one("replace") == "1")
            self.ctx.core.settle(self.id, reason="put")
            return h._json(out)
        if rest == ["copy"] and method == "POST":
            b = h._jbody()
            data = self._path(str(b.get("key", ""))).read_bytes()
            out = self.put(str(b.get("src", "")), str(b.get("path", "")), data, bool(b.get("replace")))
            self.ctx.core.settle(self.id, reason="copy")
            return h._json(out)
        if rest == ["move"] and method == "POST":
            b = h._jbody()
            out = self.move(str(b.get("src", "")), b.get("moves") or [])
            self.ctx.core.settle(self.id, reason="move")
            return h._json(out)
        if rest == ["delete"] and method == "POST":
            b = h._jbody()
            out = self.delete(str(b.get("src", "")), b.get("paths") or [], bool(b.get("force")))
            self.ctx.core.settle(self.id, reason="delete")
            return h._json(out)
        if rest == ["undo"] and method == "POST":
            out = self.undo()
            self.ctx.core.settle(self.id, reason="undo")
            return h._json(out)
        if rest == ["redo"] and method == "POST":
            out = self.redo()
            self.ctx.core.settle(self.id, reason="redo")
            return h._json(out)
        if rest == ["open"] and method == "POST":
            b = h._jbody()
            return h._json(self.open_file(str(b.get("key", "")), bool(b.get("folder"))))
        if rest == ["credits"] and method == "GET":
            return h._send(200, self.credits().encode("utf-8"), "text/markdown; charset=utf-8", {"Cache-Control": "no-store"})
        return h._err(404, "no such API")

    def _serve(self, h, key: str, width: int, as_png: bool):
        f = self._path(key)
        ext = f.suffix.lower()
        st = f.stat()
        if width or (as_png and ext in PIL_IMAGE):
            if ext == ".svg":
                return h._send(200, f.read_bytes(), "image/svg+xml", {"Cache-Control": "no-cache", "Content-Security-Policy": "script-src 'none'"})
            if ext not in PIL_IMAGE:
                return h._err(415, "no picture for this kind of file")
            width = max(32, min(width or 4096, 4096))
            tag = hashlib.sha1(f"{f}|{st.st_mtime_ns}|{st.st_size}|{width}".encode()).hexdigest()
            for suf, ct in ((".png", "image/png"), (".jpg", "image/jpeg")):
                c = THUMBS / (tag + suf)
                if c.is_file():
                    return h._send(200, c.read_bytes(), ct, {"Cache-Control": "max-age=3600"})
            from PIL import Image
            try:
                with Image.open(f) as im:
                    im.seek(0)
                    im.draft("RGB", (width, width))
                    if im.width > width:
                        im = im.resize((width, max(1, round(im.height * width / im.width))), Image.Resampling.LANCZOS)
                    buf = io.BytesIO()
                    alpha = im.mode in ("RGBA", "LA", "PA", "P")
                    if alpha:
                        im.convert("RGBA").save(buf, "PNG")
                    else:
                        im.convert("RGB").save(buf, "JPEG", quality=84)
            except Exception:  # noqa: BLE001 - whatever Pillow can't read
                return h._err(415, "Cassetto can't draw this picture")
            data = buf.getvalue()
            THUMBS.mkdir(parents=True, exist_ok=True)
            (THUMBS / (tag + (".png" if alpha else ".jpg"))).write_bytes(data)
            return h._send(200, data, "image/png" if alpha else "image/jpeg", {"Cache-Control": "max-age=3600"})
        if st.st_size > MAX_UPLOAD:
            return h._err(413, "too big to show")
        ctype = CTYPE.get(ext, "application/octet-stream")
        extra = {"Cache-Control": "no-cache", "Content-Security-Policy": "script-src 'none'; sandbox"}
        if ctype == "application/octet-stream":
            extra["Content-Disposition"] = "attachment"
        return h._send(200, f.read_bytes(), ctype, extra)

    def page(self, html: str) -> str:
        i = html.find("<script")
        bridge = '<script src="/shared/theme.js"></script>\n<script src="/shared/keys.js"></script>\n<script src="/shared/cassetto-bridge.js"></script>\n'
        html = html[:i] + bridge + html[i:] if i >= 0 else html + bridge
        return with_suite_look(html)

    def fingerprint(self) -> str:
        """What is written about the assets, the library's files, and the game's folders (a file added, moved or deleted
        changes its folder's time; a file only edited is seen when the page loads the index)."""
        if not self.ctx:
            return ""
        parts = []
        try:
            st = self.meta_file.stat()
            parts.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append("-")
        lib, _ = _walk(self.lib_dir, set(), (), limit=20000)
        parts.append(hashlib.blake2b(json.dumps(sorted(lib.items())).encode(), digest_size=8).hexdigest())
        root = Path(self._graph["root"]) if self._graph and self._graph.get("root") else None   # the game as last read
        if root and root.is_dir():
            n, newest = 0, 0
            for d, dirs, _ in os.walk(root):
                dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__")]
                try:
                    newest = max(newest, os.stat(d).st_mtime_ns)
                except OSError:
                    pass
                n += 1
                if n > 3000:
                    break
            parts.append(f"{n}:{newest}")
        return "|".join(parts)
