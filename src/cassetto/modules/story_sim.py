"""The whole game played through, before the game exists: one player who walks the world (Plastico's ways, locks
and states), talks (the conversations, their conditions and effects), and does the puzzle steps (Puzzle Charts),
with the game state changing as they go. It is what the Story page's Play view shows step by step, what agents run
with `simulate`, and what a journey (a saved run) replays to check the design still works after an edit.

The engine is pure: step(world, state, action) -> (state, events), with nothing kept between calls, so a run is
just a start and a list of actions, and the same list always gives the same result.

state   {at, act, states: {group: state}, vals: {id: value}, visits: {scene: n}, seen: [conv, conv.node],
         talk: None | {conv, node, options: [i]}, done: ["chart:step"], turn}
actions {do: "walk", scene} {do: "talk", conv} {do: "choose", option} {do: "leave"}
        {do: "set_state", group, state} {do: "set", id, value} {do: "step", chart, step}
events  {t: walk|line|choice|end|change|step|note|error, ...}
"""
from __future__ import annotations

import copy
import json
import re
import time

from ..core import expr as E
from ..core.modules import Tool, schema

MAX_PLAY = 500          # nodes played in one action before it is called a loop
MAX_ACTIONS = 2000      # actions in one run or journey
JOURNEY_RE = re.compile(r"^[a-z0-9_]{1,64}$")


class Refused(ValueError):
    """An action the player can't do now; says why."""


