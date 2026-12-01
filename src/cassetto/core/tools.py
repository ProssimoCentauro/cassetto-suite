"""The core's own tools for AI agents (the modules add theirs, see Module.tools): the project, what the person has
on screen, and showing them something in a module."""
from __future__ import annotations

from .. import __version__
from ..integrations import game as game_link
from .modules import Core, NoProject, Tool, schema, titled

MODULE_IDS = ("plastico", "puzzles", "characters", "assets", "production", "story")

GUIDE = (
    "Cassetto holds a game's design in one project: Plastico has the world (acts, scenes as blocks, ways between "
    "them, groups of states such as the weather, or before and after an event, who is where), Puzzle Charts the puzzle dependency charts (steps "
    "that need other steps, down to an end goal), Characters the cast (a sheet each, relations), Assets every file the game is made of (pictures, models, sound, "
    "scenes, code; what uses what, status, licences, planned assets) and the project's own library, Board (module id production) "
    "the work to do on the game, as cards in columns, Story the conversations "
    "(graphs of lines, choices and branches, with conditions and effects in Cassetto's language) and the game state (every "
    "flag, item and variable, with what sets and reads it). The modules share "
    "ids: a step's scene is a world scene id, its who a character id, its when a state id, its talk a conversation's line, "
    "a lock's key an id of the game state. Change the project through "
    "these tools, not by editing its files: the pages show every change at once and keep their history. A project can be "
    "linked to a game: a connector reads it (cassetto_project says which, and what it can and can't do with it), "
    "world_build writes the plan into it where the connector knows how, and other tools (an engine's own MCP server) "
    "can change the rest.")


def _assets(core: Core) -> list[dict]:
    m = core.modules.get("assets")
    if m is None or m.ctx is None:
        return []
    try:
        return m.assets()
    except Exception:  # noqa: BLE001 - the search still answers from the other modules
        return []


def _asset_there(core: Core, key: str) -> bool:
    return any(x["key"] == key for x in _assets(core))


