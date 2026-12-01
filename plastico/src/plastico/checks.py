"""The structure checks (what the player can reach, locks, states, who is where), the same rules and words as the
page's checks() in web/js/model.js, so agents and headless use get the answers the person sees. The plan is read
together with the game as its connector found it (scenes and ways the game has count as there).
tests/test_checks.py runs both on the same worlds and compares them.
"""
from __future__ import annotations

from collections import deque


def _first(n) -> str:
    return str(n or "").split(",")[0].strip()


def _names(q) -> str:
    q = [str(x) for x in q]
    return " and ".join(q) if len(q) <= 2 else ", ".join(q[:-1]) + " and " + q[-1]


class Model:
    """derive() in model.js: the plan and the game together."""

    def __init__(self, world: dict, game: dict | None, charts: dict | None):
        self.world, self.game, self.charts = world, game, charts or {"charts": []}
        self.groups = [{"id": g["id"], "name": g.get("name") or g["id"], "acts": g.get("acts") or [],
                        "states": [{"id": s["id"], "name": s.get("name") or s["id"]} for s in g.get("states") or [] if s and s.get("id")]}
                       for g in world.get("groups") or [] if g and g.get("id")]
        self.group_of, self.state_names = {}, {}
        for g in self.groups:
            for s in g["states"]:
                self.group_of[s["id"]] = g["id"]
                self.state_names[s["id"]] = s["name"]
        self.states = {a["id"]: [s for g in self.groups if a["id"] in g["acts"] for s in g["states"]] for a in world.get("acts") or []}
        self.phases = [s["id"] for g in self.groups for s in g["states"]]
        gs = (game or {}).get("scenes") or {}
        self.people = {p["id"]: p for p in world.get("people") or []}
        self.scenes: dict[str, dict] = {}
        for s in world["scenes"]:
            g = gs.get(s["id"]) if (gs.get(s["id"]) or {}).get("exists") else None
            self.scenes[s["id"]] = {**s, "g": g, "state": "delete" if s.get("delete") else "game" if g else s.get("status", "idea")}
        by_pair: dict[str, list] = {}
        self.open_ends = []
        for e in (game or {}).get("exits") or []:
            if not e.get("to"):
                self.open_ends.append(e)
                continue
            by_pair.setdefault(f"{e['from']}>{e['to']}", []).append(e)
        self.links: dict[str, dict] = {}
        self.pairs: dict[str, dict] = {}
        self.out = {i: [] for i in self.scenes}
        self.inn = {i: [] for i in self.scenes}
        for l in world["links"]:
            if l["from"] not in self.scenes or l["to"] not in self.scenes:
                continue
            exits = by_pair.get(f"{l['from']}>{l['to']}", [])
            ends = (self.scenes[l["from"]], self.scenes[l["to"]])
            state = "delete" if l.get("delete") or any(x.get("delete") for x in ends) else "game" if exits else l.get("status", "idea")
            gp = None
            for e in exits:
                if isinstance(e.get("phases"), list):
                    gp = list(dict.fromkeys((gp or []) + e["phases"]))
            L = {**l, "state": state, "gamePhases": gp}
            self.links[l["id"]] = L
            self.out[l["from"]].append(L)
            self.inn[l["to"]].append(L)
            a, b = sorted((l["from"], l["to"]))
            P = self.pairs.setdefault(f"{a}|{b}", {"a": a, "b": b, "ab": None, "ba": None})
            P["ab" if l["from"] == a else "ba"] = L
        for P in self.pairs.values():
            ls = [x for x in (P["ab"], P["ba"]) if x]
            P["links"] = ls
            P["oneWay"] = len(ls) == 1
            P["state"] = (("delete" if all(x["state"] == "delete" for x in ls) else "mixed-delete") if any(x["state"] == "delete" for x in ls)
                          else "game" if all(x["state"] == "game" for x in ls) else "mixed" if any(x["state"] == "game" for x in ls)
                          else "ready" if any(x["state"] == "ready" for x in ls) else "idea")
        self.start = world.get("start") if world.get("start") in self.scenes else ""

    # --- states ---
    def groups_of(self, act):
        return [g for g in self.groups if act in g["acts"]]

    def states_of(self, act):
        return [s["id"] for s in self.states.get(act, [])]

    def state_name(self, sid):
        return self.state_names.get(sid, sid) if sid else ""

    def _sel(self, sel):
        if not sel:
            return {}
        if isinstance(sel, str):
            return {self.group_of[sel]: sel} if sel in self.group_of else {}
        return sel

    def present(self, listed, sel) -> bool:
        if not listed:
            return False
        if "any" in listed:
            return True
        known = [s for s in listed if s in self.group_of]
        if not known:
            return False
        on = self._sel(sel)
        for g in {self.group_of[s] for s in known}:
            if on.get(g) and on[g] not in known:
                return False
        return True

    def holds(self, conds, sel) -> bool:
        known = [s for s in conds or [] if s in self.group_of]
        return not known or self.present(known, sel)

    def scene_open(self, S, sel):
        return self.holds(S.get("open"), sel)

    def link_open(self, L, sel):
        return self.holds(L.get("open"), sel) and (L.get("gamePhases") is None or self.holds(L["gamePhases"], sel))

    def combos(self, act, mx=256):
        out = [{}]
        for g in self.groups_of(act):
            if not g["states"]:
                continue
            nxt = []
            for c in out:
                for s in g["states"]:
                    if len(nxt) >= mx:
                        break
                    nxt.append({**c, g["id"]: s["id"]})
            out = nxt
        return out

    def _taken_away(self, S, pid, sel) -> bool:
        keys = [k for k, ids in (S.get("away") or {}).items() if pid in (ids or [])]
        if "any" in keys:
            return True
        on = self._sel(sel)
        for g in {self.group_of[k] for k in keys if k in self.group_of}:
            mine = [k for k in keys if self.group_of.get(k) == g]
            grp = next(x for x in self.groups if x["id"] == g)
            if (mine.count(on[g]) > 0) if on.get(g) else all(s["id"] in mine for s in grp["states"]):
                return True
        return False

    def people_at(self, S, sel) -> list[dict]:
        def listed(people):
            m: dict[str, list] = {}
            for k, ids in (people or {}).items():
                for i in ids or []:
                    m.setdefault(i, []).append(k)
            return m
        out: dict[str, str] = {}
        for pid, ks in listed((S.get("g") or {}).get("people")).items():
            if self.present(ks, sel) and not self._taken_away(S, pid, sel):
                out[pid] = "game"
        for pid, ks in listed(S.get("people")).items():
            if pid not in out and self.present(ks, sel):
                out[pid] = "plan"
        return [{"id": i, "from": f} for i, f in out.items()]

    # --- ways ---
    def adjacency(self, skip=None):
        adj = {i: [] for i in self.scenes}
        for L in self.links.values():
            if L["state"] == "delete" or L["id"] == skip:
                continue
            a, b = self.scenes.get(L["from"]), self.scenes.get(L["to"])
            if not a or not b or a["state"] == "delete" or b["state"] == "delete":
                continue
            adj[L["from"]].append(L["to"])
        return adj

    @staticmethod
    def bfs(adj, start) -> set:
        seen, q = {start}, deque([start])
        while q:
            v = q.popleft()
            for t in adj.get(v, ()):
                if t not in seen:
                    seen.add(t)
                    q.append(t)
        return seen

    def key_source(self, needs):
        """Where the player gets a key: a puzzle chart step that gives it (in its scene), else a conversation that
        does (`charts["sources"]`, from the host's dialogue: {id: [{scene, name}]}; its scene may be '' (anywhere))."""
        for c in self.charts.get("charts") or []:
            for n in c.get("nodes") or []:
                if n.get("gid") and n["gid"] == needs and n.get("scene"):
                    return {"scene": n["scene"], "chart": c.get("name", "")}
        talk = (self.charts.get("sources") or {}).get(needs) or []
        placed = next((t for t in talk if t.get("scene") in self.scenes), None)
        t = placed or (talk[0] if talk else None)
        return {"scene": t.get("scene") if placed else "", "conv": t.get("name", "")} if t else None

    def lock_keys(self):
        keys: dict[str, dict] = {}
        for L in self.links.values():
            if not L.get("lock") or L["state"] == "delete":
                continue
            k = L["lock"].get("needs", "")
            K = keys.setdefault(k, {"needs": k, "type": L["lock"].get("type") or "item", "links": [], "where": "", "given": False})
            K["links"].append(L)
            if not K["where"] and L["lock"].get("where") in self.scenes:
                K["where"] = L["lock"]["where"]
        for K in keys.values():
            if not K["where"]:
                src = self.key_source(K["needs"])
                if src and src["scene"] in self.scenes:
                    K["where"] = src["scene"]
                elif src:
                    K["given"] = True             # a conversation gives it, set nowhere in particular
        return sorted(keys.values(), key=lambda K: K["needs"])

    def nm(self, sid):
        return (self.scenes.get(sid) or {}).get("name") or sid


