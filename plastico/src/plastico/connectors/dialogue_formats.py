"""A game's conversations, read from the files it keeps them in, whatever made them.

Every reader turns its format into the same plain graph (what Story calls a conversation), so the rest of Cassetto
never needs to know the format:

    {"file": path in the game's folder, "format": "Yarn Spinner", "name": ..., "start": node id,
     "nodes": [{id, kind: line|choice|branch|hub|jump|end, who, text, if, do, next, to, goto_title, options, notes}],
     "titles": {title in the file: node id}, "speakers": [as written], "vars": {id: default} (declared in the file),
     "problems": [what couldn't be carried over, and where it was kept], "lines": n, "hash": the file's sha1}

- `if` and `do` are written in Cassetto's condition language when the format's own says the same thing (`$gold > 2`
  -> `gold > 2`, `<<set $met to true>>` -> `met = true`). What the reader can't translate is kept, as written, in
  the node's notes, and Story checks every condition again: nothing is guessed, nothing dropped.
- `goto_title` on a jump: a title this file doesn't have (another file's, or one that isn't anywhere): Story finds it
  among the files it imports.
- Node ids are 1 to 32 small letters, digits and _, from the titles when they can be.

The formats (by extension; a file that isn't one of them is not a conversation):
    .dialogue   Dialogue Manager (Godot)          .dtl    Dialogic 2 timelines (Godot)
    .yarn       Yarn Spinner (Unity, Godot, ...)  .ink    Ink (inkle; any engine): its common part
    .json       a dialogue graph: nodes with text, a speaker, what comes next and choices, under the usual names
                (text/line, speaker/character, next/goto, choices/options/responses, if/condition, set/give/take...)
A connector that knows its framework's own format passes `fields` to `read_json_graph` (no guessing) or adds a
reader of its own.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import unicodedata
from pathlib import Path

MAX_FILE = 2 * 1024 * 1024        # a dialogue file bigger than this isn't read (it is listed as unread)
MAX_FILES = 3000                  # dialogue files read in one game
MAX_WALK = 60000                  # files looked at, in all
MAX_PROBLEMS = 200
SKIP_DIRS = {"addons", "node_modules", "build", "builds", "export", "exports", "dist", "Library", "Temp", "Logs",
             "obj", "bin", "__pycache__", "venv", "backups"}
FORMATS = {".dialogue": "Dialogue Manager", ".dtl": "Dialogic", ".yarn": "Yarn Spinner", ".ink": "Ink", ".json": "JSON"}
END_WORDS = {"end", "end!", "exit", "done", "__end__", "stop", "quit", "close"}
SPEAKER = re.compile(r"^([^\s:\[\]{}<>\"'=~#*+\-][^:\[\]{}<>\"=]{0,59}?)\s*:\s+(\S.*)$")
KEYWORDS = {"and", "or", "not", "true", "false"}


# ---------------------------------------------------------------- the graph every reader builds
def slug(s: str, n: int = 28) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:n].strip("_")


def id_expr(name: str) -> str:
    """An id as Cassetto's language writes it: bare when it can be, else between backticks."""
    name = str(name)
    if re.match(r"^[^\W\d][\w.]*$", name) and not name.endswith(".") and name not in KEYWORDS:
        return name
    return f"`{name}`" if "`" not in name else name


