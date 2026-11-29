"""Games made with Popochiu (the point-and-click add-on for Godot 4, https://github.com/carenalgas/popochiu), read only.

What this reads (Popochiu 2.x, checked against its source: popochiu_resources.gd and the editor's factories):
- Rooms: the [rooms] section of res://game/popochiu_data.cfg (script_name = "res://game/rooms/<snake>/room_<snake>.tres"),
  and every res://game/rooms/<snake>/room_<snake>.tscn (a room not registered is read too, and said so). A room's id is
  its folder; its name its script_name.
- Exits: R.goto_room("Name") in the room's own scripts and in its props', hotspots' and regions' scripts
  (res://game/rooms/<snake>/hotspots/<x>/hotspot_<x>.gd …). The hotspot or prop is named as the exit.
- How a room is shown: has_player (the player character walks in it) is a place to walk; otherwise a picture.
- The start: the project's main scene (Popochiu's "set as main scene").
- Characters: the [characters] section and res://game/characters/<snake>/; inventory items from [inventory_items]
  (the puzzle ids), flags from the variables of res://game/popochiu_globals.gd.

Building is off: Popochiu makes rooms and their objects with its own editor (a scene, a script, a state script and
a .tres per room, the R autoload regenerated), and Plastico won't write those by hand.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from .godot_assets import GodotAssets
from .base import Connector, empty_game, scene_entry
from .godot_files import editor_open, is_godot_project, read_project_godot, res_to_path, snake

DATA = "game/popochiu_data.cfg"
_GOTO = re.compile(r'\bR\.goto_room\(\s*&?"([^"]+)"')
_GOTO_ANY = re.compile(r'\bR\.goto_room\(')
_SECTION = re.compile(r"^\[(\w+)\]\s*$")
_KV = re.compile(r'^\s*([\w]+)\s*=\s*"([^"]*)"\s*$')


def data_cfg(project: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    f = Path(project) / DATA
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    sec = ""
    for line in text.splitlines():
        m = _SECTION.match(line.strip())
        if m:
            sec = m.group(1)
            out.setdefault(sec, {})
            continue
        m = _KV.match(line)
        if m and sec:
            out[sec][m.group(1)] = m.group(2)
    return out


def _script_name(tscn_text: str) -> str:
    m = re.search(r'^script_name\s*=\s*&?"([^"]*)"', tscn_text, re.M)
    return m.group(1) if m else ""


class PopochiuConnector(GodotAssets, Connector):
    id = "popochiu"
    name = "Godot · Popochiu"
    about = "Point-and-click games made with the Popochiu add-on (2.x): rooms, their exits (R.goto_room), characters and items."
    builds = ()
    read_only_why = ("Popochiu makes rooms and their objects with its own editor (scene, scripts, state and the R autoload), "
                     "so Plastico won't write them by hand: make them in Godot's Popochiu dock.")

    def detect(self, path: Path, settings: dict):
        p = Path(path)
        if not is_godot_project(p):
            return None
        plugin = p / "addons" / "popochiu" / "plugin.cfg"
        if (p / DATA).is_file() and plugin.is_file():
            return 0.97, "addons/popochiu and game/popochiu_data.cfg"
        if plugin.is_file() or (p / "game" / "rooms").is_dir() and (p / "game" / "autoloads" / "r.gd").is_file():
            return 0.7, "the Popochiu add-on, but no game/popochiu_data.cfg"
        return None

    def scan(self, path: Path, settings: dict) -> dict:
        t0 = time.time()
        project = Path(path).resolve()
        meta = read_project_godot(project)
        game = empty_game(self, project, meta["name"])
        cfg = data_cfg(project)
        registered = {k: v for k, v in (cfg.get("rooms") or {}).items()}
        rooms: dict[str, dict] = {}       # script_name -> {sid, res, folder}
        base = project / "game" / "rooms"
        for d in sorted(base.iterdir()) if base.is_dir() else []:
            if not d.is_dir():
                continue
            f = d / f"room_{d.name}.tscn"
            if not f.is_file():
                game["unread"].append(f"game/rooms/{d.name}/ has no room_{d.name}.tscn.")
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
            name = _script_name(text) or "".join(x.capitalize() for x in d.name.split("_"))
            sid = snake(d.name) or d.name
            e = scene_entry(sid, f"res://game/rooms/{d.name}/room_{d.name}.tscn", f)
            hp = re.search(r"^has_player\s*=\s*(true|false)", text, re.M)
            e["kind"] = "inside" if hp and hp.group(1) == "false" else "outside"
            e["kind_hint"] = "Room"
            e["name"] = name
            game["scenes"][sid] = e
            rooms[name] = {"sid": sid, "folder": d}
            if registered and name not in registered:
                game["unread"].append(f"The room {name} (game/rooms/{d.name}/) isn't in popochiu_data.cfg.")
        for name in registered:
            if name not in rooms:
                game["problems"].append({"level": "error", "scene": "", "text": f"popochiu_data.cfg lists the room {name}, but its files are missing."})
        for name, r in rooms.items():
            sid = r["sid"]
            for gd in sorted(r["folder"].rglob("*.gd")):
                rel = str(gd.relative_to(project))
                obj = gd.parent.name if gd.parent != r["folder"] else ""
                try:
                    lines = gd.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:
                    continue
                for i, line in enumerate(lines, 1):
                    if line.lstrip().startswith("#") or not _GOTO_ANY.search(line):
                        continue
                    targets = _GOTO.findall(line)
                    if not targets:
                        game["unread"].append(f"{rel}:{i} goes to a room Plastico can't tell (not a name in quotes).")
                    for t in targets:
                        to = rooms.get(t, {}).get("sid", "")
                        if not to:
                            game["problems"].append({"level": "error", "scene": sid, "text": f"{rel}:{i} goes to the room {t}, which isn't in the game."})
                            continue
                        if to == sid:
                            continue
                        if obj:
                            ex = {"hotspot": obj, "node": obj, "name": obj.replace("_", " ").capitalize(), "to": to, "spawn": "",
                                  "phases": None, "view": ""}
                            game["scenes"][sid]["exits"].append(ex)
                            game["exits"].append({"from": sid, **ex, "via": "script", "file": rel, "line": i})
                        else:
                            game["scenes"][sid]["script_passages"].append({"to": to, "file": rel, "line": i})
                            game["exits"].append({"from": sid, "to": to, "via": "script", "file": rel, "line": i, "hotspot": "",
                                                  "node": "", "name": "", "spawn": "", "phases": None, "view": ""})
        main = meta["main_scene"]
        if main.startswith("uid://"):
            for s in game["scenes"].values():
                try:
                    if f'uid="{main}"' in Path(s["file"]).read_text(encoding="utf-8", errors="replace")[:400]:
                        main = s["res"]
                except OSError:
                    pass
        game["start"] = next((s["id"] for s in game["scenes"].values() if s["res"] == main), "")
        chars = cfg.get("characters") or {}
        cdir = project / "game" / "characters"
        for d in sorted(cdir.iterdir()) if cdir.is_dir() else []:
            if d.is_dir():
                cid = snake(d.name)
                game["characters"].setdefault(cid, {"name": "", "found": []})["found"].append(f"game/characters/{d.name}/")
        for name in chars:
            cid = snake(name)
            c = game["characters"].setdefault(cid, {"name": name, "found": []})
            c["name"] = name
            c["found"].append("popochiu_data.cfg [characters]")
        game["characters"].pop("player", None)
        # who is put in a room in its scene (instances of character scenes under Characters)
        for s in game["scenes"].values():
            text = Path(s["file"]).read_text(encoding="utf-8", errors="replace")
            here = sorted({snake(m) for m in re.findall(r'path="res://game/characters/(\w+)/', text)} & set(game["characters"]))
            if here:
                s["people"] = {"any": here}
                for cid in here:
                    game["characters"][cid]["found"].append(f"{s['id']}: placed in the room")
        game["items"] = sorted(snake(k) for k in (cfg.get("inventory_items") or {}))
        gl = project / "game" / "popochiu_globals.gd"
        if gl.is_file():
            game["flags"] = sorted(set(re.findall(r"^var\s+(\w+)\s*(?::\s*bool)?\s*:?=\s*(?:true|false)\b", gl.read_text(encoding="utf-8", errors="replace"), re.M)))
        st = str((settings or {}).get("smoke_test") or "")
        game["smoke_test"] = st if st and res_to_path(project, st).is_file() else ""
        game["has_smoke_test"] = bool(game["smoke_test"])
        game["partial"] = bool(game["unread"])
        game["editor_open"] = editor_open(project)
        game["scan_ms"] = int((time.time() - t0) * 1000)
        return game

    def smoke_scene(self, path: Path, game: dict, settings: dict) -> str:
        return game.get("smoke_test", "")
