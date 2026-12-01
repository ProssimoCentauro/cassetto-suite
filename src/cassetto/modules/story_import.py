"""Story's import of the conversations a linked game already has.

The connector reads the game's dialogue files (plastico/connectors/dialogue_formats.py: Dialogue Manager, Dialogic,
Yarn, Ink, JSON dialogue graphs, and what a framework's connector knows of its own) into plain graphs, through the
interface world.game_dialogues. Here they become Story's conversations:

- each file is one conversation, its id from the file's name; `source` says which file it came from and the file's
  hash, so Story can say when the game's file has changed since (and read it again, keeping where its nodes were
  placed and what was changed in the conversation itself);
- speakers become the cast's characters when one matches (its id, its name, its first name); a narrator speaks with
  no one; the others keep their name as an id and the checks say they aren't in the cast;
- a jump to a title in another file goes to that conversation (Yarn's titles are the whole game's, Dialogic's
  `timeline/label`, Ink's knots);
- every condition and effect is checked: what Cassetto's language can't say is moved, as written, to the node's
  notes and listed, never guessed; a branch way that loses its condition shows in the checks;
- the flags, items and variables the conversations use and the game state doesn't have yet are added, each as what
  its use says it is (give/take/has/count: an item; set/unset or true/false: a flag; a number or text: a variable).
Nothing is written into the game.
"""
from __future__ import annotations

import re
import shutil
import time
import unicodedata

from ..core import expr as E

MAX_LIST_PROBLEMS = 5
NARRATOR = {"narrator", "narration", "narrative", "description", "none", "nobody", "system"}


def slug(s: str, n: int = 60) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:n].strip("_")


def _game(mod) -> dict:
    g = mod.ctx.optional("world.game_dialogues")
    if g is None:
        return {"linked": False, "connector": "", "conversations": [], "unread": [], "more": False,
                "error": "The game is reached through Plastico, which isn't in this project."}
    return g


def _imported(convs: dict) -> dict[str, dict]:
    """{game file: conversation} for the conversations imported from the game."""
    return {c["source"]["file"]: c for c in convs.values() if c.get("source")}


def _unsaid(g: dict) -> list[str]:
    """What a file's conditions and effects say that Cassetto's language can't (the same words the import uses)."""
    out = []
    for n in g["nodes"]:
        for field, holder, label in [("if", n, ""), ("do", n, "")] + \
                [(f, o, f"{'option' if n['kind'] == 'choice' else 'way'} {i + 1}, ")
                 for i, o in enumerate(n.get("options") or []) for f in ("if", "do")]:
            src = (holder.get(field) or "").strip()
            if not src:
                continue
            r = E.analyze(src, field, None)
            if not r["ok"]:
                why = r["errors"][0]["msg"] if r["errors"] else "it can't be read"
                out.append(f"{n['id']}: {label}{'condition' if field == 'if' else 'effect'} “{src[:80]}”: kept in its notes ({why})")
    return out


def game_dialogues(mod) -> dict:
    """The game's dialogue files, short, each with what Story has of it: new, imported (the same), changed in the game."""
    g = _game(mod)
    have = _imported(mod.conversations())
    files = []
    for c in g.get("conversations") or []:
        mine = have.get(c["file"])
        status = "new" if mine is None else "imported" if mine["source"].get("hash") == c["hash"] else "changed"
        problems = c["problems"] + _unsaid(c)
        files.append({"file": c["file"], "format": c["format"], "name": c["name"], "lines": c["lines"],
                      "nodes": len(c["nodes"]), "speakers": c["speakers"][:12], "scenes": c.get("scenes") or [],
                      "problems": len(problems), "problem": problems[:MAX_LIST_PROBLEMS],
                      "status": status, "conversation": mine["id"] if mine else "",
                      "conversation_name": mine["name"] if mine else ""})
    return {"linked": g.get("linked", False), "connector": g.get("connector", ""), "error": g.get("error", ""),
            "files": files, "unread": g.get("unread") or [], "more": g.get("more", False)}


# ---------------------------------------------------------------- reading what each id is from how it is used
COMPARE = {"==", "!=", "<", ">", "<=", ">="}
ARITH = {"+", "-", "*", "/"}


def _lit(n: dict) -> str:
    t = n.get("t")
    if t == "num":
        return "float" if n.get("float") else "int"
    return {"str": "string", "bool": "bool"}.get(t, "")