class Graph:
    """What one file becomes. Flow is built with 'loose ends': the nodes and options still waiting for what comes
    next, joined to the next node written."""

    def __init__(self, file: str, fmt: str, name: str):
        self.file, self.format, self.name = file, fmt, name
        self.nodes: list[dict] = []
        self.by: dict[str, dict] = {}
        self.titles: dict[str, str] = {}
        self.speakers: list[str] = []
        self.vars: dict[str, object] = {}
        self.problems: list[str] = []
        self.pending_titles: list[str] = []
        self.pending_notes: list[str] = []
        self.pending_do: list[str] = []
        self.gotos: list[tuple[dict, str]] = []
        self.last: dict | None = None
        self.start = ""
        self._end: dict | None = None
        self._k = 0

    def problem(self, msg: str) -> None:
        if len(self.problems) < MAX_PROBLEMS:
            self.problems.append(msg)
        elif len(self.problems) == MAX_PROBLEMS:
            self.problems.append("… and more.")

    def nid(self, hint: str = "") -> str:
        s = slug(hint)
        if s and s not in self.by:
            return s
        if s:
            for k in range(2, 1000):
                c = f"{s[:24]}_{k}"
                if c not in self.by:
                    return c
        while True:
            self._k += 1
            if f"n{self._k}" not in self.by:
                return f"n{self._k}"

    def add(self, kind: str, hint: str = "", **f) -> dict:
        if self.pending_titles and not hint:
            hint = self.pending_titles[0]
        n = {"id": self.nid(hint), "kind": kind, "who": "", "text": "", "if": "", "do": "", "next": "", "to": "",
             "options": [], "notes": ""}
        n.update(f)
        self.nodes.append(n)
        self.by[n["id"]] = n
        for t in self.pending_titles:
            self.titles.setdefault(t, n["id"])
        self.pending_titles = []
        if self.pending_notes:
            self.note(n, "\n".join(self.pending_notes))
            self.pending_notes = []
        if not self.start:
            self.start = n["id"]
        self.last = n
        return n

    def put(self, nid: str, kind: str, **f) -> dict:
        n = {"id": nid, "kind": kind, "who": "", "text": "", "if": "", "do": "", "next": "", "to": "", "options": [],
             "notes": ""}
        n.update(f)
        self.nodes.append(n)
        self.by[nid] = n
        self.last = n
        if not self.start:
            self.start = nid
        return n

    @staticmethod
    def note(n: dict, text: str) -> None:
        n["notes"] = f"{n['notes']}\n{text}" if n["notes"] else text

    def keep(self, raw: str, why: str = "") -> None:
        """Something the file does that Cassetto doesn't say: kept as written, on the node it comes before."""
        self.pending_notes.append(f"In the game: {raw.strip()}" + (f" ({why})" if why else ""))

    def emit(self, ends: list, n: dict) -> list:
        """Joins the loose ends to `n`; returns n's own loose ends."""
        for e in ends:
            if not e.get("next"):
                e["next"] = n["id"]
        return [n] if n["kind"] in ("line", "hub") else []

    def flush_do(self, ends: list) -> list:
        """Effects written on their own become a hub that does them (a line skipped by its condition would skip them)."""
        if not self.pending_do:
            return ends
        n = self.add("hub", do="; ".join(self.pending_do))
        self.pending_do = []
        return self.emit(ends, n)

    def end_node(self) -> dict:
        if self._end is None:
            keep = self.pending_titles, self.pending_notes
            self.pending_titles, self.pending_notes = [], []
            self._end = self.add("end", "end")
            self.pending_titles, self.pending_notes = keep
        return self._end

    def goto(self, ends: list, title: str) -> None:
        title = title.strip()
        for e in ends:
            if not e.get("next"):
                if title.lower() in END_WORDS:
                    e["next"] = self.end_node()["id"]
                else:
                    e["next"] = "\0"
                    self.gotos.append((e, title))

    def end(self, ends: list) -> None:
        for e in ends:
            if not e.get("next"):
                e["next"] = self.end_node()["id"]

    def finish(self, ends: list | None = None, data: bytes = b"") -> dict:
        ends = self.flush_do(ends or [])
        if self.pending_notes and self.last is not None:
            self.note(self.last, "\n".join(self.pending_notes))
            self.pending_notes = []
        jumps: dict[str, dict] = {}
        for e, title in self.gotos:
            if title in self.titles:
                e["next"] = self.titles[title]
                continue
            j = jumps.get(title)
            if j is None:
                keep = self.pending_titles
                self.pending_titles = []
                j = self.add("jump", "to_" + title, goto_title=title)
                self.pending_titles = keep
                jumps[title] = j
            e["next"] = j["id"]
        if self.pending_titles:                 # a title with nothing under it: a hub that ends
            h = self.add("hub")
            self.end([h])
        for n in list(self.nodes):              # what never says what comes next stops there: an end, as the game does
            if n["kind"] in ("line", "hub", "branch") and not n["next"]:
                n["next"] = self.end_node()["id"]
            for o in n["options"]:
                if not o.get("next"):
                    o["next"] = self.end_node()["id"]
        return {"file": self.file, "format": self.format, "name": self.name, "start": self.start,
                "nodes": self.nodes, "titles": self.titles, "speakers": self.speakers, "vars": self.vars,
                "problems": self.problems, "lines": sum(1 for n in self.nodes if n["kind"] == "line"),
                "hash": hashlib.sha1(data).hexdigest() if data else ""}

    def line(self, ends: list, who: str, text: str, cond: str = "") -> list:
        ends = self.flush_do(ends)
        who = who.strip()
        if who and who not in self.speakers:
            self.speakers.append(who)
        return self.emit(ends, self.add("line", who=who, text=text.strip(), **{"if": cond}))


def outside_strings(s: str, fn) -> str:
    """Applies `fn` to the parts of `s` that aren't in quotes."""
    out, i, buf = [], 0, []
    while i < len(s):
        ch = s[i]
        if ch in "\"'":
            out.append(fn("".join(buf)))
            buf = []
            j = s.find(ch, i + 1)
            j = len(s) - 1 if j < 0 else j
            out.append(s[i:j + 1])
            i = j + 1
            continue
        buf.append(ch)
        i += 1
    out.append(fn("".join(buf)))
    return "".join(out)


# ---------------------------------------------------------------- the indented formats (Dialogue Manager, Dialogic, Yarn)
class Rec:
    __slots__ = ("ind", "kind", "a", "b", "c", "ln", "raw")

    def __init__(self, ind, kind, a="", b="", c="", ln=0, raw=""):
        self.ind, self.kind, self.a, self.b, self.c, self.ln, self.raw = ind, kind, a, b, c, ln, raw


def indent_of(line: str) -> int:
    n = 0
    for ch in line:
        if ch == "\t":
            n += 4
        elif ch == " ":
            n += 1
        else:
            break
    return n


def run_block(G: Graph, recs: list[Rec], i: int, ends: list, base: int, stop: tuple = ()) -> tuple[int, list]:
    """The records from i on, while they are indented at least `base` (and aren't one of `stop`): returns where it
    stopped and the loose ends left."""
    while i < len(recs):
        r = recs[i]
        if r.ind < base or r.kind in stop:
            break
        k = r.kind
        if k == "title":                       # a new section: what came before doesn't run into it
            ends = G.flush_do(ends)
            if r.b == "flow":                  # a label in the flow (Dialogic): the flow goes on into it
                G.pending_titles.append(r.a)
            else:
                G.pending_titles.append(r.a)
                ends = []
            i += 1
        elif k == "line":
            ends = G.line(ends, r.a, r.b, r.c)
            i += 1
        elif k == "do":
            G.pending_do.append(r.a)
            i += 1
        elif k == "keep":
            G.keep(r.a, r.b)
            i += 1
        elif k == "goto":
            ends = G.flush_do(ends)
            G.goto(ends, r.a)
            ends = []
            i += 1
        elif k == "end":
            ends = G.flush_do(ends)
            G.end(ends)
            ends = []
            i += 1
        elif k == "option":
            ends = G.flush_do(ends)
            ind = r.ind
            ch = G.add("choice")
            ends = G.emit(ends, ch)
            out: list = []
            while i < len(recs) and recs[i].kind == "option" and recs[i].ind == ind:
                o = recs[i]
                opt = {"text": o.a.strip(), "if": o.b, "do": "", "next": ""}
                ch["options"].append(opt)
                i += 1
                if o.c:
                    G.goto([opt], o.c)
                    i, _ = run_block(G, recs, i, [], ind + 1, stop)      # anything under it never runs
                else:
                    i, e = run_block(G, recs, i, [opt], ind + 1, stop)
                    out += e
            ends = out
        elif k in ("if", "while"):
            if k == "while":
                G.problem(f"{G.file}:{r.ln}: a while loop is read as an if (it runs once here).")
            ends = G.flush_do(ends)
            ind = r.ind
            br = G.add("branch")
            G.emit(ends, br)
            way = {"text": "", "if": r.a, "do": "", "next": ""}
            br["options"].append(way)
            i += 1
            explicit = r.b == "explicit"
            sub_stop = ("elif", "else", "endif") if explicit else ()
            i, out = run_block(G, recs, i, [way], ind + (0 if explicit else 1), sub_stop + stop)
            has_else = False
            while i < len(recs) and recs[i].kind in ("elif", "else") and (explicit or recs[i].ind == ind):
                e = recs[i]
                i += 1
                if e.kind == "elif":
                    way = {"text": "", "if": e.a, "do": "", "next": ""}
                    br["options"].append(way)
                    i, o2 = run_block(G, recs, i, [way], ind + (0 if explicit else 1), sub_stop + stop)
                else:
                    has_else = True
                    i, o2 = run_block(G, recs, i, [br], ind + (0 if explicit else 1), sub_stop + stop)
                out += o2
            if explicit and i < len(recs) and recs[i].kind == "endif":
                i += 1
            if not has_else:
                out.append(br)
            ends = out
        else:                                  # skip, or a stray elif/else/endif
            if k in ("elif", "else", "endif"):
                G.problem(f"{G.file}:{r.ln}: {r.raw.strip()} without its if: left out.")
            i += 1
    return i, G.flush_do(ends)                 # a block's effects stay in it


