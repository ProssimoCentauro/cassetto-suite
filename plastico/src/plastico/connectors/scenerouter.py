"""The connector for Godot games built on the SceneRouter / GameState framework (one framework among many: the
code that was all of Plastico's Godot support, moved behind the connector interface, unchanged).

- Scenes: SceneRouter.SCENES in autoload/scene_router.gd (or every scenes/<id>/<id>.tscn).
- Inside or outside: the scene script extends InteriorLocation or ExteriorLocation.
- Exits: Hotspot nodes (core/hotspot.gd) with action "exit"; an empty target_scene is a way that leads
  nowhere yet. Scripts that call SceneRouter.go(&"x") make passages too ("script").
- Phases: GameState.PHASES; a node tagged metadata/phases only exists in those phases, and a scene only drawn
  in some phases (root metadata/art_phases) shows midnight's art in the others (core/phase_art.gd).
- People: talk hotspots (their dialogue file names the character), the sprites under Characters / World/NPCs
  named like a character folder or like a hotspot you can use, and any hotspot or node named like a character
  of the plan (a cat drawn as a prop).
- Items: res://items/*.tres with an `id`; flags: set_flag("x") in code and "set" in the dialogue files.
- Building: grey stand-in scenes from core/interior_location.tscn / exterior_location.tscn, listed in the
  SceneRouter; exits as hotspots; deleted scenes' folders moved to the backups.
- Smoke test: the scene the link settings name, else tests/smoke_test.tscn when the game has one.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..tscn import Scene, Section, fmt_points, fmt_vec2, parse_value, quote, string_name, vec2
from .godot_assets import GodotAssets
from .base import Connector
from .godot_files import (editor_open, is_godot_project, pascal, read_project_godot, res_to_path, snake)

HOTSPOT_SCRIPT = "res://core/hotspot.gd"
STAND_IN_NOTE = "Plastico put this here as a stand-in: move it where it belongs in the picture."
_ROUTER_ENTRY = re.compile(r'^\s*&"(\w+)"\s*:\s*"(res://[^"]+)"\s*,?\s*$', re.M)
_GO_CALL = re.compile(r'SceneRouter\.go(?:\.call_deferred)?\(\s*&?"(\w+)"')
_PHASES = re.compile(r"const\s+PHASES\s*:\s*Array\[StringName\]\s*=\s*\[([^\]]*)\]")
_EXTENDS = re.compile(r"^extends\s+(\w+)", re.M)
_SET_FLAG = re.compile(r'set_flag\(\s*&?"([\w.\-]+)"')
_ITEM_ID = re.compile(r'^id\s*=\s*&?"([\w.\-]+)"', re.M)
DEFAULT_SMOKE = "res://tests/smoke_test.tscn"
CHAR_ID = re.compile(r"^[a-z0-9_]{1,64}$")


class BuildError(Exception):
    pass


def router_scenes(project: Path) -> dict[str, str] | None:
    f = Path(project) / "autoload" / "scene_router.gd"
    if not f.exists():
        return None
    text = f.read_text(encoding="utf-8")
    m = re.search(r"const\s+SCENES\s*:?=\s*\{(.*?)\n\}", text, re.S)
    if not m:
        return None
    return {sid: res for sid, res in _ROUTER_ENTRY.findall(m.group(1))}


def game_phases(project: Path) -> list[str]:
    f = Path(project) / "autoload" / "game_state.gd"
    if f.exists():
        m = _PHASES.search(f.read_text(encoding="utf-8"))
        if m:
            return re.findall(r'&?"(\w+)"', m.group(1))
    return []


# --- one scene ---

def _phase_tags(node: Section) -> list[str] | None:
    v = node.get("metadata/phases")
    return [str(x) for x in v] if isinstance(v, list) else None


def effective_phases(scene: Scene, node: Section) -> list[str] | None:
    """The phases a node exists in: the intersection of its own tags and its ancestors'. None = all."""
    result: set[str] | None = None
    path = node.path
    while True:
        n = scene.node(path)
        if n is not None:
            tags = _phase_tags(n)
            if tags is not None:
                result = set(tags) if result is None else result & set(tags)
        if path in (".", ""):
            break
        path = path.rsplit("/", 1)[0] if "/" in path else "."
    return None if result is None else sorted(result)


def present_in(phases_tag: list[str] | None, art_phases: list[str], all_phases: list[str]) -> list[str]:
    """The game's phases in which something tagged `phases_tag` shows (core/phase_art.gd's rule)."""
    if not all_phases:
        return [] if phases_tag is None else list(phases_tag)
    out = []
    for p in all_phases:
        shown = p if p in art_phases else "midnight"
        if phases_tag is None or shown in phases_tag:
            out.append(p)
    return out