def core_tools(core: Core) -> list[Tool]:
    def project(a: dict) -> dict:
        p = core.project
        if p is None:
            return {"open": False, "note": "No project is open in Cassetto: ask the person to open or make one.",
                    "version": __version__}
        st = core.state()
        g = game_link.status(core)
        held = game_link.in_use(core) if g.get("linked") else ""
        if held:      # the game's editor has it: ask before changing the game (game_guard says the same in the panel)
            g = {**g, "in_use": held, "in_use_note": "Don't change the game in any way while this is so (Cassetto's tools, "
                 "your own files or commands, another MCP server): ask the person whether they can close it, and wait."}
        return {"open": True, "version": __version__, "guide": GUIDE, "project": p.info(),
                "modules": [{"id": m["id"], "title": m["title"], "summary": m["summary"]} for m in st["modules"]],
                "game": g if g.get("linked") else None,
                "connectors": [{"id": c["id"], "name": c["name"], "builds": c["builds"]} for c in g["connectors"]],
                "on_screen": core.on_screen}

    def on_screen(a: dict) -> dict:
        if core.project is None:
            raise NoProject()
        return core.on_screen or {"module": "", "note": "The person hasn't looked at anything yet."}

    def show(a: dict) -> dict:
        """Shows something, after checking it is there: nothing is said to be shown that isn't."""
        if core.project is None:
            raise NoProject()
        mod = a["module"]
        if mod not in core.modules:
            raise ValueError(f"No module {mod} in this project.")
        cat = core.optional("world.catalog") or {}
        scenes = {h["id"] for h in cat.get("hierarchy") or []}
        target = {k: a[k] for k in ("scene", "chart", "step", "character", "who", "area", "asset", "kind", "card",
                                    "conversation", "node", "var") if a.get(k)}
        if "asset" in target and not _asset_there(core, target["asset"]):
            raise ValueError(f"No asset {target['asset']} (assets_list lists them).")
        if "kind" in target and target["kind"] not in {k for k, _, _ in (core.optional("assets.summary") or {}).get("kinds", [])}:
            raise ValueError(f"No assets of kind {target['kind']} in the project.")
        if "card" in target and not any(c["id"] == target["card"] for c in core.optional("production.cards") or []):
            raise ValueError(f"No card {target['card']} on the board (board_get lists them).")
        if a.get("way"):
            w = a["way"]
            if not (isinstance(w, dict) and w.get("from") and w.get("to")):
                raise ValueError("way is {from, to}.")
            if not any(l["from"] == w["from"] and l["to"] == w["to"] for l in (core.optional("world.ways") or [])):
                raise ValueError(f"There is no way {w['from']} → {w['to']} in the world.")
            target["way"] = {"from": w["from"], "to": w["to"]}
        if "scene" in target and target["scene"] not in scenes:
            raise ValueError(f"No scene {target['scene']} in the world (world_overview lists them).")
        if "area" in target and target["area"] not in {x["id"] for x in cat.get("areas") or []}:
            raise ValueError(f"No area {target['area']} in the world.")
        charts = {c["id"]: c for c in (core.optional("puzzles.charts") or {}).get("charts", [])}
        if "chart" in target and target["chart"] not in charts:
            raise ValueError(f"No chart {target['chart']} (charts_list lists them).")
        if "step" in target:
            if "chart" not in target:
                raise ValueError("A step is shown in its chart: give chart too.")
            if not any(n["id"] == target["step"] for n in charts[target["chart"]]["nodes"]):
                raise ValueError(f"No step {target['step']} in chart {target['chart']}.")
        people = {p for p, _ in cat.get("people") or []} | {c["id"] for c in (core.optional("characters.cast") or {}).get("characters", [])} | {"player"}
        for k in ("character", "who"):
            if k in target and target[k] not in people:
                raise ValueError(f"No character {target[k]} (cast_list lists them).")
        if "conversation" in target or "node" in target:
            if "conversation" not in target:
                raise ValueError("A node is shown in its conversation: give conversation too.")
            conv = core.optional("dialogue.node", target["conversation"] + (f".{target['node']}" if target.get("node") else ""))
            if conv is None:
                raise ValueError(f"No {'node ' + target['node'] + ' in ' if target.get('node') else ''}conversation "
                                 f"{target['conversation']} (conversation_list lists them).")
        if "var" in target and not any(v["id"] == target["var"] for v in (core.optional("state.registry") or {}).get("vars", [])):
            raise ValueError(f"No {target['var']} in the game state (state_list lists it).")
        act, states = a.get("act"), a.get("states")
        if act is not None:
            act = str(act)
            if act not in {x for x, _ in cat.get("acts") or []} | {"all"}:
                raise ValueError(f"No act {act} (the acts: {', '.join(x for x, _ in cat.get('acts') or [])}, or all).")
        if states is not None:
            if not isinstance(states, dict):
                raise ValueError("states is {group id: state id}.")
            groups = {g["id"]: [s for s, _ in g["states"]] for g in cat.get("groups") or []}
            for g, st in states.items():
                if g not in groups:
                    raise ValueError(f"No group of states {g} (the groups: {', '.join(groups) or 'none'}).")
                if st not in groups[g]:
                    raise ValueError(f"{st} isn't a state of {g} (its states: {', '.join(groups[g])}).")
        unused = {"scene", "area", "way"} & set(target) if mod != "plastico" else set()
        unused |= {"chart", "step", "who"} & set(target) if mod != "puzzles" else set()
        unused |= {"character"} & set(target) if mod != "characters" else set()
        unused |= {"asset", "kind"} & set(target) if mod != "assets" else set()
        unused |= {"card"} & set(target) if mod != "production" else set()
        unused |= {"conversation", "node", "var"} & set(target) if mod != "story" else set()
        if mod == "assets":
            unused -= {"scene", "character"}      # Assets shows a scene's or a character's assets too
        if unused:
            raise ValueError(f"{mod} doesn't show {', '.join(sorted(unused))}: scene, area and way are Plastico's, chart, "
                             "step and who Puzzle Charts', character Characters', card production's (Board), asset and kind "
                             "Assets' (which also shows a scene's or character's assets), conversation, node and var Story's.")
        core.events.publish("agent.show", "agent", module=mod, target=target,
                            **({"act": act} if act is not None else {}), **({"states": states} if states else {}))
        return {"shown": mod, "target": target, **({"act": act} if act is not None else {}), **({"states": states} if states else {})}

    def search(a: dict) -> dict:
        """Every scene, way, chart, step, character and state whose name, id or text has the words."""
        if core.project is None:
            raise NoProject()
        q = " ".join(str(a.get("query") or "").lower().split())
        if len(q) < 2:
            raise ValueError("Search for at least two letters.")
        words = q.split()
        limit = max(1, min(500, int(a.get("limit") or 50)))
        hits: list[dict] = []

        def hit(kind, text, **ref):
            low = text.lower()
            if all(w in low for w in words):
                i = low.find(words[0])
                hits.append({"kind": kind, **ref, "text": text[max(0, i - 40):i + 80].strip()})
        cat = core.optional("world.catalog") or {}
        for h in cat.get("hierarchy") or []:
            hit("scene", f"{h['name']} ({h['id']})", scene=h["id"], act=h["act"])
        for s in core.optional("world.scene_notes") or []:
            hit("scene notes", s["notes"], scene=s["id"])
        for g in cat.get("groups") or []:
            for sid, nm in g["states"]:
                hit("state", f"{nm} ({sid}), {g['name']}", state=sid, group=g["id"])
        for aid, nm in cat.get("acts") or []:
            hit("act", f"Act {aid} {nm}", act=aid)
        for c in (core.optional("puzzles.charts") or {}).get("charts", []):
            hit("chart", f"{c['name']} ({c['id']})", chart=c["id"])
            for n in c["nodes"]:
                hit("step", " ".join(x for x in (n.get("title"), n.get("gid"), n.get("id")) if x), chart=c["id"], step=n["id"])
        for c in core.optional("dialogue.conversations") or []:
            hit("conversation", f"{c['name']} ({c['id']})", conversation=c["id"])
        for x in core.optional("dialogue.texts") or []:
            hit("line", f"{x['who'] + ': ' if x['who'] else ''}{x['text']}", conversation=x["conv"], node=x["node"])
        for v in (core.optional("state.registry") or {}).get("vars", []):
            hit("game state", " ".join(x for x in (v["id"], v.get("name"), v.get("notes")) if x), var=v["id"], var_kind=v["kind"])
        for c in (core.optional("characters.cast") or {}).get("characters", []):
            hit("character", " ".join(x for x in (c["name"], c["id"], c.get("role"), c.get("logline"), " ".join(c.get("tags") or [])) if x),
                character=c["id"])
        for x in _assets(core):
            hit("asset", " ".join(v for v in (x["path"], " ".join(x["tags"]), x["notes"], x["author"]) if v), asset=x["key"])
        for c in core.optional("production.cards") or []:
            hit("card", f"{c['title']} {c['text']}", card=c["id"], **({"archived": True} if c["archived"] else {"column": c["column"]}))
        return {"query": q, "hits": hits[:limit], "total": len(hits), **({"more": len(hits) - limit} if len(hits) > limit else {})}

    S = {"type": "string"}
    return titled([
        Tool("cassetto_project", "The open Cassetto project: its name and folder, what each module holds, the linked "
             "game (the connector reading it, what it read and couldn't, whether it can build and run the game's test), "
             "what the person has on screen, and how the project's parts fit together. Call it first.",
             schema(), project, read_only=True),
        Tool("cassetto_on_screen", "What the person is looking at now: the module, the act and states on screen, and the "
             "scene, chart or character picked.", schema(), on_screen, read_only=True),
        Tool("cassetto_show", "Shows the person something in Cassetto: a scene, an area or a way ({from, to}) in Plastico, "
             "a chart (and a step in it, or a character's steps highlighted with `who`) in Puzzle Charts, a character's "
             "sheet in Characters, an asset (its key) or a kind of assets, or a scene's or character's assets, in Assets, a "
             "card in Board (module production), a conversation (and a node in it) or an id of the game state (var) in Story; "
             "act and states ({group: state}) put every module in that act and those states. "
             "What isn't in the project is refused, not shown.",
             schema({"module": {"type": "string", "enum": list(MODULE_IDS)}, "scene": S, "area": S,
                     "way": {"type": "object", "description": "{from: scene id, to: scene id}"}, "chart": S, "step": S,
                     "character": S, "who": S, "asset": S, "kind": S, "card": S, "conversation": S, "node": S, "var": S,
                     "act": S, "states": {"type": "object"}}, ("module",)), show, read_only=True),
        Tool("cassetto_search", "Searches the whole project: scenes (names, ids, notes), acts, states, charts, puzzle steps "
             "(titles, game ids), characters (names, roles, loglines, tags), assets (paths, tags, notes, authors), the board's "
             "cards, conversations and their lines and options, the game state's ids (names, notes). Every word must be there.",
             schema({"query": S, "limit": {"type": "integer"}}, ("query",)), search, read_only=True),
    ], {"cassetto_project": ("Read the project", ""), "cassetto_on_screen": ("Checked where you are", ""),
        "cassetto_show": ("Showed you", ""), "cassetto_search": ("Searched the project", "query")})