def _cond_suffix(text: str, open_: str = "[if", close: str = "]") -> tuple[str, str]:
    """`text [if cond]` -> (text, cond)."""
    j = text.rfind(open_)
    if j < 0:
        return text, ""
    k = text.find(close, j)
    if k < 0:
        return text, ""
    cond = text[j + len(open_):k].strip().rstrip("/").strip()
    return (text[:j] + text[k + len(close):]).strip(), cond


# ---------------------------------------------------------------- Dialogue Manager (.dialogue)
def _dm_rec(line: str, ln: int) -> Rec | None:
    ind, t = indent_of(line), line.strip()
    if not t or t.startswith("#"):
        return None
    if t.startswith("~"):
        return Rec(0, "title", t[1:].strip(), "", ln=ln, raw=t)
    if t.startswith(("import ", "using ")):
        return Rec(ind, "keep", t, "another file's titles or a game script", ln=ln, raw=t)
    if t.startswith("=><"):
        return Rec(ind, "goto", t[3:].strip(), ln=ln, raw=t)
    if t.startswith("=>"):
        tgt = t[2:].strip()
        return Rec(ind, "end" if tgt.lower() in ("end", "end!") else "goto", tgt, ln=ln, raw=t)
    if t.startswith("- ") or t == "-":
        body = t[1:].strip()
        tgt = ""
        m = re.search(r"\s*=>\s*(\S.*)$", body)
        if m:
            tgt, body = m.group(1).strip(), body[:m.start()]
        body, cond = _cond_suffix(body)
        return Rec(ind, "option", body, cond, tgt, ln=ln, raw=t)
    m = re.match(r"^(if|elif|while)\s+(.+?):?$", t)
    if m:
        return Rec(ind, m.group(1), m.group(2), ln=ln, raw=t)
    if t in ("else", "else:"):
        return Rec(ind, "else", ln=ln, raw=t)
    if t.startswith(("match ", "when ")):
        return Rec(ind, "keep", t, "a match block", ln=ln, raw=t)
    m = re.match(r"^(do!?|set)\s+(.+)$", t)
    if m:
        return Rec(ind, "do", m.group(2).strip(), ln=ln, raw=t)
    random = t.startswith("%")
    if random:
        t = re.sub(r"^%\d*\s*", "", t)
    t, cond = _cond_suffix(t)
    m = SPEAKER.match(t)
    who, text = (m.group(1), m.group(2)) if m else ("", t)
    return Rec(ind, "line", who, text, cond, ln=ln, raw=t)


def read_dialogue_manager(text: str, file: str, name: str) -> Graph:
    G = Graph(file, FORMATS[".dialogue"], name)
    recs = [r for i, line in enumerate(text.splitlines(), 1) if (r := _dm_rec(line, i))]
    if any(r.raw.startswith("%") for r in recs):
        G.problem(f"{file}: lines said at random (%) are one after the other here.")
    if any(r.raw.startswith("=><") for r in recs):
        G.problem(f"{file}: “=><” (go and come back) is a plain jump here.")
    _, ends = run_block(G, recs, 0, [], 0)
    G._ends = ends
    return G


# ---------------------------------------------------------------- Dialogic 2 timelines (.dtl)
def _dlg_expr(s: str) -> str:
    return re.sub(r"\{([^{}]+)\}", lambda m: id_expr(m.group(1).strip()), s).strip()


