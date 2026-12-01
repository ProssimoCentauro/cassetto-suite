"""Plastico as a Cassetto module.

Plastico (plastico/) brings its page, its checks and its game connectors (plastico.connectors: reading a game
and, where a connector knows how, building into it). Here it gets the project's folder instead of its own
worlds/ folder, one world per project, and the puzzle charts live from the Puzzle Charts module. The linked
game is read in Python, by its connector, when the project opens, when it is linked, on demand
(world_refresh_from_game) and whenever the page asks, so agents and headless use see the game too.

Data:   <project>/plastico/world.json (the plan), world.files/ (sketches), .history/world/ (last 60 saves)
        <project>/backups/world/<time>/ (what each build into the game replaced)
Offers: world.catalog   the scenes, the characters (`people`: the world keeps their ids and names), the groups of
                        states and the acts, for the other modules
        world.add_person, world.rename_person, world.change_person_id, world.remove_person, world.place_person,
        world.add_scene   what the other modules may change in the world (Characters edits the cast through these)
        world.game        the linked game: its connector and what it can do (capabilities)
        world.game_characters   who the game has, where its connector found them, and their own files
Uses:   puzzles.charts  the charts, to list the steps in each scene and find where locks get their keys
Tools:  world_* for AI agents (see tools()): read the world, change scenes, ways, acts, areas and states, build into the game
"""
from __future__ import annotations

import json
from pathlib import Path

import plastico as _pkg
from plastico import apply, checks, connectors, edit, link, store
from plastico.files import read_json
from plastico import server as pserver

from ..core.modules import Interface, Module, Tool, schema, titled, with_suite_look
from ..core.project import ProjectError
from ..paths import PLASTICO_WEB

WORLD = "world"
WORLD_VERSION = store.VERSION      # plastico.store's "v" (2: grid sizes, scenes inside scenes, charts per scene;
                                   # 3: states per act instead of the world's times of day)


