"""Plastico as a Cassetto module.

Plastico itself is unchanged (plastico/): its page, its checks, its Godot reading and building. Here it
gets the project's folder instead of its own worlds/ folder, one world per project, and the puzzle charts
live from the Puzzle Charts module instead of a copy synced by Claude.

Data:   <project>/plastico/world.json (the plan), world.files/ (sketches), .history/world/ (last 60 saves)
        <project>/backups/world/<time>/ (what each Godot build replaced)
Offers: world.catalog   the scenes, the characters (`people`: the world keeps their ids and names), the groups of
                        states and the acts, for the other modules
        world.add_person, world.rename_person, world.change_person_id, world.remove_person, world.place_person,
        world.add_scene   what the other modules may change in the world (Characters edits the cast through these)
Uses:   puzzles.charts  the charts, to list the steps in each scene and find where locks get their keys
Tools:  world_* for AI agents (see tools()): read the world, change scenes, ways, acts, areas and states, build into Godot
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import plastico as _pkg
from plastico import apply, store
from plastico import server as pserver

from ..core.modules import Interface, Module, Tool, schema, titled, with_agent_panel
from ..core.project import ProjectError
from ..paths import PLASTICO_WEB

WORLD = "world"
WORLD_VERSION = store.VERSION      # plastico.store's "v" (2: grid sizes, scenes inside scenes, charts per scene;
                                   # 3: states per act instead of the world's times of day)


class PlasticoModule(Module):
    id = "plastico"
    title = "Plastico"
    data_version = 3      # the world's store version (opening an older project brings it up: 1 → 2 → 3)
    web_dir = PLASTICO_WEB
    api_prefixes = ("worlds", "godot-projects")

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
                raw = json.loads(f.read_text(encoding="utf-8"))
            except ValueError as e:
                raise ProjectError(f"Plastico's world in this project is damaged and can't be read ({f}: {e}). "
                                   f"The last good saves are in {root / '.history' / WORLD}.") from e
            if int(raw.get("v", 1)) > WORLD_VERSION:
                raise ProjectError("This project's world was saved by a newer Plastico. Update Cassetto to open it.")
        _pkg.WORLDS = root
        apply.BACKUPS = ctx.project.backups_dir
        pserver.set_charts_source(self._charts)
        if not f.exists():
            store.save(store.blank_world(WORLD, ctx.project.name), root=root)
        else:
            if int(raw.get("v", 1)) < WORLD_VERSION:      # brought up to date on disk too (the old one stays in .history)
                store.save(store.load(WORLD, root), root=root)
            self.project_renamed(ctx.project.name)

    def close(self) -> None:
        pserver.set_charts_source(None)
        _pkg.WORLDS, apply.BACKUPS = self._saved_paths
        super().close()

    def project_renamed(self, name: str) -> None:
        w = store.load(WORLD, self.ctx.data_dir)
        if w["name"] != name:
            w["name"] = name
            store.save(w, root=self.ctx.data_dir)

    def seed(self, source: dict) -> None:
        """A new project starts from a Godot game (its scenes and exits) or from a Plastico world file."""
        root = self.ctx.data_dir
        if source.get("godot"):
            from plastico import godot
            proj = str(Path(source["godot"]).expanduser())
            if not godot.is_godot_project(Path(proj)):
                raise ProjectError(f"{proj} isn't a Godot project (no project.godot in it).")
            w = store.load(WORLD, root)
            w["godot"] = proj
            store.save(w, root=root)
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

    def _game_scenes(self, w: dict) -> dict:
        """The game's scenes as Godot has them now ({id: scan}), for who is where. Read again only when a scene
        file or a character folder changes (or after half a minute), so the catalog stays quick."""
        path = str(w.get("godot") or "")
        if not path:
            return {}
        try:
            from plastico import godot
            proj = Path(path)
            if not godot.is_godot_project(proj):
                return {}
            files = [f for d in ("scenes", "characters") if (proj / d).is_dir() for f in (proj / d).rglob("*") if f.suffix in (".tscn", ".gd", "")]
            stamp = (path, len(files), max((f.stat().st_mtime_ns for f in files), default=0))
            hit = getattr(self, "_game_cache", None)
            if hit and hit[0] == stamp and time.monotonic() - hit[1] < 30:
                return hit[2]
            scenes = {sid: g for sid, g in godot.scan(proj)["scenes"].items() if g.get("exists")}
            self._game_cache = (stamp, time.monotonic(), scenes)
            return scenes
        except Exception:  # noqa: BLE001 - the game unreadable: the plan alone says who is where
            return {}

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
                              "steps": sum(derived.values()), "kind": s["kind"], "delete": bool(s.get("delete")),
                              "area": s.get("area", "")})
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

    def add_person(self, name: str, pid: str = "") -> str:
        """A new character in the world (or the one already called that). `pid`: the id to give them when it is
        free (a game's characters/<id>/ folder, a sheet made before the world had them). Returns their id."""
        name = " ".join(str(name or "").split())[:120]
        if not name:
            raise ValueError("A person needs a name.")

        def change(w):
            for p in w["people"]:
                if p["id"] == name or (pid and p["id"] == pid) or (p.get("name") or "").lower() == name.lower():
                    return p["id"]
            want = str(pid or "").strip().lower()
            if want and want != "player" and all(c.isalnum() or c == "_" for c in want):
                w["people"].append({"id": want, "name": name})
                return want
            base = store.scene_id(name) or "person"
            nid, k = base, 2
            ids = {p["id"] for p in w["people"]}
            while nid in ids or nid == "player":
                nid, k = f"{base}_{k}", k + 1
            w["people"].append({"id": nid, "name": name})
            return nid
        return self._edit_world(change)

    def place_person(self, pid: str, scene: str, phases=None) -> list[str]:
        """Puts a person in a scene in those states of its act (none: always, "any"), as a scene's People here
        does. Returns the states they were added in (empty if they were already there)."""
        def change(w):
            if not any(x["id"] == pid for x in w["people"]):
                raise ValueError(f"Nobody called {pid} in the world.")
            s = next((x for x in w["scenes"] if x["id"] == scene), None)
            if s is None:
                raise ValueError(f"No scene {scene} in the world.")
            all_ph = store.act_states(w, s["act"])
            if pid in (s.get("people") or {}).get("any", []):
                return []          # always there already
            want = [ph for ph in phases if ph in all_ph] if phases else ["any"]
            added = []
            for ph in want:
                lst = s.setdefault("people", {}).setdefault(ph, [])
                away = (s.get("away") or {}).get(ph) or []
                if pid in away:
                    away.remove(pid)
                if pid not in lst:
                    lst.append(pid)
                    added.append(ph)
            return added
        return self._edit_world(change)

    def rename_person(self, pid: str, name: str) -> str:
        """A character's name (the Characters module edits it; the id stays). Returns the name."""
        name = " ".join(str(name or "").split())[:120]
        if not name:
            raise ValueError("A character needs a name.")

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
        new = str(new or "").strip().lower()
        if not new or not all(c.isalnum() or c == "_" for c in new) or new == "player":
            raise ValueError(f"{new!r} can't be a character's id: use small letters, digits and _.")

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

    def add_scene(self, name: str, act: str = "") -> str:
        """A new scene (an idea, indoors) in an act, at a free place on the map. Returns its id."""
        name = " ".join(str(name or "").split())[:120]
        if not name:
            raise ValueError("A scene needs a name.")

        def change(w):
            for s in w["scenes"]:
                if s["id"] == name or (s.get("name") or "").lower() == name.lower():
                    return s["id"]
            base = store.scene_id(name)
            sid, k = base, 2
            ids = {s["id"] for s in w["scenes"]}
            while sid in ids:
                sid, k = f"{base}_{k}", k + 1
            a = act if any(x["id"] == act for x in w["acts"]) else w["acts"][0]["id"]
            near = next(((s["x"] + 8, s["z"]) for s in w["scenes"] if s.get("act") == a and not s.get("delete")), None)
            wd, dd = store.SIZES[store.DEFAULT_KIND]
            x, z = store.free_spot(w, near, wd, dd, 0)
            w["scenes"].append({"id": sid, "name": name, "kind": store.DEFAULT_KIND, "act": a, "area": "", "x": x, "z": z,
                                "w": wd, "d": dd, "floor": 0, "status": "idea", "open": [], "people": {}, "notes": "",
                                "delete": False, "autoId": True, "parent": "", "charts": []})
            return sid
        return self._edit_world(change)

    def provides(self) -> list[Interface]:
        return [Interface("world.catalog", self.catalog,
                          "() -> {world, scenes: [[id, name]], people: [[id, name]], acts: [[id, name]], "
                          "groups: [{id, name, acts, states: [[id, name]], game}], states: {act id: [[id, name]]}, start, godot, "
                          "hierarchy: [{id, name, act, parent, charts, charts_pinned, charts_from_steps, steps, kind, delete}], "
                          "locks: [{from, to, needs, type, where}]}. `scenes` leaves out scenes marked to delete; `hierarchy` "
                          "has them all, each with the scene it is in and its charts: the ones with steps placed in it "
                          "(charts_from_steps: chart id -> steps) and the ones pinned to it by hand."),
                Interface("world.add_person", self.add_person, "(name, id='') -> id: a new character in the world (with that id when it is free), or the one already called that."),
                Interface("world.rename_person", self.rename_person, "(id, name) -> name: a character's new name (the id stays)."),
                Interface("world.change_person_id", self.change_person_id,
                          "(old id, new id) -> new id: a character's new id in the world's list and in every scene they are in."),
                Interface("world.remove_person", self.remove_person, "(id) -> removed: takes a character off the world's list and out of every scene."),
                Interface("world.add_scene", self.add_scene, "(name, act) -> id: a new scene idea in that act, or the one already called that."),
                Interface("world.place_person", self.place_person,
                          "(person id, scene id, states=None) -> [states added]: puts the person in the scene in those states of its act (none: always).")]

    # --- tools for AI agents ---
    SCENE_FIELDS = {"name": "string", "kind": "string", "act": "string", "area": "string", "status": "string",
                    "notes": "string", "parent": "string", "floor": "integer", "x": "number", "z": "number",
                    "w": "integer", "d": "integer", "open": "array", "people": "object", "away": "object", "charts": "array"}
    WAY_FIELDS = {"status": "string", "lock": ["object", "null"], "open": "array", "via": "string", "notes": "string"}

    def _ways(self, w: dict, sid: str = "") -> list[dict]:
        return [{"from": l["from"], "to": l["to"], "status": l["status"], "lock": l.get("lock"), "open": l.get("open") or [],
                 "via": l.get("via", ""), "notes": l.get("notes", ""), "delete": l.get("delete", False)}
                for l in w["links"] if not sid or sid in (l["from"], l["to"])]

    def _t_overview(self, a: dict) -> dict:
        cat = self.catalog()
        w = store.load(WORLD, self.ctx.data_dir)
        cat["ways"] = self._ways(w)
        cat["acts"] = [{"id": x["id"], "name": x.get("name", ""), "start": x.get("start", "")} for x in w["acts"]]
        cat.pop("scenes", None)        # `hierarchy` has them all, with more
        return cat

    def _t_scene(self, a: dict) -> dict:
        w = store.load(WORLD, self.ctx.data_dir)
        s = next((x for x in w["scenes"] if x["id"] == a["id"]), None)
        if s is None:
            raise ValueError(f"No scene {a['id']} in the world (world_overview lists them).")
        steps = []
        for c in (self._charts(WORLD) or {}).get("charts", []):
            steps += [{"chart": c["id"], "chart_name": c["name"], **n} for n in c.get("nodes", []) if n.get("scene") == s["id"]]
        return {"scene": s, "ways": self._ways(w, s["id"]), "steps": steps,
                "inside": [x["id"] for x in w["scenes"] if x.get("parent") == s["id"]],
                "in_game": s["id"] in self._game_scenes(w)}

    def _t_get(self, a: dict) -> dict:
        return store.load(WORLD, self.ctx.data_dir)

    @staticmethod
    def _merge(target: dict, fields: dict, allowed: dict) -> None:
        bad = [k for k in fields if k not in allowed]
        if bad:
            raise ValueError(f"Unknown fields {', '.join(bad)}: these can be set: {', '.join(allowed)}.")
        target.update(fields)

    def _t_set_scene(self, a: dict) -> dict:
        fields = dict(a.get("fields") or {})
        sid = a.get("id") or ""
        w = store.load(WORLD, self.ctx.data_dir)
        if not sid or not any(x["id"] == sid for x in w["scenes"]):
            name = fields.get("name") or (sid.replace("_", " ").capitalize() if sid else "")
            if not name:
                raise ValueError("A new scene needs a name (in fields) or an id.")
            sid = self.add_scene(name, str(fields.get("act") or ""))
        def change(w):
            s = next(x for x in w["scenes"] if x["id"] == sid)
            self._merge(s, fields, self.SCENE_FIELDS)
            if "name" in fields:
                s["autoId"] = False
            return sid
        self._edit_world(change)
        return self._t_scene({"id": sid})

    def _t_delete_scene(self, a: dict) -> dict:
        sid = a["id"]
        w0 = store.load(WORLD, self.ctx.data_dir)
        in_game = sid in self._game_scenes(w0)
        def change(w):
            s = next((x for x in w["scenes"] if x["id"] == sid), None)
            if s is None:
                raise ValueError(f"No scene {sid} in the world.")
            if in_game:          # in the game: marked, and the next build takes it out (with a backup)
                s["delete"] = True
                return "marked"
            w["scenes"] = [x for x in w["scenes"] if x["id"] != sid]
            for x in w["scenes"]:
                if x.get("parent") == sid:
                    x["parent"] = ""
            w["links"] = [l for l in w["links"] if sid not in (l["from"], l["to"])]
            return "removed"
        done = self._edit_world(change)
        return {"scene": sid, "done": done, "note": "The scene is in the game: a build will take it out of Godot." if done == "marked" else ""}

    def _t_set_way(self, a: dict) -> dict:
        fr, to, fields = a["from"], a["to"], dict(a.get("fields") or {})
        def change(w):
            ids = {x["id"] for x in w["scenes"]}
            for x in (fr, to):
                if x not in ids:
                    raise ValueError(f"No scene {x} in the world.")
            l = next((l for l in w["links"] if l["from"] == fr and l["to"] == to), None)
            if l is None:
                l = {"id": f"l_{fr}_{to}", "from": fr, "to": to, "status": "idea", "lock": None, "open": [], "via": "", "notes": "", "delete": False}
                w["links"].append(l)
            self._merge(l, fields, self.WAY_FIELDS)
            l["delete"] = False
            return l["id"]
        self._edit_world(change)
        w = store.load(WORLD, self.ctx.data_dir)
        return next(x for x in self._ways(w) if x["from"] == fr and x["to"] == to)

    def _t_remove_way(self, a: dict) -> dict:
        fr, to = a["from"], a["to"]
        def change(w):
            before = len(w["links"])
            w["links"] = [l for l in w["links"] if not (l["from"] == fr and l["to"] == to)]
            return before > len(w["links"])
        return {"removed": self._edit_world(change)}

    def _t_set_structure(self, a: dict) -> dict:
        def change(w):
            for k in ("acts", "areas", "groups"):
                if k in a:
                    if not isinstance(a[k], list):
                        raise ValueError(f"{k} is a list.")
                    w[k] = a[k]
            if "start" in a:
                w["start"] = a["start"]
            return True
        self._edit_world(change)
        w = store.load(WORLD, self.ctx.data_dir)
        return {k: w.get(k) for k in ("acts", "areas", "groups", "start")}

    def _t_place(self, a: dict) -> dict:
        return {"added_in": self.place_person(a["character"], a["scene"], a.get("states") or None)}

    def _t_changes(self, a: dict) -> dict:
        b = pserver.world_bundle(WORLD)
        return {"godot": b["world"].get("godot", ""), "game_error": b["game_error"], "changes": b["changes"],
                "last_build": b["last_build"]}

    def _t_build(self, a: dict) -> dict:
        b = pserver.world_bundle(WORLD)
        if not b["game"]:
            raise ValueError(b["game_error"] or "This world isn't linked to a Godot game.")
        ids = a.get("ids") or [c["id"] for c in b["changes"] if not c.get("blocked") and c["op"] != "manual"]
        with pserver._wlock(WORLD):
            report = apply.build(Path(b["world"]["godot"]), b["world"], b["game"], list(ids), dict(a.get("modes") or {}))
        self.ctx.core.settle(self.id, by="suite", built=True)
        return report

    def _t_undo_build(self, a: dict) -> dict:
        res = apply.undo_last(WORLD)
        self.ctx.core.settle(self.id, by="suite", undone=True)
        return res

    def tools(self) -> list[Tool]:
        S = {"type": "string"}
        fields = {"type": "object", "description": "Fields to set: " + ", ".join(self.SCENE_FIELDS) +
                  ". kind: inside|outside|closeup; status: idea|ready; act: an act id; parent: the scene it is inside; "
                  "people: {state id or 'any': [character ids]} who is here; away: the same, for people the game puts here "
                  "that the plan takes out; open: the state ids it is open in ([] always); charts: chart ids pinned to it; "
                  "x, z: position on the map, w, d: size in grid cells."}
        way = {"type": "object", "description": "Fields to set: status (idea|ready), lock ({needs: item or flag id, type: "
               "item|flag, where, note} or null for none), open ([state ids], [] always), via (how: door, stairs…), notes."}
        return titled([
            Tool("world_overview", "The world plan: acts, areas, groups of states (one state of each on at a time) and the "
                 "acts they hold for, every scene (hierarchy: act, the scene it is in, kind, status, its charts, in_game), the "
                 "ways between scenes with their locks, the characters and who is where in each state (people_at), the start "
                 "scene, and the linked Godot game. Start here.", schema(), self._t_overview, read_only=True),
            Tool("world_scene", "One scene in full: its fields, its ways in and out, the puzzle steps placed in it, the scenes "
                 "inside it, and whether the Godot game has it.", schema({"id": S}, ("id",)), self._t_scene, read_only=True),
            Tool("world_get", "The whole world plan as Plastico stores it (JSON, can be long).", schema(), self._t_get, read_only=True),
            Tool("world_set_scene", "Adds a scene (no id, or an id the world lacks: it is made, an idea indoors, at a free spot "
                 "in its act) or changes one. Returns the scene. Saved with history; Plastico shows it at once.",
                 schema({"id": {"type": "string", "description": "the scene's id; leave out to make a new one"}, "fields": fields}),
                 self._t_set_scene),
            Tool("world_delete_scene", "Takes a scene out of the plan with its ways. A scene the Godot game has is only marked, "
                 "and the next build removes it from the game (with a backup).", schema({"id": S}, ("id",)), self._t_delete_scene,
                 destructive=True),
            Tool("world_set_way", "Adds a way from one scene to another, or changes it (a lock, the states it is open in). "
                 "A way goes one direction: add the other one for a way back.",
                 schema({"from": S, "to": S, "fields": way}, ("from", "to")), self._t_set_way),
            Tool("world_remove_way", "Takes a way between two scenes out of the plan.", schema({"from": S, "to": S}, ("from", "to")),
                 self._t_remove_way, destructive=True),
            Tool("world_set_structure", "Replaces the world's acts ([{id, name, start}]), areas ([{id, name, color}]), groups of "
                 "states ([{id, name, acts: [act ids], states: [{id, name}]}]) or start scene: give only what changes. Read "
                 "world_overview first and send whole lists.",
                 schema({"acts": {"type": "array"}, "areas": {"type": "array"}, "groups": {"type": "array"}, "start": S}),
                 self._t_set_structure),
            Tool("world_place_character", "Puts a character in a scene, always (no states) or in those states of the scene's act.",
                 schema({"character": S, "scene": S, "states": {"type": "array", "items": S}}, ("character", "scene")), self._t_place),
            Tool("world_pending_build", "What a build would change in the linked Godot game now: the scenes to make, the exits "
                 "to add, the scenes to remove (ids to pass to world_build), and the last build.", schema(), self._t_changes,
                 read_only=True),
            Tool("world_build", "Builds the plan into the linked Godot game: makes the chosen changes (ids from "
                 "world_pending_build; none: every one that can be built). Every file it replaces is backed up, and "
                 "world_undo_build takes the last build back. Godot must be closed.",
                 schema({"ids": {"type": "array", "items": S}, "modes": {"type": "object"}}), self._t_build, destructive=True),
            Tool("world_undo_build", "Takes the last build back (if the game's files weren't changed since).", schema(),
                 self._t_undo_build, destructive=True),
        ], {
            "world_overview": ("Read the world plan", ""), "world_scene": ("Read a scene", "id"),
            "world_get": ("Read the whole world file", ""), "world_set_scene": ("Changed a scene", "id"),
            "world_delete_scene": ("Took out a scene", "id"), "world_set_way": ("Changed a way", "from"),
            "world_remove_way": ("Took out a way", "from"), "world_set_structure": ("Changed the acts, areas or states", ""),
            "world_place_character": ("Placed a character", "scene"), "world_pending_build": ("Checked what a build would change", ""),
            "world_build": ("Built into Godot", ""), "world_undo_build": ("Undid the last build", "")})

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
        return with_agent_panel(html)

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
