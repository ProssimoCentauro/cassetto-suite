"""Cassetto's small language for conditions and effects: what a line of dialogue needs (`has(key) and visits(pub) > 1`)
and what it does (`set(gate_open); coins += 2`). One grammar for every module (dialogue now; locks, ways and steps
later), parsed and checked the same way here and in web/shared/expr.js; tests/expr_parity.mjs keeps the two the same.

Conditions (mode "if"): one expression that is true or false.
    literals      12  1.5  "text"  'text'  true  false
    ids           gate_open  coins  Ölfass  ключ  鍵  `any id-with:other chars`
    logic         and  or  not   (also && || !)
    compare       ==  !=  <  <=  >  >=
    arithmetic    +  -  *  /  (unary -)
    calls         has(item)  count(item)  visits(scene)  seen(conversation) seen(conversation.node)
                  act()  state(group)
Effects (mode "do"): statements separated by ; or a new line.
    set(flag)  unset(flag)  give(item)  give(item, n)  take(item)  take(item, n)
    x = expr   x += expr   x -= expr

A game's ids are its own (`CrowbarItem`, `has-key`), so an id is any letter of any script, digits, _ and . (not
first), or anything at all between backticks. Positions are counted in characters (code points), the same in both
languages. Errors are reported with where they are, never guessed around: an unknown id, the wrong type, an effect
inside a condition.

    analyze(src, mode, ctx) -> {"ok", "errors": [{at, end, msg}], "reads": [ids], "writes": [ids], "ast"}
    evaluate(ast, state)    -> value of a condition (raises ExprError)
    apply(ast, state)       -> [{id, before, after}]: runs the effects on `state` (changed in place)

ctx (all optional; a missing part isn't checked):
    vars    {id: {"kind": "flag"|"item"|"var", "type": "bool"|"int"|"float"|"string"|"enum", "values": [...]}}
    scenes  [ids]     conversations {conv id: [node ids]}     groups {group id: [state ids]}     acts [ids]
state:
    vals {id: value} (flags bool, items int, vars their type)   visits {scene: n}   seen [conv or conv.node]
    act "1"   states {group: state}
"""
from __future__ import annotations

import unicodedata

KEYWORDS = {"and", "or", "not", "true", "false"}
COND_FNS = {"has": ("item",), "count": ("item",), "visits": ("scene",), "seen": ("talk",), "act": (), "state": ("group",)}
EFFECT_FNS = {"set": ("flag",), "unset": ("flag",), "give": ("item", "int?"), "take": ("item", "int?")}
FN_TYPES = {"has": "bool", "count": "int", "visits": "int", "seen": "bool", "act": "string", "state": "string"}
MAX_LEN = 2000
KIND_SAY = {"flag": "a flag", "item": "an item", "var": "a variable"}


class ExprError(Exception):
    def __init__(self, msg: str, at: int = 0, end: int | None = None):
        super().__init__(msg)
        self.msg, self.at, self.end = msg, at, (at + 1 if end is None else end)

    def info(self) -> dict:
        return {"at": self.at, "end": self.end, "msg": self.msg}


# --- characters (the same classes as the \p{...} sets in expr.js) ---
def _id_start(ch: str) -> bool:
    return ch == "_" or unicodedata.category(ch)[0] == "L"


def _id_part(ch: str) -> bool:
    c = unicodedata.category(ch)
    return ch in "_." or c[0] in "LM" or c == "Nd"


def _digit(ch: str) -> bool:
    return "0" <= ch <= "9"


# --- tokens: (kind, value, at, end, source text); kinds: num str id kw op sep end ---
OPS = ("==", "!=", "<=", ">=", "+=", "-=", "&&", "||", "<", ">", "+", "-", "*", "/", "=", "!", "(", ")", ",")


