"""Changing a world, checked: every edit an agent or another module makes goes through here. Nothing wrong is
written, coerced, merged or dropped quietly: a field that can't be is refused with the reason (the whole edit
is refused, nothing half done), and what was carried through elsewhere is said (`notes`).

Engine-neutral: these are the plan's rules. What a game can build is its connector's business.
"""
from __future__ import annotations

import math
import re

from . import store
from .store import KINDS, MAX_NAME, SETTINGS, STATUSES

ACT_ID = re.compile(r"^[1-9][0-9]?$")      # acts are numbered 1 to 99, as the pages number them (and charts name them)
GAME_GROUP = store.GAME_GROUP
LOCK_TYPES = ("item", "flag")
MAX_NOTES = 20000
MAX_POS = 100000


class Refused(ValueError):
    """An edit that wasn't made, with why."""


def _need(ok: bool, msg: str) -> None:
    if not ok:
        raise Refused(msg)


def _ids(x) -> bool:
    return isinstance(x, list) and all(isinstance(i, str) and i for i in x)


def descendants(world: dict, sid: str) -> set[str]:
    kids: dict[str, list] = {}
    for s in world["scenes"]:
        kids.setdefault(s.get("parent", ""), []).append(s["id"])
    out, q = set(), [sid]
    while q:
        for c in kids.get(q.pop(), []):
            if c not in out:
                out.add(c)
                q.append(c)
    return out


# --- scenes ---
SCENE_FIELDS = ("name", "kind", "setting", "act", "area", "status", "notes", "parent", "floor", "x", "z", "w", "d",
                "open", "people", "away", "charts")


def _people_map(world: dict, v, field: str, act: str) -> dict:
    _need(isinstance(v, dict), f"{field} is {{state id or \"any\": [character ids]}}.")
    states = set(store.act_states(world, act)) | {"any"}
    who = {p["id"] for p in world["people"]}
    for k, ids in v.items():
        _need(k in states, f"{field}: {k} isn't a state of act {act} (its states: {', '.join(sorted(states - {'any'})) or 'none'}; or any).")
        _need(_ids(ids), f"{field}[{k}] is a list of character ids.")
        bad = [i for i in ids if i not in who]
        _need(not bad, f"{field}[{k}]: no character {', '.join(bad)} in the world (add them first: character_new).")
    return {k: list(dict.fromkeys(ids)) for k, ids in v.items() if ids}