def _dtl_rec(line: str, ln: int) -> Rec | None:
    ind, t = indent_of(line), line.strip()
    if not t or t.startswith("#"):
        return None
    m = re.match(r"^label\s+(.+)$", t)
    if m:
        return Rec(ind, "title", m.group(1).strip(), "flow", ln=ln, raw=t)
    m = re.match(r"^jump\s+(.+)$", t)
    if m:
        return Rec(ind, "goto", m.group(1).strip(), ln=ln, raw=t)
    if t == "return":
        return Rec(ind, "end", ln=ln, raw=t)
    m = re.match(r"^(if|elif)\s+(.+?):$", t)
    if m:
        return Rec(ind, m.group(1), _dlg_expr(m.group(2)), ln=ln, raw=t)
    if t == "else:":
        return Rec(ind, "else", ln=ln, raw=t)
    m = re.match(r"^set\s+\{([^{}]+)\}\s*(=|\+=|-=|\*=|/=)\s*(.+)$", t)
    if m:
        if m.group(2) in ("*=", "/="):
            return Rec(ind, "keep", t, "Cassetto adds and takes away, it doesn't multiply", ln=ln, raw=t)
        return Rec(ind, "do", f"{id_expr(m.group(1).strip())} {m.group(2)} {_dlg_expr(m.group(3))}", ln=ln, raw=t)
    if re.match(r"^(join|leave|update)\s", t):
        return Rec(ind, "keep", t, "on stage", ln=ln, raw=t)
    if t.startswith("[") and t.endswith("]"):
        if re.match(r"^\[end_timeline\b", t):
            return Rec(ind, "end", ln=ln, raw=t)
        return Rec(ind, "keep", t, "", ln=ln, raw=t)
    if t.startswith("- "):
        body, cond = t[2:], ""
        if "|" in body:
            body, extra = body.split("|", 1)
            _, cond = _cond_suffix(extra)
        return Rec(ind, "option", body.strip(), _dlg_expr(cond), "", ln=ln, raw=t)
    m = re.match(r"^([^\s:\[\]{}\"][^:\[\]{}\"]{0,59}?)(?:\s*\(([^)]*)\))?\s*:\s+(\S.*)$", t)
    if m:
        return Rec(ind, "line", m.group(1), m.group(3), ln=ln, raw=t)
    return Rec(ind, "line", "", t, ln=ln, raw=t)


def read_dialogic(text: str, file: str, name: str) -> Graph:
    G = Graph(file, FORMATS[".dtl"], name)
    recs = [r for i, line in enumerate(text.splitlines(), 1) if (r := _dtl_rec(line, i))]
    _, ends = run_block(G, recs, 0, [], 0)
    G._ends = ends
    return G


# ---------------------------------------------------------------- Yarn Spinner (.yarn)
YARN_OPS = [(r"\bis\b", "=="), (r"\beq\b", "=="), (r"\bneq\b", "!="), (r"\bgte\b", ">="), (r"\blte\b", "<="),
            (r"\bgt\b", ">"), (r"\blt\b", "<"), (r"\bto\b", "=")]


def _yarn_expr(s: str) -> str:
    def fix(part: str) -> str:
        part = re.sub(r"\$([^\W\d]\w*)", r"\1", part)
        for a, b in YARN_OPS:
            part = re.sub(a, b, part)
        return part
    return outside_strings(s.strip(), fix).strip()


def _strip_tags(t: str) -> str:
    return re.sub(r"(\s+#[^\s#]+)+\s*$", "", t)


def _yarn_rec(line: str, ln: int) -> Rec | None:
    ind, t = indent_of(line), _strip_tags(line.strip())
    if not t or t.startswith("//"):
        return None
    if t.startswith("->"):
        body = t[2:].strip()
        m = re.search(r"<<\s*if\s+(.+?)>>\s*$", body)
        cond = _yarn_expr(m.group(1)) if m else ""
        if m:
            body = body[:m.start()].strip()
        return Rec(ind, "option", body, cond, "", ln=ln, raw=t)
    m = re.match(r"^<<\s*(\w+)\s*(.*?)\s*>>$", t)
    if m:
        cmd, arg = m.group(1), m.group(2)
        if cmd == "if":
            return Rec(ind, "if", _yarn_expr(arg), "explicit", ln=ln, raw=t)
        if cmd == "elseif":
            return Rec(ind, "elif", _yarn_expr(arg), ln=ln, raw=t)
        if cmd == "else":
            return Rec(ind, "else", ln=ln, raw=t)
        if cmd == "endif":
            return Rec(ind, "endif", ln=ln, raw=t)
        if cmd == "set":
            return Rec(ind, "do", _yarn_expr(arg), ln=ln, raw=t)
        if cmd == "declare":
            return Rec(ind, "declare", _yarn_expr(arg), ln=ln, raw=t)
        if cmd in ("jump", "detour"):
            if "{" in arg:
                return Rec(ind, "keep", t, "a jump worked out while playing", ln=ln, raw=t)
            return Rec(ind, "goto", arg.strip(), ln=ln, raw=t)
        if cmd in ("stop", "return"):
            return Rec(ind, "end", ln=ln, raw=t)
        return Rec(ind, "keep", t, "", ln=ln, raw=t)
    cond = ""
    m = re.search(r"<<\s*if\s+(.+?)>>\s*$", t)
    if m:
        cond, t = _yarn_expr(m.group(1)), t[:m.start()].strip()
    if t.startswith("=>"):
        t = t[2:].strip()
    m = SPEAKER.match(t)
    who, text = (m.group(1), m.group(2)) if m else ("", t)
    return Rec(ind, "line", who, text, cond, ln=ln, raw=t)


def read_yarn(text: str, file: str, name: str) -> Graph:
    G = Graph(file, FORMATS[".yarn"], name)
    lines = text.splitlines()
    i, ends = 0, []
    while i < len(lines):
        head: dict[str, str] = {}
        while i < len(lines) and lines[i].strip() != "---":
            m = re.match(r"^\s*([\w-]+)\s*:\s*(.*)$", lines[i])
            if m:
                head[m.group(1).lower()] = m.group(2).strip()
            i += 1
        if i >= len(lines):
            break
        i += 1
        body_start = i
        while i < len(lines) and lines[i].strip() != "===":
            i += 1
        title = head.get("title") or f"node_{body_start}"
        recs = []
        for k, line in enumerate(lines[body_start:i], body_start + 1):
            r = _yarn_rec(line, k)
            if r is None:
                continue
            if r.kind == "declare":
                m = re.match(r"^([^\W\d]\w*)\s*=\s*(.+)$", r.a)
                if m:
                    G.vars[m.group(1)] = _literal(m.group(2))
                continue
            recs.append(r)
        G.pending_titles.append(title)
        base = min((r.ind for r in recs), default=0)
        _, ends = run_block(G, recs, 0, [], base)
        if G.pending_titles:                   # an empty node
            G.end(G.emit([], G.add("hub")))
        i += 1
    G._ends = ends
    return G