def tokenize(src: str) -> list[tuple]:
    s = list(src)       # code points, so positions match JS's [...src]
    out, i, n = [], 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "\n" or ch == ";":
            out.append(("sep", ch, i, i + 1, ch))
            i += 1
        elif ch in " \t\r\f\v" or unicodedata.category(ch) == "Zs":
            i += 1
        elif _digit(ch):
            j = i
            while j < n and _digit(s[j]):
                j += 1
            if j + 1 < n and s[j] == "." and _digit(s[j + 1]):
                j += 1
                while j < n and _digit(s[j]):
                    j += 1
                out.append(("num", float("".join(s[i:j])), i, j, "".join(s[i:j])))
            else:
                out.append(("num", int("".join(s[i:j])), i, j, "".join(s[i:j])))
            if j < n and _id_start(s[j]):
                raise ExprError("A number can't run into a name: put a space or an operator between them.", i, j + 1)
            i = j
        elif ch in "\"'":
            j, buf = i + 1, []
            while j < n and s[j] != ch:
                if s[j] == "\\" and j + 1 < n:
                    j += 1
                    buf.append({"n": "\n", "t": "\t"}.get(s[j], s[j]))
                elif s[j] == "\n":
                    break
                else:
                    buf.append(s[j])
                j += 1
            if j >= n or s[j] != ch:
                raise ExprError(f"This text has no closing {ch}.", i, j)
            out.append(("str", "".join(buf), i, j + 1, "".join(s[i:j + 1])))
            i = j + 1
        elif ch == "`":
            j = i + 1
            while j < n and s[j] not in "`\n":
                j += 1
            if j >= n or s[j] != "`":
                raise ExprError("This id has no closing `.", i, j)
            name = "".join(s[i + 1:j])
            if not name.strip():
                raise ExprError("An id between backticks can't be empty.", i, j + 1)
            out.append(("id", name, i, j + 1, "".join(s[i:j + 1])))
            i = j + 1
        elif _id_start(ch):
            j = i + 1
            while j < n and _id_part(s[j]):
                j += 1
            word = "".join(s[i:j])
            if word.endswith("."):
                raise ExprError(f"An id can't end with a dot: {word}", i, j)
            out.append(("kw" if word in KEYWORDS else "id", word, i, j, word))
            i = j
        else:
            two = "".join(s[i:i + 2])
            op = two if two in OPS else ch if ch in OPS else None
            if op is None:
                raise ExprError(f"{ch} means nothing here.", i, i + 1)
            out.append(("op", op, i, i + len(op), op))
            i += len(op)
    out.append(("end", "", n, n, ""))
    return out


# --- the parser: a Pratt parser into plain dicts (the same shape as expr.js) ---
BINARY = {"or": 1, "||": 1, "and": 2, "&&": 2, "==": 3, "!=": 3, "<": 4, "<=": 4, ">": 4, ">=": 4,
          "+": 5, "-": 5, "*": 6, "/": 6}
CANON = {"||": "or", "&&": "and", "!": "not"}


