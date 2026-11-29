"""Any Godot project, read only: the connector for a game Plastico has no special knowledge of.

- Scenes: the .tscn files that are places, not pieces: the main scene, every scene the game changes to or from,
  and the scenes no other scene instances (a level, a menu). Pieces instanced in places (a player, a door, a
  coin) aren't scenes of the world. addons/, .godot/ and hidden folders are left out.
- Exits, from the code and the scenes:
    get_tree().change_scene_to_file("res://…tscn")      (Godot 3: change_scene("…"))
    get_tree().change_scene_to_packed(X)                (Godot 3: change_scene_to(X)), where X is
        preload("…tscn") / load("…tscn"), a const or var set to one, or an exported property whose value is
        set in the scenes using the script (`@export var next_scene: PackedScene`, `@export_file var target`)
  A call in a script belongs to the scenes that use that script (or that instance a piece using it). A call
  in an autoload runs from anywhere: it is reported, not drawn. A call Plastico can't follow (a computed path)
  is reported too, and makes the read partial.
- What a scene is: its root's type (2D, 3D or UI), shown as a hint; how it is played (a picture or a place to
  walk) isn't in the files, so the plan decides.
- Characters: scenes instanced from a characters/, npcs/ or people/ folder, and nodes named like a character
  of the plan.
- Godot 3 projects (config_version=4) are read the same way, as far as their files allow, and marked partial.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..tscn import Ctor, Scene
from .godot_assets import GodotAssets
from .base import Connector, empty_game, scene_entry
from .godot_files import (Index, editor_open, godot_major, is_godot_project, path_to_res, project_files,
                          read_project_godot, res_to_path, snake)

CALLS = ("change_scene_to_file", "change_scene_to_packed", "change_scene_to", "change_scene")
_CALL = re.compile(r"\b(change_scene_to_file|change_scene_to_packed|change_scene_to|change_scene)\s*\(")
_STR = re.compile(r'^\s*&?"((?:res|uid)://[^"]+)"\s*$')
_LOAD = re.compile(r'^\s*(?:pre)?load\(\s*"((?:res|uid)://[^"]+)"\s*\)\s*$')
_IDENT = re.compile(r"^\s*(?:self\.)?([A-Za-z_]\w*)\s*$")
_EXPORT = re.compile(r"^\s*@export\w*(?:\([^)]*\))?\s+(?:@\w+(?:\([^)]*\))?\s+)*var\s+(\w+)\s*(?::\s*[\w\[\]]+)?\s*(?::?=\s*(.+))?$")
_EXPORT3 = re.compile(r"^\s*export(?:\([^)]*\))?\s+var\s+(\w+)\s*(?::\s*[\w\[\]]+)?\s*(?::?=\s*(.+))?$")
_VAR = re.compile(r"^\s*(?:const|var|static\s+var)\s+(\w+)\s*(?::\s*[\w\[\]]+)?\s*:?=\s*(.+?)\s*$")
UI_TYPES = {"Control", "CanvasLayer", "Container", "Panel", "PanelContainer", "Label", "Button", "TextureRect",
            "ColorRect", "MarginContainer", "VBoxContainer", "HBoxContainer", "GridContainer", "CenterContainer",
            "TabContainer", "ScrollContainer", "RichTextLabel", "NinePatchRect", "AspectRatioContainer"}
PEOPLE_DIRS = ("characters", "character", "npcs", "npc", "people", "actors")


def first_arg(text: str, start: int) -> str:
    """The first argument of a call whose "(" is at text[start - 1]."""
    depth, i, in_str = 0, start, False
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return text[start:i]
            depth -= 1
        elif c == "," and depth == 0:
            return text[start:i]
        i += 1
    return text[start:]


def kind_hint(index: Index, res: str, depth: int = 0) -> str:
    t = index.text.get(res, "")
    m = re.search(r'^\[node\s+([^\]]*)\]', t, re.M)
    if not m:
        return ""
    head = m.group(1)
    tm = re.search(r'\btype="(\w+)"', head)
    if tm:
        typ = tm.group(1)
        if typ in ("Node3D", "Spatial") or typ.endswith("3D"):
            return "3D"
        if typ in UI_TYPES or typ.endswith("Container"):
            return "UI"
        if typ == "Node2D" or typ.endswith("2D") or typ in ("TileMap", "TileMapLayer"):
            return "2D"
        return typ
    im = re.search(r'\binstance=ExtResource\(\s*"?([^")\s]+)"?\s*\)', head)
    if im and depth < 6:
        for r in index.ext.get(res, []):
            if r.get("id") == im.group(1):
                return kind_hint(index, index.resolve(r.get("path") or r.get("uid", "")), depth + 1)
    return ""


def guess_kind(hint: str) -> str:
    """How a new plan scene is drawn when the game doesn't say: a level is a place to walk, a menu a close-up."""
    return {"2D": "outside", "3D": "outside", "UI": "closeup"}.get(hint, "inside")


