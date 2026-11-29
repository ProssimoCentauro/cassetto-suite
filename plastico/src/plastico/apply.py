"""Building the plan into a game, whatever connector knows how: what differs between the plan and the game
(`diff`, then `plan`: what the game's connector can build and what stays a plan only), the build itself
(`build`), and the backups that make every build undoable (`Backup`, `undo_last`). Nothing is written while
the game's editor has it open.

Every build first copies each file it will touch into backups/<world>/<time>/ (a deleted scene's folder is
moved there whole), with a manifest, so `undo_last` can put everything back as long as nobody has changed
those files since. A build that changed nothing leaves no backup, so it never hides the last real one.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

from . import BACKUPS
from .connectors.godot_files import editor_open
from .connectors.scenerouter import BuildError, STAND_IN_NOTE  # noqa: F401 (BuildError is the build layer's error)

ORDER = {"create_scene": 0, "add_exit": 1, "remove_exit": 2, "delete_scene": 3}


def _connector(game: dict | None, connector=None):
    if connector is not None:
        return connector
    from . import connectors
    return connectors.get((game or {}).get("connector") or "scenerouter")


# --- what differs between the plan and the game ---

def diff(world: dict, game: dict | None) -> list[dict]:
    """The changes that would make the game match the plan, in no connector's words: scenes to make, exits to
    add and remove, scenes to delete; ways made in code ("manual": only a person can change them)."""
    if not game:
        return []
    gs = {k: v for k, v in game["scenes"].items() if v.get("exists")}
    scenes = {s["id"]: s for s in world["scenes"]}
    names = {s["id"]: s["name"] for s in world["scenes"]}
    out: list[dict] = []
    creating = set()
    for s in world["scenes"]:
        if s.get("delete") or s["id"] in gs:
            continue
        creating.add(s["id"])
        out.append({"id": f"scene+{s['id']}", "op": "create_scene", "scene": s["id"], "name": s["name"],
                    "kind": s["kind"], "ready": s["status"] == "ready",
                    "text": f"Make {s['name']} in the game", "files": []})
    by_pair: dict[tuple[str, str], list[dict]] = {}
    for e in game["exits"]:
        if e["to"]:
            by_pair.setdefault((e["from"], e["to"]), []).append(e)
    for l in world["links"]:
        pair = (l["from"], l["to"])
        a, b = names.get(l["from"], l["from"]), names.get(l["to"], l["to"])
        exits = by_pair.get(pair, [])
        if l.get("delete"):
            for e in exits:
                if e["via"] == "exit":
                    out.append({"id": f"exit-{l['from']}:{e['node']}", "op": "remove_exit", "scene": l["from"], "to": l["to"],
                                "node": e["node"], "hotspot": e.get("hotspot", ""), "ready": True, "mode": "remove",
                                "text": f"Remove the way from {a} to {b} ({e.get('name') or e['node']})", "files": []})
                else:
                    where = f"{e['file']}, line {e['line']}" if e.get("file") else e.get("node") or "the game"
                    out.append({"id": f"script-{l['from']}:{e.get('file') or e.get('node')}:{e.get('line', 0)}", "op": "manual",
                                "scene": l["from"], "to": l["to"], "ready": False,
                                "text": f"The way from {a} to {b} is made in code ({where}): change it there, by hand or with an agent",
                                "files": [e["file"]] if e.get("file") else []})
            continue
        if exits or scenes.get(l["from"], {}).get("delete") or scenes.get(l["to"], {}).get("delete"):
            continue
        blocked = [x for x in pair if x not in gs and x not in creating]
        item = {"id": f"exit+{l['from']}>{l['to']}", "op": "add_exit", "scene": l["from"], "to": l["to"],
                "to_name": b, "via": l.get("via", ""), "ready": l["status"] == "ready",
                "text": f"Add a way from {a} to {b}", "files": []}
        if blocked:
            item["blocked"] = f"needs {', '.join(names.get(x, x) for x in blocked)} in the game first"
        out.append(item)
    for s in world["scenes"]:
        if s.get("delete") and s["id"] in gs:
            into = sorted({e["from"] for e in game["exits"] if e["to"] == s["id"] and e["from"] != s["id"] and e["via"] == "exit"})
            c = {"id": f"scene-{s['id']}", "op": "delete_scene", "scene": s["id"], "name": s["name"], "ready": True,
                 "mode": "remove", "into": into, "text": f"Delete {s['name']} from the game", "files": []}
            if s["id"] == game.get("start"):
                c["ready"] = False
                c["blocked"] = "it is where the game starts: make another scene the start first"
            out.append(c)
    return out


def plan_only(world: dict, game: dict | None, connector) -> list[dict]:
    """What the plan says that no build will make (the connector has no way to): locks, the states a way or a
    scene is open in, and the changes of a kind the connector can't build. Each says why."""
    names = {s["id"]: s["name"] for s in world["scenes"]}
    who = connector.name if connector else "No connector"
    out = []
    for l in world["links"]:
        if l.get("delete"):
            continue
        a, b = names.get(l["from"], l["from"]), names.get(l["to"], l["to"])
        if isinstance(l.get("lock"), dict) and l["lock"].get("needs"):
            out.append({"id": f"lock:{l['from']}>{l['to']}", "op": "lock", "scene": l["from"], "to": l["to"],
                        "text": f"The way from {a} to {b} is locked until the player has {l['lock']['needs']} "
                                f"({l['lock'].get('type', 'item')})",
                        "reason": f"{who} doesn't build locks: make it in the game (the exit's condition)."})
        if l.get("open"):
            out.append({"id": f"open:{l['from']}>{l['to']}", "op": "way_open", "scene": l["from"], "to": l["to"],
                        "text": f"The way from {a} to {b} is only open in {', '.join(l['open'])}",
                        "reason": f"{who} doesn't build when ways are open: make it in the game."})
    for s in world["scenes"]:
        if s.get("open") and not s.get("delete"):
            out.append({"id": f"open:{s['id']}", "op": "scene_open", "scene": s["id"],
                        "text": f"{s['name']} is only open in {', '.join(s['open'])}",
                        "reason": f"{who} doesn't build when scenes are open: make it in the game."})
    return out


