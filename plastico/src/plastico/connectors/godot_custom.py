"""A Godot game on a framework of its own, read (and built, when the mapping allows) through a mapping that the
person fills in. Plastico prefills it with a guess from the game (`suggest`). The mapping is kept in the
project's world (`link.settings.mapping`), so it travels with the project and keeps its history.

    scenes        ["res://levels/**/*.tscn", ...]   where the game's scenes are (globs of res:// paths)
    scene_id      "file" | "folder" | "path"        how a scene's id is made from its path
                  (level_1.tscn → level_1; levels/forest/main.tscn → forest; levels/forest/main.tscn → levels_forest_main)
    exit_node     {"script": "res://door.gd"} or {"scene": "res://door.tscn"} or {"type": "Area2D"}
                  what a node that leads to another scene is (its script, the scene it is an instance of, its type)
    exit_property "target"                          the property of that node naming where it leads
    target_is     "id" | "path" | "packed"          what that property holds: a scene id, a res:// path, a PackedScene
    change_call   "GameManager.goto("               a call in code that changes scene; its first argument is a scene
                                                    id or a res:// path (read like target_is)
    exit_parent   "Exits"                           where a new exit node goes in a scene (default: the root)
    template      "res://templates/room.tscn"       the scene new scenes are copied from
    new_scene     "res://levels/{id}.tscn"          where a new scene is written
    id_property   "scene_id"                        a property of the new scene's root set to its id ("" none)
    states        {"from": "const"|"enum"|"none", "file": "res://autoload/game.gd", "name": "PHASES"}
    characters    ["res://characters/*/"]            folders (or scenes) that are characters; their names are the ids
    items         {"glob": "res://items/*.tres", "id_property": "id"}   the game's items, for the puzzle ids
    flag_call     "GameState.set_flag("             a call that sets a flag (its first argument is the flag)
    smoke_test    "res://tests/smoke.tscn"          a scene that tests the game headless (exit code 0 = pass)

Building is on only when there is a template, a place for new scenes and an exit node with its property.
It makes scenes (a copy of the template) and adds and removes exit nodes. It never deletes a scene: that
stays for the person to do in Godot, where the references to it are.
"""
from __future__ import annotations

import fnmatch
import re
import time
from collections import Counter
from pathlib import Path

from ..tscn import Ctor, Scene, Section, fmt_vec2, quote
from .godot_assets import GodotAssets
from .base import Connector, empty_game, scene_entry
from .godot_files import (Index, editor_open, is_godot_project, pascal, path_to_res, project_files, read_project_godot,
                          res_to_path, snake)
from .godot_generic import kind_hint, guess_kind, _ascii_id
from .scenerouter import BuildError, STAND_IN_NOTE

KEYS = ("scenes", "scene_id", "exit_node", "exit_property", "target_is", "change_call", "exit_parent", "template",
        "new_scene", "id_property", "states", "characters", "items", "flag_call", "smoke_test")
ID_OK = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")


def _res(v) -> bool:
    return isinstance(v, str) and v.startswith("res://") and ".." not in v