class PlasticoModule(Module):
    id = "plastico"
    title = "Plastico"
    data_version = 4      # the world's store version (opening an older project brings it up: 1 → 2 → 3 → 4)
    web_dir = PLASTICO_WEB
    api_prefixes = ("worlds", "godot-projects", "games", "mapping-guess")

    def __init__(self) -> None:
        super().__init__()
        self._saved_paths = (_pkg.WORLDS, apply.BACKUPS)

    # --- lifecycle ---
    def open(self, ctx) -> None:
        super().open(ctx)
        root = ctx.data_dir
        f = store.world_path(WORLD, root)
        if f.exists():
            try:
                raw = read_json(f)
            except ValueError as e:
                raise ProjectError(f"Plastico's world in this project is damaged and can't be read ({f}: {e}). "
                                   f"The last good saves are in {root / '.history' / WORLD}.") from e
            if int(raw.get("v", 1)) > WORLD_VERSION:
                raise ProjectError("This project's world was saved by a newer Plastico. Update Cassetto to open it.")
        _pkg.WORLDS = root
        apply.BACKUPS = ctx.project.backups_dir
        pserver.set_charts_source(self._charts_for_checks)
        from ..core import settings as user_settings
        pserver.set_game_search(lambda: [Path(f).expanduser() for f in user_settings.load_search()["folders"]])
        if not f.exists():
            store.save(store.blank_world(WORLD, ctx.project.name), root=root)
        else:
            if int(raw.get("v", 1)) < WORLD_VERSION:      # brought up to date on disk too (the old one stays in .history)
                store.save(store.load(WORLD, root), root=root)
            self.project_renamed(ctx.project.name)
        self.last_refresh = self._refresh()

    def _refresh(self) -> dict:
        """Reads the linked game and merges what it has into the plan. Never raises: what went wrong is in `error`."""
        w = store.load(WORLD, self.ctx.data_dir)
        if not w.get("godot"):
            return {"changed": False, "log": [], "error": ""}
        try:
            with pserver._wlock(WORLD):
                r = link.refresh(WORLD, self.ctx.data_dir)
        except Exception as e:  # noqa: BLE001 - the project still opens; the problem is reported
            return {"changed": False, "log": [], "error": f"{type(e).__name__}: {e}"}
        r.pop("read", None)
        return r

    def close(self) -> None:
        pserver.set_charts_source(None)
        pserver.set_game_search(None)
        _pkg.WORLDS, apply.BACKUPS = self._saved_paths
        super().close()

    def project_renamed(self, name: str) -> None:
        w = store.load(WORLD, self.ctx.data_dir)
        if w["name"] != name:
            w["name"] = name
            store.save(w, root=self.ctx.data_dir)

    def seed(self, source: dict) -> None:
        """A new project starts from a game (its scenes and exits, read by its connector) or from a Plastico world file."""
        root = self.ctx.data_dir
        game = source.get("game") or source.get("godot")
        if game:
            proj = str(Path(game).expanduser().resolve())
            if not Path(proj).is_dir():
                raise ProjectError(f"There is no folder {proj}.")
            want = str(source.get("connector") or "")
            if want and not connectors.get(want):
                raise ProjectError(f"No connector called {want} (there are: {', '.join(connectors.ids())}).")
            if not want and not connectors.detect(Path(proj)):
                raise ProjectError(f"{proj} isn't a game Cassetto can read: no connector recognises it "
                                   f"(a Godot game has a project.godot).")
            w = store.load(WORLD, root)
            w["godot"] = proj
            w["link"]["connector"] = want
            store.save(w, root=root)
            self.last_refresh = self._refresh()
        if source.get("world_file"):
            src = Path(source["world_file"]).expanduser()
            try:
                w = json.loads(src.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise ProjectError(f"Couldn't read the Plastico world {src}: {e}") from e
            if not isinstance(w, dict) or not isinstance(w.get("scenes"), list):
                raise ProjectError(f"{src} isn't a Plastico world.")
            w["id"] = WORLD
            w["name"] = self.ctx.project.name
            store.save(w, root=root)
            pics = src.with_suffix(".files")
            if pics.is_dir():
                import shutil
                shutil.copytree(pics, store.files_dir(WORLD, root), dirs_exist_ok=True)

    # --- what the others get ---
    def _charts(self, wid: str):
        return self.ctx.optional("puzzles.charts") if self.ctx else None

    def _charts_for_checks(self, wid: str):
        """The charts, with what Story's conversations give the player (`sources`: {id: [{scene, conv, name}]}): the
        checks' "Where is the key?" counts a line that gives the key."""
        ch = self._charts(wid)
        givers = self.ctx.optional("state.givers") if self.ctx else None
        if not givers:
            return ch
        return {**(ch or {"charts": []}), "sources": givers}

    def _game(self, w: dict) -> dict | None:
        """The linked game as its connector reads it now (plastico.link keeps the last read until a file of the
        game changes), or None."""
        return link.read(w)["game"] if w.get("godot") else None

    def _game_scenes(self, w: dict) -> dict:
        """The game's scenes ({id: scan}), for who is where and what is in the game."""
        g = self._game(w)
        return {sid: x for sid, x in (g or {}).get("scenes", {}).items() if x.get("exists")}

    def game_status(self) -> dict:
        """The interface world.game: the link, its connector and what it can do with this game."""
        w = store.load(WORLD, self.ctx.data_dir)
        return link.capabilities(w)

    def game_characters(self) -> dict:
        """The interface world.game_characters: {id: {found: [where the connector found them], portraits, dialogues,
        portrait_dir}} for each character the game has."""
        w = store.load(WORLD, self.ctx.data_dir)
        g = self._game(w)
        if not g:
            return {}
        con = connectors.get(g["connector"])
        out = {cid: {"found": c.get("found", []), "name": c.get("name", "")} for cid, c in (g.get("characters") or {}).items()}
        for sid, s in g["scenes"].items():
            for ids in (s.get("people") or {}).values():
                for cid in ids:
                    f = out.setdefault(cid, {"found": [], "name": ""})["found"]
                    if not any(x.startswith(f"{sid}:") for x in f):
                        f.append(f"{sid}: in the scene")
        try:
            media = con.character_media(Path(g["project"]), link.settings_of(w)) if con else {}
        except Exception:  # noqa: BLE001
            media = {}
        for cid, m in media.items():
            out.setdefault(cid, {"found": [], "name": ""}).update(m)
        return out

    def game_dialogues(self) -> dict:
        """The interface world.game_dialogues: the linked game's conversations as its connector reads them."""
        w = store.load(WORLD, self.ctx.data_dir)
        if not w.get("godot"):
            return {"linked": False, "connector": "", "conversations": [], "unread": [], "more": False,
                    "error": "This project isn't linked to a game (Plastico › World settings › Game)."}
        r = link.read(w)
        g = r["game"]
        if not g:
            return {"linked": True, "connector": "", "conversations": [], "unread": [], "more": False, "error": r["error"]}
        con = connectors.get(g["connector"])
        if con is None:
            return {"linked": True, "connector": "", "conversations": [], "unread": [], "more": False,
                    "error": f"No connector {g['connector']} in this Cassetto."}
        out = con.dialogues(Path(g["project"]), link.settings_of(w), g)
        return {"linked": True, "connector": con.name, "error": "", **out}

    def game_files(self) -> dict:
        """The interface world.game_files: where the linked game is, the connector reading it, and which of its files
        is each scene of the world ({scene id: path in the game's folder}), its items, for the Assets module."""
        w = store.load(WORLD, self.ctx.data_dir)
        g = self._game(w)
        if not g:
            return {"path": w.get("godot", ""), "connector": "", "scenes": {}, "items": [], "start": ""}
        root = Path(g["project"]).resolve()
        scenes = {}
        for sid, x in g["scenes"].items():
            try:
                f = Path(x.get("file") or "").resolve()
                if x.get("exists") and f.is_relative_to(root):
                    scenes[sid] = f.relative_to(root).as_posix()
            except (OSError, ValueError):
                continue
        return {"path": str(root), "connector": g["connector"], "scenes": scenes, "items": list(g.get("items") or []),
                "start": g.get("start", "")}

    @staticmethod
    def _people_at(w: dict, game: dict) -> dict:
        """{scene: {state: [person ids]}}: who is in each scene when each state of its act's groups is on (the
        other groups in any of their states). The game's own people (less the ones the plan takes away from it)
        and the ones the plan adds, as Plastico's People here shows them. A scene whose act has no states: {"any": [...]}."""
        gof = store.group_of(w)
        group_states = {g["id"]: [s["id"] for s in g["states"]] for g in w.get("groups") or []}
        out = {}
        for s in w["scenes"]:
            if s.get("delete"):
                continue
            listed: dict[str, set] = {}          # person -> the states they are listed under (game and plan)
            from_game: dict[str, set] = {}
            for key, ids in ((s.get("people") or {}).items()):
                for i in ids or []:
                    listed.setdefault(i, set()).add(key)
            for key, ids in (((game.get(s["id"]) or {}).get("people") or {}).items()):
                for i in ids or []:
                    from_game.setdefault(i, set()).add(key)
            away: dict[str, set] = {}
            for key, ids in ((s.get("away") or {}).items()):
                for i in ids or []:
                    away.setdefault(i, set()).add(key)

            def taken_away(pid, sel):
                keys = away.get(pid) or set()
                if "any" in keys:
                    return True
                for g in {gof[k] for k in keys if k in gof}:
                    mine = {k for k in keys if gof.get(k) == g}
                    if (sel[g] in mine) if g in sel else set(group_states[g]) <= mine:
                        return True
                return False

            def here(sel):
                ids = [i for i, ks in from_game.items() if store.present(ks, sel, gof) and not taken_away(i, sel)]
                return ids + [i for i, ks in listed.items() if i not in ids and store.present(ks, sel, gof)]

            sts = store.act_states(w, s["act"])
            per = {st: here({gof[st]: st}) for st in sts} if sts else {"any": [i for i in dict.fromkeys([*from_game, *listed])]}
            per = {k: v for k, v in per.items() if v}
            if per:
                out[s["id"]] = per
        return out

    def catalog(self) -> dict:
        w = store.load(WORLD, self.ctx.data_dir)
        # Which charts go with a scene: every chart with a step placed in it (counted), plus the ones pinned
        # to it by hand in Plastico (a chart planned for a scene before it has steps there).
        from_steps: dict[str, dict[str, int]] = {}
        charts = self._charts(WORLD) or {}
        for c in charts.get("charts", []):
            for n in c.get("nodes", []):
                sid = n.get("scene")
                if sid and n.get("kind") not in ("goal", "setup"):
                    per = from_steps.setdefault(sid, {})
                    per[c["id"]] = per.get(c["id"], 0) + 1

        def scene_charts(s):
            pinned = list(s.get("charts") or [])
            derived = from_steps.get(s["id"], {})
            return pinned + [cid for cid in derived if cid not in pinned], pinned, derived

        game = self._game_scenes(w)
        hierarchy = []
        for s in w["scenes"]:
            allc, pinned, derived = scene_charts(s)
            hierarchy.append({"id": s["id"], "name": s["name"], "act": s["act"], "parent": s.get("parent", ""),
                              "in_game": s["id"] in game, "status": s.get("status", ""),
                              "charts": allc, "charts_pinned": pinned, "charts_from_steps": derived,
                              "steps": sum(derived.values()), "kind": s["kind"], "setting": s.get("setting", ""),
                              "kind_hint": (game.get(s["id"]) or {}).get("kind_hint", ""),
                              "delete": bool(s.get("delete")), "area": s.get("area", "")})
        return {
            "world": w["name"], "updated": w.get("updated", 0),
            "scenes": [[s["id"], s["name"]] for s in w["scenes"] if not s.get("delete")],
            "people": [[p["id"], p["name"] or p["id"]] for p in w["people"]],
            "acts": [[a["id"], a.get("name", "")] for a in w["acts"]],
            # the areas (a district, a building) that colour scenes, with how many scenes each has
            "areas": [{"id": a["id"], "name": a.get("name", ""), "color": a.get("color", 0),
                       "scenes": sum(1 for s in w["scenes"] if s.get("area") == a["id"] and not s.get("delete"))}
                      for a in w.get("areas") or []],
            # the groups of states (one state of each on at a time) and the acts each holds for; state ids
            # are the world's, and are what people, ways, steps and charts refer to
            "groups": [{"id": g["id"], "name": g["name"], "acts": g["acts"], "states": [[s["id"], s["name"]] for s in g["states"]],
                        "game": g["id"] == store.GAME_GROUP} for g in w.get("groups") or []],
            # each act's states (those of its groups), in order
            "states": {a["id"]: [[s["id"], s["name"]] for g in store.groups_of(w, a["id"]) for s in g["states"]] for a in w["acts"]},
            "start": w.get("start", ""),
            "godot": w.get("godot", ""),
            "game": {"path": w.get("godot", ""), "connector": (self._game(w) or {}).get("connector", "")} if w.get("godot") else None,
            # the project's structure, for the tree: every scene with its act, the scene it is in, its charts
            "hierarchy": hierarchy,
            # who is in each scene at each time of day, so a step's Who can offer the people there and say who isn't
            "people_at": self._people_at(w, game),
            # the locked ways, so a step that gives an item or sets a flag can say which lock it opens
            "locks": [{"from": l["from"], "to": l["to"], "needs": l["lock"]["needs"], "type": l["lock"].get("type", "item"),
                       "where": l["lock"].get("where", "")}
                      for l in w["links"] if isinstance(l.get("lock"), dict) and l["lock"].get("needs") and not l.get("delete")],
        }

    # --- what the others can change: the world's people and scenes, from a puzzle step that needs one ---
    def _edit_world(self, change):
        with pserver._wlock(WORLD):
            w = store.load(WORLD, self.ctx.data_dir)
            out = change(w)
            store.save(w, root=self.ctx.data_dir)
        # by="suite": made for another module, so an open Plastico page reloads it (its own saves it already has)
        self.ctx.core.settle(self.id, added=out, by="suite")
        return out

    def add_person(self, name: str, pid: str = "", strict: bool = False) -> str:
        """A new character in the world. Names may repeat: a new id every time. `pid`: the id to give them (a
        game's character, a sheet made before the world had them); when it is taken, another one (or, `strict`,
        refused). Returns their id."""
        name = store.check_name(name, "character")

        def change(w):
            ids = {p["id"] for p in w["people"]} | {"player"}
            want = str(pid or "").strip()
            if want:
                store.check_id(want, "character")
                if want not in ids:
                    w["people"].append({"id": want, "name": name})
                    return want
                if strict:
                    raise ValueError(f"There is a character {want} already: give another id, or change that one.")
            nid, _ = store.make_id(name, ids, "character")
            w["people"].append({"id": nid, "name": name})
            return nid
        return self._edit_world(change)

    def place_person(self, pid: str, scene: str, phases=None) -> list[str]:
        """Puts a person in a scene in those states of its act (none: always, "any"), as a scene's People here
        does. Unknown states are refused. Returns the states they were added in (empty if they were already there)."""
        return self._edit_world(lambda w: edit.place(w, pid, scene, phases))

    def rename_person(self, pid: str, name: str) -> str:
        """A character's name (the Characters module edits it; the id stays). Returns the name."""
        name = store.check_name(name, "character")

        def change(w):
            p = next((x for x in w["people"] if x["id"] == pid), None)
            if p is None:
                raise ValueError(f"Nobody called {pid} in the world.")
            p["name"] = name
            return name
        return self._edit_world(change)

    def change_person_id(self, old: str, new: str) -> str:
        """A character gets a new id in the world: the list and who is where (and who the plan takes away).
        The puzzle steps and the sheets follow through their own modules. Returns the new id."""
        store.check_id(new, "character")
        if new == "player":
            raise ValueError("player is the player's id.")

        def change(w):
            p = next((x for x in w["people"] if x["id"] == old), None)
            if p is None:
                raise ValueError(f"Nobody called {old} in the world.")
            if any(x["id"] == new for x in w["people"]):
                raise ValueError(f"There is a character called {new} in the world already.")
            p["id"] = new
            for s in w["scenes"]:
                for g in (s.get("people"), s.get("away")):
                    for k in list((g or {}).keys()):
                        g[k] = [new if q == old else q for q in g[k]]
            return new
        return self._edit_world(change)

    def remove_person(self, pid: str) -> bool:
        """Takes a character out of the world: off the list, and out of every scene they were put in."""
        def change(w):
            before = len(w["people"])
            w["people"] = [x for x in w["people"] if x["id"] != pid]
            for s in w["scenes"]:
                for g in (s.get("people"), s.get("away")):
                    for k in list((g or {}).keys()):
                        g[k] = [q for q in g[k] if q != pid]
            return len(w["people"]) < before
        return self._edit_world(change)

    def add_scene(self, name: str, act: str = "", sid: str = "") -> str:
        """A new scene (an idea, indoors) in an act, at a free place on the map. Names may repeat: always a new
        scene. Returns its id."""
        return self._edit_world(lambda w: edit.new_scene(w, name, act, sid)[0]["id"])

    def ways(self) -> list[dict]:
        w = store.load(WORLD, self.ctx.data_dir)
        return [{k: l.get(k) for k in ("from", "to", "status", "lock", "open")} for l in w["links"] if not l.get("delete")]

    def game_ids(self) -> dict:
        """The interface world.game_ids: the linked game's item and flag ids, as its connector lists them."""
        w = store.load(WORLD, self.ctx.data_dir)
        if not w.get("godot"):
            return {"items": [], "flags": [], "connector": "", "error": ""}
        r = link.items_and_flags(w)
        return {"items": list(r.get("items") or []), "flags": list(r.get("flags") or []), "connector": r.get("connector", ""),
                "error": r.get("error") or ""}

    def rename_key(self, old: str, new: str) -> int:
        """The interface world.rename_key: a game state id was renamed (Story); the locks that need it follow."""
        if not isinstance(new, str) or not new.strip():
            raise ValueError("A lock needs an id.")

        def change(w):
            n = 0
            for l in w["links"]:
                if isinstance(l.get("lock"), dict) and l["lock"].get("needs") == old:
                    l["lock"]["needs"] = new
                    n += 1
            return n
        return self._edit_world(change)

    def reach(self, at: str, keys=(), states: dict | None = None, to: str = "") -> dict:
        """The interface world.reach: the scenes the player can walk to from `at`, holding `keys`, in `states`
        (the plan and the game together, as the checks see them; ways and scenes marked to delete don't count)."""
        from collections import deque
        w = store.load(WORLD, self.ctx.data_dir)
        m = checks.Model(w, self._game(w), self._charts_for_checks(WORLD))
        if at not in m.scenes:
            return {"reach": [], "path": None, "why": f"there is no scene {at}"}
        keys, sel = set(keys or ()), dict(states or {})
        prev, q, locked = {at: None}, deque([at]), set()
        while q:
            v = q.popleft()
            for L in m.out.get(v, []):
                t = L["to"]
                if t in prev or L["state"] == "delete" or m.scenes[t]["state"] == "delete":
                    continue
                if not m.link_open(L, sel) or not m.scene_open(m.scenes[t], sel):
                    continue
                need = (L.get("lock") or {}).get("needs") if isinstance(L.get("lock"), dict) else ""
                if need and need not in keys:
                    locked.add(need)
                    continue
                prev[t] = v
                q.append(t)
        path = None
        if to and to in prev:
            path, v = [], to
            while v is not None:
                path.append(v)
                v = prev[v]
            path.reverse()
        why = ""
        if to and path is None and locked:
            why = f"locked: needs {', '.join(sorted(locked))}"
        return {"reach": sorted(prev), "path": path, "why": why}

    def scene_notes(self) -> list[dict]:
        w = store.load(WORLD, self.ctx.data_dir)
        return [{"id": s["id"], "notes": s["notes"]} for s in w["scenes"] if s.get("notes")]

    def checks(self) -> list[dict]:
        """The interface world.checks: the structure checks (plastico.checks), the plan with the game and the charts."""
        w = store.load(WORLD, self.ctx.data_dir)
        return checks.checks(w, self._game(w), self._charts_for_checks(WORLD))

    def provides(self) -> list[Interface]:
        return [Interface("world.catalog", self.catalog,
                          "() -> {world, scenes: [[id, name]], people: [[id, name]], acts: [[id, name]], "
                          "groups: [{id, name, acts, states: [[id, name]], game}], states: {act id: [[id, name]]}, start, godot, "
                          "hierarchy: [{id, name, act, parent, charts, charts_pinned, charts_from_steps, steps, kind, delete}], "
                          "locks: [{from, to, needs, type, where}]}. `scenes` leaves out scenes marked to delete; `hierarchy` "
                          "has them all, each with the scene it is in and its charts: the ones with steps placed in it "
                          "(charts_from_steps: chart id -> steps) and the ones pinned to it by hand."),
                Interface("world.add_person", self.add_person, "(name, id='', strict=False) -> id: a new character in the world (with that id when it is free; strict: refused when taken). Names may repeat."),
                Interface("world.rename_person", self.rename_person, "(id, name) -> name: a character's new name (the id stays)."),
                Interface("world.change_person_id", self.change_person_id,
                          "(old id, new id) -> new id: a character's new id in the world's list and in every scene they are in."),
                Interface("world.remove_person", self.remove_person, "(id) -> removed: takes a character off the world's list and out of every scene."),
                Interface("world.add_scene", self.add_scene, "(name, act, id='') -> id: a new scene idea in that act (names may repeat)."),
                Interface("world.ways", self.ways, "() -> [{from, to, status, lock, open}]: the ways of the plan (not those marked to delete)."),
                Interface("world.scene_notes", self.scene_notes, "() -> [{id, notes}]: the scenes with notes, for the project search."),
                Interface("world.checks", self.checks, "() -> [{level, head, text, scenes, links, fix}]: the structure checks, worst first."),
                Interface("world.game", self.game_status,
                          "() -> {linked, path, connector, chosen_by, detected, read: {level, scenes, exits, ...}, build: {on, reason}, "
                          "smoke: {on, reason}, pictures, puzzle_ids}: the linked game and what Cassetto can do with it."),
                Interface("world.game_characters", self.game_characters,
                          "() -> {id: {found: [where], portraits, dialogues}}: the characters the linked game has, as its connector found them."),
                Interface("world.game_files", self.game_files,
                          "() -> {path, connector, scenes: {scene id: file in the game's folder}, items, start}: the linked "
                          "game's folder, its connector, and which file is each scene of the world."),
                Interface("world.game_dialogues", self.game_dialogues,
                          "() -> {linked, connector, conversations: [{file, format, name, start, nodes, titles, speakers, "
                          "vars, problems, lines, hash, scenes}], unread: [{file, format, error}], more, error}: the linked "
                          "game's conversations, read from its dialogue files by its connector."),
                Interface("world.game_ids", self.game_ids,
                          "() -> {items, flags, connector, error}: the ids the linked game uses for items and flags, as its "
                          "connector found them (empty when it lists none)."),
                Interface("world.rename_key", self.rename_key,
                          "(old, new) -> locks: every lock that needs `old` needs `new` instead; returns how many changed."),
                Interface("world.reach", self.reach,
                          "(at, keys=[], states={group: state}, to='') -> {reach: [scene ids], path: [scene ids] | None, why}: "
                          "where the player can walk from `at` holding `keys` (the ids locks ask for), with the ways and scenes "
                          "open in those states; `path` the shortest way to `to`."),
                Interface("world.place_person", self.place_person,
                          "(person id, scene id, states=None) -> [states added]: puts the person in the scene in those states of its act (none: always).")]

    # --- tools for AI agents ---
    OVERVIEW_LIMIT = 200

    def _ways(self, w: dict, sid: str = "") -> list[dict]:
        return [{"from": l["from"], "to": l["to"], "status": l["status"], "lock": l.get("lock"), "open": l.get("open") or [],
                 "via": l.get("via", ""), "notes": l.get("notes", ""), "delete": l.get("delete", False)}
                for l in w["links"] if not sid or sid in (l["from"], l["to"])]

    def _edit(self, change):
        """An edit through plastico.edit: all or nothing, refusals as errors the agent can read."""
        try:
            return self._edit_world(change)
        except edit.Refused as e:
            raise ValueError(str(e)) from None

    def _t_overview(self, a: dict) -> dict:
        cat = self.catalog()
        w = store.load(WORLD, self.ctx.data_dir)
        rows = cat.pop("hierarchy")
        cat.pop("scenes", None)
        q = str(a.get("query") or "").lower()
        filt = {k: a[k] for k in ("act", "area", "parent") if a.get(k) not in (None,)}
        if "act" in filt:
            filt["act"] = str(filt["act"])
        sel = [r for r in rows if all(r.get(k) == v for k, v in filt.items()) and (not q or q in r["name"].lower() or q in r["id"])]
        limit = max(1, min(1000, int(a.get("limit") or self.OVERVIEW_LIMIT)))
        offset = max(0, int(a.get("offset") or 0))
        page = sel[offset:offset + limit]
        keep = {r["id"] for r in page}
        cols = ["id", "name", "act", "parent", "kind", "setting", "status", "area", "in_game", "steps", "delete"]
        cat["scenes"] = {"columns": cols, "rows": [[r.get(c) for c in cols] for r in page], "total": len(rows),
                         "matching": len(sel), "offset": offset,
                         **({"next_offset": offset + limit} if offset + limit < len(sel) else {})}
        ways = [x for x in self._ways(w) if x["from"] in keep or x["to"] in keep]
        if a.get("ways", len(ways) <= 400):
            cat["ways"] = ways
        else:
            cat["ways_count"] = len(ways)
            cat["ways_note"] = "Many ways: filter (act, area, parent, query) or read a scene with world_scene."
        cat["people_at"] = {k: v for k, v in cat["people_at"].items() if k in keep}
        cat["acts"] = [{"id": x["id"], "name": x.get("name", ""), "start": x.get("start", "")} for x in w["acts"]]
        cat["link"] = w.get("link")
        return cat

    def _t_scene(self, a: dict) -> dict:
        w = store.load(WORLD, self.ctx.data_dir)
        s = next((x for x in w["scenes"] if x["id"] == a["id"]), None)
        if s is None:
            raise ValueError(f"No scene {a['id']} in the world (world_overview lists them).")
        steps = []
        for c in (self._charts(WORLD) or {}).get("charts", []):
            steps += [{"chart": c["id"], "chart_name": c["name"], **n} for n in c.get("nodes", []) if n.get("scene") == s["id"]]
        g = self._game_scenes(w).get(s["id"])
        return {"scene": s, "ways": self._ways(w, s["id"]), "steps": steps,
                "inside": [x["id"] for x in w["scenes"] if x.get("parent") == s["id"]],
                "in_game": g is not None, **({"game": {k: g.get(k) for k in ("res", "kind", "kind_hint") if g.get(k)}} if g else {})}

    def _t_get(self, a: dict) -> dict:
        w = store.load(WORLD, self.ctx.data_dir)
        part = a.get("part") or "all"
        parts = ("all", "scenes", "links", "acts", "areas", "groups", "people", "link", "start")
        if part not in parts:
            raise ValueError(f"part is one of {', '.join(parts)}.")
        if part == "all":
            if a.get("ids"):
                raise ValueError("ids go with part scenes or links.")
            return w
        v = w.get(part)
        if a.get("ids") and part in ("scenes", "links"):
            want = set(a["ids"])
            v = [x for x in v if x["id"] in want or (part == "links" and (x["from"] in want or x["to"] in want))]
        return {part: v, "rev": w["rev"]}

    def _t_set_scene(self, a: dict) -> dict:
        fields = dict(a.get("fields") or {})
        sid = a.get("id") or ""
        notes: list[str] = []

        def change(w):
            nonlocal sid
            s = next((x for x in w["scenes"] if x["id"] == sid), None) if sid else None
            if s is None:          # a new scene: with the id given, else one from its name
                name = fields.pop("name", "") or (store.nice_name(sid) if sid else "")
                if not name:
                    raise edit.Refused("A new scene needs a name (in fields) or an id.")
                s, n = edit.new_scene(w, name, str(fields.get("act") or ""), sid, fields.get("kind") or "")
                notes.extend(n)
                sid = s["id"]
                notes.append(f"Made the scene {sid}.")
            notes.extend(edit.set_scene(w, s, fields))
            return sid
        self._edit(change)
        return {**self._t_scene({"id": sid}), "notes": notes}

    def _t_add(self, a: dict) -> dict:
        """Many scenes and ways in one save."""
        scenes, ways = a.get("scenes") or [], a.get("ways") or []
        if not isinstance(scenes, list) or not isinstance(ways, list) or not (scenes or ways):
            raise ValueError("Give scenes ([{name, id, act, kind, fields}]) and/or ways ([{from, to, fields}]).")
        if len(scenes) > 2000 or len(ways) > 5000:
            raise ValueError("Up to 2000 scenes and 5000 ways at a time.")
        notes: list[str] = []

        def change(w):
            made = []
            boxes = store._Boxes(w["scenes"], 0)
            for i, x in enumerate(scenes):
                if not isinstance(x, dict):
                    raise edit.Refused(f"scenes[{i}] is an object.")
                extra = [k for k in x if k not in ("name", "id", "act", "kind", "fields")]
                if extra:
                    raise edit.Refused(f"scenes[{i}]: unknown {', '.join(extra)} (a scene here has name, id, act, kind, fields).")
                try:
                    s, n = edit.new_scene(w, x.get("name", ""), str(x.get("act") or ""), x.get("id") or "", x.get("kind") or "", boxes=boxes)
                    edit.set_scene(w, s, dict(x.get("fields") or {}))
                except ValueError as e:
                    raise edit.Refused(f"scenes[{i}] ({x.get('name') or x.get('id')}): {e}") from None
                notes.extend(n)
                made.append(s["id"])
            have = {(l["from"], l["to"]) for l in w["links"]}
            joined = []
            for i, x in enumerate(ways):
                if not isinstance(x, dict) or not isinstance(x.get("from"), str) or not isinstance(x.get("to"), str):
                    raise edit.Refused(f"ways[{i}] is {{from, to, fields}}.")
                if (x["from"], x["to"]) in have:
                    raise edit.Refused(f"ways[{i}]: there is a way {x['from']} → {x['to']} already (world_set_way changes it).")
                try:
                    l = edit.new_way(w, x["from"], x["to"])
                    notes.extend(edit.set_way(w, l, dict(x.get("fields") or {})))
                except ValueError as e:
                    raise edit.Refused(f"ways[{i}] ({x['from']} → {x['to']}): {e}") from None
                have.add((x["from"], x["to"]))
                joined.append(f"{x['from']}>{x['to']}")
            return {"scenes": made, "ways": joined}
        out = self._edit(change)
        return {**out, "notes": notes[:100], **({"more_notes": len(notes) - 100} if len(notes) > 100 else {})}

    def _t_change_scene_id(self, a: dict) -> dict:
        old, new = a["id"], a["new_id"]
        w0 = store.load(WORLD, self.ctx.data_dir)
        if old in self._game_scenes(w0):
            raise ValueError(f"The game has {old} under that id: change it in the game (and its connector reads the new one), "
                             "or the next read would bring the old one back.")
        counts = self._edit(lambda w: edit.change_scene_id(w, old, new))
        moved = self.ctx.optional("puzzles.rename_scene", old, new, default={"steps": 0, "charts": 0})
        self.ctx.optional("story.rename_scene", old, new)
        self.ctx.optional("assets.rename_ref", "scene", old, new)
        self.ctx.optional("production.rename_ref", "scene", old, new)
        return {"id": new, "was": old, "world": counts, "steps": moved}

    def _t_delete_scene(self, a: dict) -> dict:
        sid = a["id"]
        w0 = store.load(WORLD, self.ctx.data_dir)
        in_game = sid in self._game_scenes(w0)
        notes: list[str] = []

        def change(w):
            s = next((x for x in w["scenes"] if x["id"] == sid), None)
            if s is None:
                raise edit.Refused(f"No scene {sid} in the world.")
            if in_game:          # in the game: marked, and the next build takes it out (if its connector can)
                s["delete"] = True
                notes.extend(edit.check_start(w))
                return "marked"
            kids = [x["id"] for x in w["scenes"] if x.get("parent") == sid]
            w["scenes"] = [x for x in w["scenes"] if x["id"] != sid]
            for x in w["scenes"]:
                if x.get("parent") == sid:
                    x["parent"] = ""
            n = len(w["links"])
            w["links"] = [l for l in w["links"] if sid not in (l["from"], l["to"])]
            if n - len(w["links"]):
                notes.append(f"Its {n - len(w['links'])} way{'s' if n - len(w['links']) > 1 else ''} went with it.")
            if kids:
                notes.append(f"{', '.join(kids)} {'were' if len(kids) > 1 else 'was'} inside it: now on {'their' if len(kids) > 1 else 'its'} own.")
            for l in w["links"]:
                if isinstance(l.get("lock"), dict) and l["lock"].get("where") == sid:
                    l["lock"]["where"] = ""
                    notes.append(f"The lock on {l['from']} → {l['to']} said its key is in {sid}: now it doesn't say.")
            notes.extend(edit.check_start(w))
            return "removed"
        done = self._edit(change)
        steps = sum(1 for c in (self._charts(WORLD) or {}).get("charts", []) for n in c.get("nodes", []) if n.get("scene") == sid)
        if steps:
            notes.append(f"{steps} puzzle step{'s are' if steps > 1 else ' is'} still placed in {sid}: chart_check lists them.")
        if done == "marked":
            cap = link.capabilities(store.load(WORLD, self.ctx.data_dir))
            ops = (cap.get("build") or {}).get("ops") or []
            notes.insert(0, "The game has this scene: it is marked to delete. " +
                         ("A build will take it out of the game (with a backup)." if cap["build"]["on"] and "delete_scene" in ops
                          else "Its connector doesn't delete scenes from the game: delete it there, and the next read takes it out of the plan."))
        return {"scene": sid, "done": done, "notes": notes}

    def _t_set_way(self, a: dict) -> dict:
        fr, to, fields = a["from"], a["to"], dict(a.get("fields") or {})
        notes: list[str] = []

        def change(w):
            l = next((l for l in w["links"] if l["from"] == fr and l["to"] == to), None)
            if l is None:
                l = edit.new_way(w, fr, to)
                notes.append(f"Made the way {fr} → {to}.")
            notes.extend(edit.set_way(w, l, fields))
            l["delete"] = False
            return l["id"]
        self._edit(change)
        w = store.load(WORLD, self.ctx.data_dir)
        return {**next(x for x in self._ways(w) if x["from"] == fr and x["to"] == to), "notes": notes}

    def _t_remove_way(self, a: dict) -> dict:
        fr, to = a["from"], a["to"]

        def change(w):
            l = next((l for l in w["links"] if l["from"] == fr and l["to"] == to), None)
            if l is None:
                raise edit.Refused(f"There is no way {fr} → {to} in the plan.")
            w["links"].remove(l)
            return True
        self._edit(change)
        in_game = any(e["from"] == fr and e["to"] == to for e in (self._game(store.load(WORLD, self.ctx.data_dir)) or {}).get("exits", []))
        return {"removed": f"{fr} → {to}", **({"note": "The game has this way: the next read brings it back unless a build "
                                                        "takes it out of the game (world_pending_build)."} if in_game else {})}

    def _carry_charts(self, res: dict) -> list[str]:
        notes = []
        charts = (self._charts(WORLD) or {}).get("charts", [])
        for c in charts:
            to = res["chart_acts"].get(str(c.get("act")))
            if to:
                self.ctx.optional("puzzles.set_act", c["id"], int(to))
                notes.append(f"The chart {c['name']} moved to act {to}.")
            elif res["states_gone"] and any(x in res["states_gone"] for x in c.get("states") or []):
                self.ctx.optional("puzzles.set_states", c["id"], [x for x in c["states"] if x not in res["states_gone"]])
                notes.append(f"The chart {c['name']} lost the states {', '.join(x for x in c['states'] if x in res['states_gone'])}.")
            steps = [n["id"] for n in c.get("nodes", []) if n.get("when") in res["states_gone"]]
            if steps:
                notes.append(f"Steps {', '.join(steps)} of {c['name']} are in a state that is gone: change their when (chart_edit).")
        return notes

    def _structure(self, a: dict, mode: str, into: str) -> dict:
        charts = (self._charts(WORLD) or {}).get("charts", [])
        res = self._edit(lambda w: edit.set_structure(w, a, charts, mode, into))
        res["notes"] += self._carry_charts(res)
        w = store.load(WORLD, self.ctx.data_dir)
        return {**{k: w.get(k) for k in ("acts", "areas", "groups", "start")}, "notes": res["notes"], "removed": res["removed"]}

    def _t_set_structure(self, a: dict) -> dict:
        given = {k: a[k] for k in ("acts", "areas", "groups", "start") if k in a}
        if not given:
            raise ValueError("Give acts, areas, groups or start (whole lists).")
        return self._structure(given, a.get("mode") or "refuse", str(a.get("into") or ""))

    def _t_edit_part(self, a: dict) -> dict:
        """One act, area, group or state, without sending the whole lists."""
        part, pid, f = a["part"], str(a["id"]), dict(a.get("fields") or {})
        remove = bool(a.get("remove"))
        w = store.load(WORLD, self.ctx.data_dir)
        acts = [dict(x) for x in w["acts"]]
        areas = [dict(x) for x in w.get("areas") or []]
        groups = [{**g, "acts": list(g["acts"]), "states": [dict(s) for s in g["states"]]} for g in w.get("groups") or []]

        def merge(lst, allowed, base):
            cur = next((x for x in lst if x["id"] == pid), None)
            if remove:
                if cur is None:
                    raise ValueError(f"No {part} {pid} to remove.")
                lst.remove(cur)
                return
            bad = [k for k in f if k not in allowed]
            if bad:
                raise ValueError(f"A {part} has {', '.join(allowed)}, not {', '.join(bad)}.")
            if cur is None:
                lst.append({**base, "id": pid, **f})
            else:
                cur.update(f)
        if part == "act":
            merge(acts, ("name", "start"), {"name": "", "start": ""})
            if not remove:
                for g in groups:
                    if g["id"] == store.GAME_GROUP and pid not in g["acts"]:
                        g["acts"].append(pid)
            out = {"acts": acts, "groups": groups}
        elif part == "area":
            merge(areas, ("name", "color"), {"name": "", "color": 0})
            out = {"areas": areas}
        elif part == "group":
            merge(groups, ("name", "acts"), {"name": "", "acts": [x["id"] for x in acts], "states": []})
            out = {"groups": groups}
        elif part == "state":
            if remove:
                g = next((g for g in groups if any(s["id"] == pid for s in g["states"])), None)
                if g is None:
                    raise ValueError(f"No state {pid} to remove.")
                g["states"] = [s for s in g["states"] if s["id"] != pid]
            else:
                bad = [k for k in f if k not in ("name", "group")]
                if bad:
                    raise ValueError(f"A state has name and group, not {', '.join(bad)}.")
                g_now = next((g for g in groups if any(s["id"] == pid for s in g["states"])), None)
                gid = f.get("group") or (g_now["id"] if g_now else "")
                g = next((g for g in groups if g["id"] == gid), None)
                if g is None:
                    raise ValueError(f"Say which group the state {pid} is in (fields.group; the groups: "
                                     f"{', '.join(x['id'] for x in groups) or 'none yet: add one with part group'}).")
                if g_now and g_now is not g:
                    raise ValueError(f"{pid} is a state of {g_now['id']}: a state stays in its group (remove it and add another).")
                cur = next((s for s in g["states"] if s["id"] == pid), None)
                if cur is None:
                    g["states"].append({"id": pid, "name": f.get("name") or store.nice_name(pid)})
                elif "name" in f:
                    cur["name"] = f["name"]
            out = {"groups": groups}
        else:
            raise ValueError("part is act, area, group or state.")
        return self._structure(out, a.get("mode") or "refuse", str(a.get("into") or ""))

    def _t_place(self, a: dict) -> dict:
        return {"added_in": self._edit(lambda w: edit.place(w, a["character"], a["scene"], a.get("states") or None))}

    def _t_check(self, a: dict) -> dict:
        issues = self.checks()
        if a.get("level"):
            if a["level"] not in ("error", "warn", "info"):
                raise ValueError("level is error, warn or info.")
            issues = [i for i in issues if i["level"] == a["level"]]
        if a.get("scene"):
            issues = [i for i in issues if a["scene"] in i["scenes"]]
        return checks.summary(issues, max(1, min(500, int(a.get("limit") or 50))))

    def _t_smoke(self, a: dict) -> dict:
        from plastico import smoke
        if a.get("action", "status") == "status":
            return smoke.status()
        if a["action"] != "start":
            raise ValueError("action is start or status.")
        w = store.load(WORLD, self.ctx.data_dir)
        cap = link.capabilities(w)
        if not cap["smoke"]["on"]:
            raise ValueError(cap["smoke"]["reason"])
        return smoke.start(Path(w["godot"]), cap["smoke"]["scene"])

    def _t_undo(self, a: dict) -> dict:
        with pserver._wlock(WORLD):
            r = store.undo(WORLD, self.ctx.data_dir)
        self.ctx.core.settle(self.id, by="suite", undone=True)
        return r

    def _t_redo(self, a: dict) -> dict:
        with pserver._wlock(WORLD):
            r = store.redo(WORLD, self.ctx.data_dir)
        self.ctx.core.settle(self.id, by="suite")
        return r

    def _t_game_ids(self, a: dict) -> dict:
        w = store.load(WORLD, self.ctx.data_dir)
        if not w.get("godot"):
            raise ValueError("This world isn't linked to a game.")
        return link.items_and_flags(w)

    def _t_changes(self, a: dict) -> dict:
        b = pserver.world_bundle(WORLD, fresh=True)
        cap = b["capabilities"]
        on = bool((cap.get("build") or {}).get("on"))
        out = []
        for c in b["changes"]:
            reason = c.get("blocked") or ("" if on else cap["build"]["reason"])
            if not reason and c["op"] == "manual":
                reason = "Made in the game's code, not by a node Plastico can change: change it by hand."
            out.append({"id": c["id"], "op": c["op"], "text": c["text"], "files": c.get("files", []),
                        "ready": not reason, "reason": reason, "status": "ready" if c.get("ready") else "idea",
                        **({"modes": ["remove", "nowhere"]} if c["op"] == "remove_exit" else {})})
        return {"game": b["world"].get("godot", ""), "game_error": b["game_error"],
                "connector": cap.get("connector"), "build": cap.get("build"), "changes": out,
                "plan_only": b["plan_only"], "last_build": b["last_build"],
                **({} if out else {"note": "Nothing to build: the game has everything the plan has that its connector can make."
                                   if on else cap["build"]["reason"]})}

    def _t_build(self, a: dict) -> dict:
        b = pserver.world_bundle(WORLD, fresh=True)
        if not b["game"]:
            raise ValueError(b["game_error"] or "This world isn't linked to a game.")
        bc = (b["capabilities"].get("build") or {})
        if not bc.get("on"):
            raise ValueError(f"Nothing was built: {(b['capabilities'].get('connector') or {}).get('name', 'its connector')} "
                             f"doesn't build into this game. {bc.get('reason', '')}".strip())
        ids = a.get("ids") or [c["id"] for c in b["changes"] if not c.get("blocked") and c["op"] != "manual"]
        if not ids:
            return {"built": [], "note": "Nothing that can be built is waiting (world_pending_build says why)."}
        with pserver._wlock(WORLD):
            report = apply.build(Path(b["world"]["godot"]), b["world"], b["game"], list(ids), dict(a.get("modes") or {}),
                                 settings=link.settings_of(b["world"]))
        if report.get("recorded"):
            link.refresh(WORLD, self.ctx.data_dir)
        self.ctx.core.settle(self.id, by="suite", built=True)
        return report

    def _t_refresh(self, a: dict) -> dict:
        r = self._refresh()
        if r.get("changed"):
            self.ctx.core.settle(self.id, by="suite")
        cap = r.get("capabilities") or self.game_status()
        return {"changed": r.get("changed", False), "merged": r.get("log", []), "error": r.get("error", ""),
                "connector": cap.get("connector"), "read": cap.get("read"), "build": cap.get("build")}

    def _t_link(self, a: dict) -> dict:
        """Links the world to a game (or unlinks it: game ""), and sets how it is read."""
        def change(w):
            said = []
            if "game" in a:
                g = str(a["game"] or "").strip()
                if g:
                    p = Path(g).expanduser()
                    if not p.is_dir():
                        raise ValueError(f"There is no folder {g}.")
                    g = str(p.resolve())
                w["godot"] = g
                said.append(f"linked to {g}" if g else "unlinked from its game")
            if "connector" in a:
                c = str(a["connector"] or "")
                if c and not connectors.get(c):
                    raise ValueError(f"No connector called {c} (there are: {', '.join(connectors.ids())}).")
                w["link"]["connector"] = c
                said.append(f"read by {c}" if c else "read by the connector that fits best")
            if "smoke_test" in a:
                t = str(a["smoke_test"] or "")
                if t and (not t.startswith("res://") or not t.endswith(".tscn")):
                    raise ValueError("smoke_test is the res:// path of a test scene (.tscn), or \"\" for none.")
                w["link"]["smoke_test"] = t
                said.append(f"test scene {t}" if t else "no test scene")
            if "mapping" in a:
                m, errs = connectors.clean_mapping(a["mapping"])
                if errs:
                    raise ValueError("The mapping has problems (nothing was changed): " + " ".join(errs))
                w["link"]["mapping"] = m
                said.append(f"a mapping of {len(m)} settings" if m else "no mapping")
            if not said:
                raise ValueError("Give game, connector, smoke_test or mapping.")
            return said
        before = store.load(WORLD, self.ctx.data_dir)
        said = self._edit_world(change)
        charts = self._charts(WORLD) or {}
        used = {n.get("scene") for c in charts.get("charts", []) for n in c.get("nodes", []) if n.get("scene")}
        try:
            with pserver._wlock(WORLD):
                r = link.relink(WORLD, before, self.ctx.data_dir, used)
        except Exception as e:  # noqa: BLE001 - the link is saved; reading it is what failed
            r = {"changed": False, "log": [], "error": f"{type(e).__name__}: {e}"}
        if r.get("changed"):
            self.ctx.core.settle(self.id, by="suite")
        cap = r.get("capabilities") or self.game_status()
        return {"changed": said, "merged": r.get("log", []), "error": r.get("error", ""),
                "connector": cap.get("connector"), "read": cap.get("read"), "build": cap.get("build")}

    def _t_guess_mapping(self, a: dict) -> dict:
        w = store.load(WORLD, self.ctx.data_dir)
        g = str(a.get("game") or w.get("godot") or "")
        if not g:
            raise ValueError("The world isn't linked to a game: give the game's folder.")
        p = Path(g).expanduser()
        from plastico.connectors.godot_files import is_godot_project
        if not is_godot_project(p):
            raise ValueError(f"{g} isn't a Godot project (the custom mapping is for Godot games).")
        out = connectors.suggest(p)
        out["note"] = "A guess: check it, then world_link with connector godot-custom and this mapping."
        return out

    def _t_undo_build(self, a: dict) -> dict:
        res = apply.undo_last(WORLD)
        self.ctx.core.settle(self.id, by="suite", undone=True)
        return res

    def tools(self) -> list[Tool]:
        S = {"type": "string"}
        A = {"type": "array", "items": S}
        fields = {"type": "object", "description": "Fields to set: " + ", ".join(edit.SCENE_FIELDS) + ". kind (how it is "
                  "shown): inside (a picture, first person) | outside (a place the player walks in) | closeup; setting: "
                  "indoors | outdoors | \"\"; status: idea|ready; act: an act id; area: an area id or \"\"; parent: the scene "
                  "it is inside; people: {state id or any: [character ids]} who is here; away: the same, for people the game "
                  "puts here that the plan takes out; open: the state ids of its act it is open in ([] always); charts: chart "
                  "ids pinned to it; x, z: position on the map, w, d: size in grid cells (1-60), floor."}
        way = {"type": "object", "description": "Fields to set: status (idea|ready), lock ({needs: item or flag id, type: "
               "item|flag, where: the scene the player gets it in, note} or null for none), open ([state ids of the act it "
               "starts in], [] always), via (how: door, stairs…), notes."}
        mode = {"type": "string", "description": "when something uses what is taken out: refuse (the default: says what) or "
                "carry (take it off what had it; the scenes and charts of a removed act go to `into`)"}
        return titled([
            Tool("world_overview", "The world plan, compact: acts, areas, groups of states (one state of each on at a time), "
                 "the characters, the start, the game link, and the scenes as rows (columns: " + "id, name, act, parent, kind, "
                 "setting, status, area, in_game, steps, delete) with the ways between them and who is where (people_at). "
                 f"Filter with act, area, parent or query (name or id); up to {self.OVERVIEW_LIMIT} scenes a page (limit, "
                 "offset). Start here.",
                 schema({"act": S, "area": S, "parent": S, "query": S, "limit": {"type": "integer"}, "offset": {"type": "integer"},
                         "ways": {"type": "boolean"}}), self._t_overview, read_only=True),
            Tool("world_scene", "One scene in full: its fields, its ways in and out, the puzzle steps placed in it, the scenes "
                 "inside it, and whether the game has it (and as what).", schema({"id": S}, ("id",)), self._t_scene, read_only=True),
            Tool("world_get", "The world as Plastico stores it: all of it (can be long), or one part (scenes, links, acts, "
                 "areas, groups, people, link, start), and for scenes or links only those ids.",
                 schema({"part": S, "ids": A}), self._t_get, read_only=True),
            Tool("world_set_scene", "Changes a scene, or makes one: no id or an id the world lacks makes a new scene (with that "
                 "id; an idea, at a free spot in its act). Names may repeat; ids are small Latin letters, digits and _ (made "
                 "from the name, transliterated; a name with no Latin spelling gets scene_<n>, and the notes say so). All "
                 "fields are checked first: nothing is set if one is wrong. Returns the scene and notes on what was carried through.",
                 schema({"id": {"type": "string", "description": "the scene's id; leave out to make one from its name"}, "fields": fields}),
                 self._t_set_scene),
            Tool("world_add", "Adds many scenes and ways in one save (all or nothing): scenes [{name, id, act, kind, fields}] "
                 "and ways [{from, to, fields}] (ways may join the new scenes). For building a big world quickly.",
                 schema({"scenes": {"type": "array", "items": {"type": "object"}}, "ways": {"type": "array", "items": {"type": "object"}}}),
                 self._t_add),
            Tool("world_change_scene_id", "Gives a scene a new id, and every reference follows: ways, scenes inside it, starts, "
                 "locks, puzzle steps. Not for a scene the game has (its id is the game's).",
                 schema({"id": S, "new_id": S}, ("id", "new_id")), self._t_change_scene_id),
            Tool("world_delete_scene", "Takes a scene out of the plan with its ways (says what went with it). A scene the game "
                 "has is only marked: a build takes it out of the game if its connector can.", schema({"id": S}, ("id",)),
                 self._t_delete_scene, destructive=True),
            Tool("world_set_way", "Adds a way from one scene to another, or changes it (a lock, the states it is open in). "
                 "A way goes one direction: add the other one for a way back. Checked first: nothing is set if a field is wrong.",
                 schema({"from": S, "to": S, "fields": way}, ("from", "to")), self._t_set_way),
            Tool("world_remove_way", "Takes a way between two scenes out of the plan.", schema({"from": S, "to": S}, ("from", "to")),
                 self._t_remove_way, destructive=True),
            Tool("world_set_structure", "Replaces whole lists: acts ([{id: its number, name, start}]), areas ([{id, name, color: "
                 "0xRRGGBB}]), groups of states ([{id, name, acts: [act ids], states: [{id, name}]}]) or the start scene. "
                 "Taking out what something uses is refused, listing what uses it, unless mode is carry. For one act, area, "
                 "group or state use world_edit_part.",
                 schema({"acts": {"type": "array"}, "areas": {"type": "array"}, "groups": {"type": "array"}, "start": S,
                         "mode": mode, "into": S}), self._t_set_structure),
            Tool("world_edit_part", "Adds, changes or removes one act (fields: name, start), area (name, color), group of states "
                 "(name, acts) or state (name, group). remove: true takes it out (refused if used, unless mode carry). "
                 "The game's group's states come from the game and can't be changed.",
                 schema({"part": {"type": "string", "description": "act | area | group | state"}, "id": S, "fields": {"type": "object"},
                         "remove": {"type": "boolean"}, "mode": mode, "into": S}, ("part", "id")), self._t_edit_part),
            Tool("world_place_character", "Puts a character in a scene, always (no states) or in those states of the scene's act "
                 "(an unknown state is refused).",
                 schema({"character": S, "scene": S, "states": A}, ("character", "scene")), self._t_place),
            Tool("world_check", "The structure checks Plastico shows: scenes the player can't reach or get back from, keys behind "
                 "their own locks or nowhere, dead ends, scenes never open, people in two places, steps with someone where "
                 "the world doesn't have them then, the game's own problems. Counts by level and the issues, worst first; "
                 "filter by level or scene.",
                 schema({"level": S, "scene": S, "limit": {"type": "integer"}}), self._t_check, read_only=True),
            Tool("world_smoke_test", "The game's own test scene, run headless (only when the link has a test scene and a godot "
                 "command is found; the game's user data is kept and put back). action start runs it in the background; "
                 "status (the default) says how it went.", schema({"action": S}), self._t_smoke),
            Tool("world_undo", "Puts the world back as it was before its last save (any change: a page's, an agent's). Can be "
                 "repeated, and world_redo takes it back. Not a build's undo (world_undo_build).", schema(), self._t_undo),
            Tool("world_redo", "Takes back the last world_undo, if nothing was saved since.", schema(), self._t_redo),
            Tool("world_game_ids", "The ids the linked game uses for items and flags, as its connector found them (for puzzle "
                 "steps' gid and locks' needs).", schema(), self._t_game_ids, read_only=True),
            Tool("world_pending_build", "What a build would change in the linked game now, as far as its connector can build: "
                 "each change (id, op, text, files) with ready (can be built now) and reason (why not), and status (the "
                 "plan's idea|ready). plan_only: what stays a plan because no game file holds it (locks, states a scene or "
                 "way is open in). build: whether the connector builds into this game at all, and why not.",
                 schema(), self._t_changes, read_only=True),
            Tool("world_build", "Builds the plan into the linked game: makes the chosen changes (ids from world_pending_build; "
                 "none: every one that is ready). Only a connector that knows how the game makes scenes builds. Every file it "
                 "replaces is backed up, and world_undo_build takes the last build back. The game's editor must be closed. "
                 "modes: {remove_exit id: remove|nowhere}.",
                 schema({"ids": A, "modes": {"type": "object"}}), self._t_build, destructive=True),
            Tool("world_undo_build", "Takes the last build back (if the game's files weren't changed since).", schema(),
                 self._t_undo_build, destructive=True),
            Tool("world_refresh_from_game", "Reads the linked game again and brings into the plan what it has and the plan "
                 "lacks (scenes, ways, the start, its states). Says what changed, which connector read it and what it couldn't read.",
                 schema(), self._t_refresh),
            Tool("world_link", "Links the world to a game folder (game; \"\" unlinks), chooses the connector that reads it "
                 "(connector: " + ", ".join(connectors.ids()) + "; \"\" = the best fit), the game's test scene (smoke_test: "
                 "res://….tscn) or godot-custom's mapping (mapping; world_guess_mapping makes a first one). Then reads the game.",
                 schema({"game": S, "connector": S, "smoke_test": S, "mapping": {"type": "object"}}), self._t_link),
            Tool("world_guess_mapping", "Plastico's guess at a custom mapping for a Godot game on a framework of its own (where "
                 "its scenes are, what an exit is, the scene-change call, a template), with what each guess rests on.",
                 schema({"game": {"type": "string", "description": "the game's folder; default: the linked one"}}),
                 self._t_guess_mapping, read_only=True),
        ], {
            "world_overview": ("Read the world plan", ""), "world_scene": ("Read a scene", "id"),
            "world_get": ("Read the world file", "part"), "world_set_scene": ("Changed a scene", "id"),
            "world_add": ("Added scenes and ways", ""), "world_change_scene_id": ("Changed a scene's id", "id"),
            "world_delete_scene": ("Took out a scene", "id"), "world_set_way": ("Changed a way", "from"),
            "world_remove_way": ("Took out a way", "from"), "world_set_structure": ("Changed the acts, areas or states", ""),
            "world_edit_part": ("Changed an act, area or state", "id"),
            "world_place_character": ("Placed a character", "scene"), "world_check": ("Checked the world", ""),
            "world_smoke_test": ("Ran the game's test", "action"), "world_undo": ("Undid a change", ""),
            "world_redo": ("Redid a change", ""), "world_game_ids": ("Read the game's items and flags", ""),
            "world_pending_build": ("Checked what a build would change", ""),
            "world_build": ("Built into the game", ""), "world_undo_build": ("Undid the last build", ""),
            "world_refresh_from_game": ("Read the game again", ""), "world_link": ("Changed the game link", "connector"),
            "world_guess_mapping": ("Guessed a mapping for the game", "")})

    # --- HTTP: Plastico's own API, one world per project ---
    def handle(self, h, method: str, parts: list[str], q: dict):
        if parts == ["worlds"] and method == "POST":
            return h._err(403, "In Cassetto a project has one world. Make a new project for another world.")
        if len(parts) >= 2 and parts[0] == "worlds" and parts[1] != WORLD:
            return h._err(404, "no such world in this project")
        if parts == ["worlds", WORLD] and method == "DELETE":
            return h._err(403, "The world is the project's: close or delete the project instead.")
        return pserver.handle(h, method, "/".join(parts), q)

    def page(self, html: str) -> str:
        """Plastico's page with the suite's bridge, so it can follow the project and reach Puzzle Charts."""
        tag = '<script type="module"'
        i = html.find(tag)
        bridge = '<script src="/shared/theme.js"></script>\n<script src="/shared/keys.js"></script>\n<script src="/shared/cassetto-bridge.js"></script>\n'
        html = html[:i] + bridge + html[i:] if i >= 0 else html + bridge
        return with_suite_look(html)

    def fingerprint(self) -> str:
        root = self.ctx.data_dir if self.ctx else None
        if root is None:
            return ""
        parts = []
        for f in (store.world_path(WORLD, root),):
            try:
                st = f.stat()
                parts.append(f"{st.st_mtime_ns}:{st.st_size}")
            except OSError:
                parts.append("-")
        fd = store.files_dir(WORLD, root)
        if fd.is_dir():
            parts.append(",".join(sorted(p.name for p in fd.iterdir())))
        return "|".join(parts)

    def changed_event(self) -> str:
        return "world.changed"

    def summary(self) -> dict:
        w = store.load(WORLD, self.ctx.data_dir)
        return {"scenes": len([s for s in w["scenes"] if not s.get("delete")]), "ways": len(w["links"]),
                "godot": w.get("godot", "")}