def checks(world: dict, game: dict | None = None, charts: dict | None = None) -> list[dict]:
    """Everything worth knowing about the structure, worst first: [{level: error|warn|info, head, text, scenes, links}]."""
    M = Model(world, game, charts)
    issues: list[dict] = []

    def add(level, head, text, scenes=(), links=(), fix=None):
        issues.append({"level": level, "head": head, "text": text, "scenes": list(scenes), "links": list(links), **({"fix": fix} if fix else {})})

    for p in (game or {}).get("problems") or []:
        add("error" if p.get("level") == "error" else "warn", "In the game", p["text"], [p["scene"]] if p.get("scene") else [])
    live = [s for s in M.scenes.values() if s["state"] != "delete"]
    adj = M.adjacency()
    acts = world.get("acts") or []
    keys = M.lock_keys()
    for act in acts:
        mine = [s for s in live if s.get("act") == act["id"]]
        if not mine:
            continue
        start = act.get("start") if act.get("start") in M.scenes else ""
        if not start and M.start and M.scenes[M.start].get("act") == act["id"]:
            start = M.start
        label = f"Act {act['id']}" if len(acts) > 1 else "This world"
        if not start:
            if len(mine) > 1:
                add("info", f"{label} has no start", f"Pick the scene {'the act' if len(acts) > 1 else 'the game'} starts in (World settings), "
                    "and Plastico can check what the player can reach.")
            continue
        reach = M.bfs(adj, start)
        lost = [s for s in mine if s["id"] not in reach]
        if lost:
            add("warn", "Can’t be reached", f"{_names([s['name'] for s in lost])} can’t be reached from {M.nm(start)}, the start"
                f"{f' of act {act["id"]}' if len(acts) > 1 else ''}.", [s["id"] for s in lost])
        back = {s["id"]: [] for s in live}
        for v, lst in adj.items():
            for t in lst:
                if t in back:
                    back[t].append(v)
        to_start = M.bfs(back, start)
        trapped = [s for s in mine if s["id"] in reach and s["id"] not in to_start]
        if trapped:
            add("warn", "No way back", f"Once in {_names([s['name'] for s in trapped])}, the player can’t get back to {M.nm(start)}. "
                f"Fine for the end of {'an act' if len(acts) > 1 else 'the game'}; a trap anywhere else.", [s["id"] for s in trapped])
        for K in keys:
            for L in K["links"]:
                if M.scenes[L["from"]].get("act") != act["id"] or not K["where"]:
                    continue
                without = M.bfs(M.adjacency(skip=L["id"]), start)
                if K["where"] not in without and K["where"] in reach:
                    add("error", "Key behind its own lock", f"{K['needs']} opens the way from {M.nm(L['from'])} to {M.nm(L['to'])}, but the "
                        f"player gets it in {M.nm(K['where'])}, which can only be reached through that way.",
                        [K["where"], L["from"], L["to"]], [L["id"]])
    for S in live:
        outs = [l for l in M.out.get(S["id"], []) if l["state"] != "delete"]
        ins = [l for l in M.inn.get(S["id"], []) if l["state"] != "delete"]
        if not outs and not ins and len(live) > 1:
            add("warn", "Not joined", f"{S['name']} has no ways in or out yet.", [S["id"]])
        elif not outs:
            add("warn", "Dead end", f"{S['name']} has no way out.", [S["id"]])
    for K in keys:
        if not K["where"] and not K.get("given"):
            n = len(K["links"])
            add("warn", "Where is the key?", f"The way{'s' if n > 1 else ''} from {_names([f'{M.nm(l["from"])} to {M.nm(l["to"])}' for l in K['links']])} "
                f"need{'' if n > 1 else 's'} {K['needs']}, but nothing says where the player gets it. Set it on the lock, give it a step in a puzzle chart, or a line that gives it.",
                [], [l["id"] for l in K["links"]])

    def st_name(sid):
        return f"“{M.state_name(sid)}”"
    if M.phases:
        for S in live:
            ins = [l for l in M.inn.get(S["id"], []) if l["state"] != "delete"]
            if not ins or not M.states_of(S.get("act")):
                continue
            when = [c for c in M.combos(S.get("act")) if M.scene_open(S, c) and any(M.link_open(l, c) for l in ins)]
            if not when:
                add("warn", "Never open", f"{S['name']} is never open in a state when a way into it is.", [S["id"]])
    told = set()
    for act in acts:
        for c in M.combos(act["id"]):
            where: dict[str, list] = {}
            for S in live:
                if S.get("act") == act["id"]:
                    for who in M.people_at(S, c):
                        where.setdefault(who["id"], []).append(S)
            for pid, lst in where.items():
                if len(lst) < 2:
                    continue
                k = pid + "|" + ",".join(sorted(s["id"] for s in lst))
                if k in told:
                    continue
                told.add(k)

                def planned(S, pid=pid, c=c):
                    return any(w["id"] == pid and w["from"] == "plan" for w in M.people_at(S, c))
                ordered = [S for S in lst if planned(S)] + [S for S in lst if not planned(S)]
                combo = " + ".join(st_name(v) for v in c.values())
                add("warn", "In two places", f"{_first((M.people.get(pid) or {}).get('name')) or pid} is in {_names([s['name'] for s in ordered])} at once"
                    f"{f' (in {combo})' if c else ''}. Take them out of one: the × on their name under Characters here.", [s["id"] for s in ordered])
    if M.phases:
        not_there: dict[str, dict] = {}
        for c in M.charts.get("charts") or []:
            for n in c.get("nodes") or []:
                who = n.get("who")
                if not who or who == "player" or not n.get("scene") or who not in M.people or n.get("kind") in ("goal", "setup"):
                    continue
                S = M.scenes.get(n["scene"])
                if not S or S["state"] == "delete" or not M.states_of(S.get("act")):
                    continue
                when = n.get("when") if n.get("when") in M.states_of(S.get("act")) else ""
                if any(w["id"] == who for w in M.people_at(S, when)):
                    continue
                k = f"{who}|{S['id']}|{when}"
                x = not_there.setdefault(k, {"who": who, "S": S, "when": when, "steps": [], "refs": []})
                x["steps"].append(f"“{n.get('title') or 'Untitled step'}” ({c.get('name', '')})")
                x["refs"].append({"chart": c["id"], "step": n["id"]})
        for x in not_there.values():
            who = _first((M.people.get(x["who"]) or {}).get("name")) or x["who"]

            def has(S, ph, x=x):
                return any(w["id"] == x["who"] for w in M.people_at(S, ph))
            at = []
            for S in live:
                if S["id"] != x["S"]["id"] and S.get("act") == x["S"].get("act") and has(S, x["when"]):
                    ts = [] if x["when"] else [ph for ph in M.states_of(S.get("act")) if has(S, ph)]
                    at.append(S["name"] + (f" ({_names([st_name(t) for t in ts])})" if ts and len(ts) < len(M.states_of(S.get("act"))) else ""))
            names = f"{', '.join(at[:3])} and {len(at) - 3} more" if len(at) > 3 else _names(at)
            here = [ph for ph in M.states_of(x["S"].get("act")) if has(x["S"], ph)] if x["when"] else []
            now = st_name(x["when"])
            if x["when"]:
                then = f" In {now} the world puts {who} in {names}." if at else f" In {now} the world doesn’t put {who} in any scene."
            else:
                then = f" The world puts {who} in {names}." if at else ""
            if here:
                then += f" {x['S']['name']} has {who} in {_names([st_name(t) for t in here])}."
            n = len(x["steps"])
            add("warn", "Not there then", f"{_names(x['steps'])} {'have' if n > 1 else 'has'} {who} in {x['S']['name']}"
                f"{f' in {now}' if x['when'] else ''}, where the world doesn’t have {who}{' then' if x['when'] else ' in any state'}.{then} "
                f"Put {who} there, or move the step in Puzzle Charts.", [x["S"]["id"]], [],
                {"place": {"who": x["who"], "scene": x["S"]["id"], "when": x["when"]}, "steps": x["refs"]})
        leaving = []
        for S in live:
            for ph in [*M.states_of(S.get("act")), "any"]:
                away = S.get("away") or {}
                ids = set(away.get(ph) or []) if ph else {i for v in away.values() for i in v or []}
                for pid in ids:
                    gp = (S.get("g") or {}).get("people") or {}
                    if (any(pid in (l or []) for l in gp.values()) if ph == "any" else pid in (gp.get(ph) or [])):
                        leaving.append((S, pid, ph))
        if leaving:
            by: dict[str, dict] = {}
            for S, pid, ph in leaving:
                by.setdefault(S["id"] + "|" + pid, {"S": S, "id": pid, "phs": []})["phs"].append(ph)
            parts = []
            for b in by.values():
                always = "any" in b["phs"] or len(b["phs"]) == len(M.states_of(b["S"].get("act")))
                parts.append(f"{_first((M.people.get(b['id']) or {}).get('name')) or b['id']} leaves {b['S']['name']} "
                             f"({'always' if always else ', '.join(st_name(t) for t in b['phs'])})")
            add("info", "To change in the game", f"In the plan, {_names(parts)}. Take them out of those scenes in the game.",
                list(dict.fromkeys(S["id"] for S, _, _ in leaving)))
    one_way = [P for P in M.pairs.values() if P["oneWay"] and P["state"] != "delete"]
    if one_way:
        add("info", "One-way", f"{'One way only goes' if len(one_way) == 1 else f'{len(one_way)} ways only go'} one direction: "
            f"{_names([M.nm(P['links'][0]['from']) + ' → ' + M.nm(P['links'][0]['to']) for P in one_way])}.", [], [P["links"][0]["id"] for P in one_way])
    hub: dict[str, int] = {}
    for P in M.pairs.values():
        if P["state"] != "delete":
            hub[P["a"]] = hub.get(P["a"], 0) + 1
            hub[P["b"]] = hub.get(P["b"], 0) + 1
    for S in live:
        n = hub.get(S["id"], 0)
        if n >= 6:
            add("info", "Hub", f"{S['name']} joins {n} places: the player will pass through it a lot. Worth making it rewarding to cross "
                "(changes over time, characters to meet).", [S["id"]])
    for e in M.open_ends:
        if e["from"] not in M.scenes:
            continue
        if not any(l.get("via") == e.get("hotspot") for l in M.out.get(e["from"], [])):
            add("info", "Leads nowhere yet", f"{M.nm(e['from'])} has a way ({e.get('name') or e.get('hotspot')}) that doesn’t lead anywhere yet.", [e["from"]])
    for c in M.charts.get("charts") or []:
        missing = list(dict.fromkeys(n["scene"] for n in c.get("nodes") or [] if n.get("scene") and n["scene"] not in M.scenes))
        if missing:
            add("warn", "Chart place missing", f"The puzzle chart “{c.get('name', '')}” has steps in {_names(missing)}, which "
                f"{'aren’t' if len(missing) > 1 else 'isn’t'} on this map.")
    order = {"error": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: order[i["level"]])
    return issues


def summary(issues: list[dict], limit: int = 50) -> dict:
    """Compact for agents: counts by level and the first `limit` issues."""
    n = {"error": 0, "warn": 0, "info": 0}
    for i in issues:
        n[i["level"]] += 1
    return {"counts": n, "issues": issues[:limit], **({"more": len(issues) - limit} if len(issues) > limit else {})}
