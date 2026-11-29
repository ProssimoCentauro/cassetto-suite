"""Puzzle Charts as a Cassetto module.

The page is the same one that runs as a claude.ai artifact (puzzle-charts/index.html). There it saves
through the artifact's database; here a small stand-in for that database (puzzle-charts/cassetto-db.js)
saves through this module into the project. The page doesn't know the difference.

Data:   <project>/puzzles/charts/<id>.json   one chart: its steps (nodes) and links (edges), as the page
                                             writes them ("v": 2: `states`, the states of its act it is
                                             active in, none = every state; a version 1 chart has none)
        <project>/puzzles/.trash/<time>/      deleted charts (nothing is deleted for good)
Offers: puzzles.charts        the charts, in the shape Plastico reads (steps per scene, keys for locks)
        puzzles.rename_scene  a scene got a new id in the world: move the steps that were there
        puzzles.rename_person a character got a new id: the steps with them follow
        puzzles.references    steps that point at scenes or people the world doesn't have
Uses:   world.catalog         the scene and people lists for the page's pickers (its meta/world document)
Tools:  chart_* for AI agents (see tools()): list, read, make, edit, check and delete charts
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from pathlib import Path

from ..core.modules import Interface, Module, Tool, schema, titled, with_agent_panel
from ..core.project import ProjectError
from ..paths import PUZZLES_WEB

CHART_VERSION = 2
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_CHART = 4 * 1024 * 1024
NODE_KEYS = ("id", "kind", "title", "scene", "who", "when", "gid", "status")

# The artifact page loads these from CDNs; the desktop app has its own copies (works offline).
PAGE_ASSETS = [
    ('<script src="https://cdn.jsdelivr.net/npm/elkjs@0.9.3/lib/elk.bundled.js"></script>',
     '<script src="vendor/elk.bundled.js"></script>'),
    ('<script src="https://cdnjs.cloudflare.com/ajax/libs/dagre/0.8.5/dagre.min.js"></script>',
     '<script src="vendor/dagre.min.js"></script>'),
    ('<link rel="preconnect" href="https://fonts.googleapis.com">\n', ''),
    ('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n', ''),
]
FONTS_RE = re.compile(r'<link rel="stylesheet" href="https://fonts\.googleapis\.com/[^"]*">')
BRIDGE = '<script src="/shared/theme.js"></script>\n<script src="/shared/keys.js"></script>\n<script src="/shared/cassetto-bridge.js"></script>\n<script src="cassetto-db.js"></script>\n'


def new_id() -> str:
    return "c" + secrets.token_hex(8)


def _str(v, n=4000) -> str:
    return v[:n] if isinstance(v, str) else ""


def chart_from(d: dict) -> dict | None:
    """One chart from any of the shapes charts travel in, or None:
    - the page's own document ({name, act, nodes, edges, ...}), maybe wrapped in {"data": ...};
    - the page's "Copy as JSON" ({chart, act, steps: [{..., game_id, needs}]});
    - Plastico's synced copy (a chart in {"charts": [...]}: nodes without positions)."""
    if not isinstance(d, dict):
        return None
    if isinstance(d.get("data"), dict) and isinstance(d["data"].get("nodes"), list):
        d = {**d["data"], "id": d.get("id") or d["data"].get("id")}
    if isinstance(d.get("steps"), list):
        nodes, edges = [], []
        for s in d["steps"]:
            if not isinstance(s, dict) or not isinstance(s.get("id"), str):
                continue
            nodes.append({"id": s["id"], "kind": s.get("kind", "action"), "title": _str(s.get("title")), "scene": _str(s.get("scene")),
                          "who": _str(s.get("who")), "when": _str(s.get("when")), "gid": _str(s.get("game_id") or s.get("gid")),
                          "status": _str(s.get("status")) or "idea", "notes": _str(s.get("notes")), "x": 0, "y": 0})
            for p in s.get("needs") or []:
                if isinstance(p, str):
                    edges.append({"from": p, "to": s["id"]})
        return {"v": CHART_VERSION, "name": _str(d.get("chart")) or "Imported chart", "act": d.get("act", 1),
                "notes": _str(d.get("notes")), "nodes": nodes, "edges": edges, "auto": True}
    if isinstance(d.get("nodes"), list):
        positioned = any(isinstance(n, dict) and ("x" in n or "y" in n) for n in d["nodes"])
        out = {k: d[k] for k in ("name", "act", "states", "notes", "nodes", "edges", "auto", "createdAt", "updatedAt") if k in d}
        out["v"] = CHART_VERSION
        out.setdefault("edges", [])
        out["edges"] = [e for e in out["edges"] if isinstance(e, dict)]
        if not positioned:
            out["auto"] = True
        if isinstance(d.get("id"), str):
            out["_id"] = d["id"]
        return out
    return None


