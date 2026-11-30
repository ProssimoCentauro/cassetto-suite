"""Board as a Cassetto module: the work left to do on the game, as cards on a board.

Columns (Ideas, To do, In progress, To try, Done to start with) hold cards in an order. A card has a title, a
description, a checklist, labels, the person working on it (any name), a due date, and links to what it is about: scenes,
characters, puzzle charts and assets. Cards are archived, never deleted, and every change to the board can be undone and
redone while the project is open.

The links hold ids, never copies: names are asked of the other modules when they are shown, and a link follows when a
scene's or a character's id changes, or an asset moves.

Data:   <project>/production/board.json   columns (each with its cards' ids in order), labels and cards ("v": 1). Written
                                          at the first change; a file Cassetto can't read is reported and never written over
Offers: production.cards        every card in short, for the search and for showing one
        production.rename_ref   a scene's, character's or asset's id changed: the links follow
Uses:   world.catalog, characters.cast, puzzles.charts, assets.named, assets.find
Tools:  board_get, board_add, board_move, board_undo for AI agents (see tools())
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from datetime import date
from pathlib import Path
from typing import Callable

from ..core.modules import Interface, Module, Tool, schema, titled, with_suite_look
from ..paths import BOARD_WEB

BOARD_VERSION = 1
REF_KINDS = ("scene", "character", "chart", "asset")
COLORS = 8                      # the suite's accent colours, --a0 … --a7
DEFAULT_COLUMNS = (("ideas", "Ideas", False), ("todo", "To do", False), ("doing", "In progress", False),
                   ("try", "To try", False), ("done", "Done", True))
DEFAULT_LABELS = (("code", "Code", 0), ("art", "Art", 2), ("sound", "Sound", 3), ("writing", "Writing", 1), ("bug", "Bug", 5))
MAX_CARDS, MAX_COLUMNS, MAX_LABELS, MAX_AT_ONCE = 10000, 30, 60, 200
MAX_TITLE, MAX_TEXT, MAX_PERSON, MAX_NAME = 200, 20000, 80, 60
MAX_CHECKLIST, MAX_ITEM, MAX_LINKS = 100, 300, 60
MAX_UNDO = 100
CARD_FIELDS = ("title", "description", "checklist", "labels", "person", "due", "links")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _line(v, what: str, most: int, needed: bool = False) -> str:
    """One line of text, its spaces tidied; refused when it isn't text, too long, or empty when it is needed."""
    if not isinstance(v, str):
        raise ValueError(f"{what} is text.")
    s = " ".join(v.split())
    if needed and not s:
        raise ValueError(f"{what} can't be empty.")
    if len(s) > most:
        raise ValueError(f"{what} can be up to {most} characters long (this one has {len(s)}).")
    return s


def new_board() -> dict:
    return {"v": BOARD_VERSION,
            "columns": [{"id": i, "name": n, "done": d, "cards": []} for i, n, d in DEFAULT_COLUMNS],
            "labels": [{"id": i, "name": n, "color": c} for i, n, c in DEFAULT_LABELS],
            "cards": {}}


def check_file(d) -> None:
    """A board as read from its file: refused, naming the part, when Cassetto can't work with it."""
    def need(ok: bool, what: str) -> None:
        if not ok:
            raise ValueError(what)

    def texts(v) -> bool:
        return isinstance(v, list) and all(isinstance(x, str) for x in v)
    need(isinstance(d, dict), "it isn't a board")
    v = d.get("v", 1)
    need(isinstance(v, int) and not isinstance(v, bool), "its version isn't a number")
    need(v <= BOARD_VERSION, "it was saved by a newer Cassetto")
    need(isinstance(d.get("columns"), list) and bool(d["columns"]), "it has no columns")
    for part, more in (("columns", "cards"), ("labels", "color")):
        xs = d.get(part)
        need(isinstance(xs, list), f"its {part} aren't a list")
        for x in xs:
            need(isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("name"), str), f"one of its {part} has no id or name")
            need(texts(x.get(more)) if more == "cards" else isinstance(x.get(more), int), f"{part}: {x['id']} has a wrong {more}")
        need(len({x["id"] for x in xs}) == len(xs), f"two of its {part} have the same id")
    need(isinstance(d.get("cards"), dict), "its cards aren't an object")
    for cid, c in d["cards"].items():
        need(isinstance(c, dict) and isinstance(c.get("title"), str), f"card {cid} has no title")
        for k in ("description", "person", "due", "from"):
            need(isinstance(c.get(k, ""), str), f"card {cid}: {k} isn't text")
        for k in ("labels", "links"):
            need(texts(c.get(k, [])), f"card {cid}: {k} isn't a list of texts")
        need(isinstance(c.get("checklist", []), list) and all(isinstance(x, dict) and isinstance(x.get("text"), str)
                                                              for x in c.get("checklist", [])), f"card {cid}: wrong checklist")
        for k in ("archived", "created", "updated"):
            need(isinstance(c.get(k, 0), int), f"card {cid}: {k} isn't a number")