def set_scene(world: dict, s: dict, fields: dict) -> list[str]:
    """Sets these fields of scene `s` (already in `world`), all or nothing. Returns notes."""
    _need(isinstance(fields, dict), "fields is an object.")
    bad = [k for k in fields if k not in SCENE_FIELDS]
    _need(not bad, f"Unknown fields {', '.join(bad)}: these can be set: {', '.join(SCENE_FIELDS)}.")
    f = dict(fields)
    out: dict = {}
    notes: list[str] = []
    ids = {x["id"] for x in world["scenes"]}
    if "name" in f:
        out["name"] = store.check_name(f["name"])
    if "kind" in f:
        _need(f["kind"] in KINDS, f"kind is how the scene is shown: {', '.join(KINDS)} (inside: a picture seen first person; "
              "outside: a place the player walks in; closeup: a view of one thing).")
        out["kind"] = f["kind"]
    if "setting" in f:
        _need(f["setting"] in SETTINGS, "setting is indoors, outdoors or \"\" (not said).")
        out["setting"] = f["setting"]
    if "status" in f:
        _need(f["status"] in STATUSES, f"status is {' or '.join(STATUSES)}.")
        out["status"] = f["status"]
    if "act" in f:
        acts = [a["id"] for a in world["acts"]]
        _need(f["act"] in acts, f"No act {f['act']!r} (the acts: {', '.join(acts)}).")
        out["act"] = f["act"]
    if "area" in f:
        areas = [a["id"] for a in world.get("areas") or []]
        _need(f["area"] == "" or f["area"] in areas, f"No area {f['area']!r} (the areas: {', '.join(areas) or 'none yet'}; \"\" for none).")
        out["area"] = f["area"]
    if "notes" in f:
        _need(isinstance(f["notes"], str) and len(f["notes"]) <= MAX_NOTES, f"notes is text, up to {MAX_NOTES} characters.")
        out["notes"] = f["notes"]
    if "parent" in f:
        p = f["parent"]
        _need(isinstance(p, str), "parent is a scene id, or \"\" for none.")
        if p:
            _need(p != s["id"], "A scene can't be inside itself.")
            _need(p in ids, f"No scene {p} to put it in.")
            _need(p not in descendants(world, s["id"]), f"{p} is inside {s['id']}: a scene can't be inside one of its own.")
        out["parent"] = p
    for k, lo, hi in (("floor", -20, 50), ("w", 1, 60), ("d", 1, 60)):
        if k in f:
            _need(isinstance(f[k], int) and not isinstance(f[k], bool) and lo <= f[k] <= hi, f"{k} is a whole number from {lo} to {hi}.")
            out[k] = f[k]
    for k in ("x", "z"):
        if k in f:
            _need(isinstance(f[k], (int, float)) and not isinstance(f[k], bool) and math.isfinite(f[k]) and abs(f[k]) <= MAX_POS,
                  f"{k} is a number (a position on the map, within ±{MAX_POS}).")
            out[k] = float(f[k])
    act = out.get("act", s["act"])
    if out.get("parent"):          # children are in their parent's act
        pact = next(x["act"] for x in world["scenes"] if x["id"] == out["parent"])
        if "act" in f and f["act"] != pact:
            raise Refused(f"A scene inside {out['parent']} is in its act ({pact}), not {f['act']}.")
        if act != pact:
            notes.append(f"Inside {out['parent']}, so in its act: {pact}.")
        act = out["act"] = pact
    if "open" in f:
        _need(_ids(f["open"]), "open is a list of state ids ([] = always open).")
        sts = store.act_states(world, act)
        bad = [x for x in f["open"] if x not in sts]
        _need(not bad, f"open: {', '.join(bad)} {'aren’t states' if len(bad) > 1 else 'isn’t a state'} of act {act} "
              f"(its states: {', '.join(sts) or 'none'}).")
        out["open"] = list(dict.fromkeys(f["open"]))
    for k in ("people", "away"):
        if k in f:
            out[k] = _people_map(world, f[k], k, act)
    if "charts" in f:
        _need(_ids(f["charts"]), "charts is a list of chart ids.")
        out["charts"] = list(dict.fromkeys(f["charts"]))
    if "act" in out and out["act"] != s["act"]:
        sts = set(store.act_states(world, out["act"])) | {"any"}
        if "open" not in out and any(x not in sts for x in s.get("open") or []):
            dropped = [x for x in s["open"] if x not in sts]
            out["open"] = [x for x in s["open"] if x in sts]
            notes.append(f"Its open states {', '.join(dropped)} aren't states of act {out['act']}: taken off.")
        for k in ("people", "away"):
            if k not in out and any(st not in sts for st in (s.get(k) or {})):
                dropped = [st for st in s[k] if st not in sts]
                out[k] = {st: v for st, v in s[k].items() if st in sts}
                notes.append(f"Its {k} in {', '.join(dropped)} (not states of act {out['act']}): taken off.")
        kids = descendants(world, s["id"])
        for x in world["scenes"]:
            if x["id"] in kids:
                x["act"] = out["act"]
        if kids:
            notes.append(f"The {len(kids)} scene{'s' if len(kids) > 1 else ''} inside it moved to act {out['act']} too.")
    if "name" in out:
        s["autoId"] = False
    s.update(out)
    return notes