class _Reader:
    """One read of one project (see the module's docstring)."""

    def __init__(self, project: Path, settings: dict, files: list[Path] | None = None):
        self.project = Path(project).resolve()
        self.settings = settings or {}
        self.meta = read_project_godot(self.project)
        self.major = godot_major(self.meta)
        self.files = files if files is not None else project_files(self.project)
        self.index = Index(self.project, self.files)
        self.unread: list[str] = []
        self.anywhere: list[dict] = []

    # --- the code ---
    def script_texts(self) -> dict[str, list[str]]:
        out = {}
        for f in self.files:
            if f.suffix == ".gd":
                try:
                    out[path_to_res(self.project, f)] = f.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:
                    pass
        return out

    def target_of(self, arg: str, lines: list[str], exported: dict[str, str | None]) -> tuple[str, str]:
        """("path", res) for a scene path, ("prop", name) for an exported property, ("", why) when it can't."""
        arg = arg.strip()
        m = _STR.match(arg) or _LOAD.match(arg)
        if m:
            return "path", self.index.resolve(m.group(1))
        m = _IDENT.match(arg)
        if m:
            name = m.group(1)
            if name in exported:
                return "prop", name
            for line in lines:
                v = _VAR.match(line)
                if v and v.group(1) == name:
                    m2 = _STR.match(v.group(2)) or _LOAD.match(v.group(2))
                    if m2:
                        return "path", self.index.resolve(m2.group(1))
            return "", f"the variable {name}"
        return "", "an expression"

    def scan_scripts(self):
        """{script res: [{to | prop, line}]} and the exported properties each script sends to a scene change."""
        found: dict[str, list[dict]] = {}
        props: dict[str, dict[str, str | None]] = {}
        autoloads = {self.index.resolve(v) for v in self.meta["autoloads"].values()}
        for res, lines in self.script_texts().items():
            exported: dict[str, str | None] = {}
            for line in lines:
                m = _EXPORT.match(line) or (_EXPORT3.match(line) if self.major == 3 else None)
                if m:
                    exported[m.group(1)] = m.group(2)
            text = "\n".join(lines)
            if not _CALL.search(text):
                continue
            for i, line in enumerate(lines, 1):
                if line.lstrip().startswith("#"):
                    continue
                for m in _CALL.finditer(line):
                    call = m.group(1)
                    if call == "change_scene" and self.major == 4:
                        continue      # not a Godot 4 call (a method of the game's own, maybe)
                    arg = first_arg(line, m.end())
                    how, what = self.target_of(arg, lines, exported)
                    rec = {"line": i, "call": call}
                    if how == "path":
                        rec["to"] = what
                    elif how == "prop":
                        rec["prop"] = what
                        d = exported.get(what)
                        if d:
                            m2 = _STR.match(d) or _LOAD.match(d)
                            if m2:
                                rec["default"] = self.index.resolve(m2.group(1))
                        props.setdefault(res, {})[what] = rec.get("default")
                    else:
                        self.unread.append(f"{res.removeprefix('res://')}:{i} changes scene to {what} ({arg.strip()[:60]}): "
                                           "Plastico can't tell where it goes.")
                        continue
                    if res in autoloads:
                        rec["anywhere"] = True
                    found.setdefault(res, []).append(rec)
        return found, props

    # --- the scenes ---
    def scene_script(self, res: str) -> str:
        """The script on a scene's root (its own, or the one of the scene it instances)."""
        t = self.index.text.get(res, "")
        m = re.search(r'^\[node\s+([^\]]*)\]\n((?:(?!\[).*\n)*)', t, re.M)
        if not m:
            return ""
        sm = re.search(r'^script\s*=\s*ExtResource\(\s*"?([^")\s]+)"?\s*\)', m.group(2), re.M)
        if sm:
            for r in self.index.ext.get(res, []):
                if r.get("id") == sm.group(1):
                    return self.index.resolve(r.get("path") or r.get("uid", ""))
        im = re.search(r'\binstance=ExtResource\(\s*"?([^")\s]+)"?\s*\)', m.group(1))
        if im:
            for r in self.index.ext.get(res, []):
                if r.get("id") == im.group(1):
                    return self.scene_script(self.index.resolve(r.get("path") or r.get("uid", "")))
        return ""

    def run(self) -> dict:
        t0 = time.time()
        con = GENERIC
        game = empty_game(con, self.project, self.meta["name"])
        scripts, props = self.scan_scripts()
        all_scenes = set(self.index.scenes())
        instanced = self.index.instanced_by()
        users: dict[str, list[str]] = {}          # script -> scenes using it
        for s in all_scenes:
            for sc in self.index.uses(s, "Script"):
                users.setdefault(sc, []).append(s)
        main = self.index.resolve(self.meta["main_scene"])
        # exported scene properties set on nodes: (scene, node path, prop) -> target
        prop_exits: list[dict] = []
        wanted = {p for d in props.values() for p in d}
        for s in sorted(all_scenes):
            t = self.index.text.get(s, "")
            if not wanted or not any(re.search(rf"^{re.escape(p)}\s*=", t, re.M) for p in wanted):
                continue
            try:
                sc = Scene(t)
            except Exception:  # noqa: BLE001 - a scene Plastico can't parse: noted, the rest goes on
                self.unread.append(f"{s.removeprefix('res://')} couldn't be read.")
                continue
            ext = {r.get("id"): self.index.resolve(r.get("path") or r.get("uid", "")) for r in self.index.ext.get(s, [])}
            for n in sc.nodes():
                script = ""
                v = n.get("script")
                if isinstance(v, Ctor) and v.name == "ExtResource" and v.args:
                    script = ext.get(str(v.args[0]), "")
                inst = n.attrs.get("instance")
                if not script and inst:
                    im = re.search(r'"?([^")\s]+)"?\s*\)', inst.split("(", 1)[-1])
                    if im:
                        script = self.scene_script(ext.get(im.group(1), ""))
                for p in props.get(script, {}):
                    raw = n.get(p)
                    target = ""
                    if isinstance(raw, Ctor) and raw.name == "ExtResource" and raw.args:
                        target = ext.get(str(raw.args[0]), "")
                    elif isinstance(raw, str) and raw.startswith(("res://", "uid://")):
                        target = self.index.resolve(raw)
                    if target.endswith(".tscn"):
                        prop_exits.append({"scene": s, "node": n.path, "name": n.name, "to": target, "prop": p, "script": script})
        targets = {r["to"] for lst in scripts.values() for r in lst if r.get("to")} | {e["to"] for e in prop_exits}
        targets |= {r["default"] for lst in scripts.values() for r in lst if r.get("default")}
        targets = {t for t in targets if t in all_scenes}
        tops = {s for s in all_scenes if s not in instanced}
        world = ({main} & all_scenes) | targets | tops
        # the scenes a piece belongs to: the places that instance it, all the way up
        def places_of(res: str, seen=None) -> set[str]:
            if res in world:
                return {res}
            seen = seen or set()
            out = set()
            for parent in instanced.get(res, []):
                if parent not in seen:
                    seen.add(parent)
                    out |= places_of(parent, seen)
            return out
        ids: dict[str, str] = {}
        taken: set[str] = set()
        for res in sorted(world, key=lambda r: (r.count("/"), r)):
            ids[res] = path_id(res, taken)
            taken.add(ids[res])
        for res in sorted(world):
            sid = ids[res]
            e = scene_entry(sid, res, res_to_path(self.project, res))
            e["kind_hint"] = kind_hint(self.index, res)
            e["kind_guess"] = guess_kind(e["kind_hint"])
            e["scripts"] = [x.removeprefix("res://") for x in self.index.uses(res, "Script")]
            game["scenes"][sid] = e
        game["start"] = ids.get(main, "")
        exits = []
        for script, recs in scripts.items():
            owners = set()
            for s in users.get(script, []):
                owners |= places_of(s)
            for r in recs:
                if "prop" in r and not r.get("default"):
                    continue      # the scenes set it: read from them below
                to = r.get("to") or r.get("default") or ""
                if r.get("anywhere"):
                    self.anywhere.append({"file": script.removeprefix("res://"), "line": r["line"], "to": ids.get(to, to)})
                    continue
                if not owners:
                    self.unread.append(f"{script.removeprefix('res://')}:{r['line']} changes scene, but no scene uses that script.")
                    continue
                for o in sorted(owners):
                    exits.append({"from": ids[o], "to": ids.get(to, ""), "via": "script", "file": script.removeprefix("res://"),
                                  "line": r["line"], "hotspot": "", "node": "", "name": "", "spawn": "", "phases": None, "view": "",
                                  "_target": to})
        for pe in prop_exits:
            for o in sorted(places_of(pe["scene"])):
                node = pe["node"] if pe["scene"] == o else f"{pe['scene'].removeprefix('res://')}:{pe['node']}"
                exits.append({"from": ids[o], "to": ids.get(pe["to"], ""), "via": "property", "node": node, "name": pe["name"],
                              "hotspot": pe["name"], "prop": pe["prop"], "spawn": "", "phases": None, "view": "",
                              "file": pe["scene"].removeprefix("res://"), "line": 0, "_target": pe["to"]})
        seen = set()
        for e in exits:
            key = (e["from"], e["_target"], e["via"], e.get("node"), e.get("file"), e.get("line"))
            if key in seen:
                continue
            seen.add(key)
            tgt = e.pop("_target")
            if not e["to"]:
                game["problems"].append({"level": "error", "scene": e["from"],
                                         "text": f"{e['file']}{':' + str(e['line']) if e['line'] else ''} goes to {tgt.removeprefix('res://')}, which isn't in the project."})
                continue
            game["exits"].append(e)
            if e["via"] == "script":
                game["scenes"][e["from"]]["script_passages"].append({"to": e["to"], "file": e["file"], "line": e["line"]})
            else:
                game["scenes"][e["from"]]["exits"].append({k: e[k] for k in ("hotspot", "node", "name", "to", "spawn", "phases", "view")})
        for a in self.anywhere:
            self.unread.append(f"{a['file']}:{a['line']} (an autoload) changes to {a['to'] or 'a scene'} from anywhere in the game: "
                               "not drawn as a way.")
        self.people(game, world, ids)
        if self.major == 3:
            game["problems"].append({"level": "warn", "scene": "", "text": "This is a Godot 3 project (config_version=4): "
                                     "Plastico reads its scenes and scene changes as far as it can; the read is partial."})
            self.unread.insert(0, "A Godot 3 project: only its scenes and change_scene calls are read.")
        elif self.major == 0:
            self.unread.insert(0, "project.godot doesn't say which Godot it is for (no config_version).")
        if not main:
            game["problems"].append({"level": "info", "scene": "", "text": "project.godot names no main scene (run/main_scene): "
                                     "Plastico can't tell where the game starts."})
        elif main not in all_scenes:
            game["problems"].append({"level": "warn", "scene": "", "text": f"The main scene {self.meta['main_scene']} isn't in the project."})
        pieces = len(all_scenes) - len(world)
        game["pieces"] = pieces
        game["unread"] = self.unread
        game["partial"] = bool(self.unread) or self.major != 4
        game["godot_major"] = self.major
        game["editor_open"] = editor_open(self.project)
        game["scan_ms"] = int((time.time() - t0) * 1000)
        return game

    def people(self, game: dict, world: set[str], ids: dict[str, str]) -> None:
        plan = {p for p in self.settings.get("people") or [] if isinstance(p, str)}
        chars = game["characters"]
        for res in self.index.scenes():
            parts = res.removeprefix("res://").split("/")
            if len(parts) >= 2 and parts[-2].lower() not in PEOPLE_DIRS and not any(p.lower() in PEOPLE_DIRS for p in parts[:-1]):
                continue
            if res in world:
                continue
            cid = snake(Path(res).stem) or ""
            if cid and cid != "player" and re.match(r"^[a-z0-9_]{1,64}$", cid):
                chars.setdefault(cid, {"name": "", "found": []})["found"].append(f"{res.removeprefix('res://')}")
        piece_of = {res: snake(Path(res).stem) for res in self.index.scenes() if snake(Path(res).stem) in chars}
        for res in sorted(world):
            sid = ids[res]
            t = self.index.text.get(res, "")
            here = set()
            for r in self.index.ext.get(res, []):
                p = self.index.resolve(r.get("path") or r.get("uid", ""))
                if r.get("type") == "PackedScene" and p in piece_of:
                    here.add(piece_of[p])
                    chars[piece_of[p]]["found"].append(f"{sid}: an instance of {p.removeprefix('res://')}")
            if plan:
                for m in re.finditer(r'^\[node name="([^"]+)"', t, re.M):
                    who = snake(m.group(1))
                    if who in plan and who not in here:
                        here.add(who)
                        chars.setdefault(who, {"name": "", "found": []})["found"].append(f"{sid}: node {m.group(1)}")
            if here:
                game["scenes"][sid]["people"] = {"any": sorted(here)}
        for c in chars.values():
            c["found"] = sorted(set(c["found"]))