class World:
    """What a run is played against, read once: the registry, the conversations, the charts, the world."""

    def __init__(self, mod, ix: dict | None = None):
        self.mod = mod
        ix = ix or mod.index()
        self.cat = ix["cat"] or {}
        self.convs = ix["convs"]
        self.reg = {v["id"]: v for v in ix["reg"]}
        self.ctx = ix["ctx"]
        self.charts = ix["charts"]
        self.cast = ix["cast"]
        self.scene_name = ix["scene_name"]
        self.scene_act = {s["id"]: str(s["act"]) for s in self.cat.get("hierarchy") or [] if not s.get("delete")}
        self.groups = {g["id"]: g for g in self.cat.get("groups") or []}
        self.steps: dict[str, dict] = {}
        self.needs: dict[str, list[str]] = {}
        for ch in self.charts:
            for n in ch.get("nodes") or []:
                key = f"{ch['id']}:{n['id']}"
                self.steps[key] = {**n, "chart": ch["id"], "chart_name": ch.get("name", ""), "act": str(ch.get("act", ""))}
                self.needs[key] = []
            for e in ch.get("edges") or []:
                self.needs.setdefault(f"{ch['id']}:{e['to']}", []).append(f"{ch['id']}:{e['from']}")
        self._ast: dict[tuple[str, str], dict | None] = {}

    def ast(self, src: str, mode: str) -> dict | None:
        k = (src, mode)
        if k not in self._ast:
            r = E.analyze(src, mode, self.ctx)
            self._ast[k] = r["ast"] if r["ok"] else None
        return self._ast[k]

    def start(self, at: str = "", act: str = "", states: dict | None = None) -> dict:
        acts = [a for a, _ in self.cat.get("acts") or []]
        act = str(act or (self.scene_act.get(at) if at else "") or (acts[0] if acts else ""))
        at = at or self.cat.get("start") or next((s for s, a in self.scene_act.items() if a == act), "")
        sel = {}
        for g in self.groups.values():
            if act in g.get("acts", []) and g["states"]:
                sel[g["id"]] = g["states"][0][0]
        for g, s in (states or {}).items():
            if g not in self.groups or s not in [x for x, _ in self.groups[g]["states"]]:
                raise Refused(f"No state {s} in a group {g}.")
            sel[g] = s
        st = {"at": at, "act": act, "states": sel, "vals": {vid: v["default"] for vid, v in self.reg.items()},
              "visits": {at: 1} if at else {}, "seen": [], "talk": None, "done": [], "turn": 0}
        return st

    def keys(self, st: dict) -> list[str]:
        """What the player holds that a lock can ask for: flags that are on, items they have."""
        out = [k for k, v in st["vals"].items() if (v is True) or (isinstance(v, int) and not isinstance(v, bool) and v > 0)]
        return out

    def here_now(self, st: dict) -> list[str]:
        per = (self.cat.get("people_at") or {}).get(st["at"], {})
        out = list(per.get("any", []))
        for s in st["states"].values():
            out += [p for p in per.get(s, []) if p not in out]
        return out

    def eval_if(self, src: str, st: dict) -> tuple[bool, str]:
        if not src.strip():
            return True, ""
        a = self.ast(src, "if")
        if a is None:
            return False, "its condition has a mistake"
        try:
            return bool(E.evaluate(a, st)), ""
        except E.ExprError as e:
            return False, e.msg

    def available(self, st: dict) -> list[dict]:
        """The conversations the player can start here and now, and the ones here that can't, with why."""
        out = []
        for cid, c in self.convs.items():
            if c["scene"] and c["scene"] != st["at"]:
                continue
            if c["act"] and c["act"] != st["act"]:
                continue
            why = ""
            if c["when"] and c["when"] not in st["states"].values():
                why = f"only in {c['when']}"
            ok, msg = self.eval_if(c["if"], st)
            if not why and not ok:
                why = msg or f"needs {c['if']}"
            if not why:
                away = [w for w in c["who"] if w != "player" and w not in self.here_now(st)] if self.cat else []
                if away:
                    why = f"{', '.join(self.cast.get(w, w) for w in away)} isn't here now"
            if not c["nodes"]:
                why = why or "it has no lines"
            out.append({"conv": cid, "name": c["name"], "ok": not why, "why": why})
        return out

    def possible_steps(self, st: dict) -> list[dict]:
        done = set(st["done"])
        out = []
        for key, n in self.steps.items():
            if key in done or n.get("kind") in ("setup",):
                continue
            if all(p in done for p in self.needs.get(key, [])):
                out.append({"chart": n["chart"], "step": n["id"], "title": n.get("title", ""), "kind": n.get("kind", ""),
                            "scene": n.get("scene", ""), "talk": n.get("talk", ""), "chart_name": n["chart_name"]})
        return out

    # --- steps that are done by what happened ---
    def mark_steps(self, st: dict, ev: list) -> None:
        """A step is done when what it stands for happened: its line was played (talk), or the player has what it
        gives (gid), once every step it needs is done."""
        seen = set(st["seen"])
        changed = True
        while changed:
            changed = False
            done = set(st["done"])
            for key, n in self.steps.items():
                if key in done or not all(p in done for p in self.needs.get(key, [])):
                    continue
                hit = False
                if n.get("kind") == "setup":
                    hit = True
                elif n.get("talk") and n["talk"] in seen:
                    hit = True
                elif n.get("gid") and n["gid"] in self.reg:
                    v = st["vals"].get(n["gid"])
                    hit = (v is True) or (isinstance(v, int) and not isinstance(v, bool) and v > 0)
                if hit:
                    st["done"].append(key)
                    changed = True
                    if n.get("kind") != "setup":
                        ev.append({"t": "step", "chart": n["chart"], "step": n["id"], "title": n.get("title", ""),
                                   "goal": n.get("kind") == "goal"})

    # --- effects ---
    def run_do(self, src: str, st: dict, ev: list, where: str) -> None:
        if not src.strip():
            return
        a = self.ast(src, "do")
        if a is None:
            ev.append({"t": "error", "msg": f"{where}: its effects have a mistake, so they did nothing."})
            return
        try:
            for ch in E.apply(a, st):
                ev.append({"t": "change", **ch})
        except E.ExprError as e:
            ev.append({"t": "error", "msg": f"{where}: {e.msg}"})

    # --- playing a conversation ---
    def play(self, st: dict, ev: list, conv: str, node: str) -> None:
        """Plays from `node` until the player has to choose, or it ends."""
        for _ in range(MAX_PLAY):
            c = self.convs.get(conv)
            n = next((x for x in (c or {}).get("nodes", []) if x["id"] == node), None)
            if n is None:
                ev.append({"t": "error", "msg": f"{conv}: there is no node {node}; the conversation stops."})
                st["talk"] = None
                return
            ok, _ = self.eval_if(n["if"], st)
            if not ok and n["kind"] != "choice":
                if not n["next"]:
                    break
                node = n["next"]
                continue
            for key in (conv, f"{conv}.{n['id']}"):
                if key not in st["seen"]:
                    st["seen"].append(key)
            if n["kind"] == "line":
                ev.append({"t": "line", "conv": conv, "node": n["id"], "who": n["who"], "name": self.cast.get(n["who"], n["who"]),
                           "text": n["text"]})
            self.run_do(n["do"], st, ev, f"{c['name']}, {n['id']}")
            if n["kind"] == "choice":
                opts = [i for i, o in enumerate(n["options"]) if self.eval_if(o["if"], st)[0]]
                if not opts:
                    ev.append({"t": "note", "msg": f"{c['name']}, {n['id']}: none of its options is open now; the conversation stops."})
                    break
                st["talk"] = {"conv": conv, "node": n["id"], "options": opts}
                ev.append({"t": "choice", "conv": conv, "node": n["id"],
                           "options": [{"option": i, "text": n["options"][i]["text"]} for i in opts]})
                return
            if n["kind"] == "end":
                break
            if n["kind"] == "branch":          # the first way whose condition holds; none: on to next
                way = next((o for o in n["options"] if self.eval_if(o["if"], st)[0]), None)
                if way is not None:
                    if not way["next"]:
                        break
                    node = way["next"]
                    continue
            if n["kind"] == "jump" and n["to"]:
                tc, _, tn = n["to"].partition(".")
                if tc not in self.convs:
                    ev.append({"t": "error", "msg": f"{c['name']}, {n['id']}: it jumps to {n['to']}, which isn't there."})
                    break
                conv, node = tc, tn or self.convs[tc]["start"]
                continue
            if not n["next"]:
                break
            node = n["next"]
        else:
            ev.append({"t": "error", "msg": f"{conv}: more than {MAX_PLAY} nodes in a row with no choice: it goes round in a loop."})
        st["talk"] = None
        ev.append({"t": "end", "conv": conv})


