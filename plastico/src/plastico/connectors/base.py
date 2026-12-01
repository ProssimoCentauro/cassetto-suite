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

import re
import time
from pathlib import Path

BUILD_OPS = ("create_scene", "add_exit", "remove_exit", "delete_scene")
ASSET_OPS = ("put", "move", "delete")      # what a connector can do to the game's files (Cassetto's Assets module)

# The game's files as assets, the same for every engine: folders that are never assets, and the text files read for
# the names of other files. A connector adds what its engine has (its own folders, sidecar files, file kinds).
ASSET_SKIP_DIRS = {".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", ".idea", ".vscode"}
ASSET_TEXT = {".json", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".txt", ".csv", ".lua", ".py", ".js", ".ts",
              ".cs", ".rpy", ".tmx", ".tsx", ".ldtk", ".html", ".css", ".md"}
_NAMED = re.compile(r"[\w\-./\\]*[\w\-]\.[A-Za-z0-9]{2,5}\b")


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
    def in_use(self, path: Path) -> str:
        """Why nothing should change the game's files now, in the person's words ("Godot has this game open: its
        editor, or the game running"), or '' when nothing holds it. An open editor writes its own copy over a change,
        or reloads half of one: every writer (a build, Assets, an agent) waits until it is closed."""
        return ""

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

    def dialogues(self, path: Path, settings: dict, game: dict | None = None) -> dict:
        """{conversations: [...], unread: [{file, format, error}], more}: the game's conversations, each as the plain
        graph dialogue_formats describes, with `scenes`: the game's scenes that use its file. Every connector reads the
        common formats (Dialogue Manager, Dialogic, Yarn, Ink, JSON dialogue graphs); one that knows how its
        framework writes its own says so in dialogue_json_fields, or overrides this."""
        from . import dialogue_formats as D
        r = D.read_game(Path(path), self.dialogue_json_fields)
        hints = D.scenes_using(Path(path), (game or {}).get("scenes") or {}, [c["file"] for c in r["conversations"]])
        for c in r["conversations"]:
            c["scenes"] = hints.get(c["file"], [])
        return r

    def dialogue_json_fields(self, rel: str) -> tuple[dict, str] | None:
        """For a JSON file of the game (its path in the game's folder): (which keys mean what, the format's name) when
        it is written in this framework's own dialogue format, so it is read without guessing; None to guess."""
        return None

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

    # --- the game's files (Cassetto's Assets module) ---
    # Reading: Assets walks the game's folder itself (engine-neutral: a file's kind is its extension) and asks the
    # connector what its engine adds (asset_rules), what each text file names (asset_scan) and which file a name
    # means (asset_resolve). The defaults know no engine: a name that matches a file counts as a use, nothing is
    # ever reported missing. Writing (asset_put, asset_move, asset_delete) only in a connector that knows how its
    # engine refers to files, so moving one never breaks what uses it; the default refuses, with asset_write_check's why.
    asset_ops: tuple[str, ...] = ()

    def asset_rules(self) -> dict:
        """{skip_dirs: folders that are never assets, sidecars: suffixes of files that belong to another file (an
        import setting), kinds: {extension: kind} the engine's own files, text: extensions read for references,
        roots: [files the game starts from, always used]}."""
        return {"skip_dirs": set(ASSET_SKIP_DIRS), "sidecars": (), "kinds": {}, "text": set(ASSET_TEXT), "roots": []}

    def asset_scan(self, rel: str, text: str) -> dict:
        """{uid: the id this file declares ("" none), refs: [what it names, raw]} for one text file of the game."""
        return {"uid": "", "refs": list(dict.fromkeys(m.group(0) for m in _NAMED.finditer(text)))[:5000]}

    def asset_uids(self, project: Path, rels: list[str]) -> dict:
        """{uid: rel}: ids the engine keeps beside the files (none by default)."""
        return {}

    def asset_resolve(self, token: str, rel: str, ctx: dict) -> tuple[str, bool]:
        """(the file `token` names, or "", missing: it plainly names a file that isn't there). ctx: {files: set of
        rels, uids: {uid: rel}, names: {lowercase file name: [rels]}}."""
        t = token.replace("\\", "/").lstrip("./")
        if t in ctx["files"]:
            return t, False
        base = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
        if base + t in ctx["files"]:
            return base + t, False
        hits = ctx["names"].get(t.rsplit("/", 1)[-1].lower()) or []
        return (hits[0], False) if len(hits) == 1 else ("", False)

    def asset_write_check(self, project: Path) -> tuple[bool, str]:
        """Whether Assets may change the game's files now, and why not."""
        return False, (f"{self.name} doesn't know how this game refers to its files, so Assets only reads them: "
                       "moving or deleting one could break what uses it.")

    def asset_put(self, project: Path, rel: str, data: bytes, bk) -> list[str]:
        """Writes a new file, or a new version of one, into the game. Returns the files written."""
        raise NotImplementedError

    def asset_move(self, project: Path, moves: list[tuple[str, str]], users: dict, bk) -> list[str]:
        """Moves or renames files ([(old rel, new rel)]); every file in `users` ({old rel: [rels that use it]}) is
        changed to name the new place. Returns the files changed."""
        raise NotImplementedError

    def asset_delete(self, project: Path, rels: list[str], bk) -> list[str]:
        """Deletes files (each kept in the backup first). Returns the files removed."""
        raise NotImplementedError

    def info(self) -> dict:
        return {"id": self.id, "name": self.name, "engine": self.engine, "about": self.about,
                "builds": list(self.builds), "asset_ops": list(self.asset_ops)}