def clean_mapping(m) -> tuple[dict, list[str]]:
    """The mapping checked: (what is kept, what was refused and why). Nothing wrong is kept or changed into
    something else."""
    errs: list[str] = []
    if m in (None, ""):
        return {}, errs
    if not isinstance(m, dict):
        return {}, ["The mapping is an object of settings."]
    out: dict = {}
    for k, v in m.items():
        if k not in KEYS:
            errs.append(f"{k} isn't a mapping setting (they are: {', '.join(KEYS)}).")
            continue
        if v in (None, "", [], {}):
            continue
        if k in ("scenes", "characters"):
            if not isinstance(v, list) or not all(_res(x) for x in v):
                errs.append(f"{k} is a list of res:// paths or globs.")
                continue
            out[k] = v[:40]
        elif k == "scene_id":
            if v not in ("file", "folder", "path"):
                errs.append("scene_id is file, folder or path.")
                continue
            out[k] = v
        elif k == "target_is":
            if v not in ("id", "path", "packed"):
                errs.append("target_is is id, path or packed.")
                continue
            out[k] = v
        elif k == "exit_node":
            if not isinstance(v, dict) or not any(v.get(x) for x in ("script", "scene", "type")) or \
                    any(x not in ("script", "scene", "type") for x in v):
                errs.append("exit_node is {script: res path} or {scene: res path} or {type: a node type}.")
                continue
            if (v.get("script") and not _res(v["script"])) or (v.get("scene") and not _res(v["scene"])) or \
                    (v.get("type") and not re.match(r"^[A-Z]\w{0,63}$", str(v["type"]))):
                errs.append("exit_node: script and scene are res:// paths, type a node type such as Area2D.")
                continue
            out[k] = {x: v[x] for x in ("script", "scene", "type") if v.get(x)}
        elif k in ("template", "smoke_test"):
            if not _res(v) or not v.endswith(".tscn"):
                errs.append(f"{k} is the res:// path of a .tscn.")
                continue
            out[k] = v
        elif k == "new_scene":
            if not _res(v) or "{id}" not in v or not v.endswith(".tscn"):
                errs.append("new_scene is a res:// path of a .tscn with {id} in it, e.g. res://levels/{id}.tscn.")
                continue
            out[k] = v
        elif k in ("exit_property", "id_property"):
            if not isinstance(v, str) or not re.match(r"^[A-Za-z_][\w/]{0,63}$", v):
                errs.append(f"{k} is a property name.")
                continue
            out[k] = v
        elif k == "exit_parent":
            if not isinstance(v, str) or ".." in v or v.startswith("/"):
                errs.append("exit_parent is a node path in the scene, such as Exits.")
                continue
            out[k] = v
        elif k in ("change_call", "flag_call"):
            if not isinstance(v, str) or not v.endswith("(") or len(v) > 80:
                errs.append(f"{k} is the start of a call, ending in (, such as GameManager.goto(.")
                continue
            out[k] = v
        elif k == "states":
            if not isinstance(v, dict) or v.get("from") not in ("const", "enum", "none"):
                errs.append("states is {from: const|enum|none, file: res path, name}.")
                continue
            if v["from"] != "none" and (not _res(v.get("file")) or not re.match(r"^\w+$", str(v.get("name") or ""))):
                errs.append("states needs the script (file) and the name of its const array or enum.")
                continue
            out[k] = {"from": v["from"], **({"file": v["file"], "name": v["name"]} if v["from"] != "none" else {})}
        elif k == "items":
            if not isinstance(v, dict) or not _res(v.get("glob")) or not re.match(r"^\w+$", str(v.get("id_property") or "id")):
                errs.append("items is {glob: res:// glob of .tres, id_property}.")
                continue
            out[k] = {"glob": v["glob"], "id_property": v.get("id_property") or "id"}
    return out, errs


def _match(res: str, globs: list[str]) -> bool:
    for g in globs:
        if fnmatch.fnmatchcase(res, g) or ("**/" in g and fnmatch.fnmatchcase(res, g.replace("**/", ""))):
            return True
        if g.endswith("/") and res.startswith(g):
            return True
    return False


def scene_id_of(res: str, how: str) -> str:
    parts = res.removeprefix("res://").removesuffix(".tscn").split("/")
    if how == "folder" and len(parts) >= 2:
        return _ascii_id(parts[-2])
    if how == "path":
        return "_".join(x for x in (_ascii_id(p) for p in parts) if x)[:64]
    return _ascii_id(parts[-1])


def _value(raw, ext: dict, index: Index, target_is: str, by_id: dict) -> str:
    """A scene id from an exit property's value ("" when it isn't one)."""
    if isinstance(raw, Ctor) and raw.name == "ExtResource" and raw.args:
        p = ext.get(str(raw.args[0]), "")
        return by_id.get(p, "") if p else ""
    if isinstance(raw, str) and raw:
        if raw.startswith(("res://", "uid://")):
            return by_id.get(index.resolve(raw), "")
        return raw if target_is in ("id", "") else by_id.get(raw, "")
    return ""


def states_from(project: Path, spec: dict) -> list[str]:
    if not spec or spec.get("from") in (None, "none"):
        return []
    f = res_to_path(project, spec["file"])
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    name = re.escape(spec["name"])
    if spec["from"] == "const":
        m = re.search(rf"\bconst\s+{name}\s*(?::\s*[\w\[\]]+)?\s*:?=\s*\[([^\]]*)\]", text)
        return [_ascii_id(x) for x in re.findall(r'&?"([^"]+)"', m.group(1))] if m else []
    m = re.search(rf"\benum\s+{name}\s*\{{([^}}]*)\}}", text)
    return [_ascii_id(x.split("=")[0]) for x in m.group(1).split(",") if x.strip()] if m else []