def step(W: World, state: dict, action: dict) -> tuple[dict, list[dict]]:
    """One action of the player. Raises Refused (with the reason) when they can't do it now; the state is untouched."""
    st = copy.deepcopy(state)
    ev: list[dict] = []
    if not isinstance(action, dict):
        raise Refused("An action is an object: {do: walk|talk|choose|leave|set_state|set|step, ...}.")
    do = action.get("do")
    talking = st.get("talk")
    if talking and do not in ("choose", "leave", "set"):
        raise Refused("The player is in a conversation: choose an option, or leave it.")
    if do == "walk":
        to = action.get("scene")
        if not isinstance(to, str) or to not in W.scene_act:
            raise Refused(f"No scene {to} in the world.")
        if to == st["at"]:
            raise Refused(f"The player is in {W.scene_name.get(to, to)} already.")
        r = W.mod.ctx.optional("world.reach", st["at"], W.keys(st), st["states"], to)
        if r is None:
            raise Refused("There is no world to walk in.")
        if r.get("path") is None:
            raise Refused(f"Can't get to {W.scene_name.get(to, to)} from {W.scene_name.get(st['at'], st['at'])} now"
                          f"{': ' + r['why'] if r.get('why') else ''}.")
        st["at"] = to
        st["act"] = W.scene_act.get(to, st["act"])
        for s in r["path"][1:]:
            st["visits"][s] = st["visits"].get(s, 0) + 1
        ev.append({"t": "walk", "to": to, "path": r["path"], "name": W.scene_name.get(to, to)})
    elif do == "talk":
        cid = action.get("conv")
        a = next((x for x in W.available(st) if x["conv"] == cid), None)
        if a is None:
            raise Refused(f"There is no conversation {cid} here ({W.scene_name.get(st['at'], st['at'])}, act {st['act']}).")
        if not a["ok"]:
            raise Refused(f"{a['name']} can't start now: {a['why']}.")
        W.play(st, ev, cid, W.convs[cid]["start"])
    elif do == "choose":
        if not talking:
            raise Refused("There is nothing to choose: the player isn't in a conversation.")
        i = action.get("option")
        if not isinstance(i, int) or isinstance(i, bool) or i not in talking["options"]:
            raise Refused(f"Option {i} isn't open now (the open ones: {', '.join(str(x) for x in talking['options'])}).")
        c = W.convs[talking["conv"]]
        n = next(x for x in c["nodes"] if x["id"] == talking["node"])
        o = n["options"][i]
        ev.append({"t": "chose", "conv": talking["conv"], "node": n["id"], "option": i, "text": o["text"]})
        st["talk"] = None
        W.run_do(o["do"], st, ev, f"{c['name']}, {n['id']} option {i + 1}")
        if o["next"]:
            W.play(st, ev, talking["conv"], o["next"])
        else:
            ev.append({"t": "end", "conv": talking["conv"]})
    elif do == "leave":
        if not talking:
            raise Refused("The player isn't in a conversation.")
        st["talk"] = None
        ev.append({"t": "end", "conv": talking["conv"], "left": True})
    elif do == "set_state":
        g, s = action.get("group"), action.get("state")
        if g not in W.groups or s not in [x for x, _ in W.groups[g]["states"]]:
            raise Refused(f"No state {s} in a group {g}.")
        if st["act"] not in W.groups[g].get("acts", []):
            raise Refused(f"The group {g} isn't one of act {st['act']}'s.")
        st["states"][g] = s
        ev.append({"t": "state", "group": g, "state": s})
    elif do == "set":
        vid = action.get("id")
        v = W.reg.get(vid)
        if v is None:
            raise Refused(f"No {vid} in the game state.")
        val = action.get("value")
        try:
            from .story import clean_var
            clean_var({**v, "default": val})
        except ValueError as e:
            raise Refused(str(e).replace("its start value", "its value")) from None
        before = st["vals"].get(vid)
        st["vals"][vid] = val
        ev.append({"t": "change", "id": vid, "before": before, "after": val, "by_hand": True})
    elif do == "step":
        key = f"{action.get('chart')}:{action.get('step')}"
        n = W.steps.get(key)
        if n is None:
            raise Refused(f"No step {action.get('step')} in a chart {action.get('chart')}.")
        if key in st["done"]:
            raise Refused(f"{n.get('title') or key} is done already.")
        missing = [W.steps[p].get("title") or p for p in W.needs.get(key, []) if p not in st["done"] and p in W.steps]
        if missing:
            raise Refused(f"{n.get('title') or key} needs {', '.join(missing)} first.")
        if n.get("talk"):
            raise Refused(f"{n.get('title') or key} is done by talking: play {n['talk']}.")
        if n.get("scene") and n["scene"] != st["at"]:
            raise Refused(f"{n.get('title') or key} happens in {W.scene_name.get(n['scene'], n['scene'])}.")
        st["done"].append(key)
        ev.append({"t": "step", "chart": n["chart"], "step": n["id"], "title": n.get("title", ""), "goal": n.get("kind") == "goal"})
        gid = n.get("gid")
        if gid and gid in W.reg:
            v = W.reg[gid]
            before = st["vals"].get(gid)
            if v["kind"] == "flag" or v["type"] == "bool":
                st["vals"][gid] = True
            elif v["kind"] == "item":
                st["vals"][gid] = int(before or 0) + 1
            if st["vals"].get(gid) != before:
                ev.append({"t": "change", "id": gid, "before": before, "after": st["vals"][gid]})
    else:
        raise Refused(f"Unknown action {do!r}: walk, talk, choose, leave, set_state, set or step.")
    st["turn"] += 1
    W.mark_steps(st, ev)
    return st, ev


