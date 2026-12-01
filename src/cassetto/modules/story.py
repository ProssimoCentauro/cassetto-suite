"""Story as a Cassetto module: the game's state (every flag, item and variable, in one registry) and its
conversations (graphs of lines and choices, with conditions and effects in Cassetto's own language, core/expr.py).

It is tied into the other modules, never a second copy of them:
  - a lock in Plastico needs a registry id, and a line of dialogue can be what gives it;
  - a puzzle step points at a line (its `talk`: "conversation" or "conversation.node") and its game id (`gid`) is a
    registry id it sets;
  - a line's speaker is one of the world's characters, a conversation is set in one of its scenes and states;
  - what the linked game lists (its items and flags, its own dialogue files) shows beside what the project plans.
The registry says, for every id, who sets it and who reads it: lines and choices, locks, steps and the game.

Data:   <project>/story/state.json                  {"v": 1, "vars": [{id, kind, type, values, default, name, act, notes}]}
        <project>/story/conversations/<id>.json     one conversation ("v": 1), see clean_conversation
        <project>/story/journeys/<id>.json          a saved simulated run (story_sim.py)
        <project>/story/.trash/<time>/              deleted conversations and journeys, and the registry before a removal
Offers: state.registry, state.sources, state.givers, dialogue.conversations, dialogue.texts, dialogue.lines, dialogue.node, story.checks,
        story.rename_scene, story.rename_person
Uses:   world.catalog, world.game_ids, world.rename_key, puzzles.charts, puzzles.rename_gid, characters.cast
Uses:   world.game_dialogues (story_import.py: the game's own dialogue files, imported as conversations)
Tools:  state_*, conversation_*, story_check (and simulate, journey_* from story_sim.py; game_dialogues, dialogue_import
        from story_import.py) for AI agents
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from pathlib import Path

from ..core import expr as E
from ..core.modules import Interface, Module, Tool, schema, titled, with_suite_look
from ..paths import STORY_WEB

DATA_VERSION = 1
CONV_VERSION = 1
ID_RE = re.compile(r"^[a-z0-9_]{1,64}$")
NODE_RE = re.compile(r"^[a-z0-9_]{1,32}$")
PLAYER = "player"
KINDS = ("flag", "item", "var")
TYPES = ("bool", "int", "float", "string", "enum")
NODE_KINDS = ("line", "choice", "branch", "hub", "jump", "end")     # branch: goes the first way whose `if` holds, else on to next
STATUSES = ("idea", "written", "built")
MAX_VAR_ID = 80
MAX_TEXT = 4000
MAX_NODES = 2000
MAX_OPTIONS = 30
MAX_FILE = 4 * 1024 * 1024
LEVELS = {"error": 0, "warn": 1, "info": 2}


def _str(v, n: int = MAX_TEXT) -> str:
    return v[:n] if isinstance(v, str) else ""


def check_var_id(vid) -> str:
    """A registry id: the game's own (`CrowbarItem`, `has-key`, `ключ`), 1 to 80 characters, no spaces at its ends,
    no backticks, tabs or new lines (a condition writes any id between backticks)."""
    if not isinstance(vid, str) or not vid or len(vid) > MAX_VAR_ID or vid != vid.strip() or "`" in vid \
            or any(ord(c) < 32 for c in vid):
        raise ValueError(f"{vid!r} can't be a game state id: 1 to {MAX_VAR_ID} characters, no backticks, tabs or "
                         "new lines, no spaces at either end.")
    return vid


def default_of(v: dict):
    if v["kind"] == "flag" or v["type"] == "bool":
        return False
    if v["kind"] == "item" or v["type"] == "int":
        return 0
    if v["type"] == "float":
        return 0.0
    if v["type"] == "enum":
        return (v.get("values") or [""])[0]
    return ""


def clean_var(d: dict, old: dict | None = None) -> dict:
    """One registry entry, checked: a wrong value is refused with the reason, nothing is changed to fit."""
    if not isinstance(d, dict):
        raise ValueError("A game state entry is an object: {id, kind, type, values, default, name, act, notes}.")
    bad = [k for k in d if k not in ("id", "kind", "type", "values", "default", "name", "act", "notes")]
    if bad:
        raise ValueError(f"Unknown fields {', '.join(bad)}: an entry has id, kind, type, values, default, name, act, notes.")
    d = {**(old or {}), **d}
    vid = check_var_id(d.get("id"))
    kind = d.get("kind") or "flag"
    if kind not in KINDS:
        raise ValueError(f"{vid}: kind is flag, item or var (a variable), not {kind!r}.")
    typ = {"flag": "bool", "item": "int"}.get(kind) or d.get("type") or "int"
    if kind != "var" and d.get("type") not in (None, "", typ):
        raise ValueError(f"{vid}: a{'n' if kind == 'item' else ''} {kind} is {'true or false' if kind == 'flag' else 'a count'}: "
                         "its type can't be set (make it a var to choose one).")
    if typ not in TYPES:
        raise ValueError(f"{vid}: type is one of {', '.join(TYPES)}, not {typ!r}.")
    values = d.get("values") if typ == "enum" else []
    if typ == "enum":
        if not isinstance(values, list) or not values or not all(isinstance(x, str) and x.strip() for x in values):
            raise ValueError(f"{vid}: an enum lists its values, e.g. [\"calm\", \"angry\"].")
        if len(set(values)) != len(values) or len(values) > 100:
            raise ValueError(f"{vid}: an enum's values are different from each other, up to 100.")
    out = {"id": vid, "kind": kind, "type": typ, "values": list(values), "name": _str(d.get("name"), 200),
           "act": str(d.get("act") or "")[:16], "notes": _str(d.get("notes"))}
    dv = d.get("default", None)
    if dv is None or (old and "default" not in d and old.get("type") != typ):
        dv = default_of(out)
    ok = {"bool": isinstance(dv, bool), "int": isinstance(dv, int) and not isinstance(dv, bool),
          "float": isinstance(dv, (int, float)) and not isinstance(dv, bool), "string": isinstance(dv, str),
          "enum": isinstance(dv, str) and dv in values}[typ]
    if not ok:
        what = {"bool": "true or false", "int": "a whole number", "float": "a number", "string": "text",
                "enum": f"one of {', '.join(values)}"}[typ]
        raise ValueError(f"{vid}: its start value is {what}, not {dv!r}.")
    if kind == "item" and dv < 0:
        raise ValueError(f"{vid}: the player can't start with fewer than 0.")
    out["default"] = float(dv) if typ == "float" else dv
    return out


def clean_option(o: dict, where: str) -> dict:
    if not isinstance(o, dict):
        raise ValueError(f"{where}: an option is an object {{text, if, do, next}}.")
    bad = [k for k in o if k not in ("id", "text", "if", "do", "next", "to")]
    if bad:
        raise ValueError(f"{where}: unknown option fields {', '.join(bad)} (an option has text, if, do, next).")
    for k in ("text", "if", "do", "next"):
        if k in o and not isinstance(o[k], str):
            raise ValueError(f"{where}: an option's {k} is text.")
    return {"text": _str(o.get("text")), "if": _str(o.get("if"), E.MAX_LEN), "do": _str(o.get("do"), E.MAX_LEN),
            "next": _str(o.get("next"), 32)}


NODE_FIELDS = ("kind", "who", "text", "if", "do", "next", "to", "options", "notes", "x", "y")


def clean_node(n: dict, where: str = "") -> dict:
    if not isinstance(n, dict):
        raise ValueError(f"{where}: a node is an object.")
    nid = n.get("id")
    if not isinstance(nid, str) or not NODE_RE.match(nid):
        raise ValueError(f"{where}: a node's id is 1 to 32 small letters, digits and _ (got {nid!r}).")
    where = f"{where}node {nid}"
    bad = [k for k in n if k not in ("id", *NODE_FIELDS)]
    if bad:
        raise ValueError(f"{where}: unknown fields {', '.join(bad)} (a node has id, {', '.join(NODE_FIELDS)}).")
    kind = n.get("kind") or "line"
    if kind not in NODE_KINDS:
        raise ValueError(f"{where}: kind is one of {', '.join(NODE_KINDS)}, not {kind!r}.")
    for k in ("who", "text", "if", "do", "next", "to", "notes"):
        if k in n and not isinstance(n[k], str):
            raise ValueError(f"{where}: {k} is text.")
    if len(n.get("text") or "") > MAX_TEXT:
        raise ValueError(f"{where}: a line can be up to {MAX_TEXT} characters.")
    out = {"id": nid, "kind": kind, "who": _str(n.get("who"), 64), "text": _str(n.get("text")),
           "if": _str(n.get("if"), E.MAX_LEN), "do": _str(n.get("do"), E.MAX_LEN), "next": _str(n.get("next"), 32),
           "to": _str(n.get("to"), 100), "notes": _str(n.get("notes")), "options": []}
    if kind in ("choice", "branch"):
        opts = n.get("options") or []
        if not isinstance(opts, list) or len(opts) > MAX_OPTIONS:
            raise ValueError(f"{where}: options is a list of up to {MAX_OPTIONS}.")
        out["options"] = [clean_option(o, f"{where} {'option' if kind == 'choice' else 'way'} {i + 1}") for i, o in enumerate(opts)]
        if kind == "choice":
            out["next"] = ""
        else:
            for o in out["options"]:
                o["do"] = ""                   # a branch's ways only choose: what it does is the node's own do
    elif n.get("options"):
        raise ValueError(f"{where}: only a choice or a branch has options (this is a {kind}).")
    if kind != "jump":
        out["to"] = ""
    if kind == "end":
        out["next"] = ""
    for k in ("x", "y"):
        v = n.get(k, 0)
        out[k] = round(float(v), 1) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e7 else 0
    return out


def clean_conversation(cid: str, d: dict) -> dict:
    """A conversation as it is kept. A wrong field is refused with the reason (a page sends what it shows, an agent
    what it means: neither is guessed at)."""
    if not ID_RE.match(cid or ""):
        raise ValueError(f"{cid!r} can't be a conversation's id: 1 to 64 small letters (a-z), digits and _.")
    if not isinstance(d, dict):
        raise ValueError("A conversation is an object.")
    nodes = d.get("nodes") or []
    if not isinstance(nodes, list) or len(nodes) > MAX_NODES:
        raise ValueError(f"A conversation's nodes are a list of up to {MAX_NODES}.")
    out_nodes, seen = [], set()
    for n in nodes:
        c = clean_node(n, f"{cid}: ")
        if c["id"] in seen:
            raise ValueError(f"{cid}: two nodes called {c['id']}.")
        seen.add(c["id"])
        out_nodes.append(c)
    who = d.get("who") or []
    if not isinstance(who, list) or not all(isinstance(x, str) for x in who):
        raise ValueError(f"{cid}: who is a list of character ids.")
    status = d.get("status") or "idea"
    if status not in STATUSES:
        raise ValueError(f"{cid}: status is idea, written or built (In game), not {status!r}.")
    start = _str(d.get("start"), 32)
    if not start and out_nodes:
        start = out_nodes[0]["id"]
    src = d.get("source")
    source = None
    if src:
        if not isinstance(src, dict) or not isinstance(src.get("file"), str) or not src["file"]:
            raise ValueError(f"{cid}: source is {{file, format, hash, titles, waiting, at, laid}}: the game's file it was imported from.")
        titles = src.get("titles") if isinstance(src.get("titles"), dict) else {}
        waiting = src.get("waiting") if isinstance(src.get("waiting"), dict) else {}
        source = {"file": src["file"][:400], "format": _str(src.get("format"), 80), "hash": _str(src.get("hash"), 64),
                  "titles": {str(k)[:200]: str(v)[:32] for k, v in list(titles.items())[:500]},
                  "waiting": {str(k)[:32]: str(v)[:200] for k, v in list(waiting.items())[:200]},     # jump node: a title no file had
                  "at": src.get("at") if isinstance(src.get("at"), int) else 0,
                  "laid": src.get("laid") is not False}     # False: the importer guessed the places; the page lays it out once
    name = " ".join(_str(d.get("name"), 200).split()) or "Untitled conversation"
    return {"v": CONV_VERSION, "id": cid, "name": name, "act": str(d.get("act") or "")[:16], "scene": _str(d.get("scene"), 64),
            "when": _str(d.get("when"), 64), "who": list(dict.fromkeys(x[:64] for x in who if x))[:40], "start": start,
            "if": _str(d.get("if"), E.MAX_LEN), "status": status, "notes": _str(d.get("notes")), "nodes": out_nodes,
            "auto": d.get("auto") is True,      # the page lays it out after every change (missing: cards where they were put)
            "created": d.get("created") if isinstance(d.get("created"), int) else 0,
            "updated": d.get("updated") if isinstance(d.get("updated"), int) else 0, "rev": _str(d.get("rev"), 40),
            **({"source": source} if source else {})}


def place_nodes(d: dict, ids: set) -> None:
    """Nodes that came without a place (an agent's) go right of the node that leads to them, their siblings one under
    the other, so the graph reads left to right as the page draws it, moved down until they cover no other card; the
    others stay where they are. (With auto-arrange on, the page lays the whole conversation out properly.)"""
    nodes = d["nodes"]
    if not ids or not nodes:
        return
    by = {n["id"]: n for n in nodes}
    todo = [i for i in ids if i in by]
    if not todo:
        return
    placed = {n["id"] for n in nodes if n["id"] not in ids}
    kids = {n["id"]: [t for t in [n.get("next"), *(o.get("next") for o in n.get("options") or [])] if t in by] for n in nodes}
    order, seen = [], set()
    for root in ([d["start"]] if d.get("start") in by else []) + [n["id"] for n in nodes]:
        queue = [root]
        while queue:                           # breadth first from the start, then from whatever is left
            i = queue.pop(0)
            if i in seen:
                continue
            seen.add(i)
            order.append(i)
            queue += [t for t in kids[i] if t not in seen]
    parent: dict[str, str] = {}
    for i in order:
        for t in kids[i]:
            parent.setdefault(t, i)
    tall = lambda n: 150 if n["kind"] == "line" else 70 + 32 * len(n.get("options") or []) if n["kind"] in ("choice", "branch") else 80  # noqa: E731
    under: dict[str, int] = {}
    W, COL = 240, 306                           # a card's width (230) and a little room; one column to the next

    def covers(n) -> bool:
        return any(abs(by[j]["x"] - n["x"]) < W and by[j]["y"] < n["y"] + tall(n) + 16 and n["y"] < by[j]["y"] + tall(by[j]) + 16
                   for j in placed if j != n["id"])
    for i in order:
        if i not in ids:
            continue
        n, p = by[i], parent.get(i)
        if p in placed and p != i:
            k = under.get(p, 0)
            under[p] = k + 1
            n["x"], n["y"] = by[p]["x"] + COL, by[p]["y"] + 130 * k
        else:
            n["x"], n["y"] = 0, max([by[j]["y"] + tall(by[j]) + 40 for j in placed] or [0])
        for _ in range(400):                    # a sibling's or a cousin's card is there: a little lower
            if not covers(n):
                break
            n["y"] += 40
        placed.add(i)


def edges_of(c: dict) -> list[tuple[str, str]]:
    """(from node, to node) inside the conversation: next, every option's next, a jump's next."""
    out = []
    for n in c["nodes"]:
        if n.get("next"):
            out.append((n["id"], n["next"]))
        for o in n.get("options") or []:
            if o.get("next"):
                out.append((n["id"], o["next"]))
    return out


def words(text: str) -> int:
    return len(text.split())


class StoryModule(Module):
    id = "story"
    title = "Story"
    data_version = DATA_VERSION
    web_dir = STORY_WEB
    api_prefixes = ("story",)

    # --- storage ---
    @property
    def conv_dir(self) -> Path:
        d = self.ctx.data_dir / "conversations"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def journey_dir(self) -> Path:
        d = self.ctx.data_dir / "journeys"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def state_file(self) -> Path:
        return self.ctx.data_dir / "state.json"

    @staticmethod
    def _read(f: Path) -> dict | None:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return d if isinstance(d, dict) else None

    @staticmethod
    def _write(f: Path, d: dict) -> None:
        raw = json.dumps(d, ensure_ascii=False, indent=1) + "\n"
        if len(raw.encode("utf-8")) > MAX_FILE:
            raise ValueError("That is too big to save.")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(raw, encoding="utf-8")
        tmp.replace(f)

    def _trash(self) -> Path:
        t = self.ctx.data_dir / ".trash" / time.strftime("%Y%m%d-%H%M%S")
        t.mkdir(parents=True, exist_ok=True)
        return t

    def registry_raw(self) -> list[dict]:
        d = self._read(self.state_file) if self.state_file.exists() else None
        out = []
        for v in (d or {}).get("vars") or []:
            try:
                out.append(clean_var(v))
            except ValueError:
                continue        # reported by problems()
        return out

    def save_registry(self, vars_: list[dict]) -> list[dict]:
        clean, seen = [], set()
        for v in vars_:
            c = clean_var(v)
            if c["id"] in seen:
                raise ValueError(f"{c['id']} is in the game state twice.")
            seen.add(c["id"])
            clean.append(c)
        self._write(self.state_file, {"v": DATA_VERSION, "vars": clean})
        return clean

    def conversations(self) -> dict[str, dict]:
        out = {}
        for f in sorted(self.conv_dir.glob("*.json")):
            d = self._read(f)
            if d is None or int(d.get("v", 1)) > CONV_VERSION or not ID_RE.match(f.stem):
                continue
            try:
                out[f.stem] = clean_conversation(f.stem, d)
            except ValueError:
                continue
        return out

    def conversation(self, cid: str) -> dict | None:
        if not ID_RE.match(cid or ""):
            return None
        f = self.conv_dir / f"{cid}.json"
        d = self._read(f) if f.exists() else None
        if d is None or int(d.get("v", 1)) > CONV_VERSION:
            return None
        try:
            return clean_conversation(cid, d)
        except ValueError:
            return None

    def write_conversation(self, cid: str, doc: dict, rev: str = "") -> dict:
        now = int(time.time() * 1000)
        old = self.conversation(cid) or {}
        d = clean_conversation(cid, doc)
        raw = doc.get("nodes") if isinstance(doc, dict) and isinstance(doc.get("nodes"), list) else []
        place_nodes(d, {n.get("id") for n in raw if isinstance(n, dict) and "x" not in n and "y" not in n})
        d["created"] = old.get("created") or d["created"] or now
        d["updated"] = now
        d["rev"] = rev or "save:" + secrets.token_hex(3)
        self._write(self.conv_dir / f"{cid}.json", d)
        return d

    def problems(self) -> list[str]:
        out = []
        if self.state_file.exists():
            d = self._read(self.state_file)
            if d is None:
                out.append("story/state.json can't be read: the game state is empty until it is fixed.")
            elif int(d.get("v", 1)) > DATA_VERSION:
                out.append("story/state.json was saved by a newer Cassetto.")
            else:
                for v in d.get("vars") or []:
                    try:
                        clean_var(v)
                    except ValueError as e:
                        out.append(f"story/state.json: {e} (that entry isn't shown).")
        for f in sorted(self.conv_dir.glob("*.json")):
            d = self._read(f)
            if d is None:
                out.append(f"story/conversations/{f.name} can't be read: that conversation isn't shown.")
            elif int(d.get("v", 1)) > CONV_VERSION:
                out.append(f"story/conversations/{f.name} was saved by a newer Cassetto: it isn't shown.")
            else:
                try:
                    clean_conversation(f.stem, d)
                except ValueError as e:
                    out.append(f"story/conversations/{f.name}: {e} (it isn't shown).")
        return out

    def new_conv_id(self, name: str) -> str:
        from plastico import store
        taken = {f.stem for f in self.conv_dir.glob("*.json")}
        cid, _ = store.make_id(name or "talk", taken, "talk")
        return cid

    # --- what the rest of the project says ---
    def _catalog(self) -> dict | None:
        return self.ctx.optional("world.catalog")

    def _charts(self) -> list[dict]:
        return (self.ctx.optional("puzzles.charts") or {}).get("charts", [])

    def _cast_ids(self, cat: dict | None) -> set | None:
        """Who can speak, when there is a world to say: its people and the cast as Characters has it (the sheets, whoever
        the game has); None without a world (then anyone can, as nothing says who is where)."""
        if cat is None:
            return None
        chars = self.ctx.optional("characters.cast")
        return {p for p, _ in (cat or {}).get("people") or []} | {x["id"] for x in (chars or {}).get("characters") or []} | {PLAYER}

    def _game_ids(self) -> dict:
        return self.ctx.optional("world.game_ids") or {"items": [], "flags": []}

    def context(self, cat: dict | None = None, convs: dict | None = None, reg: list | None = None) -> dict:
        """What a condition is checked against: the registry, and the world's scenes and states when there is one."""
        cat = self._catalog() if cat is None else cat
        convs = self.conversations() if convs is None else convs
        reg = self.registry_raw() if reg is None else reg
        ctx = {"vars": {v["id"]: v for v in reg}, "conversations": {cid: [n["id"] for n in c["nodes"]] for cid, c in convs.items()}}
        if cat:
            ctx["scenes"] = [s for s, _ in cat.get("scenes") or []]
            ctx["groups"] = {g["id"]: [s for s, _ in g["states"]] for g in cat.get("groups") or []}
            ctx["acts"] = [a for a, _ in cat.get("acts") or []]
        return ctx

    def index(self) -> dict:
        """Everything at once, in one pass over the project: the registry with who sets and reads each id, every
        expression's errors, and the names to say things with."""
        cat = self._catalog()
        convs = self.conversations()
        reg = self.registry_raw()
        charts = self._charts()
        game = self._game_ids()
        ctx = self.context(cat, convs, reg)
        memo: dict[tuple[str, str], dict] = {}

        def an(src: str, mode: str) -> dict:
            k = (src, mode)
            if k not in memo:
                memo[k] = E.analyze(src, mode, ctx)
            return memo[k]

        sets: dict[str, list] = {}
        reads: dict[str, list] = {}
        exprs: list[dict] = []          # {conv, node, option, field, src, errors}
        # the cast as Characters has it (the world's people, the sheets, whoever the game has), else the world's
        cast = {p: n for p, n in (cat or {}).get("people") or []}
        chars = self.ctx.optional("characters.cast")
        for x in (chars or {}).get("characters") or []:
            cast.setdefault(x["id"], x.get("name") or x["id"])
        cast[PLAYER] = "The player"
        for cid, c in convs.items():
            base = {"conv": cid, "act": c["act"], "scene": c["scene"]}
            for field in ("if",):
                if c["if"].strip():
                    r = an(c["if"], "if")
                    exprs.append({**base, "node": "", "option": None, "field": "if", "src": c["if"], "errors": r["errors"]})
                    for x in r["reads"]:
                        reads.setdefault(x, []).append({"where": "conversation", **base, "node": "", "label": c["name"]})
            for n in c["nodes"]:
                label = f"{cast.get(n['who'], n['who']) + ': ' if n['who'] else ''}{n['text'][:60] or n['kind']}"
                parts = [(None, n, label)] + [(i, o, f"Choice: {o['text'][:60] or '(no text)'}") for i, o in enumerate(n.get("options") or [])]
                for i, x, lab in parts:
                    ref = {"where": "line" if i is None else "option", **base, "node": n["id"], "option": i, "label": lab}
                    for field, mode in (("if", "if"), ("do", "do")):
                        if not x.get(field, "").strip():
                            continue
                        r = an(x[field], mode)
                        exprs.append({**base, "node": n["id"], "option": i, "field": field, "src": x[field], "errors": r["errors"]})
                        for v in r["reads"]:
                            reads.setdefault(v, []).append(ref)
                        for v in r["writes"]:
                            sets.setdefault(v, []).append(ref)
        scene_act = {s["id"]: str(s["act"]) for s in (cat or {}).get("hierarchy") or []}
        scene_name = {s["id"]: s["name"] for s in (cat or {}).get("hierarchy") or []}
        lock_types: dict[str, str] = {}
        for L in (cat or {}).get("locks") or []:
            lock_types.setdefault(L["needs"], L.get("type") or "item")
            reads.setdefault(L["needs"], []).append({"where": "lock", "from": L["from"], "to": L["to"], "act": scene_act.get(L["from"], ""),
                                                     "label": f"The way {scene_name.get(L['from'], L['from'])} → {scene_name.get(L['to'], L['to'])}"})
        step_kinds: dict[str, str] = {}
        talks: list[dict] = []
        for ch in charts:
            for n in ch.get("nodes") or []:
                ref = {"where": "step", "chart": ch["id"], "step": n.get("id"), "act": str(ch.get("act", "")),
                       "label": f"{n.get('title') or 'Untitled step'} ({ch.get('name') or 'Untitled chart'})"}
                if n.get("gid"):
                    sets.setdefault(n["gid"], []).append(ref)
                    step_kinds.setdefault(n["gid"], n.get("kind") or "")
                if n.get("talk"):
                    talks.append({**ref, "talk": n["talk"], "title": n.get("title") or ""})
        in_game = {"item": set(game.get("items") or []), "flag": set(game.get("flags") or [])}
        for kind, ids in in_game.items():
            for x in ids:
                sets.setdefault(x, []).append({"where": "game", "act": "", "label": f"The game ({'its items' if kind == 'item' else 'it sets it'})"})
        return {"cat": cat, "convs": convs, "reg": reg, "charts": charts, "game": game, "ctx": ctx, "sets": sets, "reads": reads,
                "exprs": exprs, "talks": talks, "cast": cast, "cast_known": cat is not None, "lock_types": lock_types, "step_kinds": step_kinds,
                "in_game": in_game, "scene_name": scene_name}

    # --- the registry, as the others see it ---
    def registry(self, ix: dict | None = None) -> dict:
        ix = ix or self.index()
        out = []
        for v in ix["reg"]:
            g = ix["in_game"].get(v["kind"]) if v["kind"] in ("item", "flag") else None
            out.append({**v, "set_by": ix["sets"].get(v["id"], []), "read_by": ix["reads"].get(v["id"], []),
                        "in_game": (v["id"] in g) if g else None})
        known = {v["id"] for v in ix["reg"]}
        used = [x for x in dict.fromkeys([*ix["reads"], *ix["sets"]]) if x not in known]
        return {"vars": out, "undefined": [{"id": x, "kind": self._guess_kind(x, ix), "set_by": ix["sets"].get(x, []),
                                            "read_by": ix["reads"].get(x, [])} for x in used],
                "game": {"items": sorted(ix["in_game"]["item"]), "flags": sorted(ix["in_game"]["flag"])}}

    @staticmethod
    def _guess_kind(x: str, ix: dict) -> str:
        """What an id used but not defined most likely is: what its lock says, the kind of step that gives it, what
        the game lists it as. Only a suggestion: state_adopt says which it picked."""
        if x in ix["lock_types"]:
            return "flag" if ix["lock_types"][x] == "flag" else "item"
        if x in ix["in_game"]["item"]:
            return "item"
        if x in ix["in_game"]["flag"]:
            return "flag"
        return "item" if ix["step_kinds"].get(x) in ("item", "combo") else "flag"

    def sources(self, vid: str) -> list[dict]:
        """The interface state.sources: what gives the player this key (lines, choices, steps, the game)."""
        return self.index()["sets"].get(vid, [])

    def givers(self) -> dict:
        """The interface state.givers: {id: [{conv, name, node, scene}]}, the lines and options whose effects give the
        player an id (give(x), set(x), x = something not false, x += …), for the world's "where is the key?". Read from
        the conversations alone (nothing else is asked, so the world's checks can call it)."""
        fp = self.fingerprint()
        hit = getattr(self, "_givers", None)
        if hit and hit[0] == fp:
            return hit[1]
        out: dict[str, list] = {}
        memo: dict[str, list[str]] = {}

        def given(src: str) -> list[str]:
            if src not in memo:
                ids = []
                try:
                    ast = E.parse(src, "do")
                except E.ExprError:
                    ast = {"body": []}
                for st in ast["body"]:
                    if st.get("t") == "call" and st["fn"] in ("give", "set") and st["args"] and st["args"][0].get("t") == "id":
                        ids.append(st["args"][0]["name"])
                    elif st.get("t") == "assign" and not (st["op"] == "=" and st["x"].get("t") == "bool" and not st["x"]["v"]) \
                            and st["op"] != "-=":
                        ids.append(st["name"])
                memo[src] = ids
            return memo[src]
        for cid, c in self.conversations().items():
            for n in c["nodes"]:
                for src in [n["do"]] + [o["do"] for o in n["options"]]:
                    for vid in given(src) if src.strip() else []:
                        lst = out.setdefault(vid, [])
                        if not any(x["conv"] == cid for x in lst):
                            lst.append({"conv": cid, "name": c["name"], "node": n["id"], "scene": c["scene"]})
        self._givers = (fp, out)
        return out

    # --- the checks ---
    def checks(self, ix: dict | None = None, conv: str = "") -> list[dict]:
        ix = ix or self.index()
        out: list[dict] = []

        def add(level, head, text, **k):
            out.append({"level": level, "head": head, "text": text, **k})

        cat = ix["cat"]
        acts = [a for a, _ in (cat or {}).get("acts") or []]
        order = {a: i for i, a in enumerate(acts)}
        if not conv:
            reg = {v["id"]: v for v in ix["reg"]}
            lower: dict[str, list[str]] = {}
            for vid in reg:
                lower.setdefault(vid.casefold(), []).append(vid)
            for same in lower.values():
                if len(same) > 1:
                    add("warn", "Ids that differ only in capitals", f"{' and '.join(same)} look alike: a game that ignores "
                        "capitals would mix them up.", vars=same)
            for vid, v in reg.items():
                st, rd = ix["sets"].get(vid, []), ix["reads"].get(vid, [])
                what = {"flag": "flag", "item": "item", "var": "variable"}[v["kind"]]
                if rd and not st and v["default"] in (False, 0, 0.0, ""):
                    add("warn", "Never set" if v["kind"] != "item" else "Never given",
                        f"{vid} is needed ({rd[0]['label']}{f' and {len(rd) - 1} more' if len(rd) > 1 else ''}), but no line, "
                        f"step or the game {'gives' if v['kind'] == 'item' else 'sets'} it, and the player doesn't start with it.",
                        var=vid, fix={"action": "open_var", "id": vid})
                elif st and not rd:
                    add("info", "Never read", f"{vid} is {'given' if v['kind'] == 'item' else 'set'} ({st[0]['label']}), but "
                        "nothing needs it: no lock, condition or step reads it.", var=vid)
                elif not st and not rd:
                    add("info", "Not used yet", f"The {what} {vid} isn't used anywhere yet.", var=vid)
                if st and rd and acts:
                    set_acts = [order.get(r.get("act", ""), None) for r in st]
                    if set_acts and None not in set_acts:
                        first = min(set_acts)
                        early = [r for r in rd if order.get(r.get("act", ""), 10 ** 6) < first]
                        if early:
                            add("warn", "Needed before it's set", f"{vid} is needed in act {early[0]['act']} ({early[0]['label']}), "
                                f"but only {'given' if v['kind'] == 'item' else 'set'} from act {acts[first]} on.", var=vid)
                g = ix["in_game"].get(v["kind"]) if v["kind"] in ("item", "flag") else None
                if g and vid not in g:
                    add("info", "Not in the game yet", f"The game's connector lists {len(g)} {what}s, and {vid} isn't one of them.",
                        var=vid)
            for u in self.registry(ix)["undefined"]:
                where = (u["read_by"] or u["set_by"])[0]["label"]
                add("info", "Not in the game state", f"{u['id']} is used ({where}) but isn't in the game state: add it as "
                    f"a{'n' if u['kind'] == 'item' else ''} {u['kind']} to check it.", var=u["id"],
                    fix={"action": "adopt", "id": u["id"], "kind": u["kind"]})
            for t in ix["talks"]:
                c, _, node = t["talk"].partition(".")
                if c not in ix["convs"]:
                    add("error", "Step points at no conversation", f"{t['label']} points at {t['talk']}, and there is no "
                        f"conversation {c}.", chart=t["chart"], step=t["step"])
                elif node and not any(n["id"] == node for n in ix["convs"][c]["nodes"]):
                    add("error", "Step points at no line", f"{t['label']} points at {t['talk']}: {ix['convs'][c]['name']} has no "
                        f"node {node}.", chart=t["chart"], step=t["step"], conv=c)
            if self.journey_dir.exists() and any(self.journey_dir.glob("*.json")):
                from .story_sim import World, check_journey, journeys
                W = World(self, ix)
                for j in journeys(self).values():
                    r = check_journey(W, j)
                    if not r["ok"]:
                        add("warn", "Journey broken", f"{j['name']}: {r['broken']}", journey=j["id"])
        for e in ix["exprs"]:
            if (conv and e["conv"] != conv) or not e["errors"]:
                continue
            first = e["errors"][0]
            add("error", "Condition with a mistake" if e["field"] == "if" else "Effect with a mistake",
                f"{ix['convs'][e['conv']]['name']}{', ' + e['node'] if e['node'] else ''}: {first['msg']}",
                conv=e["conv"], node=e["node"], option=e["option"], field=e["field"], at=first["at"], end=first["end"])
        for cid, c in ix["convs"].items():
            if conv and cid != conv:
                continue
            out += self._conv_checks(c, ix, order)
        out.sort(key=lambda i: LEVELS[i["level"]])
        return out

    def _conv_checks(self, c: dict, ix: dict, order: dict) -> list[dict]:
        out = []
        cid, nm = c["id"], c["name"]

        def add(level, head, text, node="", **k):
            out.append({"level": level, "head": head, "text": f"{nm}: {text}", "conv": cid, "node": node, **k})

        by = {n["id"]: n for n in c["nodes"]}
        cat = ix["cat"]
        if not c["nodes"]:
            add("info", "Empty conversation", "it has no lines yet.")
            return out
        if c["start"] not in by:
            add("error", "No start", f"it starts at {c['start'] or 'nothing'}, which isn't one of its nodes.")
        else:
            seen, todo = {c["start"]}, [c["start"]]
            adj: dict[str, list[str]] = {}
            for a, b in edges_of(c):
                adj.setdefault(a, []).append(b)
            while todo:
                for b in adj.get(todo.pop(), []):
                    if b in by and b not in seen:
                        seen.add(b)
                        todo.append(b)
            lost = [n["id"] for n in c["nodes"] if n["id"] not in seen]
            if lost:
                add("warn", "Lines nothing leads to", f"{len(lost)} node{'s' if len(lost) > 1 else ''} can't be reached from its "
                    f"start ({', '.join(lost[:6])}{'…' if len(lost) > 6 else ''}).", node=lost[0])
        for n in c["nodes"]:
            k, nid = n["kind"], n["id"]
            if n["next"] and n["next"] not in by:
                add("error", "Goes to nothing", f"{nid} goes on to {n['next']}, which isn't one of its nodes.", nid)
            if k in ("line", "hub") and not n["next"]:
                add("warn", "Stops without an end", f"{nid} leads nowhere: add what comes next, or an End.", nid)
            if k == "branch":
                if not n["options"]:
                    add("error", "Branch with no ways", f"{nid} has no way with a condition: make it a hub, or add one.", nid)
                for i, o in enumerate(n["options"]):
                    if not o["if"].strip():
                        add("warn", "Way with no condition", f"{nid}, way {i + 1} is always taken: the ways after it never are.", nid)
                    if o["next"] and o["next"] not in by:
                        add("error", "Goes to nothing", f"{nid}, way {i + 1} goes on to {o['next']}, which isn't one of its nodes.", nid)
                    elif not o["next"]:
                        add("warn", "Way that leads nowhere", f"{nid}, way {i + 1} has nothing after it.", nid)
            if k == "line" and not n["text"].strip():
                add("info", "Line with no words", f"{nid} has no text yet.", nid)
            if k == "choice":
                if not n["options"]:
                    add("error", "Choice with no options", f"{nid} gives the player nothing to pick.", nid)
                for i, o in enumerate(n["options"]):
                    if not o["next"]:
                        add("warn", "Option that leads nowhere", f"{nid}, option {i + 1} (“{o['text'][:40]}”) has nothing after it.", nid)
                    elif o["next"] not in by:
                        add("error", "Goes to nothing", f"{nid}, option {i + 1} goes on to {o['next']}, which isn't one of its nodes.", nid)
                    if not o["text"].strip():
                        add("info", "Option with no words", f"{nid}, option {i + 1} has no text.", nid)
            if k == "jump":
                if not n["to"] and not n["next"]:
                    add("error", "Jump to nothing", f"{nid} jumps nowhere: pick a node here or another conversation.", nid)
                elif n["to"]:
                    tc, _, tn = n["to"].partition(".")
                    if tc not in ix["convs"]:
                        add("error", "Jump to nothing", f"{nid} jumps to {n['to']}: there is no conversation {tc}.", nid)
                    elif tn and not any(m["id"] == tn for m in ix["convs"][tc]["nodes"]):
                        add("error", "Jump to nothing", f"{nid} jumps to {n['to']}: {ix['convs'][tc]['name']} has no node {tn}.", nid)
            if n["who"] and ix["cast_known"] and n["who"] not in ix["cast"]:
                add("error", "Speaker not in the cast", f"{nid} is spoken by {n['who']}, who isn't one of the characters.", nid)
        if cat is not None:
            if c["scene"] and c["scene"] not in {s for s, _ in cat.get("scenes") or []}:
                add("error", "No such scene", f"it is set in {c['scene']}, which isn't a scene of the world.")
            elif c["scene"]:
                here = (cat.get("people_at") or {}).get(c["scene"], {})
                when = [c["when"]] if c["when"] else list(here)
                speakers = list(dict.fromkeys([n["who"] for n in c["nodes"] if n["who"] and n["who"] != PLAYER] +
                                              [w for w in c["who"] if w != PLAYER]))
                for p in speakers:
                    if p in ix["cast"] and not any(p in here.get(w, []) or p in here.get("any", []) for w in when or ["any"]):
                        add("warn", "Not there then", f"{ix['cast'][p]} speaks in it, but the world doesn't have them in "
                            f"{ix['scene_name'].get(c['scene'], c['scene'])}{' then (' + c['when'] + ')' if c['when'] else ''}.",
                            who=p, fix={"action": "place", "who": p, "scene": c["scene"], "when": c["when"]})
            if c["act"] and c["act"] not in order:
                add("error", "No such act", f"it is in act {c['act']}, which the world doesn't have.")
            if c["when"]:
                sts = {s for s, _ in (cat.get("states") or {}).get(c["act"], [])} if c["act"] else \
                    {s for g in cat.get("groups") or [] for s, _ in g["states"]}
                if c["when"] not in sts:
                    add("error", "No such state", f"it happens in {c['when']}, which isn't a state of "
                        f"{'act ' + c['act'] if c['act'] else 'the world'}.")
        return out

    # --- the other interfaces ---
    def conv_list(self) -> list[dict]:
        """The interface dialogue.conversations."""
        out = []
        for cid, c in self.conversations().items():
            lines = [n for n in c["nodes"] if n["kind"] == "line"]
            out.append({"id": cid, "name": c["name"], "act": c["act"], "scene": c["scene"], "when": c["when"], "status": c["status"],
                        "who": list(dict.fromkeys([*c["who"], *(n["who"] for n in lines if n["who"])])), "nodes": len(c["nodes"]),
                        "lines": len(lines), "words": sum(words(n["text"]) for n in lines)})
        return out

    def texts(self) -> list[dict]:
        """The interface dialogue.texts: every line's and option's words, {conv, name, node, who, text}, for a search."""
        out = []
        for cid, c in self.conversations().items():
            for n in c["nodes"]:
                if n["kind"] == "line" and n["text"].strip():
                    out.append({"conv": cid, "name": c["name"], "node": n["id"], "who": n["who"], "text": n["text"]})
                for o in n["options"] if n["kind"] == "choice" else []:
                    if o["text"].strip():
                        out.append({"conv": cid, "name": c["name"], "node": n["id"], "who": PLAYER, "text": o["text"]})
        return out

    def lines_of(self, who: str = "") -> dict:
        """The interface dialogue.lines: per character (or one), the conversations they speak in, their lines, words
        and a few samples."""
        out: dict[str, dict] = {}
        listed: set[tuple[str, str]] = set()
        for cid, c in self.conversations().items():
            for n in c["nodes"]:
                if n["kind"] != "line" or not n["who"] or (who and n["who"] != who):
                    continue
                o = out.setdefault(n["who"], {"conversations": [], "lines": 0, "words": 0, "sample": []})
                if (n["who"], cid) not in listed:
                    listed.add((n["who"], cid))
                    o["conversations"].append({"id": cid, "name": c["name"], "act": c["act"], "scene": c["scene"]})
                o["lines"] += 1
                o["words"] += words(n["text"])
                if len(o["sample"]) < 3 and n["text"].strip():
                    o["sample"].append({"conv": cid, "node": n["id"], "text": n["text"][:300]})
        return out.get(who, {"conversations": [], "lines": 0, "words": 0, "sample": []}) if who else out

    def node_info(self, ref: str) -> dict | None:
        """The interface dialogue.node: what "conv" or "conv.node" is, for a step that points at it."""
        cid, _, nid = str(ref or "").partition(".")
        c = self.conversation(cid)
        if c is None:
            return None
        n = next((x for x in c["nodes"] if x["id"] == (nid or c["start"])), None)
        if nid and n is None:
            return None
        return {"conv": cid, "name": c["name"], "node": n["id"] if n else "", "kind": n["kind"] if n else "",
                "who": n["who"] if n else "", "text": (n["text"] if n else "")[:300], "scene": c["scene"], "act": c["act"]}

    def rename_scene(self, old: str, new: str) -> dict:
        """The interface story.rename_scene: a scene's id changed; conversations set in it and visits() follow."""
        n = 0
        for cid, c in self.conversations().items():
            changed = c["scene"] == old
            if changed:
                c["scene"] = new
            changed |= self._rewrite(c, "scene", old, new)
            if changed:
                self.write_conversation(cid, c)
                n += 1
        return {"conversations": n}

    def rename_person(self, old: str, new: str) -> dict:
        """The interface story.rename_person: a character's id changed; their lines and conversations follow."""
        n = 0
        for cid, c in self.conversations().items():
            hit = False
            for node in c["nodes"]:
                if node["who"] == old:
                    node["who"], hit = new, True
            if old in c["who"]:
                c["who"], hit = [new if w == old else w for w in c["who"]], True
            if hit:
                self.write_conversation(cid, c)
                n += 1
        return {"conversations": n}

    @staticmethod
    def _rewrite(c: dict, what: str, old: str, new: str) -> bool:
        changed = False
        new_if = E.rename(c["if"], what, old, new)
        if new_if != c["if"]:
            c["if"], changed = new_if, True
        for n in c["nodes"]:
            for x in [n, *(n.get("options") or [])]:
                for k in ("if", "do"):
                    v = E.rename(x.get(k, ""), what, old, new)
                    if v != x.get(k, ""):
                        x[k], changed = v, True
            if what == "conv" and n.get("to"):
                tc, dot, tn = n["to"].partition(".")
                if tc == old:
                    n["to"], changed = new + dot + tn, True
        return changed

    def provides(self) -> list[Interface]:
        return [
            Interface("state.registry", lambda: self.registry(),
                      "() -> {vars: [{id, kind, type, values, default, name, act, notes, set_by, read_by, in_game}], undefined: "
                      "[{id, kind, set_by, read_by}], game: {items, flags}}: every flag, item and variable, with who sets and "
                      "reads it (lines, choices, locks, steps, the game), and the ids used but not defined."),
            Interface("state.sources", self.sources,
                      "(id) -> [{where: line|option|step|game, label, conv, node, chart, step, act}]: what gives the player this."),
            Interface("state.givers", self.givers,
                      "() -> {id: [{conv, name, node, scene}]}: the conversations that give the player each id (give, set, "
                      "x = …), read from the conversations alone."),
            Interface("dialogue.conversations", self.conv_list,
                      "() -> [{id, name, act, scene, when, status, who, nodes, lines, words}]: every conversation, short."),
            Interface("dialogue.texts", self.texts,
                      "() -> [{conv, name, node, who, text}]: every line's and option's words (for a search)."),
            Interface("dialogue.lines", self.lines_of,
                      "(who='') -> {conversations, lines, words, sample} for one character, or {character id: that} for all."),
            Interface("dialogue.node", self.node_info,
                      "(\"conv\" or \"conv.node\") -> {conv, name, node, kind, who, text, scene, act} or None."),
            Interface("story.checks", lambda: self.checks(), "() -> [{level, head, text, conv, node, var, fix}]: the story's checks."),
            Interface("story.rename_scene", self.rename_scene, "(old id, new id) -> {conversations}: a scene's id changed."),
            Interface("story.rename_person", self.rename_person, "(old id, new id) -> {conversations}: a character's id changed."),
        ]

    # --- changes (the page and the agents share them) ---
    def define(self, entries: list[dict]) -> dict:
        """Adds or changes registry entries, all or nothing."""
        if not isinstance(entries, list) or not entries:
            raise ValueError("vars is a list of entries: [{id, kind, type, values, default, name, act, notes}].")
        reg = {v["id"]: v for v in self.registry_raw()}
        made, changed = [], []
        for i, e in enumerate(entries):
            if not isinstance(e, dict) or "id" not in e:
                raise ValueError(f"vars[{i}] needs an id.")
            old = reg.get(e["id"])
            try:
                c = clean_var(e, old)
            except ValueError as err:
                raise ValueError(f"vars[{i}]: {err}") from None
            (changed if old else made).append(c["id"])
            reg[c["id"]] = c
        self.save_registry(list(reg.values()))
        return {"made": made, "changed": changed}

    def adopt(self, ids: list[str] | None = None) -> dict:
        """Puts the ids used but not defined into the registry, each as what it most likely is (and says which)."""
        ix = self.index()
        und = self.registry(ix)["undefined"]
        if ids:
            missing = [x for x in ids if x not in {u["id"] for u in und}]
            if missing:
                raise ValueError(f"{', '.join(missing)}: not used-but-undefined ids (state_list with undefined lists them).")
            und = [u for u in und if u["id"] in ids]
        made = []
        for u in und:
            try:
                check_var_id(u["id"])
            except ValueError:
                continue
            made.append({"id": u["id"], "kind": u["kind"]})
        if made:
            self.define(made)
        return {"made": made, "skipped": [u["id"] for u in und if u["id"] not in {m["id"] for m in made}]}

    def rename_var(self, old: str, new: str) -> dict:
        """A registry id gets a new one, and every condition, effect, lock and step that names it follows."""
        check_var_id(new)
        reg = self.registry_raw()
        if not any(v["id"] == old for v in reg):
            raise ValueError(f"No {old} in the game state.")
        if any(v["id"] == new for v in reg):
            raise ValueError(f"There is a {new} already.")
        E.as_id(new)
        for v in reg:
            if v["id"] == old:
                v["id"] = new
        self.save_registry(reg)
        n = 0
        for cid, c in self.conversations().items():
            if self._rewrite(c, "var", old, new):
                self.write_conversation(cid, c)
                n += 1
        locks = self.ctx.optional("world.rename_key", old, new, default=0)
        steps = self.ctx.optional("puzzles.rename_gid", old, new, default={"steps": 0})
        return {"id": new, "was": old, "conversations": n, "locks": locks, "steps": steps.get("steps", 0)}

    def remove_var(self, vid: str) -> dict:
        reg = self.registry_raw()
        if not any(v["id"] == vid for v in reg):
            raise ValueError(f"No {vid} in the game state.")
        t = self._trash()
        if self.state_file.exists():
            shutil.copy2(self.state_file, t / "state.json")
        self.save_registry([v for v in reg if v["id"] != vid])
        ix = self.index()
        uses = len(ix["reads"].get(vid, [])) + len(ix["sets"].get(vid, []))
        return {"removed": vid, "still_used": uses, **({"note": f"{vid} is still used in {uses} place{'s' if uses > 1 else ''}: "
                                                         "they show as not in the game state."} if uses else {})}

    def remove_conversation(self, cid: str) -> bool:
        f = self.conv_dir / f"{cid}.json"
        if not ID_RE.match(cid or "") or not f.exists():
            return False
        shutil.move(str(f), str(self._trash() / f.name))
        return True

    def trash(self) -> list[dict]:
        out = []
        t = self.ctx.data_dir / ".trash"
        for d in sorted(t.iterdir(), reverse=True) if t.is_dir() else []:
            for f in sorted(d.glob("*.json")):
                if f.name == "state.json":
                    continue
                c = self._read(f) or {}
                out.append({"id": f.stem, "name": c.get("name", ""), "deleted": d.name, "here": (self.conv_dir / f.name).exists()})
        return out

    # --- tools for AI agents ---
    def _t_state_list(self, a: dict) -> dict:
        r = self.registry()
        vs = r["vars"]
        if a.get("kind"):
            vs = [v for v in vs if v["kind"] == a["kind"]]
        q = str(a.get("query") or "").casefold()
        if q:
            vs = [v for v in vs if q in v["id"].casefold() or q in v["name"].casefold()]
        total = len(vs)
        limit = max(1, min(1000, int(a.get("limit") or 200)))
        offset = max(0, int(a.get("offset") or 0))
        vs = vs[offset:offset + limit]
        if a.get("compact", True):
            vs = [{"id": v["id"], "kind": v["kind"], "type": v["type"], "default": v["default"], "sets": len(v["set_by"]),
                   "reads": len(v["read_by"]), "in_game": v["in_game"]} for v in vs]
        out = {"vars": vs, "total": total, "undefined": [{"id": u["id"], "kind": u["kind"]} for u in r["undefined"]],
               "game": {"items": len(r["game"]["items"]), "flags": len(r["game"]["flags"])}}
        if offset + limit < total:
            out["next_offset"] = offset + limit
        return out

    def _t_state_get(self, a: dict) -> dict:
        r = self.registry()
        v = next((v for v in r["vars"] if v["id"] == a["id"]), None) or next((u for u in r["undefined"] if u["id"] == a["id"]), None)
        if v is None:
            raise ValueError(f"No {a['id']} in the game state, and nothing uses it (state_list lists them).")
        return v

    def _t_state_define(self, a: dict) -> dict:
        return self.define(a["vars"])

    def _t_state_adopt(self, a: dict) -> dict:
        return self.adopt(a.get("ids"))

    def _t_state_rename(self, a: dict) -> dict:
        return self.rename_var(a["id"], a["new_id"])

    def _t_state_remove(self, a: dict) -> dict:
        return self.remove_var(a["id"])

    def _t_conv_list(self, a: dict) -> dict:
        cs = self.conv_list()
        for k in ("act", "scene"):
            if a.get(k):
                cs = [c for c in cs if c[k] == str(a[k])]
        if a.get("who"):
            cs = [c for c in cs if a["who"] in c["who"]]
        q = str(a.get("query") or "").casefold()
        if q:
            cs = [c for c in cs if q in c["name"].casefold() or q in c["id"]]
        return {"conversations": cs, "total": len(cs)}

    def _t_conv_get(self, a: dict) -> dict:
        c = self.conversation(a["id"])
        if c is None:
            raise ValueError(f"No conversation {a['id']} (conversation_list lists them).")
        if a.get("compact"):
            c = {**c, "nodes": [{k: v for k, v in n.items() if v not in ("", [], None) and k not in ("x", "y")} for n in c["nodes"]]}
        c["checks"] = [{k: i[k] for k in ("level", "head", "text", "node") if k in i} for i in self.checks(conv=a["id"])]
        return c

    CONV_FIELDS = ("name", "act", "scene", "when", "who", "start", "if", "status", "notes", "auto")

    def _check_conv_fields(self, f: dict) -> None:
        for k, v in f.items():
            if k == "who":
                if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                    raise ValueError("who is a list of character ids.")
            elif k == "auto":
                if not isinstance(v, bool):
                    raise ValueError("auto is true or false.")
            elif not isinstance(v, (str, int)) or isinstance(v, bool):
                raise ValueError(f"{k} is text.")
        cat = self._catalog()
        if cat is None:
            return
        if f.get("scene") and f["scene"] not in {s for s, _ in cat.get("scenes") or []}:
            raise ValueError(f"No scene {f['scene']} in the world.")
        if f.get("act") and str(f["act"]) not in {x for x, _ in cat.get("acts") or []}:
            raise ValueError(f"No act {f['act']} in the world (its acts: {', '.join(x for x, _ in cat.get('acts') or [])}).")
        people = self._cast_ids(cat)
        bad = [w for w in f.get("who") or [] if w not in people]
        if bad:
            raise ValueError(f"Not characters of the cast: {', '.join(bad)} (cast_list lists them; player is the player).")

    def _t_conv_new(self, a: dict) -> dict:
        fields = {k: a[k] for k in self.CONV_FIELDS if k in a}
        self._check_conv_fields(fields)
        if a.get("id"):
            if not ID_RE.match(a["id"]):
                raise ValueError("A conversation's id is 1 to 64 small letters (a-z), digits and _.")
            if self.conversation(a["id"]) or (self.conv_dir / f"{a['id']}.json").exists():
                raise ValueError(f"There is a conversation {a['id']} already.")
            cid = a["id"]
        else:
            cid = self.new_conv_id(a["name"])
        doc = {"auto": True, **fields, "act": str(fields.get("act") or ""), "nodes": []}
        self.write_conversation(cid, doc, rev="agent:" + secrets.token_hex(3))
        out = {"id": cid}
        if a.get("nodes") or a.get("links"):
            out.update(self._t_conv_edit({"id": cid, **{k: a[k] for k in ("nodes", "start") if k in a}}))
        return out

    def _t_conv_edit(self, a: dict) -> dict:
        """Changes a conversation in one go, all or nothing: its fields, nodes (new or changed, by id), removed nodes."""
        cid = a["id"]
        c = self.conversation(cid)
        if c is None:
            raise ValueError(f"No conversation {cid} (conversation_list lists them).")
        fields = {k: a[k] for k in self.CONV_FIELDS if k in a}
        self._check_conv_fields(fields)
        for k, v in fields.items():
            c[k] = str(v) if k == "act" else v
        by = {n["id"]: n for n in c["nodes"]}
        made, notes = [], []
        cat = self._catalog()
        people = self._cast_ids(cat)
        for i, nd in enumerate(a.get("nodes") or []):
            if not isinstance(nd, dict):
                raise ValueError(f"nodes[{i}] is an object.")
            bad = [k for k in nd if k not in ("id", *NODE_FIELDS)]
            if bad:
                raise ValueError(f"nodes[{i}]: unknown fields {', '.join(bad)} (a node has id, {', '.join(NODE_FIELDS)}).")
            nid = nd.get("id")
            if nid is None or nid not in by:
                nid = nid or self._new_node_id(by)
                if not isinstance(nid, str) or not NODE_RE.match(nid):
                    raise ValueError(f"nodes[{i}]: a node's id is 1 to 32 small letters, digits and _ (got {nid!r}).")
                base = {"id": nid, "kind": nd.get("kind") or "line"}
                made.append(nid)
            else:
                base = dict(by[nid])
            merged = {**base, **{k: v for k, v in nd.items() if k != "id"}}
            if merged.get("kind") not in ("choice", "branch") and "options" not in nd:
                merged["options"] = []      # a choice made a line: its options go (refused only when given)
            try:
                n = clean_node(merged, f"nodes[{i}]: ")
            except ValueError as e:
                raise ValueError(str(e)) from None
            if people is not None and n["who"] and n["who"] not in people:
                raise ValueError(f"nodes[{i}]: {n['who']} isn't a character of the cast (cast_list lists them; player is the player).")
            if nid not in by:
                c["nodes"].append(n)
            else:
                c["nodes"][c["nodes"].index(by[nid])] = n
            by[nid] = n
        gone = set(a.get("remove_nodes") or [])
        unknown = [x for x in gone if x not in by]
        if unknown:
            raise ValueError(f"No node {', '.join(map(str, unknown))} in this conversation to remove.")
        if gone:
            c["nodes"] = [n for n in c["nodes"] if n["id"] not in gone]
            cut = 0
            for n in c["nodes"]:
                if n["next"] in gone:
                    n["next"], cut = "", cut + 1
                for o in n["options"]:
                    if o["next"] in gone:
                        o["next"], cut = "", cut + 1
            if cut:
                notes.append(f"{cut} link{'s' if cut > 1 else ''} to the removed nodes went with them.")
            if c["start"] in gone:
                c["start"] = c["nodes"][0]["id"] if c["nodes"] else ""
                notes.append(f"The start was removed: it starts at {c['start'] or 'nothing'} now.")
        ids = {n["id"] for n in c["nodes"]}
        for n in c["nodes"]:
            for t in [n["next"], *(o["next"] for o in n["options"])]:
                if t and t not in ids:
                    raise ValueError(f"{n['id']} goes on to {t}, which isn't a node of this conversation (add it in the same call).")
        if "start" in a and a["start"] not in ids:
            raise ValueError(f"start: {a['start']} isn't a node of this conversation.")
        if not c["start"] and c["nodes"]:
            c["start"] = c["nodes"][0]["id"]
        self._place_new(c, made)
        self.write_conversation(cid, c, rev="agent:" + secrets.token_hex(3))
        out = self._t_conv_get({"id": cid, "compact": True})
        out["made"], out["notes"] = made, notes
        return out

    @staticmethod
    def _new_node_id(by: dict) -> str:
        k = len(by) + 1
        while f"n{k}" in by:
            k += 1
        return f"n{k}"

    @staticmethod
    def _place_new(c: dict, made: list[str]) -> None:
        """New nodes from an agent go below the node that leads to them, covering no other card (place_nodes)."""
        place_nodes(c, set(made))

    def _t_conv_delete(self, a: dict) -> dict:
        if not self.remove_conversation(a["id"]):
            raise ValueError(f"No conversation {a['id']}.")
        steps = [t for t in self.index()["talks"] if t["talk"].partition(".")[0] == a["id"]]
        return {"removed": a["id"], **({"note": f"{len(steps)} puzzle step{'s' if len(steps) > 1 else ''} pointed at it and now "
                                                "show as broken (conversation_restore puts it back)."} if steps else {})}

    def _t_conv_restore(self, a: dict) -> dict:
        if not a.get("id"):
            return {"trash": self.trash()}
        hit = next((x for x in self.trash() if x["id"] == a["id"] and (not a.get("deleted") or x["deleted"] == a["deleted"])), None)
        if hit is None:
            raise ValueError(f"No conversation {a['id']} in the trash (conversation_restore with no id lists it).")
        if hit["here"]:
            raise ValueError(f"There is a conversation {a['id']} already: change or remove it first.")
        shutil.move(str(self.ctx.data_dir / ".trash" / hit["deleted"] / f"{a['id']}.json"), str(self.conv_dir / f"{a['id']}.json"))
        return {"restored": a["id"], "name": hit["name"]}

    def _t_check(self, a: dict) -> dict:
        out = self.checks(conv=a.get("conversation") or "")
        n = len(out)
        level = a.get("level")
        if level:
            out = [i for i in out if LEVELS[i["level"]] <= LEVELS[level]]
        return {"checks": out[:300], "total": n, **({"more": len(out) - 300} if len(out) > 300 else {})}

    def tools(self) -> list[Tool]:
        S = {"type": "string"}
        var = {"type": "object", "description": "{id, kind: flag|item|var, type: bool|int|float|string|enum (a var's), "
               "values: [..] (an enum's), default: the start value, name, act: the act it belongs to, notes}"}
        node = {"type": "object", "description": "{id (new or existing; left out: a new one), kind: line|choice|branch|hub|jump|end, "
                "who: the speaker's character id (player: the player; '' a narrator), text, if: a condition, do: effects, next: "
                "the node after it, options: [{text, if, do, next}] (a choice's; a branch's are its ways: the first whose if holds is "
                "taken, else next), to: 'conversation' or 'conversation.node' "
                "(a jump's), notes}. Conditions and effects use Cassetto's language: has(item), count(item), visits(scene), "
                "seen(conv.node), act(), state(group), and/or/not, == != < > + - * /; effects set(flag) unset(flag) "
                "give(item[, n]) take(item[, n]) x = …, x += …, separated by ;. Only the fields given change."}
        conv_props = {"name": S, "act": S, "scene": S, "when": {"type": "string", "description": "a state of the act ('' any)"},
                      "who": {"type": "array", "items": S, "description": "the characters in it"}, "start": S,
                      "if": {"type": "string", "description": "when the player can have it (a condition)"},
                      "status": {"type": "string", "enum": list(STATUSES)}, "notes": S,
                      "auto": {"type": "boolean", "description": "Story's page lays it out as it is read after every change "
                               "(new conversations: true); set false to keep x/y you give the nodes"}}
        return titled([
            Tool("state_list", "The game state: every flag, item and variable with how many things set and read it, whether the "
                 "game has it, and the ids used (in locks, steps, lines) but not defined. Filter by kind or query.",
                 schema({"kind": {"type": "string", "enum": list(KINDS)}, "query": S, "compact": {"type": "boolean"},
                         "limit": {"type": "integer"}, "offset": {"type": "integer"}}), self._t_state_list, read_only=True),
            Tool("state_get", "One id of the game state in full: what it is, and every line, choice, lock, step and game "
                 "file that sets or reads it.", schema({"id": S}, ("id",)), self._t_state_get, read_only=True),
            Tool("state_define", "Adds flags, items and variables to the game state, or changes them (only the fields given). "
                 "All or nothing: nothing is saved if one entry is wrong.",
                 schema({"vars": {"type": "array", "items": var}}, ("vars",)), self._t_state_define),
            Tool("state_adopt", "Adds the ids used in locks, steps and lines but not in the game state yet, each as what it "
                 "most likely is (its lock's type, its step's kind, the game's lists): says what it picked.",
                 schema({"ids": {"type": "array", "items": S}}), self._t_state_adopt),
            Tool("state_rename", "Gives an id of the game state a new one; every condition, effect, lock and step that names "
                 "it follows.", schema({"id": S, "new_id": S}, ("id", "new_id")), self._t_state_rename),
            Tool("state_remove", "Takes an id out of the game state (a copy of the registry goes to the trash). What still uses "
                 "it shows as not in the game state.", schema({"id": S}, ("id",)), self._t_state_remove, destructive=True),
            Tool("conversation_list", "The conversations: id, name, act, scene, state, who is in them, lines and words. Filter by "
                 "act, scene, who or query.", schema({"act": S, "scene": S, "who": S, "query": S}), self._t_conv_list, read_only=True),
            Tool("conversation_get", "One conversation: its nodes (lines, choices, hubs, jumps, ends) and its checks. compact: "
                 "leaves out empty fields and positions.", schema({"id": S, "compact": {"type": "boolean"}}, ("id",)),
                 self._t_conv_get, read_only=True),
            Tool("conversation_new", "A new conversation, in a scene and state of an act, with its first nodes if given.",
                 schema({"name": S, "id": S, **conv_props, "nodes": {"type": "array", "items": node}}, ("name",)), self._t_conv_new),
            Tool("conversation_edit", "Changes a conversation in one call, all or nothing: its fields, nodes (new ones, or changes "
                 "to existing ones by id), and remove_nodes. Every next must be a node of the conversation once the call is done.",
                 schema({"id": S, **conv_props, "nodes": {"type": "array", "items": node},
                         "remove_nodes": {"type": "array", "items": S}}, ("id",)), self._t_conv_edit),
            Tool("conversation_delete", "Puts a conversation in the trash (conversation_restore puts it back).",
                 schema({"id": S}, ("id",)), self._t_conv_delete, destructive=True),
            Tool("conversation_restore", "Puts a deleted conversation back from the trash. With no id: lists the trash.",
                 schema({"id": S, "deleted": S}), self._t_conv_restore),
            Tool("story_check", "The story's checks, worst first: ids never set or never read or needed before they are set, "
                 "mistakes in conditions and effects, lines nothing leads to, speakers who aren't in the scene then, steps that "
                 "point at no line. conversation: only one; level: error, warn or info and worse.",
                 schema({"conversation": S, "level": {"type": "string", "enum": list(LEVELS)}}), self._t_check, read_only=True),
            *self._sim_tools(),
        ], {
            "state_list": ("Read the game state", ""), "state_get": ("Read a game state id", "id"),
            "state_define": ("Changed the game state", ""), "state_adopt": ("Added used ids to the game state", ""),
            "state_rename": ("Renamed a game state id", "id"), "state_remove": ("Removed a game state id", "id"),
            "conversation_list": ("Read the conversations", ""), "conversation_get": ("Read a conversation", "id"),
            "conversation_new": ("Made a conversation", "name"), "conversation_edit": ("Changed a conversation", "id"),
            "conversation_delete": ("Deleted a conversation", "id"), "conversation_restore": ("Restored a conversation", "id"),
            "story_check": ("Checked the story", "conversation"),
            "simulate": ("Played the game through", ""), "journey_list": ("Read the journeys", ""),
            "journey_save": ("Saved a journey", "name"), "journey_check": ("Replayed the journeys", "id"),
            "journey_delete": ("Deleted a journey", "id"),
            "game_dialogues": ("Read the game's dialogue files", ""), "dialogue_import": ("Imported the game's dialogues", "")})

    def _sim_tools(self) -> list[Tool]:
        from .story_import import import_tools
        from .story_sim import sim_tools
        return [*sim_tools(self), *import_tools(self)]

    # --- HTTP ---
    def page_data(self) -> dict:
        ix = self.index()
        cat = ix["cat"]
        reg = self.registry(ix)
        cast = (self.ctx.optional("characters.cast") or {}).get("characters")
        return {
            "registry": reg, "conversations": list(ix["convs"].values()), "checks": self.checks(ix),
            "ctx": {k: v for k, v in ix["ctx"].items() if k != "vars"},
            "world": None if cat is None else {
                "scenes": [[s["id"], s["name"], str(s["act"])] for s in cat.get("hierarchy") or [] if not s.get("delete")],
                "acts": cat.get("acts") or [], "groups": cat.get("groups") or [], "states": cat.get("states") or {},
                "people": cat.get("people") or [], "people_at": cat.get("people_at") or {}, "start": cat.get("start", ""),
                "locks": cat.get("locks") or []},
            "cast": [{"id": c["id"], "name": c["name"], "color": c.get("color", ""), "tone": c.get("tone", ""),
                      "logline": c.get("logline", "")} for c in cast] if cast is not None else
                    [{"id": PLAYER, "name": "The player"}] + [{"id": p, "name": n} for p, n in (cat or {}).get("people") or []],
            "charts": [{"id": ch["id"], "name": ch["name"], "act": ch.get("act"),
                        "steps": [{"id": n["id"], "title": n.get("title", ""), "kind": n.get("kind", ""), "talk": n.get("talk", ""),
                                   "gid": n.get("gid", "")} for n in ch.get("nodes") or [] if n.get("kind") not in ("setup",)]}
                       for ch in ix["charts"]],
            "game_linked": bool((self.ctx.optional("world.game") or {}).get("linked")),
            "problems": self.problems(),
        }

    def handle(self, h, method: str, parts: list[str], q: dict):
        rest = parts[1:]
        if rest == ["data"] and method == "GET":
            return h._json(self.page_data())
        if rest == ["state"] and method == "PUT":
            b = h._jbody()
            reg = self.save_registry(b.get("vars") if isinstance(b.get("vars"), list) else [])
            self.ctx.core.settle(self.id, what="state")
            return h._json({"ok": True, "vars": reg})
        if rest == ["state", "rename"] and method == "POST":
            b = h._jbody()
            out = self.rename_var(str(b.get("id", "")), b.get("new", ""))
            self.ctx.core.settle(self.id, what="state")
            return h._json(out)
        if rest == ["state", "adopt"] and method == "POST":
            b = h._jbody()
            out = self.adopt(b.get("ids") or None)
            self.ctx.core.settle(self.id, what="state")
            return h._json(out)
        if rest == ["new"] and method == "POST":
            b = h._jbody()
            name = " ".join(str(b.get("name") or "").split()) or "New conversation"
            cid = self.new_conv_id(name)
            fields = {k: b[k] for k in ("act", "scene", "when", "who") if k in b}
            self._check_conv_fields(fields)
            d = self.write_conversation(cid, {"name": name, "auto": b.get("auto", True) is True, **fields, "nodes": b.get("nodes") or [
                {"id": "n1", "kind": "line", "who": (fields.get("who") or [""])[0], "text": "", "next": "", "x": 0, "y": 0}]})
            self.ctx.core.settle(self.id, conversation=cid, created=True)
            return h._json({"id": cid, "conversation": d})
        if len(rest) == 2 and rest[0] == "conversations":
            cid = rest[1]
            if method == "GET":
                return h._json({"id": cid, "conversation": self.conversation(cid)})
            if method == "PUT":
                d = self.write_conversation(cid, h._jbody())
                self.ctx.core.settle(self.id, conversation=cid)
                return h._json({"ok": True, "conversation": d, "checks": self.checks(conv=cid)})
            if method == "DELETE":
                self.remove_conversation(cid)
                self.ctx.core.settle(self.id, conversation=cid, deleted=True)
                return h._json({"ok": True})
        if rest == ["restore"] and method == "POST":
            out = self._t_conv_restore({"id": str(h._jbody().get("id") or "")})
            self.ctx.core.settle(self.id, conversation=out.get("restored"), restored=True)
            return h._json(out)
        if rest == ["link-step"] and method == "POST":
            b = h._jbody()
            return h._json(self.ctx.require("puzzles.set_step_talk", str(b.get("chart", "")), str(b.get("step", "")), str(b.get("talk") or "")))
        if rest in (["game-dialogues"], ["import"]):
            from .story_import import handle as import_handle
            return import_handle(self, h, method, rest)
        if rest[:1] == ["sim"] or rest[:1] == ["journeys"]:
            from .story_sim import handle as sim_handle
            return sim_handle(self, h, method, rest, q)
        return h._err(404, "no such API")

    def page(self, html: str) -> str:
        i = html.find("<script")
        bridge = '<script src="/shared/theme.js"></script>\n<script src="/shared/keys.js"></script>\n<script src="/shared/cassetto-bridge.js"></script>\n'
        html = html[:i] + bridge + html[i:] if i >= 0 else html + bridge
        return with_suite_look(html)

    def fingerprint(self) -> str:
        if not self.ctx:
            return ""
        items = []
        for f in [self.state_file, *sorted(self.conv_dir.glob("*.json")), *sorted(self.journey_dir.glob("*.json"))]:
            try:
                st = f.stat()
            except OSError:
                continue
            items.append(f"{f.parent.name}/{f.name}:{st.st_mtime_ns}:{st.st_size}")
        return "|".join(items)

    def summary(self) -> dict:
        convs = self.conversations()
        return {"conversations": len(convs), "lines": sum(1 for c in convs.values() for n in c["nodes"] if n["kind"] == "line"),
                "state": len(self.registry_raw()), "problems": self.problems()}