def scene_kind(project: Path, scene: Scene) -> str:
    root = scene.root()
    if root is None:
        return "inside"
    script = root.get("script")
    res = scene.ext_resources().get(script.args[0]) if script is not None and hasattr(script, "args") else None
    seen = set()
    while res and res not in seen:
        seen.add(res)
        f = res_to_path(project, res)
        if not f.exists():
            break
        m = _EXTENDS.search(f.read_text(encoding="utf-8"))
        if not m:
            break
        base = m.group(1)
        if base == "InteriorLocation":
            return "inside"
        if base == "ExteriorLocation":
            return "outside"
        if base.startswith('"'):
            res = base.strip('"')
            continue
        break
    return "outside" if scene.node("WalkArea") is not None else "inside"


def read_scene(project: Path, sid: str, res: str, phases: list[str], char_ids: set[str],
               plan_people: set[str] | None = None, found: dict | None = None) -> dict:
    f = res_to_path(project, res)
    info = {"id": sid, "res": res, "file": str(f), "exists": f.exists(), "kind": "inside", "kind_hint": "", "art_phases": [],
            "hotspots": 0, "exits": [], "spawns": [], "people": {}, "scripts": [], "script_passages": [],
            "has_art": False, "views": []}
    if not f.exists():
        return info
    scene = Scene.load(f)
    root = scene.root()
    info["kind"] = scene_kind(project, scene)
    info["kind_hint"] = "Exterior" if info["kind"] == "outside" else "Interior"
    info["frame"] = [1920, 1080]
    cam = scene.node("Camera2D")
    if info["kind"] == "outside" and cam is not None:
        l, t, r, b = (cam.get(k) for k in ("limit_left", "limit_top", "limit_right", "limit_bottom"))
        if all(isinstance(v, (int, float)) for v in (l, t, r, b)) and r > l and b > t:
            info["frame"] = [r - l, b - t]
    art = root.get("metadata/art_phases") if root else None
    info["art_phases"] = [str(x) for x in art] if isinstance(art, list) else (["midnight"] if phases else [])
    ext = scene.ext_resources()
    info["has_art"] = any(p.endswith(".png") and "/art/" in p for p in ext.values())
    hotspot_ids = {rid for rid, p in ext.items() if p == HOTSPOT_SCRIPT}
    talkers: dict[str, list[str]] = {}
    usable: dict[str, Section] = {}
    plan_people = plan_people or set()

    def saw(who, how):
        if found is not None:
            found.setdefault(who, set()).add(f"{sid}: {how}")
    for n in scene.nodes():
        if n.parent == "Views" and n.type in ("Node2D", "") and n.get("script") is not None:
            info["views"].append(n.name)
        if n.parent == "SpawnPoints":
            info["spawns"].append(n.name)
        script = n.get("script")
        if not (script is not None and hasattr(script, "args") and script.args and script.args[0] in hotspot_ids):
            continue
        info["hotspots"] += 1
        hid = str(n.get("id", "") or "")
        action = str(n.get("action", "use") or "use")
        tag = effective_phases(scene, n)
        shows = present_in(tag, info["art_phases"], phases)
        view = ""
        parts = n.path.split("/")
        if len(parts) >= 3 and parts[0] == "Views":
            view = parts[1]
        target = str(n.get("target_scene", "") or "")
        if action == "exit" and (n.get("view") or (view and not target)):
            action = "view"   # steps between the room and its close-ups: not a way to another scene
        if action == "exit":
            info["exits"].append({
                "hotspot": hid, "node": n.path, "name": str(n.get("display_name", "") or ""),
                "to": str(n.get("target_scene", "") or ""), "spawn": str(n.get("target_spawn", "default") or "default"),
                "phases": shows if tag is not None else None, "view": view,
                "walk_off": n.get_raw("walk_off") is not None,
            })
        elif action == "talk":
            dlg = str(n.get("dialogue", "") or "")
            m = re.match(r"res://characters/([^/]+)/", dlg)
            who = m.group(1) if m else (hid or snake(n.name))
            talkers.setdefault(who, [])
            talkers[who] = sorted(set(talkers[who]) | set(shows))
            saw(who, f"talk hotspot {n.path}")
        elif hid in plan_people:      # someone drawn as a thing you can use (a cat as a prop)
            talkers[hid] = sorted(set(talkers.get(hid, [])) | set(shows))
            saw(hid, f"hotspot {n.path}")
        if action in ("talk", "use") and hid:
            usable[hid] = n
    # sprites that are people: under Characters (inside) or World/NPCs (outside)
    for holder in ("Characters", "World/NPCs"):
        for n in scene.children(holder):
            who = snake(n.name)
            if who == "player":
                continue
            if who in char_ids or who in usable or who in plan_people:
                shows = present_in(effective_phases(scene, n), info["art_phases"], phases)
                talkers[who] = sorted(set(talkers.get(who, [])) | set(shows))
                saw(who, f"figure {n.path}")
    people: dict[str, list[str]] = {p: [] for p in phases}
    for who, when in talkers.items():
        for p in when:
            people.setdefault(p, []).append(who)
    info["people"] = {p: sorted(set(v)) for p, v in people.items()}
    # passages made by the scene's own scripts
    folder = f.parent
    for gd in sorted(folder.glob("*.gd")):
        rel = str(gd.relative_to(project))
        info["scripts"].append(rel)
        for i, line in enumerate(gd.read_text(encoding="utf-8").splitlines(), 1):
            for to in _GO_CALL.findall(line):
                if to != sid:
                    info["script_passages"].append({"to": to, "file": rel, "line": i})
    return info