def new_scene(world: dict, name: str, act: str = "", sid: str = "", kind: str = "", near=None, boxes=None) -> tuple[dict, list[str]]:
    """A new scene (an idea, at a free place on the map). Names may repeat; the id is new. Returns (scene, notes)."""
    name = store.check_name(name)
    notes: list[str] = []
    ids = {s["id"] for s in world["scenes"]}
    if sid:
        store.check_id(sid)
        _need(sid not in ids, f"There is a scene {sid} already: give another id, or change that one (world_set_scene).")
    else:
        sid, note = store.make_id(name, ids)
        if note:
            notes.append(note)
    acts = [a["id"] for a in world["acts"]]
    if act:
        _need(act in acts, f"No act {act!r} (the acts: {', '.join(acts)}).")
    a = act or acts[0]
    kind = kind or store.DEFAULT_KIND
    _need(kind in KINDS, f"kind is {', '.join(KINDS)}.")
    if near is None:
        near = next(((s["x"] + 8, s["z"]) for s in reversed(world["scenes"]) if s.get("act") == a and not s.get("delete")), None)
    wd, dd = store.SIZES[kind]
    x, z = store.free_spot(world, near, wd, dd, 0, boxes)
    if boxes is not None:
        boxes.add(store._box(x, z, wd, dd))
    s = {"id": sid, "name": name, "kind": kind, "setting": "", "act": a, "area": "", "x": x, "z": z, "w": wd, "d": dd,
         "floor": 0, "status": "idea", "open": [], "people": {}, "away": {}, "notes": "", "delete": False,
         "autoId": True, "parent": "", "charts": []}
    world["scenes"].append(s)
    same = [x["id"] for x in world["scenes"] if x["name"].lower() == name.lower() and x["id"] != sid]
    if same:
        notes.append(f"{', '.join(same)} {'have' if len(same) > 1 else 'has'} the same name: names may repeat, ids don't.")
    return s, notes


def change_scene_id(world: dict, old: str, new: str) -> dict:
    """A scene's new id in the plan, and every reference to it in the world. Returns counts of what changed."""
    store.check_id(new)
    s = next((x for x in world["scenes"] if x["id"] == old), None)
    _need(s is not None, f"No scene {old} in the world.")
    _need(new != old, "That is its id already.")
    _need(not any(x["id"] == new for x in world["scenes"]), f"There is a scene {new} already.")
    n = {"ways": 0, "inside": 0, "starts": 0, "locks": 0}
    s["id"] = new
    s["autoId"] = False
    for x in world["scenes"]:
        if x.get("parent") == old:
            x["parent"] = new
            n["inside"] += 1
    for l in world["links"]:
        hit = False
        for k in ("from", "to"):
            if l[k] == old:
                l[k] = new
                hit = True
        if hit:
            l["id"] = f"l_{l['from']}_{l['to']}"
            n["ways"] += 1
        if isinstance(l.get("lock"), dict) and l["lock"].get("where") == old:
            l["lock"]["where"] = new
            n["locks"] += 1
    if world.get("start") == old:
        world["start"] = new
        n["starts"] += 1
    for a in world["acts"]:
        if a.get("start") == old:
            a["start"] = new
            n["starts"] += 1
    return n


# --- ways ---
WAY_FIELDS = ("status", "lock", "open", "via", "notes")