def chart_states(d: dict) -> list[str]:
    """The states of its act a chart is active in ([]: every state)."""
    return [s for s in d.get("states") or [] if isinstance(s, str) and s] if isinstance(d.get("states"), list) else []


def step_count(nodes) -> int:
    """The steps of a chart as every view counts them: its nodes but the end goals and the scene setups
    (the same rule as analyze() on the Puzzle Charts page)."""
    return sum(1 for n in nodes or [] if isinstance(n, dict) and n.get("kind") not in ("goal", "setup"))


def deadlocks(nodes, edges) -> int:
    """How many groups of steps need each other so none can be done first: the loops of two steps or more,
    as analyze() on the Puzzle Charts page counts them (its "Deadlock" errors)."""
    ids = [n.get("id") for n in nodes or [] if isinstance(n, dict) and n.get("id")]
    known = set(ids)
    nxt: dict = {i: [] for i in ids}
    prv: dict = {i: [] for i in ids}
    for e in edges or []:
        a, b = (e or {}).get("from"), (e or {}).get("to")
        if a in known and b in known:
            nxt[a].append(b)
            prv[b].append(a)
    # Kosaraju, without recursion: the finishing order on the graph, then the components on the reversed one
    seen, order = set(), []
    for root in ids:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(nxt[root]))]
        while stack:
            v, it = stack[-1]
            for w in it:
                if w not in seen:
                    seen.add(w)
                    stack.append((w, iter(nxt[w])))
                    break
            else:
                stack.pop()
                order.append(v)
    comp, n = set(), 0
    for root in reversed(order):
        if root in comp:
            continue
        size, todo = 0, [root]
        comp.add(root)
        while todo:
            v = todo.pop()
            size += 1
            for w in prv[v]:
                if w not in comp:
                    comp.add(w)
                    todo.append(w)
        n += size > 1
    return n


def charts_in(data) -> list[dict]:
    """Every chart found in a JSON value: one chart, a list, or {"charts": [...]}."""
    if isinstance(data, list):
        return [c for x in data for c in charts_in(x)]
    if isinstance(data, dict) and isinstance(data.get("charts"), list) and "nodes" not in data:
        return [c for x in data["charts"] for c in charts_in(x)]
    c = chart_from(data)
    return [c] if c else []