class _Parser:
    def __init__(self, toks: list[tuple]):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i]

    def take(self):
        tok = self.t[self.i]
        self.i += 1
        return tok

    def expect(self, value: str, what: str):
        tok = self.peek()
        if tok[0] == "op" and tok[1] == value:
            return self.take()
        raise ExprError(f"Expected {what} here.", tok[2], max(tok[3], tok[2] + 1))

    def expr(self, prec: int = 0) -> dict:
        left = self.unary()
        while True:
            tok = self.peek()
            op = tok[1] if tok[0] in ("op", "kw") else None
            if op not in BINARY or BINARY[op] <= prec:
                return left
            self.take()
            right = self.expr(BINARY[op])
            left = {"t": "bin", "op": CANON.get(op, op), "a": left, "b": right, "at": left["at"], "end": right["end"]}

    def unary(self) -> dict:
        tok = self.peek()
        if (tok[0] == "kw" and tok[1] == "not") or (tok[0] == "op" and tok[1] in ("!", "-")):
            self.take()
            # not takes a whole comparison (not a == b is not (a == b)); minus only the value after it
            x = self.expr(6 if tok[1] == "-" else BINARY["and"])
            return {"t": "un", "op": CANON.get(tok[1], tok[1]), "x": x, "at": tok[2], "end": x["end"]}
        return self.primary()

    def primary(self) -> dict:
        tok = self.take()
        kind, v, at, end, _ = tok
        if kind == "num":
            return {"t": "num", "v": v, "float": isinstance(v, float), "at": at, "end": end}
        if kind == "str":
            return {"t": "str", "v": v, "at": at, "end": end}
        if kind == "kw" and v in ("true", "false"):
            return {"t": "bool", "v": v == "true", "at": at, "end": end}
        if kind == "op" and v == "(":
            x = self.expr()
            close = self.expect(")", "a closing )")
            return {**x, "at": at, "end": close[3]}
        if kind == "id":
            nxt = self.peek()
            if nxt[0] == "op" and nxt[1] == "(":
                self.take()
                args = []
                if not (self.peek()[0] == "op" and self.peek()[1] == ")"):
                    args.append(self.expr())
                    while self.peek()[0] == "op" and self.peek()[1] == ",":
                        self.take()
                        args.append(self.expr())
                close = self.expect(")", "a closing ) or a , between the arguments")
                return {"t": "call", "fn": v, "args": args, "at": at, "end": close[3]}
            return {"t": "id", "name": v, "at": at, "end": end}
        if kind == "end":
            raise ExprError("Something is missing at the end.", at, at + 1)
        if kind == "sep":
            raise ExprError("Something is missing before this.", at, end)
        raise ExprError(f"{v} can't start a value here.", at, end)

    def statement(self) -> dict:
        tok = self.peek()
        nxt = self.t[self.i + 1]
        if tok[0] == "id" and nxt[0] == "op" and nxt[1] in ("=", "+=", "-="):
            self.take()
            self.take()
            x = self.expr()
            return {"t": "assign", "op": nxt[1], "name": tok[1], "x": x, "at": tok[2], "end": x["end"], "name_end": tok[3]}
        return self.expr()


def parse(src: str, mode: str = "if") -> dict:
    """The tree of a condition (mode "if") or of effects (mode "do": {"t": "do", "body": [statements]})."""
    if not isinstance(src, str):
        raise ExprError("A condition or an effect is text.", 0, 0)
    if len(src) > MAX_LEN:
        raise ExprError(f"This is longer than {MAX_LEN} characters.", MAX_LEN, len(src))
    toks = tokenize(src)
    if mode == "if":
        toks = [t for t in toks if not (t[0] == "sep" and t[1] == "\n")]
        p = _Parser(toks)
        if p.peek()[0] == "end":
            return {"t": "empty", "at": 0, "end": 0}
        x = p.expr()
        tok = p.peek()
        if tok[0] == "op" and tok[1] in ("=", "+=", "-="):
            raise ExprError("A condition compares, it doesn't change anything: use == to compare (effects go in Do).",
                            tok[2], tok[3])
        if tok[0] == "sep":
            raise ExprError("A condition is one expression: join the parts with and / or.", tok[2], tok[3])
        if tok[0] != "end":
            raise ExprError(f"Expected and, or or the end, not {tok[4]}.", tok[2], max(tok[3], tok[2] + 1))
        return x
    p = _Parser(toks)
    body = []
    while True:
        while p.peek()[0] == "sep":
            p.take()
        if p.peek()[0] == "end":
            break
        body.append(p.statement())
        tok = p.peek()
        if tok[0] not in ("sep", "end"):
            raise ExprError(f"Put a ; or a new line between two effects (found {tok[4]}).", tok[2], max(tok[3], tok[2] + 1))
    return {"t": "do", "body": body, "at": 0, "end": len(list(src))}