def _literal(s: str):
    s = s.strip()
    if s in ("true", "false"):
        return s == "true"
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    return None


# ---------------------------------------------------------------- Ink (.ink): knots, stitches, choices, gathers, diverts
def _ink_strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return "\n".join(re.sub(r"(?<!:)//.*$", "", line) for line in text.splitlines())


def read_ink(text: str, file: str, name: str) -> Graph:
    G = Graph(file, FORMATS[".ink"], name)
    items: list[tuple] = []          # (kind, ln, ...)
    lines = _ink_strip_comments(text).splitlines()
    knot = ""
    i = 0
    once_only = False
    while i < len(lines):
        ln, raw = i + 1, lines[i]
        t = raw.strip()
        i += 1
        if not t:
            continue
        t = re.sub(r"(\s*#[^#]*)+$", "", t).strip() if "#" in t and not t.startswith("#") else t
        if t.startswith("#"):
            continue
        m = re.match(r"^={2,}\s*(function\s+)?([\w.]+)\s*(\([^)]*\))?\s*=*$", t)
        if m:
            if m.group(1):
                G.problem(f"{file}:{ln}: the function {m.group(2)} isn't read (a function of the story's code).")
                while i < len(lines) and not re.match(r"^\s*={2,}", lines[i]):
                    i += 1
                continue
            knot = m.group(2)
            items.append(("title", ln, knot))
            continue
        m = re.match(r"^=\s*([\w]+)\s*(\([^)]*\))?\s*$", t)
        if m:
            items.append(("title", ln, f"{knot}.{m.group(1)}" if knot else m.group(1), m.group(1)))
            continue
        m = re.match(r"^(VAR|CONST)\s+(\w+)\s*=\s*(.+)$", t)
        if m:
            G.vars[m.group(2)] = _literal(m.group(3))
            continue
        if t.startswith(("INCLUDE ", "LIST ", "EXTERNAL ")):
            G.problem(f"{file}:{ln}: {t.split()[0]} isn't read.")
            continue
        if t.startswith("{") and t.count("{") > t.count("}"):      # a multi-line conditional or sequence
            depth, block = t.count("{") - t.count("}"), [t]
            while i < len(lines) and depth > 0:
                block.append(lines[i].strip())
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
            items.append(("keep", ln, " / ".join(block)[:600], "a conditional block, not read"))
            G.problem(f"{file}:{ln}: a multi-line {{…}} block is kept in a note, not read.")
            continue
        m = re.match(r"^((?:[*+]\s*)+)(.*)$", t)
        if m:
            marks = m.group(1).replace(" ", "")
            once_only = once_only or "*" in marks
            body = m.group(2).strip()
            label = ""
            lm = re.match(r"^\((\w+)\)\s*(.*)$", body)
            if lm:
                label, body = lm.group(1), lm.group(2)
            conds = []
            while True:
                cm = re.match(r"^\{([^{}]*)\}\s*(.*)$", body)
                if not cm:
                    break
                conds.append(cm.group(1).strip())
                body = cm.group(2)
            div = ""
            dm = re.search(r"->\s*([\w.]+)\s*$", body)
            if dm:
                div, body = dm.group(1), body[:dm.start()]
            bm = re.match(r"^(.*?)\[([^\]]*)\](.*)$", body)
            if bm:                             # `A [B] C`: the option says A B, and once picked the story says A C
                shown, echo = (bm.group(1) + bm.group(2)).strip(), (bm.group(1) + bm.group(3)).strip()
            else:
                shown, echo = body.strip(), ""
            cond = " and ".join(f"({c})" for c in conds) if len(conds) > 1 else (conds[0] if conds else "")
            items.append(("choice", ln, len(marks), shown, cond, div, label, echo))
            continue
        m = re.match(r"^((?:-\s*)+)(?!>)(.*)$", t)
        if m and not t.startswith("->"):
            body = m.group(2).strip()
            label = ""
            lm = re.match(r"^\((\w+)\)\s*(.*)$", body)
            if lm:
                label, body = lm.group(1), lm.group(2)
            items.append(("gather", ln, m.group(1).count("-"), body, label))
            continue
        if t.startswith("~"):
            code = t[1:].strip()
            if code.startswith("temp "):
                items.append(("keep", ln, t, "a temporary variable"))
                continue
            code = re.sub(r"^(\w+)\s*\+\+$", r"\1 += 1", code)
            code = re.sub(r"^(\w+)\s*--$", r"\1 -= 1", code)
            items.append(("do", ln, code))
            continue
        items.append(("text", ln, t))
    if once_only:
        G.problem(f"{file}: Ink's once-only choices (*) are offered every time here.")

    def text_item(it, ends):
        t = it[2]
        div = ""
        if "->" in t:
            if "->->" in t or re.search(r"->\s*[\w.]+\s*->", t):
                G.keep(t, "a tunnel")
                G.problem(f"{file}:{it[1]}: a tunnel (->->) is kept in a note.")
                return ends
            t, _, div = t.partition("->")
            div = div.strip()
            t = t.strip()
        if "<>" in t:
            t = t.replace("<>", "").strip()
        if t:
            if "{" in t:
                G.problem(f"{file}:{it[1]}: inline logic {{…}} is kept as written in the line.")
            m = SPEAKER.match(t)
            ends = G.line(ends, m.group(1) if m else "", m.group(2) if m else t)
        if div:
            ends = G.flush_do(ends)
            G.goto(ends, _ink_target(div))
            ends = []
        return ends

    def flow(i, level, ends):
        while i < len(items):
            it = items[i]
            k = it[0]
            if k == "title":
                if level > 0:
                    break
                ends = G.flush_do(ends)
                if len(it) > 3:                # a stitch is also called by its own name inside the knot
                    G.pending_titles += [it[2], it[3]]
                else:
                    G.pending_titles.append(it[2])
                ends = []
                i += 1
            elif k == "choice":
                d = it[2]
                if d <= level:
                    break
                ends = G.flush_do(ends)
                ch = G.add("choice")
                G.emit(ends, ch)
                out = []
                while i < len(items) and items[i][0] == "choice" and items[i][2] == d:
                    c = items[i]
                    opt = {"text": c[3], "if": c[4], "do": "", "next": ""}
                    if not c[3]:
                        G.note(ch, "An option with no words: the story takes it by itself when nothing else is left.")
                    ch["options"].append(opt)
                    if c[6]:
                        G.titles.setdefault(c[6], ch["id"])
                    i += 1
                    start = text_item(("text", c[1], c[7]), [opt]) if c[7] else [opt]
                    if c[5]:
                        G.goto(start, _ink_target(c[5]))
                        i, _ = flow(i, d, [])
                    else:
                        i, e = flow(i, d, start)
                        out += e
                ends = out
                if i < len(items) and items[i][0] == "gather" and items[i][2] == d:
                    g = items[i]
                    i += 1
                    if g[4]:
                        G.pending_titles.append(g[4])
                    if g[3]:
                        ends = text_item(("text", g[1], g[3]), ends)
                    elif g[4]:
                        ends = G.emit(ends, G.add("hub"))
            elif k == "gather":
                if it[2] <= level:
                    break
                if it[4]:
                    G.pending_titles.append(it[4])
                ends = text_item(("text", it[1], it[3]), ends) if it[3] else ends
                i += 1
            elif k == "do":
                G.pending_do.append(it[2])
                i += 1
            elif k == "keep":
                G.keep(it[2], it[3])
                i += 1
            else:
                ends = text_item(it, ends)
                i += 1
        return i, ends

    _, ends = flow(0, 0, [])
    G._ends = ends
    return G


