"""Characters as a Cassetto module: the cast of the game, each with a sheet, and everything the other modules
say about them.

Who the characters are (their ids and names) is the world's: Plastico keeps that list, because it places them in
scenes, and the game's characters/<id>/ folders use the same ids. This module adds the rest and never keeps a
second list: a sheet says who someone is (role, drive, voice, look, arc, relations, talk topics, notes), and the
module reads what the other modules and the game say about them:

  - where the world puts them, per act and state (world.catalog → people_at);
  - the puzzle steps they are in, the items they give, the sub goals their steps lead to, and the steps that only
    mention them (puzzles.charts);
  - in the linked Godot game: their conversation figures (characters/<id>/portrait_*.png) and their dialogue files
    (the topics the player can pick, the flags they set and need, the items they give and take).

The player is always in the cast (id "player"), as Puzzle Charts has always had them.

Data:   <project>/characters/sheets/<id>.json   one character's sheet ("v": 1)
        <project>/characters/files/              their pictures (designs, portraits), as uploaded
        <project>/characters/.trash/<time>/      deleted sheets and pictures (nothing is deleted for good)
Offers: characters.cast            every character with the short part of their sheet, for the other pages
        characters.rename_person   a character got a new id: their sheet and the relations that name them follow
Uses:   world.catalog, world.add_person, world.place_person, world.rename_person, world.change_person_id, world.remove_person,
        puzzles.charts, puzzles.rename_person
Tools:  cast_list, character_* and relations_all for AI agents (see tools())
"""
from __future__ import annotations

import io
import json
import re
import secrets
import shutil
import time
from pathlib import Path

from ..core.modules import Interface, MissingInterface, Module, Tool, schema, titled, with_agent_panel
from ..paths import CHARACTERS_WEB

SHEET_VERSION = 1
ID_RE = re.compile(r"^[a-z0-9_]{1,64}$")
FILE_RE = re.compile(r"^[a-z0-9_]{1,64}-[a-f0-9]{8}\.(png|jpg)$")
PORTRAIT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}\.png$")
MAX_SHEET = 1024 * 1024
MAX_PICTURE_W = 1600
PLAYER = "player"

TEXT = ("name", "role", "importance", "status", "color", "logline", "description", "wants", "needs", "fears",
        "secret", "flaw", "tone", "tics", "sample", "appearance", "look_notes", "function_notes", "arc_line",
        "notes", "portrait")
LISTS = ("tags", "functions", "palette")


def _str(v, n=8000) -> str:
    return v[:n] if isinstance(v, str) else ""


def clean_relation(r: dict) -> dict:
    """One relation: who it is about, what they are to them, a note, and the acts it holds in (only when it
    doesn't hold through the whole story: a rival in act 1 who is an ally by act 3)."""
    out = {"to": _str(r.get("to"), 64), "kind": _str(r.get("kind"), 80), "note": _str(r.get("note"), 1000)}
    acts = r.get("acts") if isinstance(r.get("acts"), list) else []
    acts = list(dict.fromkeys(str(a)[:8] for a in acts if isinstance(a, (str, int)) and not isinstance(a, bool) and str(a).strip()))[:20]
    if acts:
        out["acts"] = acts
    return out


def clean_sheet(cid: str, d: dict) -> dict:
    """A sheet as it is kept: the known fields, with their types, nothing else."""
    if not isinstance(d, dict):
        raise ValueError("a sheet is an object")
    out: dict = {"v": SHEET_VERSION, "id": cid}
    for k in TEXT:
        out[k] = _str(d.get(k))
    for k in LISTS:
        out[k] = [_str(x, 200) for x in d.get(k) or [] if isinstance(x, str) and x.strip()][:40] if isinstance(d.get(k), list) else []
    arc = d.get("arc") if isinstance(d.get("arc"), dict) else {}
    out["arc"] = {str(a)[:8]: _str(t) for a, t in arc.items() if isinstance(t, str) and t.strip()}
    out["pictures"] = [{"file": p["file"], "caption": _str(p.get("caption"), 300)}
                       for p in d.get("pictures") or [] if isinstance(p, dict) and FILE_RE.match(str(p.get("file", "")))][:60]
    out["relations"] = [clean_relation(r) for r in d.get("relations") or [] if isinstance(r, dict) and _str(r.get("to"), 64)][:80]
    out["topics"] = [{"text": _str(t.get("text"), 300), "notes": _str(t.get("notes"), 2000)}
                     for t in d.get("topics") or [] if isinstance(t, dict) and (_str(t.get("text")) or _str(t.get("notes")))][:80]
    for k in ("created", "updated"):
        out[k] = d.get(k) if isinstance(d.get(k), int) else 0
    out["rev"] = _str(d.get("rev"), 40)
    return out


