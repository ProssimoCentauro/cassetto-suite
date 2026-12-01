"""Where Cassetto finds its own files (from a source checkout or from a packaged build) and keeps the
user's settings. Nothing here knows about projects."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _base() -> Path:
    """The folder that holds web/, plastico/, puzzle-charts/ and characters/: the checkout, or the unpacked bundle."""
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen)
    return Path(__file__).resolve().parents[2]


BASE = _base()
SHELL_WEB = BASE / "web"                       # the suite's own pages and shared assets
PLASTICO_WEB = BASE / "plastico" / "web"       # module pages, served as they are in their repos
PUZZLES_WEB = BASE / "puzzle-charts"
CHARACTERS_WEB = BASE / "characters"
ASSETS_WEB = BASE / "assets"
BOARD_WEB = BASE / "board"
STORY_WEB = BASE / "story"


def config_dir() -> Path:
    """Settings that belong to the user, not to a project (recent projects, window size)."""
    if os.environ.get("CASSETTO_CONFIG"):
        d = Path(os.environ["CASSETTO_CONFIG"])
    elif os.environ.get("XDG_CONFIG_HOME"):
        d = Path(os.environ["XDG_CONFIG_HOME"]) / "cassetto"
    elif sys.platform == "win32" and os.environ.get("APPDATA"):
        d = Path(os.environ["APPDATA"]) / "Cassetto"
    elif sys.platform == "darwin":
        d = Path.home() / "Library" / "Application Support" / "Cassetto"
    else:
        d = Path.home() / ".config" / "cassetto"
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_projects_dir() -> Path:
    """Where new projects go unless the user picks another folder."""
    return Path(os.environ.get("CASSETTO_PROJECTS") or (Path.home() / "Cassetto"))