def _ink_target(t: str) -> str:
    t = t.strip()
    return "END" if t in ("END", "DONE") else t


# ---------------------------------------------------------------- JSON dialogue graphs
SYN = {
    "text": ("text", "line", "dialogue", "dialog", "message", "content", "say", "body", "string"),
    "who": ("speaker", "character", "who", "actor", "talker", "npc", "speaker_id", "character_id", "speakerName", "speaker_name"),
    "next": ("next", "goto", "go_to", "next_id", "nextId", "next_node", "nextNode", "target", "target_id", "to", "link", "jump", "then"),
    "choices": ("choices", "options", "responses", "answers", "replies", "branches"),
    "option_text": ("text", "label", "option", "title", "response", "answer", "line", "content"),
    "if": ("if", "condition", "conditions", "requires", "require", "cond", "when", "visible_if", "show_if", "enabled_if", "needs"),
    "if_not": ("if_not", "unless", "not_if", "hidden_if", "requires_not"),
    "set": ("set", "set_flag", "set_flags", "flags", "flag"),
    "unset": ("unset", "clear", "clear_flag", "unset_flag", "remove_flag"),
    "give": ("give", "give_item", "add_item", "items_given", "reward"),
    "take": ("take", "take_item", "remove_item", "items_taken"),
    "vars": ("set_var", "set_vars", "variables", "vars"),
    "keep": ("do", "effect", "effects", "script", "action", "actions", "event", "events", "signal", "command", "commands", "call"),
    "id": ("id", "key", "node_id", "uid", "title", "name"),
}
CONTAINERS = ("nodes", "dialogue", "dialogues", "conversation", "lines", "entries", "messages", "graph", "tree")
START_KEYS = ("start", "Start", "START", "begin", "root", "entry", "intro", "first")
POSITION = {"x", "y", "position", "pos", "editor", "editor_position", "_editor", "comment_x", "comment_y"}


def _pick(d: dict, keys) -> tuple[str, object]:
    for k in keys:
        if k in d:
            return k, d[k]
    return "", None


def _node_like(d, F) -> bool:
    if not isinstance(d, dict):
        return False
    _, t = _pick(d, F["text"])
    _, c = _pick(d, F["choices"])
    return isinstance(t, (str, list)) or isinstance(c, list)


def _find_nodes(data, F, depth=0):
    """(nodes as {key: node} or a list, keyed: bool) or (None, False)."""
    if depth > 3:
        return None, False
    if isinstance(data, dict):
        vals = list(data.values())
        good = sum(1 for v in vals if _node_like(v, F))
        if good >= 2 and good * 2 >= len(vals) or good == 1 and len(vals) == 1 and _pick(vals[0], F["choices"])[1]:
            return {k: v for k, v in data.items() if isinstance(v, dict)}, True
        for k in CONTAINERS:
            if k in data:
                r = _find_nodes(data[k], F, depth + 1)
                if r[0] is not None:
                    return r
        return None, False
    if isinstance(data, list):
        good = [v for v in data if _node_like(v, F)]
        if len(good) >= 2 and len(good) * 2 >= len(data):
            idk = next((k for k in F["id"] if all(isinstance(v.get(k), (str, int)) for v in good)
                        and len({str(v[k]) for v in good}) == len(good)), "")
            if idk:
                return {str(v[idk]): v for v in good}, True
            return good, False
    return None, False


def _cond_of(v) -> str:
    if v is None or v == "" or v == []:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        s = v.strip()
        return id_expr(s) if re.match(r"^[^\s()=<>!&|+\-*/\"'`]+$", s) else s
    if isinstance(v, list):
        parts = [_cond_of(x) for x in v]
        parts = [p for p in parts if p]
        return " and ".join(f"({p})" if " " in p else p for p in parts)
    if isinstance(v, dict):
        parts = []
        for k, x in v.items():
            if isinstance(x, bool):
                parts.append(id_expr(k) if x else f"not {id_expr(k)}")
            elif isinstance(x, (int, float)) or isinstance(x, str):
                parts.append(f"{id_expr(k)} == {json.dumps(x, ensure_ascii=False)}")
            else:
                return ""
        return " and ".join(parts)
    return ""