def set_way(world: dict, l: dict, fields: dict) -> list[str]:
    _need(isinstance(fields, dict), "fields is an object.")
    bad = [k for k in fields if k not in WAY_FIELDS]
    _need(not bad, f"Unknown fields {', '.join(bad)}: these can be set: {', '.join(WAY_FIELDS)}.")
    out: dict = {}
    notes: list[str] = []
    by = {s["id"]: s for s in world["scenes"]}
    a, b = by[l["from"]], by[l["to"]]
    if "status" in fields:
        _need(fields["status"] in STATUSES, f"status is {' or '.join(STATUSES)}.")
        out["status"] = fields["status"]
    if "lock" in fields:
        k = fields["lock"]
        if k is None:
            out["lock"] = None
        else:
            _need(isinstance(k, dict), "lock is {needs, type: item|flag, where, note}, or null for none.")
            extra = [x for x in k if x not in ("needs", "type", "where", "note")]
            _need(not extra, f"lock: unknown {', '.join(extra)} (a lock has needs, type, where, note).")
            needs = k.get("needs")
            _need(isinstance(needs, str) and needs.strip() and len(needs) <= 80, "lock.needs is the item or flag that opens it (its id).")
            typ = k.get("type", "item")
            _need(typ in LOCK_TYPES, f"lock.type is {' or '.join(LOCK_TYPES)}.")
            where = k.get("where", "")
            _need(isinstance(where, str) and (where == "" or where in by), f"lock.where is the scene the player gets {needs} in, or \"\".")
            note = k.get("note", "")
            _need(isinstance(note, str) and len(note) <= 2000, "lock.note is text.")
            out["lock"] = {"needs": needs.strip(), "type": typ, "where": where, "note": note}
    if "open" in fields:
        _need(_ids(fields["open"]), "open is a list of state ids ([] = always open).")
        sts = store.act_states(world, a["act"])
        bad = [x for x in fields["open"] if x not in sts]
        _need(not bad, f"open: {', '.join(bad)} {'aren’t states' if len(bad) > 1 else 'isn’t a state'} of act {a['act']}, "
              f"where the way starts (its states: {', '.join(sts) or 'none'}).")
        out["open"] = list(dict.fromkeys(fields["open"]))
    for k, mx in (("via", 80), ("notes", MAX_NOTES)):
        if k in fields:
            _need(isinstance(fields[k], str) and len(fields[k]) <= mx, f"{k} is text, up to {mx} characters.")
            out[k] = fields[k]
    if a["act"] != b["act"]:
        notes.append(f"This way goes from act {a['act']} to act {b['act']}: the checks look at each act on its own, so it "
                     "only counts as a way between acts (the story moving on).")
    l.update(out)
    return notes


def new_way(world: dict, fr: str, to: str) -> dict:
    by = {s["id"] for s in world["scenes"]}
    for x in (fr, to):
        _need(x in by, f"No scene {x} in the world.")
    _need(fr != to, "A way goes from one scene to another.")
    l = {"id": f"l_{fr}_{to}", "from": fr, "to": to, "status": "idea", "lock": None, "open": [], "via": "", "notes": "", "delete": False}
    world["links"].append(l)
    return l


# --- acts, areas, groups of states, the start ---
def _users(world: dict, charts: list[dict]) -> dict:
    """Who uses each act, area and state: {("act", id): [what], ("area", id): [...], ("state", id): [...]}."""
    u: dict[tuple, list] = {}
    for s in world["scenes"]:
        if s.get("delete"):
            continue
        u.setdefault(("act", s["act"]), []).append(f"scene {s['id']}")
        if s.get("area"):
            u.setdefault(("area", s["area"]), []).append(f"scene {s['id']}")
        for st in s.get("open") or []:
            u.setdefault(("state", st), []).append(f"scene {s['id']} (open in it)")
        for k in ("people", "away"):
            for st in s.get(k) or {}:
                if st != "any":
                    u.setdefault(("state", st), []).append(f"scene {s['id']} ({k})")
    for l in world["links"]:
        for st in l.get("open") or []:
            u.setdefault(("state", st), []).append(f"way {l['from']} → {l['to']}")
    for c in charts or []:
        u.setdefault(("act", str(c.get("act", ""))), []).append(f"chart {c['id']}")
        for st in c.get("states") or []:
            u.setdefault(("state", st), []).append(f"chart {c['id']}")
        for n in c.get("nodes") or []:
            if n.get("when"):
                u.setdefault(("state", n["when"]), []).append(f"step {c['id']}/{n['id']}")
    return u