def tidy(d: dict) -> list[str]:
    """Puts every card that isn't archived in exactly one column (a file edited by hand may not), and says what it did.
    In memory only: the file changes with the next change to the board."""
    notes, seen = [], set()
    for col in d["columns"]:
        keep = []
        for cid in col["cards"]:
            c = d["cards"].get(cid)
            if c is None:
                notes.append(f"{col['name']} lists a card {cid} that isn't there.")
            elif c.get("archived"):
                notes.append(f"“{c['title']}” is archived, so it doesn't show in {col['name']}.")
            elif cid in seen:
                notes.append(f"“{c['title']}” is listed twice: it shows in the first place only.")
            else:
                seen.add(cid)
                keep.append(cid)
        col["cards"] = keep
    for cid, c in d["cards"].items():
        if cid not in seen and not c.get("archived"):
            d["columns"][0]["cards"].append(cid)
            notes.append(f"“{c['title']}” was in no column: it shows in {d['columns'][0]['name']}.")
    return notes


def _clone(d: dict) -> dict:
    """A copy to change: its columns and labels are new, its cards are shared until one is replaced."""
    return {**d, "columns": [{**c, "cards": list(c["cards"])} for c in d["columns"]],
            "labels": [dict(x) for x in d["labels"]], "cards": dict(d["cards"])}


def _step(a: dict, b: dict) -> dict:
    """What turns board `a` into board `b`: its columns and labels, and only the cards that differ (None: taken out)."""
    ids = a["cards"].keys() | b["cards"].keys()
    return {"columns": b["columns"], "labels": b["labels"],
            "cards": {i: b["cards"].get(i) for i in ids if a["cards"].get(i) is not b["cards"].get(i)}}


def _apply(d: dict, step: dict) -> dict:
    cards = dict(d["cards"])
    for cid, c in step["cards"].items():
        if c is None:
            cards.pop(cid, None)
        else:
            cards[cid] = c
    return _clone({**d, "columns": step["columns"], "labels": step["labels"], "cards": cards})


