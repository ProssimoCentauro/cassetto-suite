"""Compatibility names for code written before the game connectors (plastico.connectors).

The Godot file helpers live in connectors/godot_files.py and the SceneRouter framework's reading in
connectors/scenerouter.py. New code reads a game through plastico.link (which picks the connector).
"""
from __future__ import annotations

from pathlib import Path

from .connectors import find_games
from .connectors.godot_files import (editor_open, is_godot_project, pascal, read_project_godot,  # noqa: F401
                                     res_to_path, snake)
from .connectors.scenerouter import (HOTSPOT_SCRIPT, effective_phases, game_phases, present_in,  # noqa: F401
                                     read_scene, router_scenes, scene_kind, scan, value)


def find_godot_projects(base: Path, depth: int = 2) -> list[dict]:
    """The Godot projects in `base` and its subfolders: [{path, name}]."""
    return [{"path": g["path"], "name": g["name"]} for g in find_games([Path(base)], depth=depth)["games"]]