def view(W: World, st: dict) -> dict:
    """What the Play view shows now: where, who is here, the ways out, what can be talked about and done."""
    r = W.mod.ctx.optional("world.reach", st["at"], W.keys(st), st["states"], "") if st.get("at") else None
    return {"state": st, "scene": {"id": st["at"], "name": W.scene_name.get(st["at"], st["at"])}, "here": W.here_now(st),
            "reach": (r or {}).get("reach", []), "talks": W.available(st), "steps": W.possible_steps(st),
            "goals": [k for k in st["done"] if (W.steps.get(k) or {}).get("kind") == "goal"]}


def run(W: World, start: dict, actions: list) -> dict:
    """A whole run: the start, then each action. Stops at the first action that is refused, and says which."""
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        raise ValueError(f"actions is a list of up to {MAX_ACTIONS}.")
    st = W.start(**{k: start.get(k) for k in ("at", "act", "states") if start.get(k)})
    W.mark_steps(st, [])
    trace = []
    for i, a in enumerate(actions):
        try:
            st, ev = step(W, st, a)
        except Refused as e:
            return {"ok": False, "failed_at": i, "action": a, "why": str(e), "trace": trace, "state": st}
        trace.append({"action": a, "events": ev})
    return {"ok": True, "trace": trace, "state": st}