def _hints(ast: dict, out: dict, top: bool = True) -> None:
    """Adds {id: set of hints} from one condition or effects tree."""
    if not isinstance(ast, dict):
        return
    t = ast.get("t")

    def hint(name, h):
        out.setdefault(name, set()).add(h)

    if t == "do":
        for s in ast["body"]:
            _hints(s, out, False)
    elif t == "assign":
        lt = _lit(ast["x"])
        if ast["op"] != "=":
            hint(ast["name"], "float" if lt == "float" else "int")
        elif lt:
            hint(ast["name"], lt)
        _hints(ast["x"], out, False)
    elif t == "call":
        a = ast["args"][0] if ast["args"] else None
        name = a.get("name") if isinstance(a, dict) and a.get("t") == "id" else None
        if name and ast["fn"] in ("give", "take", "has", "count"):
            hint(name, "item")
        elif name and ast["fn"] in ("set", "unset"):
            hint(name, "bool")
        for x in ast["args"][1:]:
            _hints(x, out, False)
    elif t == "bin":
        a, b, op = ast["a"], ast["b"], ast["op"]
        for x, y in ((a, b), (b, a)):
            if x.get("t") == "id":
                if op in COMPARE and _lit(y):
                    hint(x["name"], _lit(y))
                elif op in ARITH:
                    hint(x["name"], _lit(y) if _lit(y) in ("int", "float") else "int")
                elif op in ("and", "or"):
                    hint(x["name"], "bool")
        _hints(a, out, False)
        _hints(b, out, False)
    elif t == "un":
        if ast["x"].get("t") == "id" and ast["op"] == "not":
            hint(ast["x"]["name"], "bool")
        elif ast["x"].get("t") == "id" and ast["op"] == "-":
            hint(ast["x"]["name"], "int")
        _hints(ast["x"], out, False)
    elif t == "id" and top:
        hint(ast["name"], "bool")


def _entry(vid: str, hints: set, default) -> dict:
    if "item" in hints:
        return {"id": vid, "kind": "item"}
    if default is not None:
        if isinstance(default, bool):
            return {"id": vid, "kind": "flag", "default": default}
        if isinstance(default, int):
            return {"id": vid, "kind": "var", "type": "int", "default": default}
        if isinstance(default, float):
            return {"id": vid, "kind": "var", "type": "float", "default": default}
        if isinstance(default, str):
            return {"id": vid, "kind": "var", "type": "string", "default": default}
    for h, e in (("float", {"kind": "var", "type": "float"}), ("int", {"kind": "var", "type": "int"}),
                 ("string", {"kind": "var", "type": "string"})):
        if h in hints:
            return {"id": vid, **e}
    return {"id": vid, "kind": "flag"}