def plan(world: dict, game: dict | None, connector=None, settings: dict | None = None) -> dict:
    """{changes: what the connector can build (each with `blocked` when it can't yet), plan_only: the rest with
    the reason, build: {on, reason}}."""
    settings = settings or {}
    if not game:
        return {"changes": [], "plan_only": [], "build": {"on": False, "reason": "No game is linked."}}
    con = _connector(game, connector)
    on, why = con.build_check(Path(game["project"]), game, settings) if con else (False, "No connector reads this game.")
    changes, rest = [], plan_only(world, game, con)
    for c in diff(world, game):
        if c["op"] != "manual" and (not con or c["op"] not in con.builds):
            ro = con.read_only_why if con else ""
            rest.append({**c, "reason": (f"{con.name} can't {c['op'].replace('_', ' ')}s: {ro[:1].lower() + ro[1:]}" if con
                                         else "No connector reads this game.")})
            continue
        c = con.describe(c, world, game, settings) if con else c
        if c["op"] != "manual" and not on and not c.get("blocked"):
            c["blocked"] = why[:1].lower() + why[1:].rstrip(".") if why else "building is off for this game"
        changes.append(c)
    return {"changes": changes, "plan_only": rest, "build": {"on": on, "reason": why}}


def plan_changes(world: dict, game: dict | None, connector=None, settings: dict | None = None) -> list[dict]:
    """The changes the game's connector can build (see plan)."""
    return plan(world, game, connector, settings)["changes"]


# --- backups ---

class Backup:
    """`root`: the folder that keeps the backups (default BACKUPS, the project's backups/ in Cassetto)."""
    def __init__(self, project: Path, world_id: str, root: Path | None = None):
        self.project = Path(project).resolve()
        self.dir = Path(root or BACKUPS) / world_id / time.strftime("%Y%m%d-%H%M%S")
        k = 2
        while self.dir.exists():
            self.dir = self.dir.with_name(self.dir.name.split("~")[0] + f"~{k}")
            k += 1
        (self.dir / "files").mkdir(parents=True)
        self.entries: list[dict] = []
        self._seen: set[str] = set()

    def rel(self, p: Path) -> str:
        p = Path(p).resolve()
        if not p.is_relative_to(self.project):
            raise BuildError(f"{p} is outside the project")
        return str(p.relative_to(self.project))

    def touch(self, p: Path) -> None:
        """Call before writing or creating `p`."""
        rel = self.rel(p)
        if rel in self._seen:
            return
        self._seen.add(rel)
        if Path(p).exists():
            dst = self.dir / "files" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            self.entries.append({"path": rel, "kind": "file", "existed": True})
        else:
            self.entries.append({"path": rel, "kind": "file", "existed": False})

    def move_dir(self, d: Path) -> None:
        rel = self.rel(d)
        dst = self.dir / "files" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(d), str(dst))
        self.entries.append({"path": rel, "kind": "dir", "existed": True})
        self._seen.add(rel)

    def changed(self) -> bool:
        """Whether the build touched anything: a file written or made, a folder moved."""
        for e in self.entries:
            p = self.project / e["path"]
            if e["kind"] == "dir":
                return True
            if not e["existed"]:          # made by the build: a change only if it is there now
                if p.exists():
                    return True
                continue
            src = self.dir / "files" / e["path"]
            if not p.is_file() or _hash(p) != _hash(src):
                return True
        return False

    def finish(self, report: dict) -> bool:
        """Records the build (the manifest that undo reads) if it changed anything; otherwise removes the empty
        backup, so the last real build stays the one to undo. True if recorded."""
        if not self.changed():
            shutil.rmtree(self.dir, ignore_errors=True)
            parent = self.dir.parent
            if parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
            return False
        after = {}
        for e in self.entries:
            p = self.project / e["path"]
            if e["kind"] == "file" and p.is_file():
                after[e["path"]] = _hash(p)
        manifest = {"project": str(self.project), "time": int(time.time() * 1000), "entries": self.entries,
                    "after": after, "report": report}
        (self.dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        return True


def _hash(p: Path) -> str:
    return hashlib.sha1(Path(p).read_bytes()).hexdigest()


def last_backup(world_id: str, root: Path | None = None) -> dict | None:
    d = Path(root or BACKUPS) / world_id
    if not d.is_dir():
        return None
    for b in sorted(d.iterdir(), reverse=True):
        m = b / "manifest.json"
        if m.exists() and not (b / "undone").exists():
            data = json.loads(m.read_text(encoding="utf-8"))
            data["dir"] = str(b)
            return data
    return None


def undo_last(world_id: str, root: Path | None = None) -> dict:
    b = last_backup(world_id, root)
    if b is None:
        raise BuildError("There is no build to undo.")
    project = Path(b["project"])
    if not project.is_dir():
        raise BuildError(f"The game of that build isn't at {project} any more: nothing undone.")
    if editor_open(project):
        raise BuildError("The game's editor has it open: close it first, then undo.")
    changed = [rel for rel, h in b["after"].items()
               if (project / rel).is_file() and _hash(project / rel) != h]
    if changed:
        raise BuildError("These files changed after the build, so undoing it would lose that work: "
                         + ", ".join(changed) + ". Use version control to go back instead.")
    src = Path(b["dir"]) / "files"
    restored = []
    for e in reversed(b["entries"]):
        p = project / e["path"]
        if e["kind"] == "dir":
            if p.exists():
                raise BuildError(f"{e['path']} exists again: not overwriting it.")
            shutil.move(str(src / e["path"]), str(p))
        elif e["existed"]:
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / e["path"], p)
        else:
            # the file, and what the editor made for it since (Godot's script uids, import settings)
            for q in (p, p.with_name(p.name + ".uid"), p.with_name(p.name + ".import")):
                if q.exists():
                    q.unlink()
            parent = p.parent      # the folders it was made in, if nothing else is in them now
            while parent != project and parent.is_relative_to(project) and parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
        restored.append(e["path"])
    (Path(b["dir"]) / "undone").write_text(str(int(time.time())), encoding="utf-8")
    return {"restored": restored, "build": b["report"]}