# --- journeys: saved runs, replayed after every change ---
def clean_journey(jid: str, d: dict) -> dict:
    if not JOURNEY_RE.match(jid or ""):
        raise ValueError(f"{jid!r} can't be a journey's id: 1 to 64 small letters, digits and _.")
    if not isinstance(d, dict):
        raise ValueError("A journey is an object.")
    acts = d.get("actions")
    if not isinstance(acts, list) or not acts or len(acts) > MAX_ACTIONS or not all(isinstance(a, dict) and a.get("do") for a in acts):
        raise ValueError(f"A journey's actions are a list of 1 to {MAX_ACTIONS} actions ({{do: ...}}).")
    start = d.get("start") if isinstance(d.get("start"), dict) else {}
    expect = d.get("expect") if isinstance(d.get("expect"), dict) else {}
    return {"v": 1, "id": jid, "name": " ".join(str(d.get("name") or "").split())[:200] or "Untitled journey",
            "notes": str(d.get("notes") or "")[:4000],
            "start": {k: start[k] for k in ("at", "act", "states") if start.get(k)}, "actions": acts,
            "expect": {k: expect[k] for k in ("at", "goals", "vals", "done") if k in expect},
            "created": d.get("created") if isinstance(d.get("created"), int) else int(time.time() * 1000)}


def journeys(mod) -> dict[str, dict]:
    out = {}
    for f in sorted(mod.journey_dir.glob("*.json")):
        d = mod._read(f)
        try:
            out[f.stem] = clean_journey(f.stem, d or {})
        except ValueError:
            continue
    return out