class GodotCustomConnector(GodotAssets, Connector):
    id = "godot-custom"
    name = "Godot · custom mapping"
    about = ("A Godot game on a framework of its own, read through a mapping you fill in (Plastico guesses it from "
             "the game): where scenes are, what an exit is, the call that changes scene, a template for new scenes.")
    builds = ("create_scene", "add_exit", "remove_exit")
    read_only_why = "The mapping doesn't say how to make scenes and exits yet (a template, where new scenes go, an exit node and its property)."

    def detect(self, path: Path, settings: dict):
        m, _ = clean_mapping((settings or {}).get("mapping"))
        if not is_godot_project(path) or not m.get("scenes"):
            return None
        return 0.99, "the project's mapping says where the scenes are"

    # --- reading ---
    def scan(self, path: Path, settings: dict) -> dict:
        t0 = time.time()
        project = Path(path).resolve()
        mapping, errs = clean_mapping((settings or {}).get("mapping"))
        meta = read_project_godot(project)
        game = empty_game(self, project, meta["name"])
        game["unread"] = [f"Mapping: {e}" for e in errs]
        files = project_files(project)
        index = Index(project, files)
        how = mapping.get("scene_id", "file")
        globs = mapping.get("scenes") or []
        by_id: dict[str, str] = {}        # res -> id, and id -> id
        for res in index.scenes():
            if not _match(res, globs):
                continue
            sid = scene_id_of(res, how)
            if not ID_OK.match(sid or ""):
                game["unread"].append(f"{res}: its id ({sid or 'none'}) can't be a scene id.")
                continue
            if sid in game["scenes"]:
                game["problems"].append({"level": "warn", "scene": sid, "text": f"{res} and {game['scenes'][sid]['res']} get the same id "
                                         f"{sid} (scene_id: {how}): only the first is read. Choose another way of making ids."})
                continue
            e = scene_entry(sid, res, res_to_path(project, res))
            e["kind_hint"] = kind_hint(index, res)
            e["kind_guess"] = guess_kind(e["kind_hint"])
            e["scripts"] = [x.removeprefix("res://") for x in index.uses(res, "Script")]
            game["scenes"][sid] = e
            by_id[res] = sid
        ids = set(game["scenes"])
        main = index.resolve(meta["main_scene"])
        game["start"] = by_id.get(main, "")
        target_is = mapping.get("target_is", "id")
        lookup = {**by_id, **{i: i for i in ids}}
        node_spec = mapping.get("exit_node") or {}
        prop = mapping.get("exit_property", "")
        for sid, e in game["scenes"].items():
            res = e["res"]
            text = index.text.get(res, "")
            if node_spec and prop:
                try:
                    sc = Scene(text)
                except Exception:  # noqa: BLE001
                    game["unread"].append(f"{res} couldn't be read.")
                    continue
                ext = {r.get("id"): index.resolve(r.get("path") or r.get("uid", "")) for r in index.ext.get(res, [])}
                for n in sc.nodes():
                    if not self._is_exit(n, ext, node_spec):
                        continue
                    raw = n.get(prop)
                    to = _value(raw, ext, index, target_is, lookup)
                    if raw not in (None, "") and not to:
                        game["problems"].append({"level": "error", "scene": sid,
                                                 "text": f"The exit {n.path} in {sid} leads to {raw}, which isn't a scene of the mapping."})
                        continue
                    e["exits"].append({"hotspot": n.name, "node": n.path, "name": n.name, "to": to, "spawn": "", "phases": None, "view": ""})
                    game["exits"].append({"from": sid, "to": to, "via": "exit", "hotspot": n.name, "node": n.path, "name": n.name,
                                          "spawn": "", "phases": None, "view": ""})
        call = mapping.get("change_call", "")
        if call:
            rx = re.compile(re.escape(call) + r'\s*&?"([^"]+)"')
            owners: dict[str, set] = {}
            for sid, e in game["scenes"].items():
                for s in index.uses(e["res"], "Script"):
                    owners.setdefault(s, set()).add(sid)
                folder = str(Path(e["res"]).parent)
                for f in files:
                    if f.suffix == ".gd" and str(Path(path_to_res(project, f)).parent) == folder:
                        owners.setdefault(path_to_res(project, f), set()).add(sid)
            for f in files:
                if f.suffix != ".gd":
                    continue
                r = path_to_res(project, f)
                try:
                    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:
                    continue
                for i, line in enumerate(lines, 1):
                    if call not in line or line.lstrip().startswith("#"):
                        continue
                    targets = rx.findall(line)
                    if not targets:
                        game["unread"].append(f"{r.removeprefix('res://')}:{i} calls {call}…) with something Plastico can't follow.")
                        continue
                    for t in targets:
                        to = lookup.get(index.resolve(t) if t.startswith(("res://", "uid://")) else t, "")
                        if not owners.get(r):
                            game["unread"].append(f"{r.removeprefix('res://')}:{i} changes scene to {t} from code no scene of the mapping uses.")
                            continue
                        for o in sorted(owners[r]):
                            if not to:
                                game["problems"].append({"level": "error", "scene": o, "text": f"{r.removeprefix('res://')}:{i} goes to {t}, which isn't a scene."})
                                continue
                            if to == o:
                                continue
                            game["scenes"][o]["script_passages"].append({"to": to, "file": r.removeprefix("res://"), "line": i})
                            game["exits"].append({"from": o, "to": to, "via": "script", "file": r.removeprefix("res://"), "line": i,
                                                  "hotspot": "", "node": "", "name": "", "spawn": "", "phases": None, "view": ""})
        game["phases"] = states_from(project, mapping.get("states") or {})
        if mapping.get("states", {}).get("from") not in (None, "none") and not game["phases"]:
            game["unread"].append(f"Mapping: no {mapping['states']['from']} {mapping['states']['name']} in {mapping['states']['file']}.")
        for g in mapping.get("characters") or []:
            for f in files:
                r = path_to_res(project, f)
                if _match(r, [g]) or (g.endswith("/") and fnmatch.fnmatchcase(r.rsplit("/", 1)[0] + "/", g)):
                    cid = _ascii_id(Path(r).parent.name if g.endswith("/") else Path(r).stem)
                    if cid and cid != "player":
                        game["characters"].setdefault(cid, {"name": "", "found": []})["found"].append(
                            r.rsplit("/", 1)[0].removeprefix("res://") + "/" if g.endswith("/") else r.removeprefix("res://"))
        for c in game["characters"].values():
            c["found"] = sorted(set(c["found"]))[:10]
        it = mapping.get("items")
        if it:
            rxp = re.compile(rf'^{re.escape(it["id_property"])}\s*=\s*&?"([^"]+)"', re.M)
            for f in files:
                r = path_to_res(project, f)
                if f.suffix == ".tres" and _match(r, [it["glob"]]):
                    m = rxp.search(index.text.get(r, ""))
                    if m:
                        game["items"].append(m.group(1))
            game["items"] = sorted(set(game["items"]))
        fc = mapping.get("flag_call")
        if fc:
            rxf = re.compile(re.escape(fc) + r'\s*&?"([^"]+)"')
            flags = set()
            for f in files:
                if f.suffix == ".gd":
                    try:
                        flags.update(rxf.findall(f.read_text(encoding="utf-8", errors="replace")))
                    except OSError:
                        pass
            game["flags"] = sorted(flags)
        st = mapping.get("smoke_test", "")
        game["smoke_test"] = st if st and res_to_path(project, st).is_file() else ""
        game["has_smoke_test"] = bool(game["smoke_test"])
        if st and not game["smoke_test"]:
            game["unread"].append(f"Mapping: the smoke test {st} isn't in the project.")
        if not globs:
            game["unread"].append("Mapping: no scenes set, so Plastico reads nothing. Fill in where the scenes are.")
        if not (node_spec and prop) and not call:
            game["unread"].append("Mapping: no exit node with its property and no scene-change call: Plastico reads no ways.")
        game["partial"] = bool(game["unread"])
        game["mapping"] = mapping
        game["editor_open"] = editor_open(project)
        game["scan_ms"] = int((time.time() - t0) * 1000)
        return game

    @staticmethod
    def _is_exit(n: Section, ext: dict, spec: dict) -> bool:
        if spec.get("script"):
            v = n.get("script")
            if not (isinstance(v, Ctor) and v.name == "ExtResource" and v.args and ext.get(str(v.args[0])) == spec["script"]):
                return False
        if spec.get("scene"):
            inst = n.attrs.get("instance", "")
            m = re.search(r'ExtResource\(\s*"?([^")\s]+)"?\s*\)', inst)
            if not m or ext.get(m.group(1)) != spec["scene"]:
                return False
        if spec.get("type") and n.type != spec["type"]:
            return False
        return True

    # --- building ---
    def build_check(self, path: Path, game: dict, settings: dict) -> tuple[bool, str]:
        m, errs = clean_mapping((settings or {}).get("mapping"))
        need = [k for k in ("template", "new_scene", "exit_node", "exit_property") if not m.get(k)]
        if need:
            return False, f"The mapping needs {', '.join(need)} before Plastico can build."
        if not res_to_path(Path(path), m["template"]).is_file():
            return False, f"The template {m['template']} isn't in the project."
        ex = m["exit_node"]
        if not (ex.get("script") or ex.get("scene")):
            return False, "A new exit needs a script or a scene for its node (exit_node), not only a type."
        for k in ("script", "scene"):
            if ex.get(k) and not res_to_path(Path(path), ex[k]).is_file():
                return False, f"The exit node's {k} {ex[k]} isn't in the project."
        probe = m["new_scene"].replace("{id}", "probe_x")
        if scene_id_of(probe, m.get("scene_id", "file")) != "probe_x" or not _match(probe, m.get("scenes") or []):
            return False, (f"A scene made at {m['new_scene']} wouldn't be read back with the same id "
                           f"(scene_id: {m.get('scene_id', 'file')}, scenes: {', '.join(m.get('scenes') or [])}).")
        return True, ""

    def describe(self, c: dict, world: dict, game: dict, settings: dict) -> dict:
        m, _ = clean_mapping((settings or {}).get("mapping"))
        names = {s["id"]: s["name"] for s in world["scenes"]}

        def file_of(sid):
            g = game["scenes"].get(sid)
            return g["res"].removeprefix("res://") if g else (m.get("new_scene", "").replace("{id}", sid).removeprefix("res://"))
        if c["op"] == "create_scene":
            c["text"] = f"Make {c['name']}: a copy of {m.get('template', 'the template').removeprefix('res://')}"
            c["files"] = [file_of(c["scene"])]
            if game["scenes"].get(c["scene"]) is None and res_to_path(Path(game["project"]), m.get("new_scene", "x").replace("{id}", c["scene"])).exists():
                c["blocked"] = f"{file_of(c['scene'])} exists already but isn't one of the mapping's scenes"
        elif c["op"] == "add_exit":
            c["text"] = f"Add an exit from {names.get(c['scene'], c['scene'])} to {c['to_name']} (a {self._exit_label(m)})"
            c["files"] = [file_of(c["scene"])]
        elif c["op"] == "remove_exit":
            c["text"] = f"Remove the exit {c['node']} from {names.get(c['scene'], c['scene'])}"
            c["files"] = [file_of(c["scene"])]
        return c

    @staticmethod
    def _exit_label(m: dict) -> str:
        ex = m.get("exit_node") or {}
        return Path(ex.get("scene") or ex.get("script") or "").name or ex.get("type", "node")

    def create_scene(self, project, c, game, bk, settings):
        m, _ = clean_mapping(settings.get("mapping"))
        sid = c["scene"]
        res = m["new_scene"].replace("{id}", sid)
        f = res_to_path(project, res)
        if f.exists():
            raise BuildError(f"{res} already exists: Plastico won't overwrite it.")
        text = res_to_path(project, m["template"]).read_text(encoding="utf-8")
        text = re.sub(r'^(\[gd_scene[^\]]*?)\s+uid="uid://[^"]+"', r"\1", text, count=1, flags=re.M)   # Godot gives the copy its own uid
        sc = Scene(text)
        root = sc.root()
        if root is None:
            raise BuildError(f"The template {m['template']} has no root node.")
        root.head = re.sub(r'name="[^"]*"', f'name="{pascal(sid) or "Scene"}"', root.head, count=1)
        for s in sc.nodes():
            s.head = re.sub(r"unique_id=\d+", lambda _m: f"unique_id={sc.new_unique_id()}", s.head)
        if m.get("id_property"):
            root.set_raw(m["id_property"], quote(sid))
        f.parent.mkdir(parents=True, exist_ok=True)
        bk.touch(f)
        sc.save(f)
        c["made"] = res.removeprefix("res://")
        game["scenes"][sid] = {**scene_entry(sid, res, f), "kind": c.get("kind", "")}
        return [c["made"]]

    def add_exit(self, project, c, game, slot, bk, settings):
        m, _ = clean_mapping(settings.get("mapping"))
        g = game["scenes"].get(c["scene"])
        if not g:
            raise BuildError(f"{c['scene']} isn't in the game yet.")
        f = Path(g["file"])
        sc = Scene.load(f)
        parent = m.get("exit_parent") or "."
        if parent != "." and sc.node(parent) is None:
            raise BuildError(f"{c['scene']} has no {parent} node to put the exit in (exit_parent).")
        ex = m["exit_node"]
        name, k = f"ExitTo{pascal(c['to']) or 'Scene'}", 2
        taken = {n.name for n in sc.children(parent)}
        while name in taken:
            name, k = f"ExitTo{pascal(c['to'])}{k}", k + 1
        uid = f" unique_id={sc.new_unique_id()}" if any("unique_id=" in n.head for n in sc.nodes()) else ""
        body: list[str] = []
        if ex.get("scene"):
            rid = sc.ensure_ext_resource("PackedScene", ex["scene"], "plastico_exit")
            head = f'[node name="{name}" parent="{parent}" instance=ExtResource("{rid}"){uid}]\n'
        else:
            typ = ex.get("type") or "Area2D"
            head = f'[node name="{name}" type="{typ}" parent="{parent}"{uid}]\n'
            rid = sc.ensure_ext_resource("Script", ex["script"], "plastico_exit")
            body.append(f'script = ExtResource("{rid}")\n')
        if (ex.get("type") or "").endswith("2D") or (not ex.get("type") and not ex.get("scene")):
            body.insert(0, f"position = {fmt_vec2(120 + (slot % 6) * 160, 120)}\n")
        target_is = m.get("target_is", "id")
        to_res = (game["scenes"].get(c["to"]) or {}).get("res") or m["new_scene"].replace("{id}", c["to"])
        if target_is == "packed":
            tid = sc.ensure_ext_resource("PackedScene", to_res, "plastico_to")
            body.append(f'{m["exit_property"]} = ExtResource("{tid}")\n')
        elif target_is == "path":
            body.append(f'{m["exit_property"]} = {quote(to_res)}\n')
        else:
            body.append(f'{m["exit_property"]} = {quote(c["to"])}\n')
        body.append(f"editor_description = {quote(STAND_IN_NOTE)}\n")
        body.append("\n")
        sc.insert_after_subtree(parent, [Section("node", head, body)])
        bk.touch(f)
        sc.save(f)
        return [str(f.relative_to(project))]

    def remove_exit(self, project, c, game, mode, bk, settings):
        m, _ = clean_mapping(settings.get("mapping"))
        g = game["scenes"].get(c["scene"])
        if not g:
            return []
        f = Path(g["file"])
        sc = Scene.load(f)
        node = sc.node(c["node"])
        if node is None:
            return []
        if mode == "nowhere":
            node.set_raw(m["exit_property"], quote("") if m.get("target_is") != "packed" else "null")
        else:
            sc.remove_subtree(c["node"])
        bk.touch(f)
        sc.save(f)
        return [str(f.relative_to(project))]

    def smoke_scene(self, path: Path, game: dict, settings: dict) -> str:
        return game.get("smoke_test", "")

    def pictures(self, game: dict) -> bool:
        return True