# --- checking: types and ids against what the project knows ---
def _num(t: str) -> bool:
    return t in ("int", "float")


class _Checker:
    def __init__(self, ctx: dict | None, mode: str):
        ctx = ctx or {}
        self.vars = ctx.get("vars")
        self.scenes = set(ctx["scenes"]) if ctx.get("scenes") is not None else None
        self.convs = ctx.get("conversations")
        self.groups = ctx.get("groups")
        self.mode = mode
        self.errors: list[dict] = []
        self.reads: list[str] = []
        self.writes: list[str] = []

    def err(self, msg: str, node: dict) -> None:
        self.errors.append({"at": node["at"], "end": node["end"], "msg": msg})

    def var(self, name: str, node: dict, want: str | None = None) -> dict | None:
        """The registry entry for an id (None, and an error, if there is none)."""
        if self.vars is None:
            return {"kind": want or "var", "type": "any"}
        v = self.vars.get(name)
        if v is None:
            what = {"flag": "flag", "item": "item"}.get(want or "", "flag, item or variable")
            self.err(f"No {what} called {name} (add it to the game state first).", node)
            return None
        if want and v.get("kind") != want:
            self.err(f"{name} is {KIND_SAY.get(v.get('kind'), v.get('kind'))}, not {KIND_SAY[want]}.", node)
            return None
        return v

    def type_of(self, v: dict) -> str:
        if v.get("kind") == "flag":
            return "bool"
        if v.get("kind") == "item":
            return "int"
        t = v.get("type", "any")
        return "string" if t == "enum" else t

    def arg_id(self, a: dict) -> str | None:
        return a["name"] if a["t"] == "id" else a["v"] if a["t"] == "str" else None

    def check(self, n: dict) -> str:
        t = n["t"]
        if t == "num":
            return "float" if n.get("float") else "int"
        if t == "str":
            return "string"
        if t == "bool":
            return "bool"
        if t == "empty":
            return "bool"
        if t == "id":
            v = self.var(n["name"], n)
            if v is None:
                return "any"
            self.reads.append(n["name"])
            return self.type_of(v)
        if t == "un":
            x = self.check(n["x"])
            if n["op"] == "not" and x not in ("bool", "any"):
                self.err("not goes before something true or false.", n["x"])
            if n["op"] == "-" and not (_num(x) or x == "any"):
                self.err("Only a number can be made negative.", n["x"])
            return "bool" if n["op"] == "not" else x
        if t == "bin":
            a, b, op = self.check(n["a"]), self.check(n["b"]), n["op"]
            if op in ("and", "or"):
                for side, ty in ((n["a"], a), (n["b"], b)):
                    if ty not in ("bool", "any"):
                        self.err(f"{op} joins things that are true or false.", side)
                return "bool"
            if op in ("==", "!="):
                if "any" not in (a, b) and a != b and not (_num(a) and _num(b)):
                    self.err(f"These can't be compared: {_said(a)} and {_said(b)}.", n)
                self.enum_literal(n)
                return "bool"
            if op in ("<", "<=", ">", ">="):
                for side, ty in ((n["a"], a), (n["b"], b)):
                    if not (_num(ty) or ty == "any"):
                        self.err(f"{op} compares numbers.", side)
                return "bool"
            for side, ty in ((n["a"], a), (n["b"], b)):
                if not (_num(ty) or ty == "any"):
                    self.err(f"{op} works on numbers.", side)
            if "any" in (a, b):
                return "any"
            return "float" if op == "/" or "float" in (a, b) else "int"
        if t == "call":
            return self.call(n)
        if t == "assign":
            self.err("A change goes in the effects (Do), not in a condition.", n)
            return "any"
        return "any"

    def enum_literal(self, n: dict) -> None:
        """`mood == "angry"` where mood is an enum: the text must be one of its values."""
        for x, y in ((n["a"], n["b"]), (n["b"], n["a"])):
            if x["t"] == "id" and y["t"] == "str" and self.vars:
                v = self.vars.get(x["name"]) or {}
                if v.get("type") == "enum" and v.get("values") and y["v"] not in v["values"]:
                    self.err(f"{x['name']} is one of {', '.join(v['values'])}, never \"{y['v']}\".", y)
            if x["t"] == "call" and x["fn"] == "state" and y["t"] == "str" and self.groups and x["args"]:
                g = self.arg_id(x["args"][0])
                if g in self.groups and y["v"] not in self.groups[g]:
                    self.err(f"{g} has no state {y['v']} (its states: {', '.join(self.groups[g]) or 'none'}).", y)

    def call(self, n: dict) -> str:
        fn, args = n["fn"], n["args"]
        if fn in EFFECT_FNS:
            if self.mode == "if":
                self.err(f"{fn}() changes the game: it goes in the effects (Do), not in a condition.", n)
                return "any"
            return self.effect(n)
        if fn not in COND_FNS:
            known = ", ".join(f"{f}()" for f in (*COND_FNS, *(EFFECT_FNS if self.mode == "do" else ())))
            self.err(f"There is no {fn}() (there are {known}).", n)
            return "any"
        want = COND_FNS[fn]
        if len(args) != len(want):
            self.err(f"{fn}() takes {len(want) or 'no'} argument{'s' if len(want) != 1 else ''}"
                     f"{': ' + ', '.join('an ' + w if w == 'item' else 'a ' + w for w in want) if want else ''}.", n)
            return FN_TYPES[fn]
        if want:
            a = args[0]
            name = self.arg_id(a)
            if name is None:
                self.err(f"{fn}() takes the id of a{'n' if want[0] == 'item' else ''} {want[0].replace('talk', 'conversation')}.", a)
            elif want[0] == "item":
                if self.var(name, a, "item") is not None:
                    self.reads.append(name)
            elif want[0] == "scene":
                if self.scenes is not None and name not in self.scenes:
                    self.err(f"No scene {name} in the world.", a)
            elif want[0] == "talk":
                if self.convs is not None:
                    conv, _, node = name.partition(".")
                    if conv not in self.convs:
                        self.err(f"No conversation {conv}.", a)
                    elif node and node not in self.convs[conv]:
                        self.err(f"The conversation {conv} has no node {node}.", a)
            elif want[0] == "group":
                if self.groups is not None and name not in self.groups:
                    self.err(f"No group of states called {name} (the world's: {', '.join(self.groups) or 'none'}).", a)
        return FN_TYPES[fn]

    def effect(self, n: dict) -> str:
        fn, args = n["fn"], n["args"]
        want = EFFECT_FNS[fn]
        need = sum(1 for w in want if not w.endswith("?"))
        if not need <= len(args) <= len(want):
            self.err(f"{fn}() takes {'a flag' if want[0] == 'flag' else 'an item, and how many (1 if left out)'}.", n)
            return "effect"
        a = args[0]
        name = self.arg_id(a)
        if name is None:
            self.err(f"{fn}() takes the id of a{'n' if want[0] == 'item' else ''} {want[0]}.", a)
        elif self.var(name, a, want[0]) is not None:
            self.writes.append(name)
        if len(args) > 1:
            ty = self.check(args[1])
            if ty not in ("int", "any"):
                self.err(f"How many to {fn} is a whole number.", args[1])
        return "effect"

    def statement(self, n: dict) -> None:
        if n["t"] == "assign":
            node = {"at": n["at"], "end": n["name_end"]}
            v = self.var(n["name"], node)
            ty = self.check(n["x"])
            if v is None:
                return
            if v.get("kind") == "item":
                self.err(f"{n['name']} is an item: give() and take() change how many the player has.", node)
                return
            vt = self.type_of(v)
            self.writes.append(n["name"])
            if n["op"] != "=":
                self.reads.append(n["name"])
                if not (_num(vt) or vt == "any"):
                    self.err(f"{n['op']} adds to or takes from a number; {n['name']} is {_say(vt)}.", node)
                elif not (_num(ty) or ty == "any"):
                    self.err(f"{n['op']} takes a number.", n["x"])
                elif vt == "int" and ty == "float":
                    self.err(f"{n['name']} is a whole number.", n["x"])
                return
            if "any" in (vt, ty):
                return
            if vt == "int" and ty == "float":
                self.err(f"{n['name']} is a whole number.", n["x"])
            elif vt != ty and not (vt == "float" and ty == "int"):
                self.err(f"{n['name']} is {_say(vt)}, this is {_say(ty)}.", n["x"])
            elif v.get("type") == "enum" and n["x"]["t"] == "str" and v.get("values") and n["x"]["v"] not in v["values"]:
                self.err(f"{n['name']} is one of {', '.join(v['values'])}, never \"{n['x']['v']}\".", n["x"])
            return
        if n["t"] == "call" and n["fn"] in EFFECT_FNS:
            self.effect(n)
            return
        self.check(n)
        self.err("An effect changes something: set(x), unset(x), give(x), take(x) or x = …", n)


