"""A Godot game's files as assets, for Cassetto's Assets module: what every Godot connector knows about them.

Godot names files by res:// paths and uid:// ids. A picture or a sound has an .import file beside it (its import
settings, and its uid), a script a .uid file (Godot 4.4+); scenes and resources say their uid in their header. Godot's
own folder (.godot/) and add-ons are not the game's assets.

Moving a file moves its sidecars with it and changes every res:// path that names it, in every file that uses it
(scenes, resources, scripts, project.godot); uid:// references need nothing, the uid goes with the file. Nothing is
written while Godot has the project open. Every write goes through the caller's backup (apply.Backup), so it can be
undone. Nothing here knows a framework.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .base import ASSET_SKIP_DIRS
from .godot_files import editor_open

SIDECARS = (".import", ".uid")
KINDS = {".tscn": "scene", ".scn": "scene", ".gd": "script", ".cs": "script", ".gdshader": "shader",
         ".gdshaderinc": "shader", ".tres": "resource", ".res": "resource", ".godot": "data", ".gdextension": "data"}
TEXT = {".tscn", ".tres", ".gd", ".cs", ".gdshader", ".gdshaderinc", ".cfg", ".godot", ".json", ".gdextension", ".import"}
_RES = re.compile(r'res://[^"\'\s()\[\]{}<>,;]+')
_UID = re.compile(r'uid://[0-9a-z]+')
_HEAD_UID = re.compile(r'^\[gd_(?:scene|resource)[^\]]*\buid="(uid://[0-9a-z]+)"', re.M)
_IMPORT_UID = re.compile(r'^uid="(uid://[0-9a-z]+)"', re.M)


class GodotAssets:
    """Mixed into every Godot connector (before Connector)."""
    asset_ops = ("put", "move", "delete")

    def asset_rules(self) -> dict:
        return {"skip_dirs": set(ASSET_SKIP_DIRS) | {".godot", ".import", "addons"}, "sidecars": SIDECARS,
                "kinds": dict(KINDS), "text": set(TEXT), "roots": ["project.godot"],
                "left_out": "Godot's own folder (.godot), the add-ons (addons/) and the .import and .uid files beside other files."}

    def asset_scan(self, rel: str, text: str) -> dict:
        if rel.endswith(".import"):     # a sidecar: only its uid counts (its paths name its own file and Godot's copies)
            m = _IMPORT_UID.search(text)
            return {"uid": m.group(1) if m else "", "refs": []}
        m = _HEAD_UID.search(text) if rel.endswith((".tscn", ".tres")) else None
        refs = [r.rstrip(".:") for r in _RES.findall(text)] + _UID.findall(text)
        own = m.group(1) if m else ""
        return {"uid": own, "refs": [r for r in dict.fromkeys(refs) if r != own][:5000]}

    def asset_uids(self, project: Path, rels: list[str]) -> dict:
        out = {}
        for rel in rels:
            for side in SIDECARS:
                f = Path(project) / (rel + side)
                try:
                    if not f.is_file() or f.stat().st_size > 64_000:
                        continue
                    t = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if side == ".uid":
                    u = t.strip()
                    if _UID.fullmatch(u):
                        out[u] = rel
                else:
                    m = _IMPORT_UID.search(t)
                    if m:
                        out[m.group(1)] = rel
        return out

    def asset_resolve(self, token: str, rel: str, ctx: dict) -> tuple[str, bool]:
        if token.startswith("uid://"):
            return ctx["uids"].get(token, ""), False       # a uid of an add-on's file isn't missing
        if not token.startswith("res://"):
            return "", False
        p = token[6:].split("::")[0]
        if not p or p.startswith((".godot/", "addons/")) or any(c in p for c in "%{*?") or "..." in p:
            return "", False     # Godot's own copies, add-ons, and paths made in code ("level_%d.tscn")
        if p in ctx["files"]:
            return p, False
        if p.endswith("/"):
            return "", False     # a folder
        last = p.rsplit("/", 1)[-1]
        return "", "." in last   # a path to a file that isn't there

    def in_use(self, path: Path) -> str:
        return "Godot has this game open (its editor, or the game running)" if editor_open(Path(path)) else ""

    def asset_write_check(self, project: Path) -> tuple[bool, str]:
        if editor_open(Path(project)):
            return False, "The game's editor has it open: close it first, so Godot doesn't write over the change."
        return True, ""

    def asset_put(self, project: Path, rel: str, data: bytes, bk) -> list[str]:
        f = Path(project) / rel
        bk.touch(f)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".cassetto-tmp")
        tmp.write_bytes(data)
        tmp.replace(f)
        return [rel]

    def asset_move(self, project: Path, moves: list[tuple[str, str]], users: dict, bk) -> list[str]:
        project = Path(project)
        changed: list[str] = []
        renames = {f"res://{a}": f"res://{b}" for a, b in moves}
        # the files that name a moved one: every res:// path to it changes (uid:// ones need nothing)
        touched = sorted({u for a, _ in moves for u in users.get(a, [])} | {a + ".import" for a, _ in moves
                                                                           if (project / (a + ".import")).is_file()})
        pat = re.compile("(" + "|".join(re.escape(k) for k in sorted(renames, key=len, reverse=True)) + r")(?![\w./\-])")
        for rel in touched:
            f = project / rel
            try:
                t = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            n = pat.sub(lambda m: renames[m.group(1)], t)
            if n != t:
                bk.touch(f)
                f.write_text(n, encoding="utf-8")
                changed.append(rel)
        for a, b in moves:
            for side in ("",) + SIDECARS:
                src, dst = project / (a + side), project / (b + side)
                if not src.exists():
                    continue
                bk.touch(src)
                bk.touch(dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                src.unlink()
                changed.append(b + side)
            _prune(project, (project / a).parent)
        return list(dict.fromkeys(changed))

    def asset_delete(self, project: Path, rels: list[str], bk) -> list[str]:
        project = Path(project)
        out = []
        for rel in rels:
            for side in ("",) + SIDECARS:
                f = project / (rel + side)
                if f.is_file():
                    bk.touch(f)
                    f.unlink()
                    out.append(rel + side)
            _prune(project, (project / rel).parent)
        return out


def _prune(project: Path, d: Path) -> None:
    """Removes the folders a move or delete left empty (never the game's own folder)."""
    project = project.resolve()
    d = d.resolve()
    while d != project and d.is_relative_to(project):
        try:
            d.rmdir()
        except OSError:
            return
        d = d.parent