def _listed(v) -> list:
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def _effects_of(d: dict, F, G: Graph, where: str) -> tuple[str, list[str]]:
    """(effects in Cassetto's language, notes of what the game does that Cassetto can't say)."""
    out, notes = [], []
    for kind, fn in (("set", "set"), ("unset", "unset")):
        for k in F[kind]:
            for x in _listed(d.get(k)):
                if isinstance(x, str) and x:
                    out.append(f"{fn}({id_expr(x)})")
                elif isinstance(x, dict):
                    for a, b in x.items():
                        out.append(f"{id_expr(a)} = {json.dumps(b, ensure_ascii=False)}" if isinstance(b, (bool, int, float, str)) else "")
    for kind in ("give", "take"):
        for k in F[kind]:
            for x in _listed(d.get(k)):
                if isinstance(x, str) and x:
                    out.append(f"{kind}({id_expr(x)})")
                elif isinstance(x, dict):
                    item = x.get("id") or x.get("item") or x.get("name")
                    n = x.get("count", x.get("amount", x.get("n", 1)))
                    if isinstance(item, str) and isinstance(n, int):
                        out.append(f"{kind}({id_expr(item)}{'' if n == 1 else f', {n}'})")
                    elif not item:
                        for a, b in x.items():
                            if isinstance(b, int):
                                out.append(f"{kind}({id_expr(a)}{'' if b == 1 else f', {b}'})")
    for k in F["vars"]:
        v = d.get(k)
        if isinstance(v, dict):
            for a, b in v.items():
                if isinstance(b, (bool, int, float, str)):
                    out.append(f"{id_expr(a)} = {json.dumps(b, ensure_ascii=False)}")
    for k in F["keep"]:
        if k in d and d[k] not in (None, "", []):
            v = d[k]
            notes.append(f"In the game: {k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)[:300]}")
    return "; ".join(x for x in out if x), notes


def read_json_graph(data, file: str, name: str, fields: dict | None = None, fmt: str = "JSON dialogue") -> Graph | None:
    """A dialogue graph in JSON, or None when the file isn't one. `fields` ({role: [key names]}) replaces the usual
    names: a connector that knows its framework's format says which keys mean what."""
    F = dict(SYN)
    if fields:
        F.update({k: tuple(v) for k, v in fields.items()})
    nodes, keyed = _find_nodes(data, F)
    if nodes is None:
        return None
    G = Graph(file, fmt, name)
    known = set().union(*(v for k, v in F.items() if k != "who_default")) | POSITION
    items = list(nodes.items()) if keyed else [(str(i), v) for i, v in enumerate(nodes)]
    if not items:
        return None
    # each key's first node id, decided before anything links to it
    first: dict[str, str] = {}
    for key, _ in items:
        first[key] = G.nid(key if keyed else "")
        G.by[first[key]] = {"id": first[key]}          # reserved until the node is made

    def target(v, where) -> str:
        if v is None or v == "":
            return ""
        s = str(v)
        if s.strip().lower() in END_WORDS:
            return G.end_node()["id"]
        if s in first:
            return first[s]
        G.problem(f"{file}: {where} goes on to {s}, which isn't in the file.")
        return ""

    start_key = next((k for k in START_KEYS if k in (nodes if keyed else {})), "")
    if isinstance(data, dict):
        for k in ("start", "start_node", "startNode", "root", "entry"):
            if isinstance(data.get(k), (str, int)) and str(data[k]) in first:
                start_key = str(data[k])
                break
    made: dict[str, dict] = {}
    order = items
    for idx, (key, d) in enumerate(order):
        where = f"node {key}"
        _, text = _pick(d, F["text"])
        if isinstance(text, list):
            text = "\n".join(str(x) for x in text if isinstance(x, (str, int, float)))
        text = text if isinstance(text, str) else ""
        _, who = _pick(d, F["who"])
        if isinstance(who, dict):
            who = who.get("id") or who.get("name") or ""
        who = who if isinstance(who, str) else ""
        if not who.strip() and text and F.get("who_default"):      # the framework's own rule for a line with no speaker
            who = F["who_default"][0]
        _, choices = _pick(d, F["choices"])
        choices = choices if isinstance(choices, list) else []
        cond = _cond_of(_pick(d, F["if"])[1])
        notcond = _cond_of(_pick(d, F["if_not"])[1])
        if notcond:
            cond = f"{cond} and not ({notcond})" if cond else f"not ({notcond})"
        do, notes = _effects_of(d, F, G, where)
        extra = [f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)[:200]}" for k, v in d.items()
                 if k not in known and not isinstance(v, (dict, list)) and v not in (None, "")]
        if extra:
            notes.append("In the game: " + "; ".join(extra))
        nk, nxt = _pick(d, F["next"])
        if text.strip():
            n = G.put(first[key], "line", who=who.strip(), text=text.strip(), **{"if": cond, "do": do})
            if who.strip() and who.strip() not in G.speakers:
                G.speakers.append(who.strip())
        else:
            n = G.put(first[key], "choice" if choices else "hub", **{"if": cond, "do": do})
        if notes:
            G.note(n, "\n".join(notes))
        made[key] = n
        if choices:
            ch = n
            if n["kind"] != "choice":
                ch = G.add("choice", f"{first[key]}_choice")
                n["next"] = ch["id"]
            for j, c in enumerate(choices):
                if not isinstance(c, dict):
                    if isinstance(c, str):
                        ch["options"].append({"text": c, "if": "", "do": "", "next": ""})
                    continue
                _, ot = _pick(c, F["option_text"])
                ocond = _cond_of(_pick(c, F["if"])[1])
                onot = _cond_of(_pick(c, F["if_not"])[1])
                if onot:
                    ocond = f"{ocond} and not ({onot})" if ocond else f"not ({onot})"
                odo, onotes = _effects_of(c, F, G, f"{where}, option {j + 1}")
                if onotes:
                    G.note(ch, f"Option {j + 1}: " + "; ".join(onotes))
                _, on = _pick(c, F["next"])
                ch["options"].append({"text": str(ot or "").strip(), "if": ocond, "do": odo,
                                      "next": target(on, f"{where}, option {j + 1}") if on not in (None, "") else G.end_node()["id"]})
            if nxt not in (None, "") and n is not ch:
                G.note(ch, f"In the game: when no option is shown it goes on to {nxt}.")
        else:
            if nxt not in (None, ""):
                n["next"] = target(nxt, where)
            elif not keyed and idx + 1 < len(order):        # a list without links: one after the other
                n["next"] = first[order[idx + 1][0]]
    if start_key and start_key in first:
        G.start = first[start_key]
    if not G.start and items:
        G.start = first[items[0][0]]
    G._ends = []
    return G