def _say(t: str) -> str:
    return {"bool": "true or false", "int": "a whole number", "float": "a number", "string": "text"}.get(t, t)


def _said(t: str) -> str:
    return "a number" if _num(t) else _say(t)


def analyze(src: str, mode: str = "if", ctx: dict | None = None) -> dict:
    """Parses and checks a condition ("if") or effects ("do"). Never raises on bad input: says what is wrong."""
    if mode not in ("if", "do"):
        raise ValueError("mode is 'if' or 'do'")
    try:
        ast = parse(src, mode)
    except ExprError as e:
        return {"ok": False, "errors": [e.info()], "reads": [], "writes": [], "ast": None}
    c = _Checker(ctx, mode)
    if mode == "if":
        ty = c.check(ast)
        if ty not in ("bool", "any") and not c.errors:
            c.err(f"A condition is true or false; this is {_say(ty)} (compare it: … > 0, … == \"x\").", ast)
    else:
        for st in ast["body"]:
            c.statement(st)
    return {"ok": not c.errors, "errors": c.errors, "reads": list(dict.fromkeys(c.reads)),
            "writes": list(dict.fromkeys(c.writes)), "ast": ast}


# --- running ---
def _val(state: dict, name: str, node: dict):
    vals = state.get("vals") or {}
    if name not in vals:
        raise ExprError(f"{name} has no value.", node["at"], node["end"])
    return vals[name]


