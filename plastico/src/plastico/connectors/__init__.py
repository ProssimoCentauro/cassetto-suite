"""The game connectors Plastico knows, and choosing one for a game.

Each connector (base.Connector) knows one way games are made. `detect` asks each how well it fits a folder and
picks the best; the person can choose another in the link settings (`link.connector`). Engine-neutral names
(`game`, `connector`) are used everywhere outside the Godot connectors, so a connector for another engine can be
added to REGISTRY without changing Plastico.

    scenerouter    Godot · the SceneRouter framework        reads and builds
    popochiu       Godot · Popochiu add-on                  reads
    godot-custom   Godot · a mapping the person fills in    reads; builds once the mapping says how
    godot-generic  Godot · any project                      reads
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from .base import BUILD_OPS, Connector  # noqa: F401
from .godot_custom import CUSTOM, clean_mapping, suggest  # noqa: F401
from .godot_files import is_godot_project, read_project_godot
from .godot_generic import GENERIC
from .popochiu import PopochiuConnector
from .scenerouter import SceneRouterConnector

REGISTRY: list[Connector] = [SceneRouterConnector(), PopochiuConnector(), CUSTOM, GENERIC]


def get(cid: str) -> Connector | None:
    return next((c for c in REGISTRY if c.id == cid), None)


def ids() -> list[str]:
    return [c.id for c in REGISTRY]


def detect(path: Path, settings: dict | None = None) -> list[dict]:
    """Every connector that fits the folder, best first: [{id, name, score, why}]."""
    out = []
    for c in REGISTRY:
        try:
            hit = c.detect(Path(path), settings or {})
        except OSError:
            hit = None
        if hit:
            out.append({"id": c.id, "name": c.name, "score": round(hit[0], 2), "why": hit[1]})
    out.sort(key=lambda d: -d["score"])
    return out


def choose(path: Path, settings: dict | None = None) -> tuple[Connector | None, dict]:
    """The connector for a game: the one the settings name (`connector`), else the best detected one.
    Returns it with {chosen_by: "set"|"detected", detected: [...], note}."""
    settings = settings or {}
    found = detect(path, settings)
    want = str(settings.get("connector") or "")
    if want:
        c = get(want)
        if c is None:
            return (get(found[0]["id"]) if found else None), {
                "chosen_by": "detected", "detected": found,
                "note": f"The link asks for the connector {want!r}, which this Cassetto doesn't have: using the best fit instead."}
        note = "" if any(f["id"] == want for f in found) else f"{c.name} was chosen by hand, though it doesn't recognise this folder."
        return c, {"chosen_by": "set", "detected": found, "note": note}
    if not found:
        return None, {"chosen_by": "", "detected": [], "note": "No connector recognises this folder as a game."}
    return get(found[0]["id"]), {"chosen_by": "detected", "detected": found, "note": ""}


# --- finding games on this computer, for "Start from a game" ---

SKIP = {"node_modules", "__pycache__", "Library", "AppData", "snap", "venv", "site-packages", "dist", "build",
        "target", "Downloads", "Music", "Pictures", "Videos", "Movies", "Applications", "Program Files",
        "Program Files (x86)", "Windows", "proc", "sys"}


def find_games(folders: list[Path] | None = None, depth: int = 3, budget_s: float = 2.5, max_entries: int = 3000) -> dict:
    """The games found in these folders (default: the home folder) and a few levels down, skipping hidden
    folders, big folders and the usual places that hold no projects. {games: [{path, name, engine,
    connector}], searched: [folders], stopped: why it stopped early, or ""}."""
    folders = [Path(f).expanduser() for f in (folders or [Path.home()])]
    found, seen = [], set()
    t0 = time.monotonic()
    stopped = ""
    stack = [(f, 0) for f in reversed(folders) if f.is_dir()]
    while stack:
        if time.monotonic() - t0 > budget_s:
            stopped = f"stopped after {budget_s:g} s: set fewer or narrower folders to look further down"
            break
        d, k = stack.pop()
        try:
            real = d.resolve()
        except OSError:
            continue
        if real in seen:
            continue
        seen.add(real)
        if is_godot_project(d):
            best = detect(d)
            found.append({"path": str(d), "name": read_project_godot(d)["name"], "engine": "godot",
                          "connector": best[0]["id"] if best else ""})
            continue
        if k >= depth:
            continue
        try:
            with os.scandir(d) as it:
                kids = []
                for n, e in enumerate(it):
                    if n > max_entries:
                        kids = []      # a huge folder (a photo library, a cache): not a place for projects
                        break
                    if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and e.name not in SKIP:
                        kids.append(Path(e.path))
        except OSError:
            continue
        stack.extend((c, k + 1) for c in sorted(kids, reverse=True))
    return {"games": sorted(found, key=lambda p: p["name"].lower()), "searched": [str(f) for f in folders],
            "depth": depth, "stopped": stopped}