# ---------------------------------------------------------------- finding and reading a game's dialogue files
_cache: dict[tuple, dict] = {}
_lock = threading.Lock()


def read_file(path: Path, rel: str, fmt_ext: str, json_fields: dict | None = None, json_format: str = "") -> dict | None:
    """One file: its conversation, {"error": why} when it is one but can't be read, or None when it isn't one."""
    try:
        st = path.stat()
    except OSError as e:
        return {"file": rel, "error": f"can't be read: {e.strerror or e}"}
    key = (str(path), st.st_mtime_ns, st.st_size, json.dumps(json_fields, sort_keys=True) if json_fields else "", json_format)
    with _lock:
        if key in _cache:
            return _cache[key]
    out = _read_file(path, rel, fmt_ext, st.st_size, json_fields, json_format)
    with _lock:
        _cache[key] = out
        if len(_cache) > 8000:
            _cache.pop(next(iter(_cache)))
    return out


def _read_file(path: Path, rel: str, ext: str, size: int, json_fields, json_format) -> dict | None:
    fmt = FORMATS.get(ext)
    if size > MAX_FILE:
        return {"file": rel, "format": fmt, "error": f"bigger than {MAX_FILE // (1024 * 1024)} MB: not read"} if ext != ".json" else None
    try:
        data = path.read_bytes()
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        return {"file": rel, "format": fmt, "error": f"can't be read as text: {e}"} if ext != ".json" else None
    name = path.stem.replace("_", " ").strip() or path.stem
    try:
        if ext == ".json":
            try:
                obj = json.loads(text)
            except ValueError:
                return None
            G = read_json_graph(obj, rel, name, json_fields, json_format or "JSON dialogue")
            if G is None:
                return None
            if not any(n["kind"] == "line" for n in G.nodes):
                return None
        elif ext == ".dialogue":
            G = read_dialogue_manager(text, rel, name)
        elif ext == ".dtl":
            G = read_dialogic(text, rel, name)
        elif ext == ".yarn":
            G = read_yarn(text, rel, name)
        elif ext == ".ink":
            G = read_ink(text, rel, name)
        else:
            return None
    except RecursionError:
        return {"file": rel, "format": fmt, "error": "nested too deep to read"}
    except Exception as e:  # noqa: BLE001 - one bad file never stops the others; it is listed with the reason
        return {"file": rel, "format": fmt, "error": f"couldn't be read: {type(e).__name__}: {e}"}
    out = G.finish(getattr(G, "_ends", []), data)
    if not out["nodes"]:
        return {"file": rel, "format": fmt, "error": "has no lines Cassetto could read"} if ext != ".json" else None
    return out


def find_files(project: Path, exts=tuple(FORMATS), skip: set | None = None) -> list[tuple[Path, str]]:
    """The files with these extensions in the game's folder, without hidden folders, add-ons and builds."""
    skip = SKIP_DIRS | (skip or set())
    out, seen = [], 0
    root = Path(project)
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in skip)
        for f in sorted(files):
            seen += 1
            if seen > MAX_WALK or len(out) >= MAX_FILES * 4:
                return out
            ext = os.path.splitext(f)[1].lower()
            if ext in exts:
                p = Path(dirpath) / f
                out.append((p, p.relative_to(root).as_posix()))
    return out


def read_game(project: Path, json_fields_for=None, skip: set | None = None) -> dict:
    """{conversations: [...], unread: [{file, format, error}], more: bool}. `json_fields_for(rel) -> (fields, format)
    | None` lets a connector say how its own JSON files are written."""
    convs, unread = [], []
    more = False
    for p, rel in find_files(project, skip=skip):
        if len(convs) >= MAX_FILES:
            more = True
            break
        ext = p.suffix.lower()
        jf = json_fields_for(rel) if (json_fields_for and ext == ".json") else None
        r = read_file(p, rel, ext, jf[0] if jf else None, jf[1] if jf else "")
        if r is None:
            continue
        if "error" in r:
            unread.append(r)
        else:
            convs.append(r)
    return {"conversations": convs, "unread": unread, "more": more}


def scenes_using(project: Path, scenes: dict, files: list[str]) -> dict:
    """{file: [scene ids]}: the game's scenes whose file names the dialogue file (or a script next to it does).
    `scenes`: {scene id: {"file": absolute path}} as the connector read them."""
    want = {f: f for f in files}
    stems = {}
    for f in files:
        stems.setdefault(Path(f).name, []).append(f)
    out: dict[str, list[str]] = {}
    texts: dict[str, str] = {}

    def text_of(p: Path) -> str:
        k = str(p)
        if k not in texts:
            try:
                texts[k] = p.read_text(encoding="utf-8", errors="replace") if p.stat().st_size <= MAX_FILE else ""
            except OSError:
                texts[k] = ""
        return texts[k]

    for sid, s in (scenes or {}).items():
        f = s.get("file") if isinstance(s, dict) else None
        if not f or not s.get("exists", True):
            continue
        p = Path(f)
        body = text_of(p)
        if not body:
            continue
        for sib in sorted(p.parent.glob("*.gd"))[:20]:
            body += "\n" + text_of(sib)
        for name, rels in stems.items():
            if name not in body:
                continue
            for rel in rels:
                if rel in body or (len(rels) == 1 and name in body):
                    out.setdefault(want[rel], [])
                    if sid not in out[want[rel]]:
                        out[want[rel]].append(sid)
    return out
