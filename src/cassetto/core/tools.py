"""The core's own tools for AI agents (the modules add theirs, see Module.tools): the project, what the person has
on screen, and showing them something in a module."""
from __future__ import annotations

from .. import __version__
from ..integrations import godot as godot_link
from .modules import Core, NoProject, Tool, schema, titled

MODULE_IDS = ("plastico", "puzzles", "characters")

GUIDE = (
    "Cassetto holds a game's design in one project: Plastico has the world (acts, scenes as blocks, ways between "
    "them, groups of states such as times of day, who is where), Puzzle Charts the puzzle dependency charts (steps "
    "that need other steps, down to an end goal), Characters the cast (a sheet each, relations). The modules share "
    "ids: a step's scene is a world scene id, its who a character id, its when a state id. Change the project through "
    "these tools, not by editing its files: the pages show every change at once and keep their history. A linked Godot "
    "game is changed by world_build (Plastico's plan into scenes and exits) or by other tools such as a Godot MCP server.")


def core_tools(core: Core) -> list[Tool]:
    def project(a: dict) -> dict:
        p = core.project
        if p is None:
            return {"open": False, "note": "No project is open in Cassetto: ask the person to open or make one.",
                    "version": __version__}
        st = core.state()
        cat = core.optional("world.catalog") or {}
        g = cat.get("godot", "")
        return {"open": True, "version": __version__, "guide": GUIDE, "project": p.info(),
                "modules": [{"id": m["id"], "title": m["title"], "summary": m["summary"]} for m in st["modules"]],
                "godot": {"path": g, **(godot_link.status(g) if g else {})} if g else None,
                "on_screen": core.on_screen}

    def on_screen(a: dict) -> dict:
        if core.project is None:
            raise NoProject()
        return core.on_screen or {"module": "", "note": "The person hasn't looked at anything yet."}

    def show(a: dict) -> dict:
        if core.project is None:
            raise NoProject()
        mod = a["module"]
        target = {k: a[k] for k in ("scene", "chart", "step", "character", "who") if a.get(k)}
        core.events.publish("agent.show", "agent", module=mod, target=target)
        return {"shown": mod, "target": target}

    S = {"type": "string"}
    return titled([
        Tool("cassetto_project", "The open Cassetto project: its name and folder, what each module holds, the linked "
             "Godot game, what the person has on screen, and how the project's parts fit together. Call it first.",
             schema(), project, read_only=True),
        Tool("cassetto_on_screen", "What the person is looking at now: the module, the act and states on screen, and the "
             "scene, chart or character picked.", schema(), on_screen, read_only=True),
        Tool("cassetto_show", "Shows the person something in Cassetto: a scene in Plastico, a chart (and a step in it, or a "
             "character's steps highlighted with `who`) in Puzzle Charts, a character's sheet in Characters.",
             schema({"module": {"type": "string", "enum": list(MODULE_IDS)}, "scene": S, "chart": S, "step": S,
                     "character": S, "who": S}, ("module",)), show, read_only=True),
    ], {"cassetto_project": ("Read the project", ""), "cassetto_on_screen": ("Looked at your screen", ""),
        "cassetto_show": ("Showed you", "")})