def suggest(path: Path) -> dict:
    """Plastico's guess at the mapping, from the game's files: {mapping, evidence: [what each guess rests on]}."""
    from .godot_generic import _Reader
    project = Path(path).resolve()
    r = _Reader(project, {})
    g = r.run()
    index = r.index
    ev: list[str] = []
    m: dict = {}
    world = [s["res"] for s in g["scenes"].values()]
    folders = Counter(str(Path(x.removeprefix("res://")).parent) for x in world)
    if folders:
        top, n = folders.most_common(1)[0]
        m["scenes"] = [f"res://{top}/*.tscn" if top != "." else "res://*.tscn"]
        if n < len(world):
            m["scenes"].append("res://**/*.tscn")
        ev.append(f"{n} of the {len(world)} scenes that look like places are in {top}/.")
        stems = Counter(Path(x).stem for x in world)
        m["scene_id"] = "folder" if stems and stems.most_common(1)[0][1] > 1 else "file"
    # what a scene may be called in the game's code and properties: its file's name, its folder's name, its id
    stems = {Path(x).stem for x in index.scenes()} | {Path(x).parent.name for x in index.scenes()} | set(g["scenes"])
    stems.discard("")
    # exit nodes: a node property holding a scene path or a scene's name
    pairs: Counter = Counter()
    kinds: dict = {}
    for res in index.scenes():
        t = index.text.get(res, "")
        ext = {x.get("id"): index.resolve(x.get("path") or x.get("uid", "")) for x in index.ext.get(res, [])}
        for mm in re.finditer(r'^\[node ([^\]]*)\]\n((?:(?!\[).*\n)*)', t, re.M):
            head, body = mm.group(1), mm.group(2)
            sm = re.search(r'^script\s*=\s*ExtResource\("([^"]+)"\)', body, re.M)
            im = re.search(r'instance=ExtResource\("([^"]+)"\)', head)
            who = ("script", ext.get(sm.group(1), "")) if sm else ("scene", ext.get(im.group(1), "")) if im else None
            if not who or not who[1]:
                continue
            for pm in re.finditer(r'^(\w+)\s*=\s*(.+)$', body, re.M):
                k, v = pm.group(1), pm.group(2).strip()
                if k in ("script", "position", "name", "text"):
                    continue
                e = re.match(r'ExtResource\("([^"]+)"\)', v)
                sv = re.match(r'^&?"([^"]+)"$', v)
                if e and ext.get(e.group(1), "").endswith(".tscn"):
                    pairs[(who, k)] += 1
                    kinds[(who, k)] = "packed"
                elif sv and sv.group(1).endswith(".tscn"):
                    pairs[(who, k)] += 1
                    kinds[(who, k)] = "path"
                elif sv and sv.group(1) in stems:
                    pairs[(who, k)] += 1
                    kinds[(who, k)] = "id"
    if pairs:
        (who, prop), n = pairs.most_common(1)[0]
        m["exit_node"] = {who[0]: who[1]}
        m["exit_property"] = prop
        m["target_is"] = kinds[(who, prop)]
        ev.append(f"{n} nodes ({who[1].removeprefix('res://')}) have {prop} set to another scene ({kinds[(who, prop)]}).")
    calls: Counter = Counter()
    rx = re.compile(r'\b([A-Z]\w*\.\w+)\(\s*&?"([^"]+)"')
    for res, lines in r.script_texts().items():
        for line in lines:
            for callee, arg in rx.findall(line):
                if arg.endswith(".tscn") or arg in stems:
                    calls[callee] += 1
    if calls:
        callee, n = calls.most_common(1)[0]
        m["change_call"] = callee + "("
        ev.append(f"{callee}(…) is called {n} times with a scene's name or path.")
    tpl = [x for x in index.scenes() if "template" in x.lower() or "/templates/" in x]
    if tpl:
        m["template"] = tpl[0]
        ev.append(f"{tpl[0].removeprefix('res://')} looks like a template.")
    if m.get("scenes"):
        base = m["scenes"][0].rsplit("/", 1)[0]
        m["new_scene"] = f"{base}/{{id}}/{{id}}.tscn" if m.get("scene_id") == "folder" else f"{base}/{{id}}.tscn"
    for name, path in read_project_godot(project)["autoloads"].items():
        f = res_to_path(project, index.resolve(path))
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        sm = re.search(r"\bconst\s+(PHASES|STATES|TIMES|TIMES_OF_DAY|PERIODS|CHAPTERS)\s*(?::\s*[\w\[\]]+)?\s*:?=\s*\[", text)
        em = re.search(r"\benum\s+(Phase|State|TimeOfDay|Chapter)\s*\{", text)
        if sm or em:
            m["states"] = {"from": "const" if sm else "enum", "file": index.resolve(path), "name": (sm or em).group(1)}
            ev.append(f"{name} ({index.resolve(path).removeprefix('res://')}) has {(sm or em).group(1)}.")
            break
    for d in ("characters", "npcs", "people"):
        if (project / d).is_dir():
            m["characters"] = [f"res://{d}/*/"]
            ev.append(f"{d}/ holds a folder per character, it seems.")
            break
    if (project / "tests").is_dir():
        t = sorted((project / "tests").glob("*.tscn"))
        if t:
            m["smoke_test"] = path_to_res(project, t[0])
            ev.append(f"{m['smoke_test'].removeprefix('res://')} may be a test scene.")
    m = {k: v for k, v in m.items() if v}
    clean, _ = clean_mapping(m)
    return {"mapping": clean, "evidence": ev}


CUSTOM = GodotCustomConnector()
_ = snake