def scan(project: Path, settings: dict | None = None) -> dict:
    settings = settings or {}
    project = Path(project).resolve()
    t0 = time.time()
    meta = read_project_godot(project)
    phases = game_phases(project)
    routed = router_scenes(project)
    scenes_res: dict[str, str] = {}
    if routed is not None:
        scenes_res = routed
    else:
        for f in sorted((project / "scenes").glob("*/*.tscn")):
            if f.stem == f.parent.name:
                scenes_res[f.stem] = "res://" + str(f.relative_to(project))
    chars = project / "characters"
    char_ids = {d.name for d in chars.iterdir() if d.is_dir()} if chars.is_dir() else set()
    char_ids -= {"player", "debug"}
    plan_people = {p for p in settings.get("people") or [] if isinstance(p, str)}
    found: dict[str, set] = {c: {f"characters/{c}/"} for c in char_ids}
    scenes = {sid: read_scene(project, sid, res, phases, char_ids, plan_people, found) for sid, res in scenes_res.items()}
    start = ""
    for sid, res in scenes_res.items():
        if res == meta["main_scene"]:
            start = sid
    exits, problems = [], []
    for sid, s in scenes.items():
        if not s["exists"]:
            problems.append({"level": "error", "scene": sid, "text": f"SceneRouter lists {sid}, but {s['res']} is missing."})
            continue
        for e in s["exits"]:
            exits.append({"from": sid, "to": e["to"], "via": "exit", "hotspot": e["hotspot"], "node": e["node"],
                          "name": e["name"], "spawn": e["spawn"], "phases": e["phases"], "view": e["view"]})
            if e["to"] and e["to"] not in scenes:
                problems.append({"level": "error", "scene": sid,
                                 "text": f"The exit {e['hotspot']} in {sid} leads to {e['to']}, which isn't a scene."})
            elif e["to"] and scenes[e["to"]]["kind"] == "outside" and e["spawn"] not in scenes[e["to"]]["spawns"]:
                problems.append({"level": "warn", "scene": sid,
                                 "text": f"The exit {e['hotspot']} in {sid} arrives at spawn point {e['spawn']}, which {e['to']} doesn't have: the player appears at its default point."})
        for p in s["script_passages"]:
            exits.append({"from": sid, "to": p["to"], "via": "script", "file": p["file"], "line": p["line"],
                          "hotspot": "", "name": "", "spawn": "", "phases": None, "view": ""})
            if p["to"] not in scenes:
                problems.append({"level": "error", "scene": sid, "text": f"{p['file']}:{p['line']} goes to {p['to']}, which isn't a scene."})
    smoke = settings.get("smoke_test") or (DEFAULT_SMOKE if res_to_path(project, DEFAULT_SMOKE).exists() else "")
    out = {
        "connector": "scenerouter", "connector_name": SceneRouterConnector.name, "engine": "godot",
        "project": str(project), "name": meta["name"], "start": start, "phases": phases,
        "scenes": scenes, "exits": exits, "problems": problems, "unread": [], "partial": False,
        "characters": {c: {"name": "", "found": sorted(w)} for c, w in found.items() if CHAR_ID.match(c)},
        "items": _items(project), "flags": _flags(project),
        "has_router": routed is not None,
        "smoke_test": smoke if smoke and res_to_path(project, smoke).exists() else "",
        "editor_open": editor_open(project), "scanned_at": int(time.time() * 1000),
        "scan_ms": int((time.time() - t0) * 1000),
    }
    out["has_smoke_test"] = bool(out["smoke_test"])
    if routed is None:
        out["unread"].append("There is no autoload/scene_router.gd with a SCENES list: the scenes are the scenes/<id>/<id>.tscn files, "
                             "and new scenes can't be listed anywhere.")
        out["partial"] = True
    return out


