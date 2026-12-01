"""Cassetto and the linked game: the one place the suite asks about it, whatever its engine.

Cassetto works without a game. A project is linked to one through Plastico's world (World settings, or
New project › A game); a connector (plastico.connectors) reads it and says what it can do with it. This module
reports that for the whole suite (status), finds games on this computer for "start from a game" (find_games,
in the folders the person sets), and lists what is planned but not built yet.
"""
from __future__ import annotations

from pathlib import Path

from plastico import connectors

from ..core import settings

# what works is computed per game (plastico.link.capabilities); these are only prepared, nothing runs yet
PLANNED = [
    {"id": "puzzle-build", "by": "puzzles", "text": "Build puzzle steps (items, flags, actions) into the game."},
    {"id": "editor", "by": "core", "text": "Open a scene in the game's editor from Cassetto."},
]


def find_games(folders: list[str] | None = None) -> dict:
    """{games: [{path, name, engine, connector}], searched, depth, stopped}: the games in the folders the person
    set (Settings › Games; default: the home folder), a few levels down."""
    s = settings.load_search()
    fs = [Path(f).expanduser() for f in (folders or s["folders"])]
    return connectors.find_games(fs, depth=s["depth"])


def connector(core):
    """(the connector reading the linked game, its folder, world.game_files) or (None, None, files) with no game."""
    files = (core.optional("world.game_files") if core is not None else None) or {}
    con = connectors.get(files.get("connector") or "")
    p = Path(files["path"]) if files.get("path") else None
    if con is None or p is None or not p.is_dir():
        return None, None, files
    return con, p, files


_IN_USE: dict = {}
IN_USE_TTL = 2.0       # seconds an answer is kept (the editor check reads the process list)


def in_use(core) -> str:
    """Why nothing should change the linked game now ("Godot has this game open …", from its connector), or ''
    (no game, or nothing holds it). Never raises."""
    import time
    try:
        con, p, _files = connector(core)
    except Exception:  # noqa: BLE001 - no answer is "not in use"
        return ""
    if con is None or p is None:
        return ""
    hit = _IN_USE.get(str(p))
    now = time.monotonic()
    if hit and now - hit[0] < IN_USE_TTL:
        return hit[1]
    try:
        why = con.in_use(p) or ""
    except Exception:  # noqa: BLE001
        why = ""
    _IN_USE[str(p)] = (now, why)
    return why


def game_folder(core) -> Path | None:
    """The linked game's folder, or None."""
    try:
        return connector(core)[1]
    except Exception:  # noqa: BLE001
        return None


def status(core) -> dict:
    """What Cassetto knows about the linked game. Never raises: a broken link is a status, not an error."""
    st = core.optional("world.game") if core is not None else None
    if not st:
        return {"linked": False, "path": "", "planned": PLANNED, "connectors": [c.info() for c in connectors.REGISTRY]}
    return {**st, "planned": PLANNED, "connectors": [c.info() for c in connectors.REGISTRY]}