# ---------------------------------------------------------------- one file into a conversation
class _Batch:
    def __init__(self, mod, picked: list[dict], have: dict[str, dict]):
        self.mod = mod
        cast = (mod.ctx.optional("characters.cast") or {}).get("characters")
        cat = mod.ctx.optional("world.catalog") or {}
        people = [(c["id"], c.get("name") or c["id"]) for c in cast] if cast is not None else list(cat.get("people") or [])
        self.cast_ids = {p for p, _ in people} | {"player"}
        self.by_key: dict[str, str] = {"player": "player", "the player": "player"}
        for pid, name in people:                        # the id, the name, the first name: the first that is free wins
            for k in (pid, pid.lower(), slug(pid), name.lower(), slug(name)):
                self.by_key.setdefault(k, pid)
        for pid, name in people:
            first = name.split()[0].lower() if name.split() else ""
            if first:
                self.by_key.setdefault(first, pid)
                self.by_key.setdefault(slug(first), pid)
        self.scene_act = {s["id"]: str(s.get("act") or "") for s in cat.get("hierarchy") or [] if not s.get("delete")}
        self.unknown_speakers: dict[str, list[str]] = {}
        # where every title of every file is: the ones being imported and the ones imported before
        self.titles: dict[str, list[tuple[str, str]]] = {}
        self.stems: dict[str, list[str]] = {}
        self.cid_of: dict[str, str] = {}
        taken = set(mod.conversations()) | {f.stem for f in mod.conv_dir.glob("*.json")}
        for f, c in have.items():
            self.cid_of[f] = c["id"]
        for g in picked:
            if g["file"] in have:
                continue
            base = slug(g["name"]) or slug(g["file"].rsplit("/", 1)[-1].rsplit(".", 1)[0]) or "talk"
            cid, k = base, 2
            while cid in taken:
                cid, k = f"{base[:58]}_{k}", k + 1
            taken.add(cid)
            self.cid_of[g["file"]] = cid
        for f, c in have.items():
            if f not in {g["file"] for g in picked}:
                for t, nid in (c["source"].get("titles") or {}).items():
                    self.titles.setdefault(t, []).append((c["id"], nid))
                self._stem(f, c["id"])
        for g in picked:
            for t, nid in g["titles"].items():
                self.titles.setdefault(t, []).append((self.cid_of[g["file"]], nid))
            self._stem(g["file"], self.cid_of[g["file"]])

    def _stem(self, file: str, cid: str) -> None:
        stem = file.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        for k in {stem, stem.lower()}:
            self.stems.setdefault(k, []).append(cid)

    def speaker(self, raw: str, file: str) -> str:
        r = " ".join(raw.split())
        if not r:
            return ""
        for k in (r, r.lower(), slug(r)):
            if k in self.by_key:
                return self.by_key[k]
        if r.lower() in NARRATOR:
            return ""
        self.unknown_speakers.setdefault(r, [])
        if file not in self.unknown_speakers[r]:
            self.unknown_speakers[r].append(file)
        return (slug(r, 64) or r[:64])

    def resolve(self, title: str, cid: str) -> str:
        """A title of another file: 'conversation.node' (or 'conversation' for its start), '' when none has it."""
        t = title.strip()
        for cand in (t, t.rstrip("/")):
            hits = [h for h in self.titles.get(cand, []) if h[0] != cid] or self.titles.get(cand, [])
            if hits:
                return f"{hits[0][0]}.{hits[0][1]}"
        if "/" in t:                       # `file/title` (Dialogic's timeline/label; `file/` is its start)
            bare = t.rstrip("/")
            left, right = (bare, "") if t.endswith("/") else bare.rsplit("/", 1)
            left = left.rsplit("/", 1)[-1]
            convs = self.stems.get(left) or self.stems.get(left.lower()) or []
            if convs:
                if not right:
                    return convs[0]
                hit = [h for h in self.titles.get(right, []) if h[0] == convs[0]]
                return f"{convs[0]}.{hit[0][1]}" if hit else ""
        convs = self.stems.get(t) or self.stems.get(t.lower()) or []
        return convs[0] if convs else ""


def _note(n: dict, text: str) -> None:
    n["notes"] = f"{n['notes']}\n{text}" if n.get("notes") else text


def _convert(B: _Batch, g: dict, cid: str, problems: list[str], hints: dict) -> dict:
    """The conversation a file makes (not saved). Raises ValueError when it can't be one."""
    from .story import MAX_NODES, MAX_OPTIONS, MAX_TEXT
    waiting: dict[str, str] = {}
    if len(g["nodes"]) > MAX_NODES:
        raise ValueError(f"it has {len(g['nodes'])} nodes; a conversation has up to {MAX_NODES}.")
    nodes = []
    for raw in g["nodes"]:
        n = {k: raw.get(k, "") for k in ("id", "kind", "who", "text", "if", "do", "next", "to", "notes")}
        n["options"] = [dict(o) for o in raw.get("options") or []]
        if len(n["options"]) > MAX_OPTIONS:
            raise ValueError(f"{n['id']} has {len(n['options'])} options; a choice has up to {MAX_OPTIONS}.")
        n["who"] = B.speaker(n["who"], g["file"]) if n["kind"] == "line" else ""
        if len(n["text"]) > MAX_TEXT:
            _note(n, f"In the game the line goes on: …{n['text'][MAX_TEXT - 1:MAX_TEXT + 400]}")
            n["text"] = n["text"][:MAX_TEXT - 1] + "…"
            problems.append(f"{n['id']}: the line is longer than {MAX_TEXT} characters: cut, the rest is in its notes.")
        if raw.get("goto_title"):
            to = B.resolve(raw["goto_title"], cid)
            if to:
                n["to"] = to
            else:
                _note(n, f"In the game it goes to {raw['goto_title']}, which isn't in the files imported (yet).")
                problems.append(f"{n['id']}: it goes to {raw['goto_title']}, which no imported dialogue file has (yet).")
                waiting[n["id"]] = raw["goto_title"]
        for field, mode, holder, label in [("if", "if", n, ""), ("do", "do", n, "")] + \
                [(f, f, o, f"{'option' if n['kind'] == 'choice' else 'way'} {i + 1}, ")
                 for i, o in enumerate(n["options"]) for f in ("if", "do")]:
            src = (holder.get(field) or "").strip()
            if not src:
                continue
            r = E.analyze(src, mode, None)
            if r["ok"]:
                _hints(r["ast"], hints)
                continue
            why = r["errors"][0]["msg"] if r["errors"] else "it can't be read"
            _note(n, f"In the game, {label}{'when' if field == 'if' else 'does'}: {src}  (Cassetto can't say this: {why})")
            problems.append(f"{n['id']}: {label}{'condition' if field == 'if' else 'effect'} “{src[:80]}”: kept in its notes ({why})")
            holder[field] = ""
        if len(n["notes"]) > MAX_TEXT:
            n["notes"] = n["notes"][:MAX_TEXT - 1] + "…"
        nodes.append(n)
    who = list(dict.fromkeys(n["who"] for n in nodes if n["who"] and n["who"] != "player"))
    scenes = [s for s in g.get("scenes") or [] if s in B.scene_act]
    return {"name": g["name"][:1].upper() + g["name"][1:], "start": g["start"], "who": who[:40],
            "scene": scenes[0] if len(scenes) == 1 else "", "act": B.scene_act.get(scenes[0], "") if len(scenes) == 1 else "",
            "status": "built", "nodes": nodes, "auto": True,
            "notes": f"Imported from the game's {g['file']} ({g['format']})." +
                     (f" Used in {', '.join(scenes)}." if len(scenes) > 1 else ""),
            "source": {"file": g["file"], "format": g["format"], "hash": g["hash"], "titles": g["titles"],
                       "waiting": waiting, "at": int(time.time() * 1000), "laid": False}}