def _arg(a: dict) -> str:
    return a["name"] if a["t"] == "id" else str(a.get("v", ""))


def evaluate(n: dict, state: dict):
    t = n["t"]
    if t in ("num", "str", "bool"):
        return n["v"]
    if t == "empty":
        return True
    if t == "id":
        return _val(state, n["name"], n)
    if t == "un":
        x = evaluate(n["x"], state)
        return (not x) if n["op"] == "not" else -x
    if t == "bin":
        op = n["op"]
        if op == "and":
            return bool(evaluate(n["a"], state)) and bool(evaluate(n["b"], state))
        if op == "or":
            return bool(evaluate(n["a"], state)) or bool(evaluate(n["b"], state))
        a, b = evaluate(n["a"], state), evaluate(n["b"], state)
        if op == "==":
            return a == b
        if op == "!=":
            return a != b
        if op == "<":
            return a < b
        if op == "<=":
            return a <= b
        if op == ">":
            return a > b
        if op == ">=":
            return a >= b
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            if b == 0:
                raise ExprError("Division by zero.", n["at"], n["end"])
            return a / b
    if t == "call":
        fn, args = n["fn"], n["args"]
        if fn == "has":
            return int((state.get("vals") or {}).get(_arg(args[0]), 0) or 0) > 0
        if fn == "count":
            return int((state.get("vals") or {}).get(_arg(args[0]), 0) or 0)
        if fn == "visits":
            return int((state.get("visits") or {}).get(_arg(args[0]), 0))
        if fn == "seen":
            return _arg(args[0]) in set(state.get("seen") or [])
        if fn == "act":
            return str(state.get("act") or "")
        if fn == "state":
            return str((state.get("states") or {}).get(_arg(args[0])) or "")
    raise ExprError("This can't be worked out.", n["at"], n["end"])