class PuzzlesModule(Module):
    id = "puzzles"
    title = "Puzzle Charts"
    data_version = 2      # 2: charts say the states they are active in (a version 1 chart reads as active in every state)
    web_dir = PUZZLES_WEB
    api_prefixes = ("puzzles",)

    @property
    def dir(self) -> Path:
        d = self.ctx.data_dir / "charts"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # --- storage ---
    def _file(self, cid: str) -> Path:
        if not ID_RE.match(cid or ""):
            raise ValueError(f"bad chart id {cid!r}")
        return self.dir / f"{cid}.json"

    def _read(self, f: Path) -> dict | None:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return d if isinstance(d, dict) else None

    def docs(self) -> list[tuple[str, dict]]:
        out = []
        for f in sorted(self.dir.glob("*.json")):
            d = self._read(f)
            if d is None or int(d.get("v", 1)) > CHART_VERSION:
                continue    # a damaged chart, or one from a newer Cassetto: left on disk, not shown
            out.append((f.stem, d))
        return out

    def problems(self) -> list[str]:
        out = []
        for f in sorted(self.dir.glob("*.json")):
            d = self._read(f)
            if d is None:
                out.append(f"{f.name} can't be read: it isn't shown. Fix or remove it.")
            elif int(d.get("v", 1)) > CHART_VERSION:
                out.append(f"{f.name} was saved by a newer Cassetto: it isn't shown.")
        return out

    def write(self, cid: str, doc: dict) -> None:
        if not isinstance(doc, dict) or not isinstance(doc.get("nodes"), list) or not isinstance(doc.get("edges", []), list):
            raise ValueError("a chart needs nodes and edges")
        doc = {**doc, "v": CHART_VERSION}
        doc.pop("_id", None)
        raw = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
        if len(raw) > MAX_CHART:
            raise ValueError("that chart is too big to save")
        f = self._file(cid)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(raw, encoding="utf-8")
        tmp.replace(f)

    def remove(self, cid: str) -> None:
        f = self._file(cid)
        if f.exists():
            trash = self.ctx.data_dir / ".trash" / time.strftime("%Y%m%d-%H%M%S")
            trash.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(trash / f.name))

    def import_charts(self, data) -> list[str]:
        found = charts_in(data)
        if not found:
            raise ValueError("No puzzle charts in that: expected the JSON the Puzzle Charts page copies, or chart documents.")
        have = {cid for cid, _ in self.docs()}
        ids = []
        now = int(time.time() * 1000)
        for c in found:
            cid = c.get("_id") if isinstance(c.get("_id"), str) and ID_RE.match(c["_id"]) and c["_id"] not in have else new_id()
            c.setdefault("createdAt", now)
            c["updatedAt"] = now
            c["rev"] = "import:" + secrets.token_hex(3)
            self.write(cid, c)
            have.add(cid)
            ids.append(cid)
        return ids

    # --- lifecycle ---
    def seed(self, source: dict) -> None:
        f = source.get("charts_file")
        if f:
            try:
                data = json.loads(Path(f).expanduser().read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise ProjectError(f"Couldn't read the puzzle charts in {f}: {e}") from e
            self.import_charts(data)

    # --- what the others get ---
    def charts(self) -> dict:
        """The contract Plastico has always read (worlds/<id>.charts.json), now live."""
        out = []
        for cid, d in self.docs():
            nodes = [{k: (n.get(k) or "") for k in NODE_KEYS} for n in d.get("nodes", []) if isinstance(n, dict)]
            edges = [{"from": e.get("from"), "to": e.get("to")} for e in d.get("edges", []) if isinstance(e, dict)]
            out.append({"id": cid, "name": d.get("name") or "Untitled chart", "act": d.get("act", 1), "states": chart_states(d),
                        "nodes": nodes, "edges": edges, "updated": d.get("updatedAt", 0), "steps": step_count(nodes),
                        "deadlocks": deadlocks(nodes, edges)})
        out.sort(key=lambda c: (c["act"] if isinstance(c["act"], int) else 99, c["name"].lower()))
        return {"synced": int(time.time() * 1000), "source": "cassetto", "live": True, "charts": out}

    def create_chart(self, name: str = "", act=1) -> str:
        """A new chart with just its end goal, as the page's New chart makes it, in that act. Returns its id."""
        cid = new_id()
        now = int(time.time() * 1000)
        try:
            act = max(1, min(99, int(act)))
        except (TypeError, ValueError):
            act = 1
        self.write(cid, {"name": (str(name).strip() or "Untitled chart")[:200], "act": act, "states": [], "notes": "", "auto": True,
                         "nodes": [{"id": "n" + secrets.token_hex(4), "kind": "goal", "title": "The end goal", "scene": "", "who": "",
                                    "when": "", "gid": "", "status": "idea", "notes": "", "x": 0, "y": 0}],
                         "edges": [], "createdAt": now, "updatedAt": now, "rev": "create:" + secrets.token_hex(3)})
        self.ctx.core.settle(self.id, chart=cid, created=True)
        return cid

    def set_act(self, cid: str, act) -> dict:
        """The chart goes to another act (the project tree's drag and drop). Returns {changed}."""
        try:
            act = int(act)
        except (TypeError, ValueError):
            raise ValueError(f"A chart's act is a number from 1 to 99, not {act!r}.") from None
        if not 1 <= act <= 99:
            raise ValueError(f"A chart's act is a number from 1 to 99, not {act}.")
        f = self._file(cid)
        d = self._read(f) if f.exists() else None
        if d is None or int(d.get("v", 1)) > CHART_VERSION:
            raise ValueError("That chart isn't in the project any more.")
        if d.get("act") == act:
            return {"changed": False}
        d["act"] = act
        d["states"] = []        # the old act's states mean nothing in the new one: active in every state
        d["updatedAt"] = int(time.time() * 1000)
        d["rev"] = "move:" + secrets.token_hex(3)
        self.write(cid, d)
        self.ctx.core.settle(self.id, chart=cid, reason="set_act")
        return {"changed": True}

    def set_states(self, cid: str, states) -> dict:
        """The states of its act the chart is active in ([]: every state). Returns {changed}."""
        if not isinstance(states, list) or not all(isinstance(s, str) and s for s in states):
            raise ValueError("A chart's states are a list of state ids.")
        states = list(dict.fromkeys(states))
        f = self._file(cid)
        d = self._read(f) if f.exists() else None
        if d is None or int(d.get("v", 1)) > CHART_VERSION:
            raise ValueError("That chart isn't in the project any more.")
        if chart_states(d) == states:
            return {"changed": False}
        d["states"] = states
        d["updatedAt"] = int(time.time() * 1000)
        d["rev"] = "states:" + secrets.token_hex(3)
        self.write(cid, d)
        self.ctx.core.settle(self.id, chart=cid, reason="set_states")
        return {"changed": True}

    def rename_scene(self, old: str, new: str) -> dict:
        return self._relink("scene", old, new, "rename_scene")

    def rename_person(self, old: str, new: str) -> dict:
        return self._relink("who", old, new, "rename_person")

    def _relink(self, field: str, old: str, new: str, reason: str) -> dict:
        """Every step whose `field` (scene or who) is `old` gets `new`."""
        if not old or not new or old == new:
            return {"steps": 0, "charts": 0}
        steps = charts = 0
        for cid, d in self.docs():
            n = 0
            for node in d.get("nodes", []):
                if isinstance(node, dict) and node.get(field) == old:
                    node[field] = new
                    n += 1
            if n:
                d["updatedAt"] = int(time.time() * 1000)
                d["rev"] = "rename:" + secrets.token_hex(3)
                self.write(cid, d)
                steps += n
                charts += 1
        if charts:
            self.ctx.core.settle(self.id, reason=reason, old=old, new=new)
        return {"steps": steps, "charts": charts}

    def add_to_world(self, kind: str, value: str, name: str = "", act: str = "") -> dict:
        """A step names a person or a scene the world doesn't have: add it to the world (through Plastico) and
        point every step that names it at the new one. kind is "person" or "scene"; `value` is what the
        steps say now; `name` is the name to give it (default: `value` without a trailing "(new)")."""
        if kind not in ("person", "scene") or not isinstance(value, str) or not value.strip():
            raise ValueError("Say what to add: a person or a scene, and the name the steps use.")
        nice = " ".join((name or re.sub(r"\s*\((new|nuovo|nuova)\)\s*$", "", value, flags=re.I)).split()) or value.strip()
        nice = nice[:1].upper() + nice[1:]
        if kind == "person":
            new = self.ctx.require("world.add_person", nice)
        else:
            if not act:
                act = next((str(d.get("act")) for _, d in self.docs() for n in d.get("nodes", [])
                            if isinstance(n, dict) and n.get("scene") == value), "")
            new = self.ctx.require("world.add_scene", nice, act)
        field = "who" if kind == "person" else "scene"
        if new == value:      # the steps already name it by the id it got: nothing to rewrite
            hits = [sum(1 for n in d.get("nodes", []) if isinstance(n, dict) and n.get(field) == value) for _, d in self.docs()]
            moved = {"steps": sum(hits), "charts": sum(1 for k in hits if k)}
        else:
            moved = self._relink(field, value, new, "add_to_world")
        placed = []
        if kind == "person":   # where the steps have them: that scene, in the step's state (none: always)
            cat = self.ctx.optional("world.catalog") or {}
            scenes = {s for s, _ in cat.get("scenes", [])}
            act_of = {s["id"]: s["act"] for s in cat.get("hierarchy", [])}
            states = {a: [sid for sid, _ in lst] for a, lst in (cat.get("states") or {}).items()}
            where: dict[str, set] = {}
            for _, d in self.docs():
                for n in d.get("nodes", []):
                    if isinstance(n, dict) and n.get("who") == new and n.get("scene") in scenes and n.get("kind") not in ("goal", "setup"):
                        phases = states.get(act_of.get(n["scene"]), [])
                        where.setdefault(n["scene"], set()).add(n["when"] if n.get("when") in phases else "any")
            for sid, phs in where.items():
                order = ["any"] if "any" in phs else [ph for ph in states.get(act_of.get(sid), []) if ph in phs]
                self.ctx.require("world.place_person", new, sid, None if order == ["any"] else order)
                placed.append({"scene": sid, "phases": order})
        return {"id": new, "name": nice, **moved, "placed": placed}

    def references(self) -> dict:
        cat = self.ctx.optional("world.catalog")
        out = {"world": bool(cat), "missing_scenes": [], "missing_people": [], "missing_charts": []}
        if not cat:
            return out
        have = {cid for cid, _ in self.docs()}
        for s in cat.get("hierarchy", []):     # charts put with a scene, then deleted
            for cid in s.get("charts", []):
                if cid not in have:
                    out["missing_charts"].append({"scene": s["id"], "scene_name": s["name"], "chart": cid})
        scenes = {s for s, _ in cat["scenes"]}
        people = {p for p, _ in cat["people"]} | {"player"}
        for cid, d in self.docs():
            for n in d.get("nodes", []):
                if not isinstance(n, dict):
                    continue
                ref = {"chart": cid, "chart_name": d.get("name") or "Untitled chart", "step": n.get("id"), "title": n.get("title") or "Untitled step"}
                if n.get("scene") and n["scene"] not in scenes:
                    out["missing_scenes"].append({**ref, "scene": n["scene"]})
                if n.get("who") and n["who"] not in people:
                    out["missing_people"].append({**ref, "who": n["who"]})
        return out

    def provides(self) -> list[Interface]:
        return [
            Interface("puzzles.charts", self.charts,
                      "() -> {charts: [{id, name, act, nodes: [{id, kind, title, scene, who, when, gid, status}], edges: [{from, to}]}]}"),
            Interface("puzzles.create_chart", self.create_chart,
                      "(name, act=1) -> id: a new chart with just its end goal, in that act."),
            Interface("puzzles.set_act", self.set_act,
                      "(chart id, act) -> {changed}: the chart goes to that act (1 to 99), active in every state of it."),
            Interface("puzzles.set_states", self.set_states,
                      "(chart id, [state ids]) -> {changed}: the states of its act the chart is active in ([]: every state)."),
            Interface("puzzles.rename_scene", self.rename_scene,
                      "(old, new) -> {steps, charts}: the steps placed in scene `old` move to `new`."),
            Interface("puzzles.rename_person", self.rename_person,
                      "(old, new) -> {steps, charts}: the steps with character `old` (their Who) get `new`."),
            Interface("puzzles.add_to_world", self.add_to_world,
                      "(kind, value, name='', act='') -> {id, name, steps, charts}: adds the person or scene that steps name "
                      "but the world lacks (through Plastico), and points those steps at it."),
            Interface("puzzles.references", self.references,
                      "() -> {missing_scenes, missing_people, missing_charts}: steps whose scene or person the world lacks, "
                      "and charts put with a scene that the project no longer has."),
        ]

    # --- tools for AI agents ---
    STEP_KINDS = ("setup", "subgoal", "goal", "action", "item", "combo", "phase")
    STEP_FIELDS = ("kind", "title", "scene", "who", "when", "gid", "status", "notes")

    def _doc(self, cid: str) -> dict:
        f = self._file(cid)
        d = self._read(f) if f.exists() else None
        if d is None:
            raise ValueError(f"No chart {cid} (charts_list lists them).")
        return d

    def _t_list(self, a: dict) -> dict:
        return {"charts": [{k: c[k] for k in ("id", "name", "act", "states", "steps", "deadlocks", "updated")}
                           for c in self.charts()["charts"]],
                "step_kinds": {"setup": "how things stand when the puzzle starts", "subgoal": "a milestone (gid: the flag set)",
                               "goal": "the end goal (gid: the flag set)", "action": "something the player does (gid: the flag it sets)",
                               "item": "the player gets an item (gid: the item id)", "combo": "items combined (gid: the item id)",
                               "phase": "the act must be in a state (when: the state id)"}}

    def _t_get(self, a: dict) -> dict:
        d = self._doc(a["id"])
        return {"id": a["id"], **{k: d.get(k) for k in ("name", "act", "states", "notes", "nodes", "edges")},
                "deadlocks": deadlocks(d.get("nodes"), d.get("edges"))}

    def _t_new(self, a: dict) -> dict:
        cid = self.create_chart(a.get("name", ""), a.get("act", 1))
        return self._t_get({"id": cid})

    def _t_edit(self, a: dict) -> dict:
        cid = a["id"]
        d = self._doc(cid)
        nodes = [n for n in d.get("nodes", []) if isinstance(n, dict)]
        edges = [e for e in d.get("edges", []) if isinstance(e, dict)]
        by = {n.get("id"): n for n in nodes}
        for k in ("name", "notes"):
            if k in a:
                d[k] = str(a[k])[:4000]
        if "act" in a:
            d["act"] = max(1, min(99, int(a["act"])))
        if "states" in a:
            d["states"] = [x for x in a["states"] if isinstance(x, str) and x]
        made = []
        for st in a.get("steps") or []:
            if not isinstance(st, dict):
                raise ValueError("Each step is an object.")
            bad = [k for k in st if k not in ("id", *self.STEP_FIELDS)]
            if bad:
                raise ValueError(f"Unknown step fields {', '.join(bad)}: a step has id, {', '.join(self.STEP_FIELDS)}.")
            if "kind" in st and st["kind"] not in self.STEP_KINDS:
                raise ValueError(f"A step's kind is one of {', '.join(self.STEP_KINDS)}.")
            n = by.get(st.get("id"))
            if n is None:
                n = {"id": st.get("id") or "n" + secrets.token_hex(4), "kind": "action", "title": "New action", "scene": "",
                     "who": "", "when": "", "gid": "", "status": "idea", "notes": ""}
                nodes.append(n)
                by[n["id"]] = n
                made.append(n["id"])
            for k in self.STEP_FIELDS:
                if k in st:
                    n[k] = _str(st[k])
        gone = set(a.get("remove_steps") or [])
        if gone:
            nodes = [n for n in nodes if n.get("id") not in gone]
            edges = [e for e in edges if e.get("from") not in gone and e.get("to") not in gone]
        for e in a.get("remove_links") or []:
            edges = [x for x in edges if not (x.get("from") == e.get("from") and x.get("to") == e.get("to"))]
        ids = {n.get("id") for n in nodes}
        for e in a.get("links") or []:
            fr, to = (e or {}).get("from"), (e or {}).get("to")
            if fr not in ids or to not in ids:
                raise ValueError(f"A link needs two steps of this chart: {fr} → {to}.")
            if fr != to and not any(x.get("from") == fr and x.get("to") == to for x in edges):
                edges.append({"from": fr, "to": to})
        # new steps go next to a step they are linked to (what a step needs is above it), so the page's own layout stays
        pos = {n["id"]: n for n in nodes if isinstance(n.get("x"), (int, float)) and isinstance(n.get("y"), (int, float))}
        for k, nid in enumerate(made):
            n = by[nid]
            near = next(((pos[e["from"]], 150) for e in edges if e.get("to") == nid and e.get("from") in pos), None) or \
                next(((pos[e["to"]], -150) for e in edges if e.get("from") == nid and e.get("to") in pos), None)
            if near:
                n["x"], n["y"] = near[0]["x"] + 40 * (k % 3), near[0]["y"] + near[1]
            else:
                n["x"], n["y"] = max((m["x"] for m in pos.values()), default=0) + 260, min((m["y"] for m in pos.values()), default=0)
            pos[nid] = n
        d["nodes"], d["edges"] = nodes, edges
        d["updatedAt"] = int(time.time() * 1000)
        d["rev"] = "agent:" + secrets.token_hex(3)
        self.write(cid, d)
        out = self._t_get({"id": cid})
        out["made"] = made
        return out

    def _t_check(self, a: dict) -> dict:
        refs = self.references()
        cs = self.charts()["charts"]
        if a.get("id"):
            cs = [c for c in cs if c["id"] == a["id"]]
            refs = {k: [r for r in v if r.get("chart") == a["id"]] for k, v in refs.items()}
        return {"deadlocks": {c["id"]: c["deadlocks"] for c in cs if c["deadlocks"]}, **refs, "problems": self.problems()}

    def _t_delete(self, a: dict) -> dict:
        self._doc(a["id"])
        self.remove(a["id"])
        return {"deleted": a["id"], "note": "Moved to puzzles/.trash in the project."}

    def tools(self) -> list[Tool]:
        S = {"type": "string"}
        step = {"type": "object", "description": "A step: id (leave out for a new one; give an existing id to change it), kind ("
                + "|".join(self.STEP_KINDS) + "), title, scene (a scene id of the world), who (a character id), when (a state "
                "id: only then), gid (the game id: flag set, or item id), status (idea|ready), notes."}
        link = {"type": "object", "description": "{from: step id, to: step id}: `to` needs `from` (arrows run from what a step "
                "needs to what it opens, down to the end goal)."}
        return titled([
            Tool("charts_list", "The puzzle dependency charts: id, name, act, the states they are active in, how many steps, "
                 "and deadlocks (steps that need each other). Also what each kind of step means.", schema(), self._t_list,
                 read_only=True),
            Tool("chart_get", "One chart in full: its steps (nodes) and links (edges: from what is needed to what it opens).",
                 schema({"id": S}, ("id",)), self._t_get, read_only=True),
            Tool("chart_new", "A new chart in an act, with just its end goal.", schema({"name": S, "act": {"type": "integer"}}),
                 self._t_new),
            Tool("chart_edit", "Changes a chart in one go: its name, notes, act or states; steps to add or change; steps to "
                 "remove (with their links); links to add or remove. Puzzle Charts shows it at once.",
                 schema({"id": S, "name": S, "notes": S, "act": {"type": "integer"}, "states": {"type": "array", "items": S},
                         "steps": {"type": "array", "items": step}, "remove_steps": {"type": "array", "items": S},
                         "links": {"type": "array", "items": link}, "remove_links": {"type": "array", "items": link}}, ("id",)),
                 self._t_edit),
            Tool("chart_check", "What is wrong in the charts (or one): deadlocks, steps whose scene or character the world "
                 "lacks, charts pinned to scenes that are gone, charts that can't be read.", schema({"id": S}), self._t_check,
                 read_only=True),
            Tool("chart_delete", "Deletes a chart (it goes to the project's trash).", schema({"id": S}, ("id",)), self._t_delete,
                 destructive=True),
        ], {
            "charts_list": ("Read the puzzle charts", ""), "chart_get": ("Read a chart", "id"),
            "chart_new": ("Made a chart", "id"), "chart_edit": ("Changed a chart", "id"),
            "chart_check": ("Checked the charts", "id"), "chart_delete": ("Deleted a chart", "id")})

    # --- HTTP ---
    def handle(self, h, method: str, parts: list[str], q: dict):
        rest = parts[1:]
        if rest == ["charts"] and method == "GET":
            return h._json({"docs": [{"id": cid, "data": d} for cid, d in self.docs()], "problems": self.problems()})
        if len(rest) == 2 and rest[0] == "charts":
            cid = rest[1]
            if method == "PUT":
                self.write(cid, h._jbody())
                self.ctx.core.settle(self.id, chart=cid)
                return h._json({"ok": True})
            if method == "DELETE":
                self.remove(cid)
                self.ctx.core.settle(self.id, chart=cid, deleted=True)
                return h._json({"ok": True})
            if method == "GET":
                f = self._file(cid)
                d = self._read(f) if f.exists() else None
                return h._json({"id": cid, "data": d}) if d else h._err(404, "no such chart")
        if rest == ["world"] and method == "GET":
            cat = self.ctx.optional("world.catalog")
            return h._json({"world": cat})
        if rest == ["import"] and method == "POST":
            b = h._jbody()
            if "text" in b:
                try:
                    data = json.loads(b["text"])
                except ValueError as e:
                    return h._err(400, f"That isn't JSON: {e}")
            elif b.get("path"):
                try:
                    data = json.loads(Path(b["path"]).expanduser().read_text(encoding="utf-8"))
                except (OSError, ValueError) as e:
                    return h._err(400, f"Couldn't read {b['path']}: {e}")
            else:
                return h._err(400, "Nothing to import.")
            ids = self.import_charts(data)
            self.ctx.core.settle(self.id, imported=ids)
            return h._json({"imported": ids})
        if rest == ["references"] and method == "GET":
            return h._json(self.references())
        return h._err(404, "no such API")

    def page(self, html: str) -> str:
        for a, b in PAGE_ASSETS:
            html = html.replace(a, b)
        html = FONTS_RE.sub('<link rel="stylesheet" href="/shared/fonts.css">', html)
        i = html.find("<script")
        html = html[:i] + BRIDGE + html[i:] if i >= 0 else html + BRIDGE
        return with_agent_panel(html)

    def fingerprint(self) -> str:
        if not self.ctx:
            return ""
        items = []
        for f in sorted(self.dir.glob("*.json")):
            try:
                st = f.stat()
            except OSError:
                continue
            items.append(f"{f.name}:{st.st_mtime_ns}:{st.st_size}")
        return "|".join(items)

    def summary(self) -> dict:
        docs = self.docs()
        refs = self.references()
        return {"charts": len(docs), "steps": sum(step_count(d.get("nodes")) for _, d in docs),
                "missing": len(refs["missing_scenes"]) + len(refs["missing_people"]) + len(refs["missing_charts"]),
                "problems": self.problems()}