def import_dialogues(mod, files: list[str] | None = None, update: bool = False) -> dict:
    """Imports the game's dialogue files (all, or `files`) as conversations. A file imported before is read again only
    with update (its conversation's own fields and its nodes' places stay; the old one goes to the trash)."""
    if files is not None and (not isinstance(files, list) or not all(isinstance(f, str) for f in files)):
        raise ValueError("files is a list of the game's dialogue files, as game_dialogues lists them.")
    g = _game(mod)
    if g.get("error") and not g.get("conversations"):
        raise ValueError(g["error"])
    found = {c["file"]: c for c in g.get("conversations") or []}
    if files:
        missing = [f for f in files if f not in found]
        if missing:
            unread = {u["file"]: u.get("error", "") for u in g.get("unread") or []}
            raise ValueError("; ".join(f"{f}: {unread[f]}" if f in unread else f"{f}: not a dialogue file of the game"
                                       for f in missing[:10]) + " (game_dialogues lists them).")
    convs = mod.conversations()
    have = _imported(convs)
    picked, skipped = [], []
    for f in (files or list(found)):
        c = found[f]
        mine = have.get(f)
        if mine is not None and not update:
            same = mine["source"].get("hash") == c["hash"]
            skipped.append({"file": f, "conversation": mine["id"],
                            "why": "imported already" + ("" if same else ", and changed in the game since: update reads it again")})
            continue
        picked.append(c)
    if not picked:
        return {"imported": [], "updated": [], "skipped": skipped, "defined": [], "speakers_not_in_cast": {}, "problems": 0}
    B = _Batch(mod, picked, have)
    hints: dict[str, set] = {}
    out_new, out_upd, notes_all = [], [], 0
    docs: list[tuple[str, dict, dict | None]] = []
    from .story import clean_conversation
    for c in picked:
        cid = B.cid_of[c["file"]]
        problems = list(c["problems"])
        try:
            doc = _convert(B, c, cid, problems, hints)
            old = have.get(c["file"])
            if old is not None:
                at = {n["id"]: (n["x"], n["y"]) for n in old["nodes"]}
                for n in doc["nodes"]:
                    if n["id"] in at:
                        n["x"], n["y"] = at[n["id"]]
                # laid out before and every node where it was: nothing to do; a new node, or places that were only
                # the importer's guess: the page lays it out
                doc["source"]["laid"] = (old.get("source") or {}).get("laid") is not False and all(n["id"] in at for n in doc["nodes"])
                doc.update({k: old[k] for k in ("name", "act", "scene", "when", "who", "if", "status", "notes", "auto")})
                doc["created"] = old.get("created", 0)
            clean_conversation(cid, doc)
        except ValueError as e:
            skipped.append({"file": c["file"], "why": f"can't be a conversation: {e}"})
            continue
        docs.append((cid, doc, have.get(c["file"])))
        notes_all += len(problems)
        row = {"file": c["file"], "id": cid, "name": doc["name"], "lines": c["lines"], "problems": problems[:8],
               **({"more_problems": len(problems) - 8} if len(problems) > 8 else {})}
        (out_upd if have.get(c["file"]) else out_new).append(row)
    # the game state: what they use that it doesn't have
    reg = {v["id"] for v in mod.registry_raw()}
    declared = {}
    for c in picked:
        declared.update({k: v for k, v in (c.get("vars") or {}).items() if v is not None})
    entries, refused = [], []
    from .story import check_var_id
    for vid in sorted(set(hints) | set(declared)):
        if vid in reg:
            continue
        try:
            check_var_id(vid)
        except ValueError as e:
            refused.append(str(e))
            continue
        entries.append(_entry(vid, hints.get(vid, set()), declared.get(vid)))
    # conversations imported before whose jumps waited for a file that has come in now
    joined = []
    for f, c in have.items():
        if f in {g["file"] for g in picked} or not c["source"].get("waiting"):
            continue
        by = {n["id"]: n for n in c["nodes"]}
        left, changed = {}, False
        for nid, title in c["source"]["waiting"].items():
            n = by.get(nid)
            if n is None or n["kind"] != "jump" or n["to"] or n["next"]:
                continue                       # changed here since: not the import's to touch
            to = B.resolve(title, c["id"])
            if to:
                n["to"] = to
                changed = True
                joined.append({"conversation": c["id"], "node": nid, "to": to})
            else:
                left[nid] = title
        if changed:
            c["source"]["waiting"] = left
            docs.append((c["id"], c, None))
    for cid, doc, old in docs:
        if old is not None:
            shutil.copy2(mod.conv_dir / f"{cid}.json", mod._trash() / f"{cid}.json")
        mod.write_conversation(cid, doc, rev="import:" + str(int(time.time())))
    if entries:
        mod.define(entries)
    if docs:
        mod.ctx.core.settle(mod.id, what="import", conversation=docs[0][0] if len(docs) == 1 else None)
    return {"imported": out_new, "updated": out_upd, "skipped": skipped,
            "defined": [{"id": e["id"], "kind": e["kind"], **({"type": e["type"]} if e.get("type") else {})} for e in entries][:200],
            **({"more_defined": len(entries) - 200} if len(entries) > 200 else {}),
            **({"not_defined": refused[:20]} if refused else {}),
            **({"jumps_joined": joined[:50]} if joined else {}),
            "speakers_not_in_cast": {k: v[:5] for k, v in list(B.unknown_speakers.items())[:40]},
            "problems": notes_all}


