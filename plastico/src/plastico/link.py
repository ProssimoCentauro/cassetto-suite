"""A world and the game it is linked to, whatever the engine: which connector reads it, what it found, what it
can do with it (capabilities), and keeping the plan in step with it (refresh).

The world says where the game is (`godot`, the folder: the name is from before other engines) and how to read it
(`link`: {connector: "" = the best detected one, smoke_test: a res:// test scene, mapping: godot-custom's settings}).
Everything here is engine-neutral; what a game's files mean is its connector's business (plastico.connectors).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import connectors, store
from .connectors.godot_files import fingerprint, godot_command, project_files

_cache: dict = {}
_lock = threading.Lock()
FRESH_S = 2.0        # a read this recent is used again without even looking at the files' times


def settings_of(world: dict) -> dict:
    lk = world.get("link") if isinstance(world.get("link"), dict) else {}
    return {"connector": lk.get("connector") or "", "smoke_test": lk.get("smoke_test") or "",
            "mapping": lk.get("mapping") or {}, "people": [p["id"] for p in world.get("people") or []]}


def game_path(world: dict) -> str:
    return str(world.get("godot") or "")


def read(world: dict, fresh: bool = False) -> dict:
    """{game: the scan or None, error: why there is none, connector: its info, choice: how it was chosen}.
    Never raises: a game that can't be read is an error to show, not a failure. Read again only when one of the
    game's files changes (or `fresh`)."""
    path = game_path(world)
    out = {"game": None, "error": "", "connector": None, "choice": None, "path": path}
    if not path:
        out["error"] = "This world isn't linked to a game."
        return out
    p = Path(path).expanduser()
    if not p.is_dir():
        out["error"] = f"The linked game isn't at {path} any more."
        return out
    st = settings_of(world)
    con, choice = connectors.choose(p, st)
    out["choice"] = choice
    if con is None:
        out["error"] = f"{path} isn't a game Cassetto can read: {choice['note']}"
        return out
    out["connector"] = con.info()
    key = (str(p.resolve()), con.id, json.dumps({k: st[k] for k in ("smoke_test", "mapping", "people")}, sort_keys=True))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and not fresh and now - hit["at"] < FRESH_S:
        out["game"] = hit["game"]
        return out
    try:
        files = project_files(p, suffixes=(".tscn", ".gd", ".tres", ".cfg", ".json", ".godot"))
        stamp = fingerprint(files + [p / "project.godot"])
        if hit and not fresh and hit["stamp"] == stamp:
            hit["at"] = now
            out["game"] = hit["game"]
            return out
        game = con.scan(p, st)
    except Exception as e:  # noqa: BLE001 - shown in the app and to agents
        out["error"] = f"{con.name} couldn't read the game: {type(e).__name__}: {e}"
        return out
    with _lock:
        _cache[key] = {"at": now, "stamp": stamp, "game": game}
        if len(_cache) > 16:
            _cache.pop(next(iter(_cache)))
    out["game"] = game
    return out


def capabilities(world: dict, r: dict | None = None) -> dict:
    """What Cassetto can do with the linked game, computed from what was actually read."""
    r = r or read(world)
    g = r["game"]
    out = {"linked": bool(game_path(world)), "path": game_path(world), "connector": r["connector"],
           "chosen_by": (r["choice"] or {}).get("chosen_by", ""), "detected": (r["choice"] or {}).get("detected", []),
           "note": (r["choice"] or {}).get("note", ""), "error": r["error"], "problem": r["error"],
           "found": g is not None, "name": (g or {}).get("name", ""), "editor_open": bool((g or {}).get("editor_open"))}
    if g is None:
        out["read"] = {"level": "none", "why": r["error"]}
        out["build"] = {"on": False, "reason": r["error"] or "No game is linked."}
        out["smoke"] = {"on": False, "reason": r["error"] or "No game is linked."}
        out["pictures"] = {"on": False}
        out["puzzle_ids"] = {"on": False, "reason": r["error"] or "No game is linked."}
        return out
    con = connectors.get(g["connector"])
    st = settings_of(world)
    scenes = [s for s in g["scenes"].values() if s.get("exists")]
    exits = [e for e in g["exits"] if e.get("to")]
    level = "none" if not scenes else "partial" if g.get("partial") else "full"
    out["read"] = {"level": level, "scenes": len(scenes), "exits": sum(1 for e in exits if e["via"] != "script"),
                   "passages": sum(1 for e in exits if e["via"] == "script"),
                   "characters": len(g.get("characters") or {}), "states": len(g.get("phases") or []),
                   "unread": list(g.get("unread") or [])[:50], "unread_count": len(g.get("unread") or []),
                   "problems": len(g.get("problems") or [])}
    if not scenes:
        out["read"]["why"] = "The connector found no scenes in the game."
    on, why = con.build_check(Path(g["project"]), g, st) if con else (False, "no connector")
    out["build"] = {"on": on, "reason": why, "ops": list(con.builds) if con else []}
    if on and g.get("editor_open"):
        out["build"]["note"] = "The game's editor has it open now: close it before building."
    scene = con.smoke_scene(Path(g["project"]), g, st) if con else ""
    cmd = godot_command()
    if not scene:
        out["smoke"] = {"on": False, "reason": "No test scene is set for this game (the link settings' smoke_test)."}
    elif not cmd:
        out["smoke"] = {"on": False, "scene": scene, "reason": "No godot command was found on this computer (set CASSETTO_GODOT)."}
    else:
        out["smoke"] = {"on": True, "scene": scene, "command": " ".join(cmd)}
    out["pictures"] = {"on": bool(con and con.pictures(g))}
    items, flags = g.get("items") or [], g.get("flags") or []
    out["puzzle_ids"] = {"on": bool(items or flags), "items": len(items), "flags": len(flags),
                         **({} if items or flags else {"reason": f"{con.name if con else 'The connector'} lists no items or flags for this game."})}
    return out


def refresh(wid: str, root: Path | None = None, fresh: bool = True) -> dict:
    """Reads the game and brings into the plan what it has and the plan lacks (reconcile), saving if that changed
    anything. {changed, log: [what changed, in words], error, capabilities}."""
    w = store.load(wid, root)
    r = read(w, fresh=fresh)
    log: list[str] = []
    changed = False
    if r["game"] is not None:
        changed = store.reconcile(w, r["game"], log)
        if changed:
            store.save(w, root=root)
    return {"changed": changed, "log": log, "error": r["error"], "capabilities": capabilities(w, r), "read": r}


def relink(wid: str, before: dict, root: Path | None = None, used: set | frozenset = frozenset()) -> dict:
    """The link changed (game, connector or mapping): what the old read brought in and the new one doesn't
    leaves the plan (store.forget_old_read), then the new read comes in (reconcile). Like refresh's answer."""
    old = read(before)["game"] if game_path(before) else None
    w = store.load(wid, root)
    r = read(w, fresh=True)
    log: list[str] = []
    changed = store.forget_old_read(w, old, r["game"], used, log)
    if r["game"] is not None:
        changed = store.reconcile(w, r["game"], log) or changed
    if changed:
        store.save(w, root=root)
    return {"changed": changed, "log": log, "error": r["error"], "capabilities": capabilities(w, r), "read": r}


def items_and_flags(world: dict) -> dict:
    r = read(world)
    g = r["game"]
    if g is None:
        return {"items": [], "flags": [], "error": r["error"]}
    return {"items": g.get("items") or [], "flags": g.get("flags") or [], "connector": g["connector"],
            **({} if g.get("items") or g.get("flags") else {"note": f"{g['connector_name']} lists no items or flags for this game."})}