def check_journey(W: World, j: dict) -> dict:
    """Replays a journey: does every action still work, and does it still end where it did?"""
    r = run(W, j["start"], j["actions"])
    out = {"id": j["id"], "name": j["name"], "ok": r["ok"], "actions": len(j["actions"])}
    if not r["ok"]:
        out["broken"] = f"At action {r['failed_at'] + 1} ({_say(r['action'])}): {r['why']}"
        out["failed_at"] = r["failed_at"]
        return out
    st, ex, misses = r["state"], j["expect"], []
    if ex.get("at") and st["at"] != ex["at"]:
        misses.append(f"it ends in {W.scene_name.get(st['at'], st['at'])}, not {W.scene_name.get(ex['at'], ex['at'])}")
    for k in ex.get("done") or []:
        if k not in st["done"]:
            misses.append(f"the step {(W.steps.get(k) or {}).get('title') or k} isn't done any more")
    for vid, want in (ex.get("vals") or {}).items():
        if st["vals"].get(vid) != want:
            misses.append(f"{vid} is {json.dumps(st['vals'].get(vid))}, it was {json.dumps(want)}")
    if misses:
        out["ok"] = False
        out["broken"] = "It still plays, but " + "; ".join(misses) + "."
    return out


def _say(a: dict) -> str:
    do = a.get("do")
    return {"walk": f"walk to {a.get('scene')}", "talk": f"talk: {a.get('conv')}", "choose": f"choose option {a.get('option')}",
            "leave": "leave the conversation", "set_state": f"{a.get('group')} → {a.get('state')}",
            "set": f"set {a.get('id')} to {json.dumps(a.get('value'))}", "step": f"do {a.get('step')}"}.get(do, str(do))


def save_journey(mod, name: str, start: dict, actions: list, notes: str = "", jid: str = "") -> dict:
    W = World(mod)
    r = run(W, start or {}, actions)
    if not r["ok"]:
        raise ValueError(f"That run doesn't play to the end: at action {r['failed_at'] + 1} ({_say(r['action'])}), {r['why']}")
    st = r["state"]
    from plastico import store
    taken = {f.stem for f in mod.journey_dir.glob("*.json")}
    if jid:
        if not JOURNEY_RE.match(jid):
            raise ValueError("A journey's id is 1 to 64 small letters, digits and _.")
    else:
        jid, _ = store.make_id(name or "journey", taken, "journey")
    d = clean_journey(jid, {"name": name, "notes": notes, "start": start or {}, "actions": actions,
                            "expect": {"at": st["at"], "done": [k for k in st["done"] if (W.steps.get(k) or {}).get("kind") in ("goal", "subgoal")],
                                       "vals": {k: v for k, v in st["vals"].items() if W.reg.get(k, {}).get("kind") != "var" or v != W.reg[k]["default"]}}})
    mod._write(mod.journey_dir / f"{jid}.json", d)
    return d