def handle(mod, h, method: str, rest: list[str]):
    if rest == ["game-dialogues"] and method == "GET":
        return h._json(game_dialogues(mod))
    if rest == ["import"] and method == "POST":
        b = h._jbody()
        return h._json(import_dialogues(mod, b.get("files") if b.get("files") is not None else None, bool(b.get("update"))))
    return h._err(404, "no such API")


def import_tools(mod) -> list:
    from ..core.modules import Tool, schema
    S = {"type": "string"}
    return [
        Tool("game_dialogues", "The linked game's dialogue files, as its connector reads them (Dialogue Manager, Dialogic, "
             "Yarn, Ink, JSON dialogue graphs, a framework's own): each with its format, lines, speakers, the scenes that use "
             "it, what couldn't be carried over, and whether Story has it (new, imported, changed in the game since). "
             "unread: the files that look like dialogue but can't be read, and why.",
             schema({}), lambda a: _compact_list(game_dialogues(mod)), read_only=True),
        Tool("dialogue_import", "Imports the game's dialogue files as conversations (all, or files): speakers become the "
             "cast's characters, jumps between files follow, the flags, items and variables they use are added to the game "
             "state. What Cassetto's language can't say is kept in the nodes' notes and listed. A file imported before is read "
             "again only with update (its conversation's fields and its nodes' places stay; the old one goes to the trash). "
             "Nothing is written into the game.",
             schema({"files": {"type": "array", "items": S}, "update": {"type": "boolean"}}),
             lambda a: import_dialogues(mod, a.get("files"), bool(a.get("update")))),
    ]


def _compact_list(d: dict) -> dict:
    files = [{k: v for k, v in f.items() if v not in ("", [], 0) or k in ("status", "lines")} for f in d["files"][:300]]
    return {**{k: v for k, v in d.items() if k != "files" and v not in ("", [], False)}, "files": files,
            **({"more_files": len(d["files"]) - 300} if len(d["files"]) > 300 else {})}