def apply(ast: dict, state: dict) -> list[dict]:
    """Runs effects on `state` (its vals change in place); returns what changed, in order."""
    vals = state.setdefault("vals", {})
    out = []
    for st in ast.get("body") or []:
        if st["t"] == "assign":
            before = vals.get(st["name"])
            x = evaluate(st["x"], state)
            if st["op"] == "+=":
                x = _val(state, st["name"], st) + x
            elif st["op"] == "-=":
                x = _val(state, st["name"], st) - x
            vals[st["name"]] = x
        else:
            fn, name = st["fn"], _arg(st["args"][0])
            before = vals.get(name)
            if fn in ("set", "unset"):
                vals[name] = fn == "set"
            else:
                k = int(evaluate(st["args"][1], state)) if len(st["args"]) > 1 else 1
                have = int(before or 0)
                if fn == "take" and have < k:
                    raise ExprError(f"take({name}): the player has {have}, not {k}.", st["at"], st["end"])
                vals[name] = have + k if fn == "give" else have - k
        out.append({"id": st["name"] if st["t"] == "assign" else _arg(st["args"][0]), "before": before,
                    "after": vals[st["name"] if st["t"] == "assign" else _arg(st["args"][0])]})
    return out


# --- renaming: an id changed, and every condition and effect that names it follows ---
SCENE_FNS, TALK_FNS, GROUP_FNS = {"visits"}, {"seen"}, {"state"}


def as_id(name: str) -> str:
    """How an id is written in an expression: bare when it reads as one, else between backticks."""
    try:
        toks = tokenize(name)
    except ExprError:
        toks = []
    if len(toks) == 2 and toks[0][0] == "id" and toks[0][4] == name:
        return name
    if "`" in name or "\n" in name:
        raise ValueError(f"{name!r} can't be written in a condition (no backticks or new lines in an id).")
    return f"`{name}`"


def rename(src: str, what: str, old: str, new: str) -> str:
    """`src` with every mention of `old` as a `what` ("var": a flag, item or variable; "scene"; "conv": a conversation,
    also as conv.node) written as `new`. Text that doesn't parse is left as it is (its error still shows)."""
    if not src or old not in src:
        return src
    try:
        toks = tokenize(src)
    except ExprError:
        return src
    chars = list(src)
    edits = []          # (at, end, text), applied from the end
    for k, tok in enumerate(toks):
        if tok[0] not in ("id", "str"):
            continue
        fn = toks[k - 2][1] if k >= 2 and toks[k - 1][:2] == ("op", "(") and toks[k - 2][0] == "id" else ""
        is_call = k + 1 < len(toks) and toks[k + 1][:2] == ("op", "(")
        if what == "var":
            hit = tok[0] == "id" and not is_call and fn not in SCENE_FNS | TALK_FNS | GROUP_FNS and tok[1] == old
            text = as_id(new) if hit else ""
        elif what == "scene":
            hit = fn in SCENE_FNS and tok[1] == old
            text = (as_id(new) if tok[0] == "id" else f"\"{new}\"") if hit else ""
        else:
            conv, dot, node = tok[1].partition(".")
            hit = fn in TALK_FNS and conv == old
            text = new + dot + node if hit else ""
            if hit and tok[0] == "str":
                text = f"\"{text}\""
        if hit:
            edits.append((tok[2], tok[3], text))
    for at, end, text in reversed(edits):
        chars[at:end] = list(text)
    return "".join(chars)