def _clean_states(world: dict, gone: set[str]) -> int:
    n = 0
    for s in world["scenes"]:
        before = (list(s.get("open") or []), dict(s.get("people") or {}), dict(s.get("away") or {}))
        s["open"] = [x for x in s.get("open") or [] if x not in gone]
        for k in ("people", "away"):
            s[k] = {st: v for st, v in (s.get(k) or {}).items() if st not in gone}
        n += before != (s["open"], s["people"], s["away"])
    for l in world["links"]:
        if any(x in gone for x in l.get("open") or []):
            l["open"] = [x for x in l["open"] if x not in gone]
            n += 1
    return n


def set_structure(world: dict, a: dict, charts: list[dict] | None = None, mode: str = "refuse", into: str = "") -> dict:
    """Replaces the acts, areas, groups or start given (whole lists). Taking out an act, area or state that something
    uses is refused (`mode` "refuse", listing what uses it) or carried through (`mode` "carry": scenes of a removed
    act go to act `into`, removed areas and states are taken off what had them; the charts are the caller's).
    Returns {notes, removed: {acts, areas, states}, chart_acts: {old: new}}."""
    _need(mode in ("refuse", "carry"), "mode is refuse (the default: say what uses it) or carry (take it off, move scenes into `into`).")
    notes: list[str] = []
    new = {k: world.get(k) for k in ("acts", "areas", "groups", "start")}
    if "acts" in a:
        acts = a["acts"]
        _need(isinstance(acts, list) and acts, "acts is a list of at least one act: [{id, name, start}].")
        seen = set()
        clean = []
        for x in acts:
            _need(isinstance(x, dict), "Each act is {id, name, start}.")
            extra = [k for k in x if k not in ("id", "name", "start")]
            _need(not extra, f"An act has id, name and start, not {', '.join(extra)}.")
            aid = x.get("id")
            if isinstance(aid, int) and not isinstance(aid, bool):
                aid = str(aid)
            _need(isinstance(aid, str) and ACT_ID.match(aid or ""), f"An act's id is its number, 1 to 99 (got {aid!r}): every act needs one.")
            _need(aid not in seen, f"Two acts have the id {aid}.")
            seen.add(aid)
            nm = x.get("name", "")
            _need(isinstance(nm, str) and len(nm) <= MAX_NAME, f"Act {aid}'s name is text up to {MAX_NAME} characters.")
            clean.append({"id": aid, "name": " ".join(nm.split()), "start": x.get("start", "")})
        new["acts"] = clean
    act_ids = [x["id"] for x in new["acts"]]
    if "areas" in a:
        areas = a["areas"]
        _need(isinstance(areas, list), "areas is a list: [{id, name, color}].")
        seen, clean = set(), []
        for x in areas:
            _need(isinstance(x, dict) and isinstance(x.get("id"), str) and store.SCENE_ID_RE.match(x.get("id") or ""),
                  "Each area is {id (small letters, digits, _), name, color}.")
            _need(x["id"] not in seen, f"Two areas have the id {x['id']}.")
            seen.add(x["id"])
            extra = [k for k in x if k not in ("id", "name", "color")]
            _need(not extra, f"An area has id, name and color, not {', '.join(extra)}.")
            c = x.get("color", 0)
            _need(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 0xFFFFFF,
                  f"Area {x['id']}'s color is a whole number 0 to 16777215 (0xRRGGBB), not {c!r}.")
            nm = x.get("name", "")
            _need(isinstance(nm, str) and len(nm) <= MAX_NAME, f"Area {x['id']}'s name is text.")
            clean.append({"id": x["id"], "name": " ".join(nm.split()), "color": c})
        new["areas"] = clean
    if "groups" in a:
        groups = a["groups"]
        _need(isinstance(groups, list), "groups is a list: [{id, name, acts, states: [{id, name}]}].")
        gids, sids, clean = set(), set(), []
        for g in groups:
            _need(isinstance(g, dict) and isinstance(g.get("id"), str) and store.SCENE_ID_RE.match(g.get("id") or ""),
                  "Each group is {id (small letters, digits, _), name, acts, states}.")
            _need(g["id"] not in gids, f"Two groups have the id {g['id']}.")
            gids.add(g["id"])
            extra = [k for k in g if k not in ("id", "name", "acts", "states", "game")]
            _need(not extra, f"A group has id, name, acts and states, not {', '.join(extra)}.")
            ga = g.get("acts", [])
            _need(_ids(ga), f"Group {g['id']}: acts is a list of act ids.")
            bad = [x for x in ga if x not in act_ids]
            _need(not bad, f"Group {g['id']}: no act {', '.join(bad)}.")
            sts = []
            for st in g.get("states") or []:
                _need(isinstance(st, dict) and isinstance(st.get("id"), str) and store.SCENE_ID_RE.match(st.get("id") or ""),
                      f"Group {g['id']}: each state is {{id, name}}, its id small letters, digits and _.")
                _need(st["id"] not in sids, f"Two states have the id {st['id']}: state ids are the world's, one each.")
                sids.add(st["id"])
                sts.append({"id": st["id"], "name": " ".join(str(st.get("name") or store.nice_name(st["id"])).split())[:80]})
            nm = g.get("name", "")
            _need(isinstance(nm, str) and len(nm) <= 80, f"Group {g['id']}'s name is text.")
            clean.append({"id": g["id"], "name": nm or store.nice_name(g["id"]), "acts": list(dict.fromkeys(ga)), "states": sts})
        old_game = next((g for g in world.get("groups") or [] if g["id"] == GAME_GROUP), None)
        new_game = next((g for g in clean if g["id"] == GAME_GROUP), None)
        if old_game and (new_game is None or [s["id"] for s in new_game["states"]] != [s["id"] for s in old_game["states"]]):
            raise Refused("The group “game” holds the game's own states, read from the game: its states can't be changed "
                          "here (its name and acts can).")
        new["groups"] = clean
    else:
        new["groups"] = [{**g, "acts": [x for x in g["acts"] if x in act_ids]} for g in world.get("groups") or []]
    removed = {"acts": [x["id"] for x in world["acts"] if x["id"] not in act_ids],
               "areas": [x["id"] for x in world.get("areas") or [] if x["id"] not in {y["id"] for y in new["areas"] or []}],
               "states": sorted({s["id"] for g in world.get("groups") or [] for s in g["states"]}
                                - {s["id"] for g in new["groups"] for s in g["states"]})}
    users = _users(world, charts or [])
    using = {f"{k[:-1]} {i}": users.get((k[:-1], i), []) for k in ("acts", "areas", "states") for i in removed[k] if users.get((k[:-1], i))}
    # a state taken out of one act's groups but kept in the world: people/open of scenes in that act lose it
    lost_in_act: list[str] = []
    for s in world["scenes"]:
        if s.get("delete") or s["act"] not in act_ids:
            continue
        keep = {st["id"] for g in new["groups"] if s["act"] in g["acts"] for st in g["states"]}
        for st in list(s.get("open") or []) + [k for k in (s.get("people") or {}) if k != "any"]:
            if st not in keep and st not in removed["states"]:
                lost_in_act.append(f"scene {s['id']} uses {st}, which wouldn't be a state of act {s['act']}")
    if mode == "refuse" and (using or lost_in_act):
        lines = [f"{k}: used by {', '.join(v[:8])}{' and more' if len(v) > 8 else ''}" for k, v in using.items()] + lost_in_act[:8]
        raise Refused("Nothing was changed: " + "; ".join(lines) + ". Move or change those first, or send mode carry "
                      "(with into: the act for the scenes of a removed act) to carry it through.")
    chart_acts: dict[str, str] = {}
    if removed["acts"] and any(f"act {x}" in using for x in removed["acts"]):
        _need(into in act_ids, f"Scenes and charts of act {', '.join(removed['acts'])} need an act to go to: into (one of {', '.join(act_ids)}).")
        for s in world["scenes"]:
            if s["act"] in removed["acts"]:
                s["act"] = into
        chart_acts = {x: into for x in removed["acts"]}
        notes.append(f"The scenes of act {', '.join(removed['acts'])} are in act {into} now.")
    if removed["areas"]:
        n = 0
        for s in world["scenes"]:
            if s.get("area") in removed["areas"]:
                s["area"] = ""
                n += 1
        if n:
            notes.append(f"{n} scene{'s' if n > 1 else ''} had area {', '.join(removed['areas'])}: now none.")
    world.update({k: v for k, v in new.items() if k != "start"})
    gone = set(removed["states"])
    for s in world["scenes"]:          # states no longer of a scene's act
        keep = {st["id"] for g in new["groups"] if s["act"] in g["acts"] for st in g["states"]}
        gone |= {st for st in list(s.get("open") or []) + [k for k in (s.get("people") or {}) if k != "any"] if st not in keep}
    if gone:
        n = _clean_states(world, gone)
        if n:
            notes.append(f"States {', '.join(sorted(gone))} taken off {n} scene{'s' if n > 1 else ''} and way{'s' if n > 1 else ''} that had them.")
    live = {s["id"] for s in world["scenes"] if not s.get("delete")}
    for x in world["acts"]:
        st = x.get("start", "")
        _need(st == "" or st in live, f"Act {x['id']}'s start {st!r} isn't a scene of the world.")
        if st:
            sa = next(s["act"] for s in world["scenes"] if s["id"] == st)
            _need(sa == x["id"], f"Act {x['id']} can't start in {st}, a scene of act {sa}.")
    if "start" in a:
        st = a["start"]
        _need(isinstance(st, str) and (st == "" or st in live), f"The start {st!r} isn't a scene of the world (or is marked to delete).")
        world["start"] = st
    return {"notes": notes, "removed": removed, "chart_acts": chart_acts, "states_gone": sorted(gone)}