def written(sheet: dict | None) -> int:
    """How much of a sheet is filled in: the number of fields with something in them."""
    if not sheet:
        return 0
    n = sum(1 for k in TEXT if k not in ("name", "status", "color", "portrait", "importance") and sheet.get(k))
    return n + sum(1 for k in ("tags", "functions", "palette", "pictures", "relations", "topics") if sheet.get(k)) + len(sheet.get("arc") or {})


def first_name(name: str) -> str:
    return (name or "").split(",")[0].strip()


# --- the game's characters (Godot), read only ---
def game_characters(godot: str) -> dict:
    """{id: {portraits: [file], dialogue: {...}}} for each folder in the game's characters/, or {} with no game."""
    if not godot:
        return {}
    root = Path(godot).expanduser() / "characters"
    if not (Path(godot).expanduser() / "project.godot").is_file() or not root.is_dir():
        return {}
    out = {}
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name.startswith(".") or d.name == "debug" or not ID_RE.match(d.name):
            continue
        portraits = sorted(f.name for f in d.glob("portrait_*.png"))
        portraits.sort(key=lambda n: (n != "portrait_idle.png", n))
        files = []
        for f in sorted(d.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                files.append({"file": f.name, "error": "can't be read"})
                continue
            if isinstance(data, dict) and isinstance(data.get("start"), dict):
                files.append({"file": f.name, **dialogue_summary(data, d.name)})
        out[d.name] = {"portraits": portraits, "dialogues": files}
    return out


def dialogue_summary(data: dict, cid: str) -> dict:
    """What a conversation (the game's dialogue format, section 4.8 of its guide) does: the topics the player can
    pick at its start, how many lines the character says, the flags it sets and needs, the items it gives and takes."""
    def listed(v):
        return [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x]
    sets, needs, gives, takes, events, speakers = set(), set(), set(), set(), set(), set()
    lines = 0
    sample: list[str] = []
    for node in data.values():
        if not isinstance(node, dict):
            continue
        if node.get("speaker"):
            speakers.add(str(node["speaker"]))
        if node.get("text") and node.get("speaker") == cid:
            lines += 1
            if len(sample) < 3 and isinstance(node["text"], str):
                sample.append(node["text"][:400])
        sets.update(listed(node.get("set")) + listed(node.get("set_flag")))
        gives.update(listed(node.get("give")))
        takes.update(listed(node.get("take")))
        events.update(listed(node.get("event")))
        for c in node.get("choices") or []:
            if isinstance(c, dict):
                needs.update(listed(c.get("if")))
                needs.update("not " + x for x in listed(c.get("if_not")))
    topics = []
    for c in (data.get("start") or {}).get("choices") or []:
        if isinstance(c, dict) and c.get("text") and c.get("goto") != "END":
            cond = listed(c.get("if")) + ["not " + x for x in listed(c.get("if_not"))]
            topics.append({"text": _str(c["text"], 300), "if": cond})
    return {"nodes": sum(1 for v in data.values() if isinstance(v, dict)), "lines": lines, "sample": sample, "topics": topics,
            "sets": sorted(sets), "needs": sorted(needs), "gives": sorted(gives), "takes": sorted(takes),
            "events": sorted(events), "speakers": sorted(speakers - {cid})}


def _picture(data: bytes) -> tuple[bytes, str]:
    """An uploaded picture, no wider than MAX_PICTURE_W: a PNG when it has see-through parts, else a JPEG."""
    from PIL import Image
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:  # noqa: BLE001 - whatever Pillow can't read
        raise ValueError("That isn't a picture Cassetto can read (PNG, JPEG, WebP, GIF).") from e
    if img.width > MAX_PICTURE_W:
        img = img.resize((MAX_PICTURE_W, round(img.height * MAX_PICTURE_W / img.width)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
    if alpha:
        img.convert("RGBA").save(buf, "PNG", optimize=True)
        return buf.getvalue(), "png"
    img.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue(), "jpg"


def _thumb(data: bytes, width: int, ctype: str) -> tuple[bytes, str]:
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    if img.width <= width:
        return data, ctype
    img = img.resize((width, round(img.height * width / img.width)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    if img.mode in ("RGBA", "LA", "P"):
        img.convert("RGBA").save(buf, "PNG")
        return buf.getvalue(), "image/png"
    img.convert("RGB").save(buf, "JPEG", quality=84)
    return buf.getvalue(), "image/jpeg"


class CharactersModule(Module):
    id = "characters"
    title = "Characters"
    data_version = 1
    web_dir = CHARACTERS_WEB
    api_prefixes = ("characters",)

    # --- storage ---
    @property
    def sheets_dir(self) -> Path:
        d = self.ctx.data_dir / "sheets"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def files_dir(self) -> Path:
        return self.ctx.data_dir / "files"

    def _file(self, cid: str) -> Path:
        if not ID_RE.match(cid or ""):
            raise ValueError(f"bad character id {cid!r}")
        return self.sheets_dir / f"{cid}.json"

    def _read(self, f: Path) -> dict | None:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return d if isinstance(d, dict) else None

    def sheets(self) -> dict[str, dict]:
        out = {}
        for f in sorted(self.sheets_dir.glob("*.json")):
            d = self._read(f)
            if d is None or int(d.get("v", 1)) > SHEET_VERSION or not ID_RE.match(f.stem):
                continue        # damaged, or from a newer Cassetto: left on disk, reported by problems()
            out[f.stem] = d
        return out

    def problems(self) -> list[str]:
        out = []
        for f in sorted(self.sheets_dir.glob("*.json")):
            d = self._read(f)
            if d is None:
                out.append(f"characters/sheets/{f.name} can't be read: that sheet isn't shown. Fix or remove it.")
            elif int(d.get("v", 1)) > SHEET_VERSION:
                out.append(f"characters/sheets/{f.name} was saved by a newer Cassetto: it isn't shown.")
        return out

    def sheet(self, cid: str) -> dict | None:
        f = self._file(cid)
        d = self._read(f) if f.exists() else None
        return d if d and int(d.get("v", 1)) <= SHEET_VERSION else None

    def write(self, cid: str, doc: dict) -> dict:
        now = int(time.time() * 1000)
        old = self.sheet(cid) or {}
        d = clean_sheet(cid, doc)
        d["created"] = old.get("created") or d["created"] or now
        d["updated"] = now
        d["rev"] = d["rev"] or "save:" + secrets.token_hex(3)
        raw = json.dumps(d, ensure_ascii=False, indent=1) + "\n"
        if len(raw) > MAX_SHEET:
            raise ValueError("That sheet is too big to save.")
        f = self._file(cid)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(raw, encoding="utf-8")
        tmp.replace(f)
        return d

    def _trash(self) -> Path:
        t = self.ctx.data_dir / ".trash" / time.strftime("%Y%m%d-%H%M%S")
        t.mkdir(parents=True, exist_ok=True)
        return t

    def remove_sheet(self, cid: str) -> bool:
        f = self._file(cid)
        if not f.exists():
            return False
        d = self._read(f) or {}
        t = self._trash()
        shutil.move(str(f), str(t / f.name))
        for p in d.get("pictures") or []:
            pf = self.files_dir / str(p.get("file", ""))
            if isinstance(p, dict) and FILE_RE.match(str(p.get("file", ""))) and pf.exists():
                shutil.move(str(pf), str(t / pf.name))
        return True

    # --- what the other modules say about the cast ---
    def _world(self) -> dict | None:
        return self.ctx.optional("world.catalog")

    def cast(self) -> dict:
        """Every character with their sheet and what the world, the puzzle charts and the game say about them."""
        cat = self._world()
        charts = (self.ctx.optional("puzzles.charts") or {}).get("charts", [])
        sheets = self.sheets()
        game = game_characters((cat or {}).get("godot", ""))
        people = [[PLAYER, "The player"]] + [p for p in (cat or {}).get("people", []) if p[0] != PLAYER]
        in_world = {p[0] for p in (cat or {}).get("people", [])}
        scene_name = {s["id"]: s["name"] for s in (cat or {}).get("hierarchy", [])}
        scene_act = {s["id"]: str(s["act"]) for s in (cat or {}).get("hierarchy", []) if not s.get("delete")}
        act_states = {a: [s[0] for s in lst] for a, lst in ((cat or {}).get("states") or {}).items()}
        people_at = (cat or {}).get("people_at") or {}
        # the cast: the player, the world's list, the sheets made without it, and whoever the game has (a
        # characters/<id>/ folder, or someone its scenes put somewhere) that the world doesn't list yet
        ids = list(dict.fromkeys([p[0] for p in people] + sorted(sheets)
                                 + sorted(set(game) | {i for per in people_at.values() for who in per.values() for i in who})))
        ids = [i for i in ids if ID_RE.match(i)]
        names = {p[0]: p[1] for p in people}

        # where each one is: {act: {state or "any": [scene ids]}}
        where: dict[str, dict] = {}
        for sid, per in people_at.items():
            a = scene_act.get(sid)
            if a is None:
                continue
            for st, who in per.items():
                for pid in who:
                    lst = where.setdefault(pid, {}).setdefault(a, {}).setdefault(st, [])
                    if sid not in lst:
                        lst.append(sid)

        def here_then(pid, scene, when):
            per = people_at.get(scene) or {}
            sts = act_states.get(scene_act.get(scene, ""), [])
            if not sts:
                return pid in per.get("any", [])
            return pid in per.get(when, []) if when in sts else any(pid in v for v in per.values())

        # each character's steps, and what those steps lead to (the sub goals and goals downstream)
        steps: dict[str, list] = {}
        mentions: dict[str, list] = {}
        pat = {cid: re.compile(r"\b" + re.escape(first_name(names.get(cid) or (sheets.get(cid) or {}).get("name") or cid).lower()) + r"\b")
               for cid in ids if len(first_name(names.get(cid) or (sheets.get(cid) or {}).get("name") or cid)) >= 3 and cid != PLAYER}
        for c in charts:
            nodes = {n["id"]: n for n in c.get("nodes", [])}
            nxt: dict[str, list] = {}
            for e in c.get("edges", []):
                nxt.setdefault(e.get("from"), []).append(e.get("to"))

            def leads(nid, seen=None):
                seen = seen or set()
                out = []
                for t in nxt.get(nid, []):
                    if t in seen or t not in nodes:
                        continue
                    seen.add(t)
                    if nodes[t].get("kind") in ("subgoal", "goal"):
                        out.append(nodes[t].get("title") or "Untitled goal")
                    else:
                        out.extend(leads(t, seen))
                return list(dict.fromkeys(out))
            for n in c.get("nodes", []):
                ref = {"chart": c["id"], "chart_name": c.get("name") or "Untitled chart", "act": str(c.get("act", "")),
                       "step": n["id"], "kind": n.get("kind", ""), "title": n.get("title") or "Untitled step",
                       "scene": n.get("scene", ""), "when": n.get("when", ""), "status": n.get("status", "")}
                who = n.get("who") or ""
                if who:
                    s = {**ref, "leads_to": leads(n["id"])}
                    if who != PLAYER and n.get("scene") in scene_act and n.get("kind") not in ("goal", "setup"):
                        s["not_there"] = not here_then(who, n["scene"], n.get("when", ""))
                    steps.setdefault(who, []).append(s)
                title = (n.get("title") or "").lower()
                for cid, rx in pat.items():
                    if cid != who and rx.search(title):
                        mentions.setdefault(cid, []).append(ref)

        out = []
        for cid in ids:
            sh = sheets.get(cid)
            name = names.get(cid) or (sh or {}).get("name") or cid.replace("_", " ").capitalize()
            if cid == PLAYER and sh and sh.get("name"):
                name = sh["name"]
            mine = steps.get(cid, [])
            acts = sorted({*where.get(cid, {}).keys(), *(s["act"] for s in mine)}, key=lambda a: (len(a), a))
            g = game.get(cid) or {}
            out.append({
                "id": cid, "name": name, "player": cid == PLAYER,
                "in_world": cid in in_world or cid == PLAYER, "in_game": cid in game,
                "sheet": sh, "written": written(sh),
                "where": where.get(cid, {}),
                "steps": mine, "mentions": mentions.get(cid, []),
                "gives": [s["title"] for s in mine if s["kind"] == "item"],
                "acts": acts,
                "charts": list(dict.fromkeys(s["chart"] for s in mine)),
                "scenes": sorted({sc for per in where.get(cid, {}).values() for lst in per.values() for sc in lst}
                                 | {s["scene"] for s in mine if s["scene"] in scene_act}),
                "portraits": g.get("portraits", []), "dialogues": g.get("dialogues", []),
            })
        return {
            "world": bool(cat), "godot": (cat or {}).get("godot", ""),
            "acts": (cat or {}).get("acts", []), "groups": (cat or {}).get("groups", []), "states": (cat or {}).get("states", {}),
            "scenes": [[sid, scene_name[sid], scene_act[sid]] for sid in scene_act],
            "charts": [{"id": c["id"], "name": c.get("name") or "Untitled chart", "act": str(c.get("act", ""))} for c in charts],
            "characters": out,
            "problems": self.problems(),
        }

    def cast_short(self) -> dict:
        """The interface: every character with the short part of their sheet (no derived lists)."""
        out = []
        for c in self.cast()["characters"]:
            sh = c["sheet"] or {}
            out.append({"id": c["id"], "name": c["name"], "role": sh.get("role", ""), "importance": sh.get("importance", ""),
                        "logline": sh.get("logline", ""), "color": sh.get("color", ""), "tags": sh.get("tags", []),
                        "status": sh.get("status", "") or "idea", "acts": c["acts"], "charts": c["charts"],
                        "in_world": c["in_world"], "in_game": c["in_game"], "steps": len(c["steps"])})
        return {"characters": out}

    # --- changes that reach the other modules ---
    def new_character(self, name: str) -> str:
        """A new character: in the world's list (so Plastico can place them) and with an empty sheet."""
        name = " ".join(str(name or "").split())[:120]
        if not name:
            raise ValueError("A character needs a name.")
        try:
            cid = self.ctx.require("world.add_person", name)
        except MissingInterface:      # no world: the sheet alone holds them
            base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:48] or "character"
            cid, k = base, 2
            while self._file(cid).exists() or cid == PLAYER:
                cid, k = f"{base}_{k}", k + 1
        if not self.sheet(cid):
            self.write(cid, {"name": name, "status": "idea"})
        return cid

    def adopt(self, cid: str, name: str = "") -> dict:
        """Puts a character the world doesn't have into it, with the id they have here (a sheet made without a
        world, a folder of the game's characters/). Returns {id}: another one only if that id was taken."""
        if cid == PLAYER or not ID_RE.match(cid or ""):
            raise ValueError("That character can't be added to the world.")
        sh = self.sheet(cid) or {}
        name = " ".join(str(name or sh.get("name") or cid.replace("_", " ").capitalize()).split())[:120]
        new = self.ctx.require("world.add_person", name, cid)
        if new != cid:
            self.rename_person(cid, new)
        return {"id": new, "name": name}

    def set_name(self, cid: str, name: str) -> dict:
        name = " ".join(str(name or "").split())[:120]
        if not name:
            raise ValueError("A character needs a name.")
        if cid != PLAYER and cid in {p[0] for p in (self._world() or {}).get("people", [])}:
            self.ctx.require("world.rename_person", cid, name)
        sh = self.sheet(cid)
        if sh is not None or cid == PLAYER:
            self.write(cid, {**(sh or {}), "name": name})
        return {"id": cid, "name": name}

    def change_id(self, old: str, new: str) -> dict:
        """A character gets a new id everywhere: the world (and who is where), the puzzle steps, their sheet and the
        relations other sheets have with them."""
        new = re.sub(r"[^a-z0-9_]+", "_", str(new or "").strip().lower()).strip("_")[:64]
        if old == PLAYER or new == PLAYER:
            raise ValueError("The player's id stays “player”.")
        if not ID_RE.match(old or "") or not new:
            raise ValueError("An id is made of small letters, digits and _.")
        if old == new:
            return {"id": old, "steps": 0}
        known = {p[0] for p in (self._world() or {}).get("people", [])}
        if new in known or self._file(new).exists():
            raise ValueError(f"There is a character called {new} already.")
        if old in known:
            self.ctx.require("world.change_person_id", old, new)
        moved = self.ctx.optional("puzzles.rename_person", old, new, default={"steps": 0, "charts": 0})
        self.rename_person(old, new)
        return {"id": new, **moved}

    def rename_person(self, old: str, new: str) -> dict:
        """The interface: a character's id changed in the world. Their sheet moves to the new id, and the relations
        that point at them follow. Returns {sheets} (how many sheets changed)."""
        if not old or not new or old == new or not ID_RE.match(old) or not ID_RE.match(new):
            return {"sheets": 0}
        n = 0
        f, g = self._file(old), self._file(new)
        if f.exists() and not g.exists():
            d = self._read(f) or {}
            self.write(new, d)
            f.unlink()
            n += 1
        for cid, d in self.sheets().items():
            rel = d.get("relations") or []
            if any(isinstance(r, dict) and r.get("to") == old for r in rel):
                for r in rel:
                    if isinstance(r, dict) and r.get("to") == old:
                        r["to"] = new
                self.write(cid, d)
                n += 1
        if n:
            self.ctx.core.settle(self.id, reason="rename_person", old=old, new=new)
        return {"sheets": n}

    def remove(self, cid: str) -> dict:
        """Takes a character out of the world (and every scene) and puts their sheet in the trash. The puzzle steps
        that name them are left as they are: they show as broken links until they are changed."""
        if cid == PLAYER:
            raise ValueError("The player can't be taken out of the cast.")
        known = {p[0] for p in (self._world() or {}).get("people", [])}
        if cid in known:
            self.ctx.require("world.remove_person", cid)
        steps = sum(1 for c in (self.ctx.optional("puzzles.charts") or {}).get("charts", []) for n in c.get("nodes", []) if n.get("who") == cid)
        return {"removed": self.remove_sheet(cid) or cid in known, "steps": steps}

    # --- the interfaces ---
    def provides(self) -> list[Interface]:
        return [
            Interface("characters.cast", self.cast_short,
                      "() -> {characters: [{id, name, role, importance, logline, color, tags, in_world, in_game, steps}]}: "
                      "every character (the player first) with the short part of their sheet."),
            Interface("characters.rename_person", self.rename_person,
                      "(old id, new id) -> {sheets}: a character's id changed in the world; their sheet and the relations "
                      "naming them follow."),
        ]

    # --- tools for AI agents ---
    SHEET_FIELDS = (*TEXT, *LISTS, "arc", "relations", "topics")

    def _t_cast(self, a: dict) -> dict:
        return self.cast_short()

    def _t_get(self, a: dict) -> dict:
        c = next((c for c in self.cast()["characters"] if c["id"] == a["id"]), None)
        if c is None:
            raise ValueError(f"No character {a['id']} (cast_list lists them).")
        return c

    def _t_new(self, a: dict) -> dict:
        cid = self.new_character(a["name"])
        if a.get("fields"):
            self._t_update({"id": cid, "fields": a["fields"]})
        return {"id": cid, "sheet": self.sheet(cid)}

    def _t_update(self, a: dict) -> dict:
        cid, fields = a["id"], dict(a.get("fields") or {})
        bad = [k for k in fields if k not in self.SHEET_FIELDS]
        if bad:
            raise ValueError(f"Unknown fields {', '.join(bad)}: a sheet has {', '.join(self.SHEET_FIELDS)}.")
        known = {c["id"] for c in self.cast()["characters"]}
        if cid not in known:
            raise ValueError(f"No character {cid} (cast_list lists them; character_new makes one).")
        if "name" in fields:
            self.set_name(cid, fields.pop("name"))
        sh = self.sheet(cid) or {"name": next((c["name"] for c in self.cast()["characters"] if c["id"] == cid), cid)}
        if isinstance(fields.get("arc"), dict):      # the arc is per act: the acts given change, the others stay
            fields["arc"] = {**(sh.get("arc") or {}), **fields["arc"]}
        d = self.write(cid, {**sh, **fields, "rev": ""})
        return {"id": cid, "sheet": d}

    def _t_remove(self, a: dict) -> dict:
        return self.remove(a["id"])

    def _t_relations(self, a: dict) -> dict:
        out = []
        for cid, sh in self.sheets().items():
            for r in sh.get("relations") or []:
                out.append({"from": cid, **r})
        return {"relations": out, "note": "Each relation is written on the sheet of `from`: what `to` is to them "
                "(change it with character_update, relations: the whole list)."}

    def tools(self) -> list[Tool]:
        S = {"type": "string"}
        fields = {"type": "object", "description": "Sheet fields to set (the others stay): text fields " + ", ".join(TEXT) +
                  "; lists of strings " + ", ".join(LISTS) + " (palette: colours like #a0522d); arc: {act id: text} (only "
                  "the acts given change); relations: the whole list, [{to: character id, kind: what they are to them, "
                  "note, acts: [act ids] when it holds only then}]; topics: [{text, notes}] what the player can talk to "
                  "them about. importance: main|supporting|minor; status: idea|ready."}
        return titled([
            Tool("cast_list", "The cast (the player first): each character's id, name, role, importance, logline, tags, "
                 "status, the acts and charts they are in, whether the world and the game have them, and how many puzzle "
                 "steps they are in.", schema(), self._t_cast, read_only=True),
            Tool("character_get", "One character in full: their sheet, where the world puts them in each act and state, "
                 "their puzzle steps and what they give, and what the Godot game has for them (portraits, dialogues).",
                 schema({"id": S}, ("id",)), self._t_get, read_only=True),
            Tool("character_new", "A new character: in the world's list (so Plastico can place them) with a sheet, filled "
                 "with `fields` if given.", schema({"name": S, "fields": fields}, ("name",)), self._t_new),
            Tool("character_update", "Changes a character's sheet: only the fields given. A new name reaches the world too.",
                 schema({"id": S, "fields": fields}, ("id", "fields")), self._t_update),
            Tool("character_remove", "Takes a character out of the world and every scene; their sheet goes to the trash. "
                 "Puzzle steps naming them stay, and show as broken.", schema({"id": S}, ("id",)), self._t_remove,
                 destructive=True),
            Tool("relations_all", "Every relation in the cast: who, what they are to whom, in which acts.", schema(),
                 self._t_relations, read_only=True),
        ], {
            "cast_list": ("Read the cast", ""), "character_get": ("Read a character", "id"),
            "character_new": ("Made a character", "id"), "character_update": ("Changed a character", "id"),
            "character_remove": ("Took out a character", "id"), "relations_all": ("Read the relations", "")})

    # --- HTTP ---
    def handle(self, h, method: str, parts: list[str], q: dict):
        rest = parts[1:]
        if rest == ["cast"] and method == "GET":
            return h._json(self.cast())
        if len(rest) == 2 and rest[0] == "sheets":
            cid = rest[1]
            if method == "GET":
                d = self.sheet(cid)
                return h._json({"id": cid, "sheet": d})
            if method == "PUT":
                d = self.write(cid, h._jbody())
                self.ctx.core.settle(self.id, character=cid)
                return h._json({"ok": True, "sheet": d})
            if method == "DELETE":
                self.remove_sheet(cid)
                self.ctx.core.settle(self.id, character=cid, deleted=True)
                return h._json({"ok": True})
        if rest == ["new"] and method == "POST":
            cid = self.new_character(h._jbody().get("name", ""))
            self.ctx.core.settle(self.id, character=cid, created=True)
            return h._json({"id": cid})
        if rest == ["name"] and method == "POST":
            b = h._jbody()
            return h._json(self.set_name(str(b.get("id", "")), b.get("name", "")))
        if rest == ["rename"] and method == "POST":
            b = h._jbody()
            return h._json(self.change_id(str(b.get("old", "")), b.get("new", "")))
        if rest == ["adopt"] and method == "POST":
            b = h._jbody()
            return h._json(self.adopt(str(b.get("id", "")), b.get("name", "")))
        if rest == ["remove"] and method == "POST":
            return h._json(self.remove(str(h._jbody().get("id", ""))))
        if len(rest) == 2 and rest[0] == "pictures" and method == "PUT":
            cid = rest[1]
            if not ID_RE.match(cid):
                raise ValueError("bad character id")
            data, ext = _picture(h._body())
            name = f"{cid}-{secrets.token_hex(4)}.{ext}"
            self.files_dir.mkdir(parents=True, exist_ok=True)
            (self.files_dir / name).write_bytes(data)
            return h._json({"file": name})
        if len(rest) == 2 and rest[0] == "files" and method == "GET":
            name = rest[1]
            f = self.files_dir / name
            if not FILE_RE.match(name) or not f.is_file():
                return h._err(404, "no such picture")
            return self._image(h, f.read_bytes(), "image/png" if name.endswith(".png") else "image/jpeg", q)
        if len(rest) == 3 and rest[0] == "game" and method == "GET":    # a conversation figure from the Godot game
            cid, name = rest[1], rest[2]
            godot = (self._world() or {}).get("godot", "")
            if not godot or not ID_RE.match(cid) or not PORTRAIT_RE.match(name):
                return h._err(404, "no such picture")
            f = Path(godot).expanduser() / "characters" / cid / name
            if not f.is_file():
                return h._err(404, "no such picture")
            return self._image(h, f.read_bytes(), "image/png", q)
        return h._err(404, "no such API")

    @staticmethod
    def _image(h, data: bytes, ctype: str, q: dict):
        width = int((q.get("w") or ["0"])[0] or 0)
        if width:
            data, ctype = _thumb(data, max(48, min(width, 2000)), ctype)
        return h._send(200, data, ctype, {"Cache-Control": "no-cache"})

    def page(self, html: str) -> str:
        i = html.find("<script")
        bridge = '<script src="/shared/theme.js"></script>\n<script src="/shared/keys.js"></script>\n<script src="/shared/cassetto-bridge.js"></script>\n'
        html = html[:i] + bridge + html[i:] if i >= 0 else html + bridge
        return with_agent_panel(html)

    def fingerprint(self) -> str:
        if not self.ctx:
            return ""
        items = []
        for f in sorted(self.sheets_dir.glob("*.json")):
            try:
                st = f.stat()
            except OSError:
                continue
            items.append(f"{f.name}:{st.st_mtime_ns}:{st.st_size}")
        return "|".join(items)

    def summary(self) -> dict:
        sheets = self.sheets()
        people = (self._world() or {}).get("people", [])
        return {"characters": len(people) + 1 + sum(1 for cid in sheets if cid not in {p[0] for p in people} and cid != PLAYER),
                "sheets": sum(1 for d in sheets.values() if written(d)), "problems": self.problems()}