def path_id(res: str, taken: set[str]) -> str:
    """A scene id from its path: the file's name, or with its folder when another scene has that name."""
    parts = res.removeprefix("res://").removesuffix(".tscn").split("/")
    base = _ascii_id(parts[-1]) or "scene"
    sid = base
    k = 2
    i = len(parts) - 2
    while sid in taken and i >= 0:
        sid = (_ascii_id(parts[i]) + "_" + sid).strip("_")[:64]
        i -= 1
    while sid in taken:
        sid, k = f"{base}_{k}", k + 1
    return sid


def _ascii_id(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", snake(s) if s.isascii() else s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:48]


class GodotGenericConnector(GodotAssets, Connector):
    id = "godot-generic"
    name = "Godot · any project (read only)"
    about = ("Any Godot 4 project (and Godot 3, partly): scenes and the scene changes in its code and scenes "
             "(change_scene_to_file, change_scene_to_packed, exported PackedScene properties).")
    builds = ()
    read_only_why = ("It doesn't know how this game makes its scenes and exits, so it never writes into it. A connector "
                     "for its framework, or the custom mapping (godot-custom), can build.")

    def detect(self, path: Path, settings: dict):
        if not is_godot_project(path):
            return None
        return 0.1, "a Godot project (project.godot)"

    def scan(self, path: Path, settings: dict) -> dict:
        return _Reader(Path(path), settings).run()

    def pictures(self, game: dict) -> bool:
        return True

    def smoke_scene(self, path: Path, game: dict, settings: dict) -> str:
        s = str((settings or {}).get("smoke_test") or "")
        return s if s and res_to_path(Path(path), s).is_file() else ""


GENERIC = GodotGenericConnector()