class BoardModule(Module):
    id = "production"
    title = "Board"
    data_version = 1
    web_dir = BOARD_WEB
    api_prefixes = ("production",)

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.RLock()
        self._forget()

    def _forget(self) -> None:
        self._raw: bytes | None = None      # the file as last read or written
        self._doc: dict | None = None
        self._notes: list[str] = []
        self._undo: list[dict] = []         # [{text, back, again}]
        self._redo: list[dict] = []

    def open(self, ctx) -> None:
        super().open(ctx)
        self._forget()

    def close(self) -> None:
        super().close()
        self._forget()

    # --- storage ---
    @property
    def file(self) -> Path:
        return self.ctx.data_dir / "board.json"

    def board(self) -> dict:
        """The board as it is on disk (not to be changed: edit() does). A file changed by something else drops the
        undo: its steps are about the board as it was."""
        with self._lock:
            try:
                raw = self.file.read_bytes()
            except FileNotFoundError:
                raw = b""
            except OSError as e:
                raise ValueError(f"production/board.json can't be read: {e.strerror}.") from e
            if self._doc is not None and raw == self._raw:
                return self._doc
            if raw:
                try:
                    d = json.loads(raw.decode("utf-8"))
                    check_file(d)
                except ValueError as e:
                    raise ValueError(f"production/board.json can't be read ({e}). Fix or remove it: until then the board "
                                     "can't be changed, and nothing is written over it.") from e
            else:
                d = new_board()
            notes = tidy(d)
            self._undo, self._redo = [], []
            self._raw, self._doc, self._notes = raw, d, notes
            return d

    def _save(self, d: dict) -> None:
        raw = (json.dumps(d, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_name(self.file.name + ".tmp")
        tmp.write_bytes(raw)
        tmp.replace(self.file)
        self._raw, self._doc, self._notes = raw, d, []

    def edit(self, text: str, change: Callable[[dict], object]):
        """One change to the board, undoable. `change` gets a copy; when it refuses (raises), nothing changes."""
        with self._lock:
            old = self.board()
            new = _clone(old)
            out = change(new)
            back, again = _step(new, old), _step(old, new)
            if not again["cards"] and new["columns"] == old["columns"] and new["labels"] == old["labels"]:
                return out
            self._save(new)
            self._undo = [*self._undo, {"text": text, "back": back, "again": again}][-MAX_UNDO:]
            self._redo = []
            return out

    def undo(self, redo: bool = False) -> dict:
        with self._lock:
            d = self.board()
            here, there = (self._redo, self._undo) if redo else (self._undo, self._redo)
            if not here:
                raise ValueError(f"There is no change to the board to {'redo' if redo else 'undo'}.")
            s = here[-1]
            self._save(_apply(d, s["again" if redo else "back"]))
            here.pop()
            there.append(s)
            return {"redone" if redo else "undone": s["text"]}

    # --- finding things on the board ---
    @staticmethod
    def _column(d: dict, cid) -> dict:
        c = next((c for c in d["columns"] if c["id"] == cid), None)
        if c is None:
            raise ValueError(f"No column {cid!r} on the board (its columns: {', '.join(x['name'] for x in d['columns'])}).")
        return c

    @staticmethod
    def _card(d: dict, cid, active: bool = True) -> dict:
        c = d["cards"].get(cid) if isinstance(cid, str) else None
        if c is None:
            raise ValueError(f"No card {cid!r} on the board.")
        if active and c.get("archived"):
            raise ValueError(f"“{c['title']}” is archived: put it back on the board first.")
        return c

    @staticmethod
    def _ids(ids) -> list[str]:
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError("cards is a list of card ids.")
        if len(set(ids)) != len(ids):
            raise ValueError("A card is given twice.")
        return ids

    @staticmethod
    def _places(d: dict) -> dict[str, dict]:
        return {cid: col for col in d["columns"] for cid in col["cards"]}

    # --- the rest of the project, for the links ---
    def _targets(self, kinds=REF_KINDS) -> dict[str, dict]:
        """{"scene:id": {name, act}} of what a card may link to, but the assets (there can be very many: see _known)."""
        out: dict[str, dict] = {}
        if "scene" in kinds:
            for s in (self.ctx.optional("world.catalog") or {}).get("hierarchy", []):
                if not s.get("delete"):
                    out[f"scene:{s['id']}"] = {"name": s["name"], "act": str(s["act"])}
        if "character" in kinds:
            for c in (self.ctx.optional("characters.cast") or {}).get("characters", []):
                out[f"character:{c['id']}"] = {"name": c["name"], "act": ""}
        if "chart" in kinds:
            for c in (self.ctx.optional("puzzles.charts") or {}).get("charts", []):
                out[f"chart:{c['id']}"] = {"name": c.get("name") or "Untitled chart", "act": str(c.get("act", ""))}
        return out

    def _known(self, refs) -> dict[str, dict]:
        """What is there of these links: {ref: {name, act}}. Only the modules they name are asked."""
        refs = set(refs)
        kinds = {r.partition(":")[0] for r in refs}
        have = {r: x for r, x in self._targets(kinds).items() if r in refs}
        keys = [r[6:] for r in refs if r.startswith("asset:")]
        if keys:
            for k, x in (self.ctx.optional("assets.named", keys) or {}).items():
                have[f"asset:{k}"] = {"name": x["name"], "act": ""}
        return have

    def refs(self, d: dict | None = None) -> dict:
        """Every link of the cards (the archived ones too): {ref: {name, act, there}}. `d`: the board, when it was read."""
        used = {r for c in (d or self.board())["cards"].values() for r in c.get("links", [])}
        have = self._known(used)
        return {r: {**have.get(r, {"name": r.partition(":")[2].rsplit("/", 1)[-1], "act": ""}), "there": r in have} for r in used}

    def find_targets(self, q: str, limit: int = 40) -> list[dict]:
        """What a card may be linked to whose name or id has every word of `q`."""
        words = q.lower().split()
        out = [{"ref": r, "name": x["name"], "act": x["act"]} for r, x in self._targets().items()
               if all(w in f"{x['name']} {r}".lower() for w in words)][:limit]
        if words:       # assets only when looked for: a project can have tens of thousands
            for x in self.ctx.optional("assets.find", q, limit - len(out), default=[]) if len(out) < limit else []:
                out.append({"ref": f"asset:{x['key']}", "name": x["name"], "act": ""})
        return out

    # --- checking a card's fields: what is wrong is refused, never changed ---
    def check_fields(self, d: dict, f, old: dict | None = None) -> dict:
        if not isinstance(f, dict):
            raise ValueError("A card's fields are an object.")
        bad = [k for k in f if k not in CARD_FIELDS]
        if bad:
            raise ValueError(f"Unknown fields {', '.join(map(str, bad))}: a card has {', '.join(CARD_FIELDS)}.")
        out: dict = {}
        if "title" in f or old is None:
            out["title"] = _line(f.get("title", ""), "A card's title", MAX_TITLE, needed=True)
        if "description" in f:
            if not isinstance(f["description"], str) or len(f["description"]) > MAX_TEXT:
                raise ValueError(f"description is text, up to {MAX_TEXT} characters.")
            out["description"] = f["description"]
        if "person" in f:
            out["person"] = _line(f["person"], "person", MAX_PERSON)
        if "due" in f:
            out["due"] = self._date(f["due"])
        if "labels" in f:
            v = f["labels"]
            known = {x["id"] for x in d["labels"]}
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v) or len(set(v)) != len(v):
                raise ValueError("labels is a list of label ids, each once.")
            missing = [x for x in v if x not in known]
            if missing:
                raise ValueError(f"No label {', '.join(missing)} on the board (its labels: {', '.join(x['name'] for x in d['labels']) or 'none'}).")
            out["labels"] = list(v)
        if "checklist" in f:
            v = f["checklist"]
            if not isinstance(v, list) or len(v) > MAX_CHECKLIST or not all(
                    isinstance(x, dict) and set(x) <= {"text", "done"} and isinstance(x.get("done", False), bool) for x in v):
                raise ValueError(f"checklist is a list of up to {MAX_CHECKLIST} things: [{{text, done}}].")
            out["checklist"] = [{"text": _line(x.get("text", ""), "A checklist's line", MAX_ITEM, needed=True), "done": x.get("done", False)} for x in v]
        if "links" in f:
            v = f["links"]
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v) or len(set(v)) != len(v) or len(v) > MAX_LINKS:
                raise ValueError(f"links is a list of up to {MAX_LINKS} links, each once, such as scene:kitchen.")
            for r in v:
                kind, _, rid = r.partition(":")
                if kind not in REF_KINDS or not rid:
                    raise ValueError(f"{r!r} isn't a link: use {', '.join(k + ':id' for k in REF_KINDS)} (an asset's id is its key).")
            new = [r for r in v if r not in ((old or {}).get("links") or [])]     # one that broke may stay on its card
            have = self._known(new) if new else {}
            gone = [r for r in new if r not in have]
            if gone:
                raise ValueError(f"Not in the project: {', '.join(gone)}.")
            out["links"] = list(v)
        return out

    @staticmethod
    def _date(v) -> str:
        if v == "":
            return ""
        try:
            if not (isinstance(v, str) and DATE_RE.match(v)):
                raise ValueError
            date.fromisoformat(v)
        except ValueError:
            raise ValueError(f"due is a day such as 2030-01-31, or \"\" for none (not {v!r}).") from None
        return v

    # --- the cards ---
    def add(self, cards: list, column: str = "") -> list[str]:
        """New cards at the end of their column (`column`, or each card's own; else the first). All or none."""
        if not isinstance(cards, list) or not cards or len(cards) > MAX_AT_ONCE or not all(isinstance(c, dict) for c in cards):
            raise ValueError(f"cards is a list of 1 to {MAX_AT_ONCE} cards.")

        def change(d: dict) -> list[str]:
            if len(d["cards"]) + len(cards) > MAX_CARDS:
                raise ValueError(f"A board holds up to {MAX_CARDS} cards, the archived ones too.")
            now, made = int(time.time() * 1000), []
            for c in cards:
                col = self._column(d, c.get("column") or column or d["columns"][0]["id"])
                f = self.check_fields(d, {k: v for k, v in c.items() if k != "column"})
                cid = "c" + secrets.token_hex(5)
                while cid in d["cards"]:
                    cid = "c" + secrets.token_hex(5)
                d["cards"][cid] = {"title": "", "description": "", "checklist": [], "labels": [], "person": "", "due": "",
                                   "links": [], "archived": 0, "created": now, "updated": now, **f}
                col["cards"].append(cid)
                made.append(cid)
            return made
        return self.edit("Added a card" if len(cards) == 1 else f"Added {len(cards)} cards", change)

    def update(self, cid: str, fields: dict) -> dict:
        def change(d: dict) -> dict:
            c = self._card(d, cid)
            f = self.check_fields(d, fields, c)
            if any(c.get(k) != v for k, v in f.items()):
                d["cards"][cid] = {**c, **f, "updated": int(time.time() * 1000)}
            return d["cards"][cid]
        return self.edit("Changed a card", change)

    def move(self, ids, column: str, before: str = "") -> dict:
        """Moves cards, in the order given, to a column: before another of its cards, or at its end. An archived card
        comes back on the board."""
        ids = self._ids(ids)

        def change(d: dict) -> dict:
            col = self._column(d, column)
            if before and (before in ids or before not in col["cards"]):
                raise ValueError(f"before is another card of {col['name']}, not {before!r}.")
            back = []
            for i in ids:
                c = self._card(d, i, active=False)
                if c.get("archived"):
                    d["cards"][i] = {**{k: v for k, v in c.items() if k != "from"}, "archived": 0, "updated": int(time.time() * 1000)}
                    back.append(i)
            going = set(ids)
            for x in d["columns"]:
                x["cards"] = [i for i in x["cards"] if i not in going]
            at = col["cards"].index(before) if before else len(col["cards"])
            col["cards"][at:at] = ids
            return {"column": col["id"], "moved": ids, **({"back_from_archive": back} if back else {})}
        return self.edit("Moved a card" if len(ids) == 1 else f"Moved {len(ids)} cards", change)

    def archive(self, ids) -> dict:
        ids = self._ids(ids)

        def change(d: dict) -> dict:
            place = self._places(d)
            now = int(time.time() * 1000)
            for i in ids:
                d["cards"][i] = {**self._card(d, i), "archived": now, "from": place[i]["id"]}
            going = set(ids)
            for x in d["columns"]:
                x["cards"] = [i for i in x["cards"] if i not in going]
            return {"archived": ids}
        return self.edit("Archived a card" if len(ids) == 1 else f"Archived {len(ids)} cards", change)

    def restore(self, ids) -> dict:
        """Puts archived cards back where they were: at the end of their column, or of the first if theirs is gone."""
        ids = self._ids(ids)

        def change(d: dict) -> dict:
            out = {}
            for i in ids:
                c = self._card(d, i, active=False)
                if not c.get("archived"):
                    raise ValueError(f"“{c['title']}” isn't archived.")
                col = next((x for x in d["columns"] if x["id"] == c.get("from")), d["columns"][0])
                d["cards"][i] = {**{k: v for k, v in c.items() if k != "from"}, "archived": 0, "updated": int(time.time() * 1000)}
                col["cards"].append(i)
                out[i] = col["id"]
            return {"restored": out}
        return self.edit("Put a card back" if len(ids) == 1 else f"Put {len(ids)} cards back", change)

    # --- columns and labels ---
    @staticmethod
    def _free_name(xs: list[dict], name, what: str, but: str = "") -> str:
        n = _line(name, f"A {what}'s name", MAX_NAME, needed=True)
        if any(x["name"].casefold() == n.casefold() and x["id"] != but for x in xs):
            raise ValueError(f"There is a {what} called {n} already.")
        return n

    def column_add(self, name) -> str:
        def change(d: dict) -> str:
            if len(d["columns"]) >= MAX_COLUMNS:
                raise ValueError(f"A board has up to {MAX_COLUMNS} columns.")
            cid = "col" + secrets.token_hex(4)
            d["columns"].append({"id": cid, "name": self._free_name(d["columns"], name, "column"), "done": False, "cards": []})
            return cid
        return self.edit("Added a column", change)

    def column_set(self, cid: str, fields: dict) -> None:
        if not isinstance(fields, dict) or not fields or set(fields) - {"name", "done"}:
            raise ValueError("A column has a name and done.")

        def change(d: dict) -> None:
            col = self._column(d, cid)
            if "name" in fields:
                col["name"] = self._free_name(d["columns"], fields["name"], "column", cid)
            if "done" in fields:
                if not isinstance(fields["done"], bool):
                    raise ValueError("done is true or false.")
                col["done"] = fields["done"]
        self.edit("Renamed a column" if "name" in fields else "Changed a column", change)

    def column_move(self, cid: str, before: str = "") -> None:
        def change(d: dict) -> None:
            col = self._column(d, cid)
            d["columns"].remove(col)
            at = d["columns"].index(self._column(d, before)) if before else len(d["columns"])
            d["columns"].insert(at, col)
        self.edit("Moved a column", change)

    def column_remove(self, cid: str, move_to: str = "") -> dict:
        """Takes a column out. Its cards go to the end of `move_to`; without it, a column with cards is refused."""
        def change(d: dict) -> dict:
            col = self._column(d, cid)
            if len(d["columns"]) == 1:
                raise ValueError("A board needs a column: this is the last one.")
            if col["cards"]:
                if not move_to:
                    raise ValueError(f"{col['name']} has cards: choose the column they go to.")
                if move_to == cid:
                    raise ValueError("The cards can't go to the column being taken out.")
                self._column(d, move_to)["cards"].extend(col["cards"])
            d["columns"].remove(col)
            return {"moved": len(col["cards"])}
        return self.edit("Took out a column", change)

    @staticmethod
    def _color(v) -> int:
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v < COLORS:
            raise ValueError(f"A label's color is a number from 0 to {COLORS - 1}.")
        return v

    @staticmethod
    def _label(d: dict, lid) -> dict:
        x = next((x for x in d["labels"] if x["id"] == lid), None)
        if x is None:
            raise ValueError(f"No label {lid!r} on the board.")
        return x

    def label_add(self, name, color) -> str:
        def change(d: dict) -> str:
            if len(d["labels"]) >= MAX_LABELS:
                raise ValueError(f"A board has up to {MAX_LABELS} labels.")
            lid = "lab" + secrets.token_hex(4)
            d["labels"].append({"id": lid, "name": self._free_name(d["labels"], name, "label"), "color": self._color(color)})
            return lid
        return self.edit("Added a label", change)

    def label_set(self, lid: str, fields: dict) -> None:
        if not isinstance(fields, dict) or not fields or set(fields) - {"name", "color"}:
            raise ValueError("A label has a name and a color.")

        def change(d: dict) -> None:
            x = self._label(d, lid)
            if "name" in fields:
                x["name"] = self._free_name(d["labels"], fields["name"], "label", lid)
            if "color" in fields:
                x["color"] = self._color(fields["color"])
        self.edit("Changed a label", change)

    def label_remove(self, lid: str) -> dict:
        def change(d: dict) -> dict:
            d["labels"].remove(self._label(d, lid))
            n = 0
            for cid, c in d["cards"].items():
                if lid in c.get("labels", []):
                    d["cards"][cid] = {**c, "labels": [x for x in c["labels"] if x != lid]}
                    n += 1
            return {"cards": n}
        return self.edit("Took out a label", change)

    # --- what the page and the other modules get ---
    def index(self) -> dict:
        with self._lock:
            try:
                d = self.board()
            except ValueError as e:
                return {"damaged": str(e)}
            return {"columns": d["columns"], "labels": d["labels"],
                    "cards": {i: c for i, c in d["cards"].items() if not c.get("archived")},
                    "archived": {i: c for i, c in d["cards"].items() if c.get("archived")},
                    "undo": self._undo[-1]["text"] if self._undo else "", "redo": self._redo[-1]["text"] if self._redo else "",
                    "problems": list(self._notes)}

    def cards(self) -> list[dict]:
        """The interface: every card in short (none when the board can't be read: the page says why)."""
        try:
            d = self.board()
        except ValueError:
            return []
        place, names = self._places(d), {x["id"]: x["name"] for x in d["labels"]}
        return [{"id": i, "title": c["title"], "column": place[i]["name"] if i in place else "", "archived": bool(c.get("archived")),
                 "text": " ".join([c.get("description", ""), c.get("person", ""), *(x["text"] for x in c.get("checklist", [])),
                                   *(names.get(x, "") for x in c.get("labels", []))])} for i, c in d["cards"].items()]

    def rename_ref(self, kind: str, old: str, new: str) -> dict:
        """The interface: a scene's or character's id changed, or an asset moved; the links naming it follow, in the
        undo's steps too (so undoing something older doesn't bring the old id back). {cards: how many changed}."""
        if kind not in REF_KINDS or not old or not new or old == new:
            return {"cards": 0}
        a, b = f"{kind}:{old}", f"{kind}:{new}"

        def follow(c):
            if not c or a not in (c.get("links") or []):
                return c
            return {**c, "links": list(dict.fromkeys(b if r == a else r for r in c["links"]))}
        with self._lock:
            try:
                d = self.board()
            except ValueError as e:         # the id has changed already: say so, don't fail what changed it
                return {"cards": 0, "note": str(e)}
            for s in (*self._undo, *self._redo):
                for part in (s["back"], s["again"]):
                    part["cards"] = {i: follow(c) for i, c in part["cards"].items()}
            cards = {i: follow(c) for i, c in d["cards"].items()}
            n = sum(1 for i, c in cards.items() if c is not d["cards"][i])
            if n:
                self._save({**d, "cards": cards})
                self.ctx.core.settle(self.id, reason="rename_ref", kind=kind, old=old, new=new)
        return {"cards": n}

    def provides(self) -> list[Interface]:
        return [
            Interface("production.cards", self.cards,
                      "() -> [{id, title, column, archived, text}]: every card of the board, with the text a search looks in."),
            Interface("production.rename_ref", self.rename_ref,
                      "(kind, old id, new id) -> {cards}: a scene's or character's id changed, or an asset moved; the cards' "
                      "links naming it follow."),
        ]

    # --- tools for AI agents ---
    @staticmethod
    def _by_name(xs: list[dict], v: str, what: str) -> str:
        """A column's or label's id, given its id or its name."""
        x = next((x for x in xs if x["id"] == v), None) or next((x for x in xs if x["name"].casefold() == v.casefold()), None)
        if x is None:
            raise ValueError(f"No {what} {v!r} on the board (its {what}s: {', '.join(x['name'] for x in xs) or 'none'}).")
        return x["id"]

    def _t_get(self, a: dict) -> dict:
        d = self.board()
        place, names = self._places(d), {x["id"]: x["name"] for x in d["labels"]}
        if a.get("card"):
            c = self._card(d, a["card"], active=False)
            return {"id": a["card"], **c, "labels": [names.get(x, x) for x in c.get("labels", [])], "archived": bool(c.get("archived")),
                    "column": place[a["card"]]["name"] if a["card"] in place else ""}
        col = self._by_name(d["columns"], a["column"], "column") if a.get("column") else ""
        label = self._by_name(d["labels"], a["label"], "label") if a.get("label") else ""
        words = str(a.get("query") or "").lower().split()
        person = str(a.get("person") or "").casefold()
        archived = a.get("archived") is True
        ids = [i for i, c in d["cards"].items() if c.get("archived")] if archived else [i for x in d["columns"] for i in x["cards"]]
        hits = []
        for i in ids:
            c = d["cards"][i]
            if (col and (i not in place or place[i]["id"] != col)) or (label and label not in c.get("labels", [])) \
                    or (person and c.get("person", "").casefold() != person) or (a.get("link") and a["link"] not in c.get("links", [])):
                continue
            hay = " ".join([c["title"], c.get("description", ""), *(x["text"] for x in c.get("checklist", []))]).lower()
            if not all(w in hay for w in words):
                continue
            ck = c.get("checklist", [])
            hits.append({"id": i, "title": c["title"], **({"column": place[i]["name"]} if i in place else {}),
                         **({"labels": [names.get(x, x) for x in c["labels"]]} if c.get("labels") else {}),
                         **{k: c[k] for k in ("person", "due", "links") if c.get(k)},
                         **({"checklist": f"{sum(1 for x in ck if x.get('done'))}/{len(ck)}"} if ck else {})})
        limit = max(1, min(500, int(a.get("limit") or 100)))
        offset = max(0, int(a.get("offset") or 0))
        return {"columns": [{"id": x["id"], "name": x["name"], "done": bool(x.get("done")), "cards": len(x["cards"])} for x in d["columns"]],
                "labels": [x["name"] for x in d["labels"]],
                "people": sorted({c["person"] for c in d["cards"].values() if c.get("person")}),
                "archived": sum(1 for c in d["cards"].values() if c.get("archived")),
                "cards": hits[offset:offset + limit], "total": len(hits),
                **({"next_offset": offset + limit} if offset + limit < len(hits) else {}),
                **({"problems": list(self._notes)} if self._notes else {})}

    def _t_add(self, a: dict) -> dict:
        d = self.board()
        cards = []
        for c in a["cards"]:
            if not isinstance(c, dict):
                raise ValueError("cards is a list of objects: [{title, …}].")
            c = dict(c)
            if c.get("column"):
                c["column"] = self._by_name(d["columns"], str(c["column"]), "column")
            if isinstance(c.get("labels"), list):
                c["labels"] = [self._by_name(d["labels"], str(x), "label") for x in c["labels"]]
            cards.append(c)
        made = self.add(cards, self._by_name(d["columns"], a["column"], "column") if a.get("column") else "")
        return {"added": [{"id": i, "title": self.board()["cards"][i]["title"]} for i in made]}

    def _t_move(self, a: dict) -> dict:
        if bool(a.get("column")) == (a.get("archive") is True):
            raise ValueError("Give a column to move the cards to, or archive: true.")
        if a.get("archive") is True:
            if a.get("before"):
                raise ValueError("before goes with a column.")
            return self.archive(a["cards"])
        return self.move(a["cards"], self._by_name(self.board()["columns"], a["column"], "column"), str(a.get("before") or ""))

    def tools(self) -> list[Tool]:
        S = {"type": "string"}
        card = {"type": "object", "properties": {
            "title": S, "description": S, "column": S, "person": S, "due": {"type": "string", "description": "a day, such as 2030-01-31"},
            "labels": {"type": "array", "items": S}, "links": {"type": "array", "items": S},
            "checklist": {"type": "array", "items": {"type": "object", "properties": {"text": S, "done": {"type": "boolean"}}}}}, "required": ["title"]}
        return titled([
            Tool("board_get", "The board of work to do on the game: its columns, labels, people and cards (short), filtered by "
                 "column, label, person, link (scene:id, character:id, chart:id, asset:key) or the words in query; archived: "
                 "the archived cards instead; limit/offset for a big board. card: one card in full.",
                 schema({"card": S, "column": S, "label": S, "person": S, "link": S, "query": S, "archived": {"type": "boolean"},
                         "limit": {"type": "integer"}, "offset": {"type": "integer"}}), self._t_get, read_only=True),
            Tool("board_add", f"New cards on the board (1 to {MAX_AT_ONCE} at once), at the end of `column` (its id or name; a card's "
                 "own column wins; else the first). labels: names or ids of the board's labels; links: what the card is about, "
                 "scene:id, character:id, chart:id or asset:key, which must be in the project; person: any name. All are "
                 "checked first: none is added if one is wrong.",
                 schema({"cards": {"type": "array", "items": card}, "column": S}, ("cards",)), self._t_add),
            Tool("board_move", "Moves cards (ids) to a column (its id or name), before one of its cards or at its end; an archived "
                 "card comes back on the board. archive: true instead of a column archives them (nothing is deleted).",
                 schema({"cards": {"type": "array", "items": S}, "column": S, "before": S, "archive": {"type": "boolean"}}, ("cards",)), self._t_move),
            Tool("board_undo", "Undoes the last change to the board, whoever made it, and says which it was.", schema(),
                 lambda a: self.undo()),
        ], {"board_get": ("Read the board", "card"), "board_add": ("Added cards to the board", "column"),
            "board_move": ("Moved cards on the board", "column"), "board_undo": ("Undid a change to the board", "")})

    # --- HTTP ---
    def handle(self, h, method: str, parts: list[str], q: dict):
        rest = parts[1:]
        if method == "GET":
            if rest == ["board"]:
                return h._json(self.index())
            if rest == ["refs"]:
                try:
                    d = self.board()
                except ValueError as e:     # the file broke after the page read the board: said as index() says it
                    return h._json({"damaged": str(e)})
                return h._json({"refs": self.refs(d)})
            if rest == ["targets"]:
                return h._json({"targets": self.find_targets((q.get("q") or [""])[0])})
        if method == "POST" and len(rest) == 1:
            b = h._jbody()
            s = lambda k: str(b.get(k) or "")  # noqa: E731
            ops: dict[str, Callable] = {
                "add": lambda: self.add(b.get("cards"), s("column")),
                "update": lambda: self.update(s("id"), b.get("fields")),
                "move": lambda: self.move(b.get("cards"), s("column"), s("before")),
                "archive": lambda: self.archive(b.get("cards")),
                "restore": lambda: self.restore(b.get("cards")),
                "column-add": lambda: self.column_add(b.get("name")),
                "column-set": lambda: self.column_set(s("id"), b.get("fields")),
                "column-move": lambda: self.column_move(s("id"), s("before")),
                "column-remove": lambda: self.column_remove(s("id"), s("move_to")),
                "label-add": lambda: self.label_add(b.get("name"), b.get("color")),
                "label-set": lambda: self.label_set(s("id"), b.get("fields")),
                "label-remove": lambda: self.label_remove(s("id")),
                "undo": lambda: self.undo(),
                "redo": lambda: self.undo(redo=True),
            }
            if rest[0] in ops:
                out = ops[rest[0]]()
                self.ctx.core.settle(self.id, reason=rest[0])
                return h._json({"result": out, "board": self.index()})
        return h._err(404, "no such API")

    def page(self, html: str) -> str:
        i = html.find("<script")
        bridge = '<script src="/shared/theme.js"></script>\n<script src="/shared/keys.js"></script>\n<script src="/shared/cassetto-bridge.js"></script>\n'
        html = html[:i] + bridge + html[i:] if i >= 0 else html + bridge
        return with_suite_look(html)

    def fingerprint(self) -> str:
        if not self.ctx:
            return ""
        try:
            st = self.file.stat()
        except OSError:
            return ""
        return f"{st.st_mtime_ns}:{st.st_size}"

    def summary(self) -> dict:
        b = self.index()
        if "damaged" in b:
            return {"cards": 0, "problems": [b["damaged"]]}
        return {"cards": len(b["cards"]), "done": sum(len(c["cards"]) for c in b["columns"] if c.get("done")),
                "archived": len(b["archived"]), "problems": b["problems"]}