# --- agent tools and HTTP, for StoryModule ---
def sim_tools(mod) -> list[Tool]:
    S = {"type": "string"}
    action = {"type": "object", "description": "{do: walk, scene} | {do: talk, conv} | {do: choose, option: index} | {do: leave} | "
              "{do: set_state, group, state} | {do: set, id, value} | {do: step, chart, step}"}
    start = {"type": "object", "description": "{at: scene id, act, states: {group: state}} (left out: the world's start)"}

    def t_sim(a):
        W = World(mod)
        r = run(W, a.get("start") or {}, a.get("actions") or [])
        v = view(W, r["state"])
        out = {"ok": r["ok"], "now": {"at": v["scene"], "act": r["state"]["act"], "states": r["state"]["states"], "here": v["here"],
                                      "talk": r["state"]["talk"], "vals": r["state"]["vals"]},
               "can": {"walk": v["reach"], "talk": [t for t in v["talks"] if t["ok"]], "steps": v["steps"][:50]},
               "done": r["state"]["done"], "trace": [{"action": _say(x["action"]), "events": x["events"]} for x in r["trace"]][-60:]}
        if not r["ok"]:
            out["refused"] = {"at": r["failed_at"], "action": r["action"], "why": r["why"]}
        return out

    def t_list(a):
        return {"journeys": [{"id": j["id"], "name": j["name"], "actions": len(j["actions"]), "notes": j["notes"]}
                             for j in journeys(mod).values()]}

    def t_save(a):
        d = save_journey(mod, a["name"], a.get("start") or {}, a.get("actions") or [], a.get("notes") or "")
        return {"id": d["id"], "expect": d["expect"]}

    def t_check(a):
        W = World(mod)
        js = journeys(mod)
        if a.get("id"):
            if a["id"] not in js:
                raise ValueError(f"No journey {a['id']} (journey_list lists them).")
            js = {a["id"]: js[a["id"]]}
        res = [check_journey(W, j) for j in js.values()]
        return {"journeys": res, "broken": sum(1 for x in res if not x["ok"])}

    def t_delete(a):
        f = mod.journey_dir / f"{a['id']}.json"
        if not JOURNEY_RE.match(a["id"]) or not f.exists():
            raise ValueError(f"No journey {a['id']}.")
        import shutil
        shutil.move(str(f), str(mod._trash() / f.name))
        return {"removed": a["id"]}

    return [
        Tool("simulate", "Plays the game through from a start, action by action (walk to a scene the ways and locks allow, talk, "
             "choose an option, leave, change a state, set a value, do a step), with the game state changing as lines and "
             "steps say. Returns where the player is, what they can do next (scenes in reach, conversations, possible steps), "
             "what is done, and what each action did. Stops at the first action that can't be done, and says why.",
             schema({"start": start, "actions": {"type": "array", "items": action}}), t_sim, read_only=True),
        Tool("journey_list", "The saved journeys (playthroughs kept as checks of the design).", schema(), t_list, read_only=True),
        Tool("journey_save", "Saves a run as a journey: it must play to the end now; later edits that break it show in "
             "journey_check and the story's checks.", schema({"name": S, "notes": S, "start": start,
                                                              "actions": {"type": "array", "items": action}}, ("name", "actions")), t_save),
        Tool("journey_check", "Replays the journeys (or one) and says which still work and where the others break.",
             schema({"id": S}), t_check, read_only=True),
        Tool("journey_delete", "Puts a journey in the trash.", schema({"id": S}, ("id",)), t_delete, destructive=True),
    ]


def handle(mod, h, method: str, rest: list[str], q: dict):
    if rest == ["sim", "start"] and method == "POST":
        b = h._jbody()
        W = World(mod)
        try:
            st = W.start(**{k: b.get(k) for k in ("at", "act", "states") if b.get(k)})
        except Refused as e:
            return h._err(400, str(e))
        ev: list = []
        W.mark_steps(st, ev)
        return h._json({**view(W, st), "events": ev})
    if rest == ["sim", "step"] and method == "POST":
        b = h._jbody()
        W = World(mod)
        if not isinstance(b.get("state"), dict):
            return h._err(400, "state is needed")
        try:
            st, ev = step(W, b["state"], b.get("action") or {})
        except Refused as e:
            return h._json({"refused": str(e), **view(W, b["state"])})
        return h._json({**view(W, st), "events": ev})
    if rest == ["journeys"] and method == "GET":
        W = World(mod)
        return h._json({"journeys": [{**j, "check": check_journey(W, j)} for j in journeys(mod).values()]})
    if rest == ["journeys"] and method == "POST":
        b = h._jbody()
        d = save_journey(mod, str(b.get("name") or ""), b.get("start") or {}, b.get("actions") or [], str(b.get("notes") or ""))
        mod.ctx.core.settle(mod.id, journey=d["id"])
        return h._json({"journey": d})
    if len(rest) == 2 and rest[0] == "journeys" and method == "DELETE":
        f = mod.journey_dir / f"{rest[1]}.json"
        if JOURNEY_RE.match(rest[1]) and f.exists():
            import shutil
            shutil.move(str(f), str(mod._trash() / f.name))
        mod.ctx.core.settle(mod.id, journey=rest[1], deleted=True)
        return h._json({"ok": True})
    return h._err(404, "no such API")