def check_start(world: dict) -> list[str]:
    """The start (and acts' starts) pointing at a scene no longer there: cleared, and said."""
    live = {s["id"] for s in world["scenes"] if not s.get("delete")}
    notes = []
    if world.get("start") and world["start"] not in live:
        notes.append(f"The start was {world['start']}, which is gone: the world has no start now (set one with world_set_structure).")
        world["start"] = ""
    for a in world["acts"]:
        if a.get("start") and a["start"] not in live:
            notes.append(f"Act {a['id']} started in {a['start']}, which is gone: it has no start now.")
            a["start"] = ""
    return notes


def place(world: dict, pid: str, scene: str, states=None) -> list[str]:
    """Puts a character in a scene in those states of its act (none: always). Unknown states are refused."""
    _need(any(x["id"] == pid for x in world["people"]), f"Nobody called {pid} in the world (character_new adds them).")
    s = next((x for x in world["scenes"] if x["id"] == scene), None)
    _need(s is not None, f"No scene {scene} in the world.")
    all_ph = store.act_states(world, s["act"])
    if states:
        _need(_ids(states), "states is a list of state ids.")
        bad = [x for x in states if x not in all_ph]
        _need(not bad, f"{', '.join(bad)} {'aren’t states' if len(bad) > 1 else 'isn’t a state'} of act {s['act']} "
              f"(its states: {', '.join(all_ph) or 'none: leave states out'}).")
    if pid in (s.get("people") or {}).get("any", []):
        return []
    want = list(dict.fromkeys(states)) if states else ["any"]
    added = []
    for ph in want:
        lst = s.setdefault("people", {}).setdefault(ph, [])
        away = (s.get("away") or {}).get(ph) or []
        if pid in away:
            away.remove(pid)
        if pid not in lst:
            lst.append(pid)
            added.append(ph)
    return added