# --- building ---

def build(project: Path, world: dict, game: dict, chosen: list[str], modes: dict[str, str], connector=None,
          settings: dict | None = None) -> dict:
    """Applies the chosen changes (ids from plan) through the game's connector. Returns a report; a build that
    fails half way still records what it changed (so it can be undone) and then raises."""
    settings = settings or {}
    project = Path(project).resolve()
    con = _connector(game, connector)
    if con is None or not con.builds:
        raise BuildError(f"{con.name if con else 'No connector'} only reads this game: it can't build into it. "
                         + (con.read_only_why if con else ""))
    on, why = con.build_check(project, game, settings)
    if not on:
        raise BuildError(f"Building is off for this game: {why}")
    if editor_open(project):
        raise BuildError("The game's editor has it open. Close it (editor and game), then build again: "
                         "it would otherwise write its own copy of these files over the changes.")
    changes = {c["id"]: c for c in plan(world, game, con, settings)["changes"]}
    unknown = [i for i in chosen if i not in changes]
    if unknown:
        raise BuildError("These aren't changes the build can make now (world_pending_build lists them): " + ", ".join(unknown))
    todo = [changes[i] for i in chosen]
    bad = [c for c in todo if c.get("blocked") or c["op"] == "manual"]
    if bad:
        raise BuildError("These can't be built: " + "; ".join(c["text"] + (f" ({c['blocked']})" if c.get("blocked") else "") for c in bad))
    if not todo:
        raise BuildError("Nothing chosen to build.")
    todo.sort(key=lambda c: ORDER.get(c["op"], 9))
    bk = Backup(project, world["id"])
    report = {"done": [], "files": [], "references": [], "time": int(time.time() * 1000), "connector": con.id}
    slots: dict[str, int] = {}
    try:
        for c in todo:
            if c["op"] == "create_scene":
                files = con.create_scene(project, c, game, bk, settings)
                game["scenes"][c["scene"]] = {"exists": True, "kind": c["kind"], "file": str(project / c["made"])}
            elif c["op"] == "add_exit":
                slot = slots.get(c["scene"], 0)
                slots[c["scene"]] = slot + 1
                files = con.add_exit(project, c, game, slot, bk, settings)
            elif c["op"] == "remove_exit":
                files = con.remove_exit(project, c, game, modes.get(c["id"], "remove"), bk, settings)
            elif c["op"] == "delete_scene":
                files, refs = con.delete_scene(project, c, game, modes.get(c["id"], "remove"), bk, settings)
                report["references"] += [dict(r, scene=c["scene"]) for r in refs]
            else:
                continue
            report["done"].append(c["text"])
            report["files"] += files
    except BuildError as e:
        report["failed"] = str(e)
        raise
    finally:
        report["files"] = sorted(set(report["files"]))
        report["recorded"] = bk.finish(report)
    report["backup"] = str(bk.dir) if report["recorded"] else ""
    return report
