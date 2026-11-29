"""The interface between Plastico and a game: a connector.

A connector knows one way games are made (an engine, and maybe a framework on top of it). It says how well
it fits a folder (`detect`), reads the game into the shape Plastico merges with the plan (`scan`), says what
it could and couldn't read (`capabilities`, from what the scan actually found), and, only if it knows how,
writes planned changes into the game (`create_scene`, `add_exit`, `remove_exit`, `delete_scene`). A connector
with no build operations is read-only. Backups and undo are not a connector's business: apply.Backup sees
every file a build touches, whatever connector wrote it.

The game dict a scan returns (every key is there, empty when the connector found nothing):

    connector, connector_name, engine     who read it
    project, name, start                  the game's folder, its name, the scene it starts in ("" unknown)
    phases                                the game's own states, if it has a list of them ([] none)
    scenes   {id: {id, res, file, exists, kind, kind_hint, exits, spawns, people, scripts, script_passages,
                   has_art, views, art_phases, frame}}
             kind: "inside" | "outside" | "closeup" when the connector knows how the scene is shown, else "";
             kind_hint: what the game says it is ("2D", "3D", "UI", "Room"...), for people to read
    exits    [{from, to, via ("exit" a node in the scene | "script" code | "property" a node property),
              hotspot, node, name, spawn, phases, view, file, line}]   to "" = an exit that leads nowhere yet
    problems [{level: error|warn|info, scene, text}]   what is wrong in the game
    unread   [text]                       what the connector saw but couldn't follow (says the read is partial)
    characters {id: {name, found: [where]}}   who the game has, and where the connector found them
    items, flags  [ids]                   the game's item and flag ids, when the connector can list them
    partial  bool                         the read is known to miss things (unread, an old engine version)
    editor_open, scanned_at, scan_ms, has_smoke_test, smoke_test (res path or "")
"""
from __future__ import annotations

import time
from pathlib import Path

BUILD_OPS = ("create_scene", "add_exit", "remove_exit", "delete_scene")


def empty_game(connector: "Connector", project: Path, name: str = "") -> dict:
    return {"connector": connector.id, "connector_name": connector.name, "engine": connector.engine,
            "project": str(project), "name": name or Path(project).name, "start": "", "phases": [],
            "scenes": {}, "exits": [], "problems": [], "unread": [], "characters": {}, "items": [], "flags": [],
            "partial": False, "editor_open": False, "scanned_at": int(time.time() * 1000), "scan_ms": 0,
            "has_smoke_test": False, "smoke_test": "", "has_router": False}


def scene_entry(sid: str, res: str, file: Path, exists: bool = True) -> dict:
    return {"id": sid, "res": res, "file": str(file), "exists": exists, "kind": "", "kind_hint": "", "art_phases": [],
            "hotspots": 0, "exits": [], "spawns": [], "people": {}, "scripts": [], "script_passages": [],
            "has_art": False, "views": []}


class Connector:
    id = ""
    name = ""
    engine = "godot"
    about = ""                 # one line: what games it is for
    builds: tuple[str, ...] = ()     # the build operations it has (a subset of BUILD_OPS); () = read-only
    read_only_why = "It only reads the game."

    # --- reading ---
    def detect(self, path: Path, settings: dict) -> tuple[float, str] | None:
        """How well it fits the folder (0..1, higher is better) and why, or None when it doesn't."""
        return None

    def scan(self, path: Path, settings: dict) -> dict:
        raise NotImplementedError

    # --- what it can do with this game ---
    def build_check(self, path: Path, game: dict, settings: dict) -> tuple[bool, str]:
        """Whether a build can run on this game now, and why not."""
        if not self.builds:
            return False, self.read_only_why
        return True, ""

    def describe(self, change: dict, world: dict, game: dict, settings: dict) -> dict:
        """The words and files of one planned change (the change as apply.diff made it). Connectors that build
        override this to name the files they would write."""
        return change

    def smoke_scene(self, path: Path, game: dict, settings: dict) -> str:
        """The res:// path of the game's test scene, if the connector or its settings name one that exists."""
        return ""

    def pictures(self, game: dict) -> bool:
        """Whether Plastico can draw the scenes' own pictures from the game (2D scenes of sprites)."""
        return False

    def character_media(self, path: Path, settings: dict) -> dict:
        """{character id: {portraits: [{file, res}], dialogues: [...]}}: what the game has for each one beyond
        where they are (conversation figures, dialogue files), when the connector knows its format."""
        return {}

    def references(self, path: Path, sid: str, game: dict) -> list[dict]:
        """Places in the game outside the scene itself that still name it (after deleting it)."""
        return []

    # --- building (only the ones in `builds`) ---
    def create_scene(self, project: Path, change: dict, game: dict, bk, settings: dict) -> list[str]:
        raise NotImplementedError

    def add_exit(self, project: Path, change: dict, game: dict, slot: int, bk, settings: dict) -> list[str]:
        raise NotImplementedError

    def remove_exit(self, project: Path, change: dict, game: dict, mode: str, bk, settings: dict) -> list[str]:
        raise NotImplementedError

    def delete_scene(self, project: Path, change: dict, game: dict, mode: str, bk, settings: dict) -> tuple[list[str], list[dict]]:
        raise NotImplementedError

    def info(self) -> dict:
        return {"id": self.id, "name": self.name, "engine": self.engine, "about": self.about,
                "builds": list(self.builds)}