def _items(project: Path) -> list[str]:
    d = project / "items"
    out = set()
    if d.is_dir():
        for f in d.glob("*.tres"):
            try:
                m = _ITEM_ID.search(f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            if m:
                out.add(m.group(1))
    return sorted(out)


def _flags(project: Path) -> list[str]:
    out = set()
    for d in ("scenes", "autoload", "core"):
        for f in (project / d).rglob("*.gd") if (project / d).is_dir() else []:
            try:
                out.update(_SET_FLAG.findall(f.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                pass
    chars = project / "characters"
    for f in chars.rglob("*.json") if chars.is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for node in (data.values() if isinstance(data, dict) else []):
            if isinstance(node, dict):
                for k in ("set", "set_flag"):
                    v = node.get(k)
                    out.update(x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x)
    return sorted(out)


# --- the characters' own files: conversation figures and dialogue files (this framework's format) ---

# How its dialogue files say things (dialogue_formats.read_json_graph): a node's "speaker" (none: the player), "text",
# "goto" ("END" closes), "choices" [{text, goto, if, if_not}], "set" flags, "give"/"take" an item, and "event" for the
# scene's script (kept in the node's notes: Cassetto can't say what a scene's script does).
DIALOGUE_FIELDS = {"text": ("text",), "who": ("speaker",), "who_default": ("player",), "next": ("goto",),
                   "choices": ("choices",), "option_text": ("text",), "if": ("if",), "if_not": ("if_not",),
                   "set": ("set",), "unset": (), "give": ("give",), "take": ("take",), "vars": (), "keep": ("event",),
                   "id": ()}

def dialogue_summary(data: dict, cid: str) -> dict:
    """What a conversation does: the topics the player can pick at its start, how many lines the character says,
    the flags it sets and needs, the items it gives and takes."""
    def listed(v):
        return [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x]
    sets, needs, gives, takes, events, speakers = set(), set(), set(), set(), set(), set()
    lines = 0
    sample: list[str] = []
    for node in data.values():
        if not isinstance(node, dict):
            continue
        if node.get("speaker"):
            speakers.add(str(node["speaker"]))
        if node.get("text") and node.get("speaker") == cid:
            lines += 1
            if len(sample) < 3 and isinstance(node["text"], str):
                sample.append(node["text"][:400])
        sets.update(listed(node.get("set")) + listed(node.get("set_flag")))
        gives.update(listed(node.get("give")))
        takes.update(listed(node.get("take")))
        events.update(listed(node.get("event")))
        for c in node.get("choices") or []:
            if isinstance(c, dict):
                needs.update(listed(c.get("if")))
                needs.update("not " + x for x in listed(c.get("if_not")))
    topics = []
    for c in (data.get("start") or {}).get("choices") or []:
        if isinstance(c, dict) and c.get("text") and c.get("goto") != "END":
            cond = listed(c.get("if")) + ["not " + x for x in listed(c.get("if_not"))]
            topics.append({"text": str(c["text"])[:300], "if": cond})
    return {"nodes": sum(1 for v in data.values() if isinstance(v, dict)), "lines": lines, "sample": sample, "topics": topics,
            "sets": sorted(sets), "needs": sorted(needs), "gives": sorted(gives), "takes": sorted(takes),
            "events": sorted(events), "speakers": sorted(speakers - {cid})}


def character_media(project: Path) -> dict:
    root = Path(project) / "characters"
    if not is_godot_project(project) or not root.is_dir():
        return {}
    out = {}
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name.startswith(".") or d.name == "debug" or not CHAR_ID.match(d.name):
            continue
        portraits = sorted(f.name for f in d.glob("portrait_*.png"))
        portraits.sort(key=lambda n: (n != "portrait_idle.png", n))
        files = []
        for f in sorted(d.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                files.append({"file": f.name, "error": "can't be read"})
                continue
            if isinstance(data, dict) and isinstance(data.get("start"), dict):
                files.append({"file": f.name, **dialogue_summary(data, d.name)})
        out[d.name] = {"portraits": portraits, "portrait_dir": f"res://characters/{d.name}/", "dialogues": files}
    return out


# --- writing ---

def _router_file(project: Path) -> Path:
    return project / "autoload" / "scene_router.gd"


def register_scene(project: Path, sid: str, bk) -> None:
    f = _router_file(project)
    if not f.exists():
        raise BuildError("This project has no autoload/scene_router.gd to list the scene in.")
    text = f.read_text(encoding="utf-8")
    m = re.search(r"const\s+SCENES\s*:?=\s*\{(.*?)\n\}", text, re.S)
    if not m:
        raise BuildError("Couldn't find `const SCENES := {` in scene_router.gd.")
    if re.search(rf'&"{re.escape(sid)}"\s*:', m.group(1)):
        return
    entry = f'\t&"{sid}": "res://scenes/{sid}/{sid}.tscn",\n'
    at = m.end(1) + 1   # just after the newline that ends the last entry
    bk.touch(f)
    f.write_text(text[:at] + entry + text[at:], encoding="utf-8")


def unregister_scene(project: Path, sid: str, bk) -> None:
    f = _router_file(project)
    if not f.exists():
        return
    text = f.read_text(encoding="utf-8")
    new = re.sub(rf'^[ \t]*&"{re.escape(sid)}"\s*:\s*"[^"]*"\s*,?[ \t]*\n', "", text, flags=re.M)
    if new != text:
        bk.touch(f)
        f.write_text(new, encoding="utf-8")


def _label_props(name: str, w: int, h: int) -> list[tuple[str, str]]:
    return [("offset_top", f"{h // 2 - 120}.0"), ("offset_right", f"{w}.0"), ("offset_bottom", f"{h // 2 + 120}.0"),
            ("theme_override_colors/font_color", "Color(0.86, 0.87, 0.89, 1)"),
            ("theme_override_font_sizes/font_size", "56"),
            ("text", quote(f"{name}\n(a stand-in made by Plastico: no art yet)")),
            ("horizontal_alignment", "1"), ("vertical_alignment", "1")]


def _template(project: Path, kind: str) -> Path:
    return project / "core" / ("exterior_location.tscn" if kind == "outside" else "interior_location.tscn")


def create_scene(project: Path, sid: str, name: str, kind: str, bk) -> list[str]:
    folder = project / "scenes" / sid
    if folder.exists():
        raise BuildError(f"scenes/{sid}/ already exists: Plastico won't overwrite it.")
    template = _template(project, kind)
    if not template.exists():
        raise BuildError(f"This project has no {template.relative_to(project)} to make the scene from.")
    sc = Scene.load(template)
    base = "ExteriorLocation" if kind == "outside" else "InteriorLocation"
    w, h = (3840, 2160) if kind == "outside" else (1920, 1080)
    root = sc.root()
    old_script = root.get("script")
    rid = str(old_script.args[0]) if old_script is not None else ""
    for s in sc.sections:
        if s.kind == "ext_resource" and s.attr("id") == rid:
            s.head = f'[ext_resource type="Script" path="res://scenes/{sid}/{sid}.gd" id="{rid}"]\n'
    root.head = re.sub(r'name="[^"]*"', f'name="{pascal(sid)}"', root.head, count=1)
    root.set_raw("scene_id", string_name(sid))
    hs = sc.ensure_ext_resource("Script", HOTSPOT_SCRIPT, "plastico_hotspot")
    for s in sc.nodes():
        s.head = re.sub(r"unique_id=\d+", lambda _m: f"unique_id={sc.new_unique_id()}", s.head)
    grey = Section("node", f'[node name="Greybox" type="ColorRect" parent="." unique_id={sc.new_unique_id()}]\n',
                   [f"offset_right = {w}.0\n", f"offset_bottom = {h}.0\n", "mouse_filter = 2\n",
                    "color = Color(0.2, 0.21, 0.23, 1)\n", "\n"])
    title = Section("node", f'[node name="Title" type="Label" parent="Greybox" unique_id={sc.new_unique_id()}]\n',
                    [f"{k} = {v}\n" for k, v in _label_props(name, w, h)] + ["\n"])
    first_child = next(i for i, s in enumerate(sc.sections) if s.kind == "node" and s.parent == ".")
    sc.sections[first_child:first_child] = [grey, title]
    spawn = sc.node("SpawnPoints/default")
    sx, sy = vec2(spawn.get("position"), (w / 2, h / 2)) if spawn is not None else (w / 2, h / 2)
    sign_pos = (sx, sy - 260) if kind == "outside" else (w / 2, h / 2 + 260)
    sign = _hotspot_sections(sc, "Hotspots", "StandIn", hs, sign_pos, 160, 110, [
        ("id", string_name("stand_in")), ("display_name", quote(name)),
        ("examine_text", quote(f"{name}. Nothing here yet: it's only a plan.")), ("action", quote("use")),
    ], walk_to=(sx, sy) if kind == "outside" else None)
    sc.insert_after_subtree("Hotspots", sign)
    folder.mkdir(parents=True)
    gd = folder / f"{sid}.gd"
    tscn = folder / f"{sid}.tscn"
    bk.touch(gd)
    bk.touch(tscn)
    gd.write_text(
        f"extends {base}\n"
        f"## {name}. Made by Plastico as a grey stand-in with its exits: no art yet. Draw it, then add\n"
        f"## its story logic here: match on h.id in on_hotspot() and call super for the defaults\n"
        f"## (exits already work from their settings).\n",
        encoding="utf-8")
    sc.save(tscn)
    register_scene(project, sid, bk)
    return [str(gd.relative_to(project)), str(tscn.relative_to(project)), "autoload/scene_router.gd"]


def _hotspot_sections(sc: Scene, parent: str, name: str, script_id: str, pos: tuple[float, float],
                      half_w: float, half_h: float, props: list[tuple[str, str]],
                      walk_to: tuple[float, float] | None = None) -> list[Section]:
    taken = {s.name for s in sc.children(parent)}
    node_name, k = name, 2
    while node_name in taken:
        node_name, k = f"{name}{k}", k + 1
    path = f"{parent}/{node_name}" if parent != "." else node_name
    extra = ' node_paths=PackedStringArray("walk_to")' if walk_to else ""
    head = f'[node name="{node_name}" type="Area2D" parent="{parent}" unique_id={sc.new_unique_id()}{extra}]\n'
    body = [f"position = {fmt_vec2(*pos)}\n", "collision_layer = 2\n", "collision_mask = 0\n",
            "input_pickable = false\n", "monitoring = false\n", f"editor_description = {quote(STAND_IN_NOTE)}\n",
            f'script = ExtResource("{script_id}")\n']
    body += [f"{k} = {v}\n" for k, v in props]
    body.append("pick_priority = 4\n")
    if walk_to:
        body.append('walk_to = NodePath("WalkTo")\n')
    body.append("\n")
    out = [Section("node", head, body)]
    poly = [(-half_w, -half_h), (half_w, -half_h), (half_w, half_h), (-half_w, half_h)]
    out.append(Section("node", f'[node name="CollisionPolygon2D" type="CollisionPolygon2D" parent="{path}" unique_id={sc.new_unique_id()}]\n',
                       [f"polygon = {fmt_points(poly)}\n", "\n"]))
    if walk_to:
        out.append(Section("node", f'[node name="WalkTo" type="Marker2D" parent="{path}" unique_id={sc.new_unique_id()}]\n',
                           [f"position = {fmt_vec2(walk_to[0] - pos[0], walk_to[1] - pos[1])}\n", "\n"]))
    return out


def _scene_file(project: Path, sid: str, game: dict) -> Path:
    g = game["scenes"].get(sid)
    if g:
        return Path(g["file"])
    return project / "scenes" / sid / f"{sid}.tscn"


def _kind_of(sc: Scene) -> str:
    return "outside" if sc.node("WalkArea") is not None else "inside"


def add_exit(project: Path, game: dict, src: str, dst: str, dst_name: str, via: str, slot: int, bk) -> list[str]:
    f = _scene_file(project, src, game)
    if not f.exists():
        raise BuildError(f"{src} isn't in the game yet.")
    sc = Scene.load(f)
    hs = sc.ensure_ext_resource("Script", HOTSPOT_SCRIPT, "plastico_hotspot")
    spawn_name = f"from_{src}"
    touched = []
    if via:
        node = next((n for n in sc.nodes() if n.get("id") == via), None)
        if node is None:
            raise BuildError(f"{src} has no hotspot {via} any more.")
        node.set_raw("target_scene", string_name(dst))
        node.set_raw("target_spawn", string_name(spawn_name))
    else:
        kind = _kind_of(sc)
        ids = {str(n.get("id")) for n in sc.nodes() if n.get("id") is not None}
        hid, k = f"exit_to_{dst}", 2
        while hid in ids:
            hid, k = f"exit_to_{dst}_{k}", k + 1
        props = [("id", string_name(hid)), ("display_name", quote(f"To {dst_name}")),
                 ("examine_text", quote(f"The way to {dst_name}.")), ("action", quote("exit")),
                 ("target_scene", string_name(dst)), ("target_spawn", string_name(spawn_name))]
        if kind == "outside":
            spawn = sc.node("SpawnPoints/default")
            sx, sy = vec2(spawn.get("position"), (1920, 1250)) if spawn is not None else (1920, 1250)
            pos = (sx - 600 + (slot % 5) * 300, sy - 420)
            secs = _hotspot_sections(sc, "Hotspots", f"ExitTo{pascal(dst)}", hs, pos, 120, 120, props, walk_to=(sx, sy))
        else:
            pos = (240 + (slot % 6) * 290, 930)
            secs = _hotspot_sections(sc, "Hotspots", f"ExitTo{pascal(dst)}", hs, pos, 130, 90, props)
        if sc.node("Hotspots") is None:
            raise BuildError(f"{src} has no Hotspots node to put the exit in.")
        sc.insert_after_subtree("Hotspots", secs)
    bk.touch(f)
    sc.save(f)
    touched.append(str(f.relative_to(project)))
    tf = _scene_file(project, dst, game)
    if tf.exists():
        tsc = Scene.load(tf)
        if _kind_of(tsc) == "outside" and tsc.node("SpawnPoints") is not None and tsc.node(f"SpawnPoints/{spawn_name}") is None:
            default = tsc.node("SpawnPoints/default")
            dx, dy = vec2(default.get("position"), (1920, 1250)) if default is not None else (1920, 1250)
            sec = Section("node", f'[node name="{spawn_name}" type="Marker2D" parent="SpawnPoints" unique_id={tsc.new_unique_id()}]\n',
                          [f"position = {fmt_vec2(dx, dy)}\n", "\n"])
            tsc.insert_after_subtree("SpawnPoints", [sec])
            bk.touch(tf)
            tsc.save(tf)
            touched.append(str(tf.relative_to(project)))
    return touched


def remove_exit(project: Path, game: dict, src: str, node_path: str, mode: str, bk) -> list[str]:
    f = _scene_file(project, src, game)
    if not f.exists():
        return []
    sc = Scene.load(f)
    node = sc.node(node_path)
    if node is None:
        return []
    if mode == "nowhere":
        node.set_raw("target_scene", string_name(""))
    else:
        sc.remove_subtree(node_path)
    bk.touch(f)
    sc.save(f)
    return [str(f.relative_to(project))]


_REF_EXT = (".gd", ".tscn", ".tres", ".cfg", ".godot")


def references(project: Path, sid: str) -> list[dict]:
    """Places outside the scene's folder that still name it (code, other scenes, tests)."""
    pats = [re.compile(rf'&"{re.escape(sid)}"'), re.compile(rf"res://scenes/{re.escape(sid)}/")]
    out = []
    own = project / "scenes" / sid
    for p in project.rglob("*"):
        if not p.is_file() or p.suffix not in _REF_EXT:
            continue
        parts = p.relative_to(project).parts
        if parts[0] in (".godot", ".git", "addons") or p.is_relative_to(own):
            continue
        try:
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if any(rx.search(line) for rx in pats):
                    out.append({"file": str(p.relative_to(project)), "line": i, "text": line.strip()[:160]})
        except (OSError, UnicodeDecodeError):
            continue
    return out


def delete_scene(project: Path, game: dict, sid: str, mode: str, bk) -> tuple[list[str], list[dict]]:
    if sid == game.get("start"):
        raise BuildError("That is where the game starts.")
    touched = []
    for e in game["exits"]:
        if e["to"] == sid and e["from"] != sid and e["via"] == "exit":
            touched += remove_exit(project, game, e["from"], e["node"], mode, bk)
    unregister_scene(project, sid, bk)
    touched.append("autoload/scene_router.gd")
    folder = project / "scenes" / sid
    if folder.exists():
        bk.move_dir(folder)
        touched.append(f"scenes/{sid}/ (moved to Plastico's backups)")
    return touched, references(project, sid)


class SceneRouterConnector(GodotAssets, Connector):
    id = "scenerouter"
    name = "Godot · SceneRouter framework"
    about = ("Godot 4 games on the SceneRouter / GameState framework: autoload/scene_router.gd lists the scenes, "
             "hotspots (core/hotspot.gd) are the exits, GameState.PHASES the game's phases.")
    builds = ("create_scene", "add_exit", "remove_exit", "delete_scene")

    def detect(self, path: Path, settings: dict):
        p = Path(path)
        if not is_godot_project(p):
            return None
        routed = router_scenes(p) if (p / "autoload" / "scene_router.gd").is_file() else None
        hotspot = (p / "core" / "hotspot.gd").is_file()
        if routed is not None:
            return (0.95 if hotspot else 0.8), "autoload/scene_router.gd lists the scenes" + (" and core/hotspot.gd makes the exits" if hotspot else "")
        if hotspot and any(f.stem == f.parent.name for f in (p / "scenes").glob("*/*.tscn")):
            return 0.45, "core/hotspot.gd and scenes/<id>/<id>.tscn, but no SceneRouter"
        return None

    def scan(self, path: Path, settings: dict) -> dict:
        return scan(path, settings)

    def build_check(self, path: Path, game: dict, settings: dict) -> tuple[bool, str]:
        if not game.get("has_router"):
            return False, "The game has no autoload/scene_router.gd with a SCENES list to put new scenes in."
        return True, ""

    def describe(self, c: dict, world: dict, game: dict, settings: dict) -> dict:
        names = {s["id"]: s["name"] for s in world["scenes"]}
        gs = {k: v for k, v in game["scenes"].items() if v.get("exists")}
        scenes = {s["id"]: s for s in world["scenes"]}
        op = c["op"]
        if op == "create_scene":
            kind = "outside" if c["kind"] == "outside" else "inside"
            c["kind"] = kind
            c["text"] = f"Make {c['name']} ({'outside, third person' if kind == 'outside' else 'inside, first person'}): a grey stand-in scene, listed in the SceneRouter"
            c["files"] = [f"scenes/{c['scene']}/{c['scene']}.tscn", f"scenes/{c['scene']}/{c['scene']}.gd", "autoload/scene_router.gd"]
            if not _template(Path(game["project"]), kind).exists():
                c["blocked"] = f"the game has no {_template(Path(game['project']), kind).relative_to(Path(game['project']))} to make it from"
        elif op == "add_exit":
            a, b = names.get(c["scene"], c["scene"]), c["to_name"]
            c["text"] = (f"Lead the way {c['via']} in {a}, which goes nowhere yet, to {b}" if c.get("via")
                         else f"Add a way from {a} to {b} (a stand-in exit to place in the picture)")
            outside = gs.get(c["to"], {}).get("kind") == "outside" or (c["to"] not in gs and scenes.get(c["to"], {}).get("kind") == "outside")
            c["files"] = [f"scenes/{c['scene']}/{c['scene']}.tscn"] + ([f"scenes/{c['to']}/{c['to']}.tscn"] if outside else [])
        elif op == "remove_exit":
            c["text"] = f"Remove the way from {names.get(c['scene'], c['scene'])} to {names.get(c['to'], c['to'])} (hotspot {c['hotspot']})"
            c["files"] = [f"scenes/{c['scene']}/{c['scene']}.tscn"]
        elif op == "delete_scene":
            if c.get("blocked"):
                c["blocked"] = "it is where the game starts: make another scene the start first (project.godot, run/main_scene)"
                c["files"] = []
            else:
                into = c.get("into", [])
                c["text"] = (f"Delete {c['name']}: its folder goes to Plastico's backups, it leaves the SceneRouter"
                             + (f", and the exits to it in {', '.join(names.get(x, x) for x in into)} go too" if into else ""))
                c["files"] = [f"scenes/{c['scene']}/", "autoload/scene_router.gd"] + [f"scenes/{x}/{x}.tscn" for x in into]
        return c

    def smoke_scene(self, path: Path, game: dict, settings: dict) -> str:
        return game.get("smoke_test", "")

    def pictures(self, game: dict) -> bool:
        return True

    def dialogue_json_fields(self, rel: str) -> tuple[dict, str] | None:
        """The framework's conversations: res://characters/<id>/*.json, as ui/dialogue.gd plays them."""
        if not re.match(r"^characters/[^/]+/[^/]+\.json$", rel):
            return None
        return DIALOGUE_FIELDS, "SceneRouter dialogue (JSON)"

    def character_media(self, path: Path, settings: dict) -> dict:
        return character_media(Path(path))

    def references(self, path: Path, sid: str, game: dict) -> list[dict]:
        return references(Path(path), sid)

    def create_scene(self, project, c, game, bk, settings):
        c["made"] = f"scenes/{c['scene']}/{c['scene']}.tscn"
        return create_scene(project, c["scene"], c["name"], c["kind"], bk)

    def add_exit(self, project, c, game, slot, bk, settings):
        return add_exit(project, game, c["scene"], c["to"], c["to_name"], c.get("via", ""), slot, bk)

    def remove_exit(self, project, c, game, mode, bk, settings):
        return remove_exit(project, game, c["scene"], c["node"], mode, bk)

    def delete_scene(self, project, c, game, mode, bk, settings):
        return delete_scene(project, game, c["scene"], mode, bk)


def value(raw: str):
    return parse_value(raw)

