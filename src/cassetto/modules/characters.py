"""Characters as a Cassetto module: the cast of the game, each with a sheet, and everything the other modules
say about them.

Who the characters are (their ids and names) is the world's: Plastico keeps that list, because it places them in
scenes, and the game's characters/<id>/ folders use the same ids. This module adds the rest and never keeps a
second list: a sheet says who someone is (role, drive, voice, look, arc, relations, talk topics, notes), and the
module reads what the other modules and the game say about them:

  - where the world puts them, per act and state (world.catalog → people_at);
  - the puzzle steps they are in, the items they give, the sub goals their steps lead to, and the steps that only
    mention them (puzzles.charts);
  - in the linked game, as its connector found them (world.game_characters): where it found each one (a folder,
    a figure or a hotspot in a scene), and, when the connector knows the game's format, their conversation figures
    and dialogue files (the topics the player can pick, the flags they set and need, the items they give and take).

The player is always in the cast (id "player"), as Puzzle Charts has always had them.

Data:   <project>/characters/sheets/<id>.json   one character's sheet ("v": 1)
        <project>/characters/files/              their pictures (designs, portraits), as uploaded
        <project>/characters/.trash/<time>/      deleted sheets and pictures (nothing is deleted for good)
Offers: characters.cast            every character with the short part of their sheet, for the other pages
        characters.rename_person   a character got a new id: their sheet and the relations that name them follow
Uses:   world.catalog, world.game_characters, world.add_person, world.place_person, world.rename_person, world.change_person_id, world.remove_person,
        puzzles.charts, puzzles.rename_person, story.rename_person (their lines follow a new id)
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

from plastico.files import FileBusy, read_json, save_file

from ..core.modules import Interface, MissingInterface, Module, Tool, schema, titled, with_suite_look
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
IMPORTANCE = ("main", "supporting", "minor", "background")      # the page's choices
STATUSES = ("idea", "written", "built")                        # Idea, Written, In game
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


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
            d = read_json(f)
        except FileBusy:
            raise            # a sheet that can't be opened now isn't one that isn't there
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
        save_file(f, raw)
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
        game = self.ctx.optional("world.game_characters") or {}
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
                "portraits": g.get("portraits", []), "dialogues": g.get("dialogues", []), "found_in_game": g.get("found", []),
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
    def new_character(self, name: str, cid: str = "") -> str:
        """A new character (names may repeat): in the world's list (so Plastico can place them) and with an empty
        sheet. `cid`: the id to give them (refused if taken)."""
        from plastico import store
        name = store.check_name(name, "character")
        if cid and (self._file(cid).exists() or cid == PLAYER):
            raise ValueError(f"There is a character {cid} already.")
        try:
            cid = self.ctx.require("world.add_person", name, cid, True)
        except MissingInterface:      # no world: the sheet alone holds them
            if cid:
                store.check_id(cid, "character")
            else:
                cid, _ = store.make_id(name, {f.stem for f in self.sheets_dir.glob("*.json")} | {PLAYER}, "character")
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
        new = str(new or "").strip()
        if not ID_RE.match(new):
            raise ValueError(f"{new!r} can't be a character's id: use small letters (a-z), digits and _.")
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
        self.ctx.optional("story.rename_person", old, new)
        self.rename_person(old, new)
        self.ctx.optional("assets.rename_ref", "character", old, new)
        self.ctx.optional("production.rename_ref", "character", old, new)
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

    def pictures(self) -> dict:
        return {cid: d.get("pictures") or [] for cid, d in self.sheets().items() if d.get("pictures")}

    # --- the interfaces ---
    def provides(self) -> list[Interface]:
        return [
            Interface("characters.cast", self.cast_short,
                      "() -> {characters: [{id, name, role, importance, logline, color, tags, in_world, in_game, steps}]}: "
                      "every character (the player first) with the short part of their sheet."),
            Interface("characters.pictures", self.pictures,
                      "() -> {id: [{file, caption}]}: the pictures on each character's sheet (designs, portraits)."),
            Interface("characters.rename_person", self.rename_person,
                      "(old id, new id) -> {sheets}: a character's id changed in the world; their sheet and the relations "
                      "naming them follow."),
        ]

    # --- tools for AI agents ---
    SHEET_FIELDS = (*TEXT, *LISTS, "arc", "relations", "topics")

    def check_fields(self, cid: str, f: dict) -> None:
        """A sheet's fields from a tool, checked: wrong values are refused with the reason, not kept or changed."""
        bad = [k for k in f if k not in self.SHEET_FIELDS]
        if bad:
            raise ValueError(f"Unknown fields {', '.join(bad)}: a sheet has {', '.join(self.SHEET_FIELDS)}.")
        for k in TEXT:
            if k in f and not isinstance(f[k], str):
                raise ValueError(f"{k} is text.")
            if k in f and len(f[k]) > 8000:
                raise ValueError(f"{k} can be up to 8000 characters.")
        if f.get("importance") and f["importance"] not in IMPORTANCE:
            raise ValueError(f"importance is {', '.join(IMPORTANCE)} or \"\".")
        if "status" in f and f["status"] not in STATUSES:
            raise ValueError(f"status is {', '.join(STATUSES)} (Idea, Written, In game).")
        if f.get("color") and not COLOR_RE.match(f["color"]):
            raise ValueError(f"color is a colour like #a0522d, not {f['color']!r}.")
        for k in LISTS:
            if k in f:
                v = f[k]
                if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() and len(x) <= 200 for x in v) or len(v) > 40:
                    raise ValueError(f"{k} is a list of up to 40 short texts.")
                if k == "palette" and not all(COLOR_RE.match(x) for x in v):
                    raise ValueError(f"palette is a list of colours like #a0522d (not {', '.join(x for x in v if not COLOR_RE.match(x))}).")
        w = self._world() or {}
        acts = [x for x, _ in w.get("acts") or []]
        who = {c for c, _ in w.get("people") or []} | set(self.sheets()) | {PLAYER}
        if "arc" in f:
            if not isinstance(f["arc"], dict) or not all(isinstance(t, str) for t in f["arc"].values()):
                raise ValueError("arc is {act id: text}.")
            missing = [a for a in f["arc"] if acts and str(a) not in acts]
            if missing:
                raise ValueError(f"arc: the world has no act {', '.join(map(str, missing))} (its acts: {', '.join(acts)}).")
        if "relations" in f:
            rel = f["relations"]
            if not isinstance(rel, list) or not all(isinstance(r, dict) for r in rel):
                raise ValueError("relations is a list: [{to, kind, note, acts}].")
            for r in rel:
                extra = [k for k in r if k not in ("to", "kind", "note", "acts")]
                if extra:
                    raise ValueError(f"A relation has to, kind, note and acts, not {', '.join(extra)}.")
                if r.get("to") == cid:
                    raise ValueError("A relation is with someone else (to is this character).")
                if r.get("to") not in who:
                    raise ValueError(f"No character {r.get('to')!r} to have a relation with (cast_list lists them).")
                for k in ("kind", "note"):
                    if k in r and not isinstance(r[k], str):
                        raise ValueError(f"A relation's {k} is text.")
                ra = r.get("acts", [])
                if not isinstance(ra, list) or any(acts and str(a) not in acts for a in ra):
                    raise ValueError(f"A relation's acts are acts of the world ({', '.join(acts)}).")
        if "topics" in f:
            if not isinstance(f["topics"], list) or not all(isinstance(t, dict) and set(t) <= {"text", "notes"} for t in f["topics"]):
                raise ValueError("topics is a list: [{text, notes}].")

    def _t_cast(self, a: dict) -> dict:
        cs = self.cast_short()["characters"]
        q = str(a.get("query") or "").lower()
        if q:
            cs = [c for c in cs if q in c["id"] or q in c["name"].lower() or q in (c["role"] or "").lower()]
        if a.get("act"):
            cs = [c for c in cs if str(a["act"]) in [str(x) for x in c["acts"]]]
        total = len(cs)
        limit = max(1, min(1000, int(a.get("limit") or 200)))
        offset = max(0, int(a.get("offset") or 0))
        cs = cs[offset:offset + limit]
        if a.get("compact"):
            cs = [{k: c[k] for k in ("id", "name", "role", "importance", "status", "in_world", "in_game", "steps")} for c in cs]
        return {"characters": cs, "total": total, **({"next_offset": offset + limit} if offset + limit < total else {})}

    def _t_get(self, a: dict) -> dict:
        c = next((c for c in self.cast()["characters"] if c["id"] == a["id"]), None)
        if c is None:
            raise ValueError(f"No character {a['id']} (cast_list lists them).")
        return c

    def _t_new(self, a: dict) -> dict:
        fields = dict(a.get("fields") or {})
        self.check_fields(a.get("id") or "", {k: v for k, v in fields.items() if k != "name"})
        same = [c["id"] for c in self.cast()["characters"] if c["name"].lower() == " ".join(str(a["name"]).split()).lower()]
        cid = self.new_character(a["name"], a.get("id") or "")
        if fields:
            self._t_update({"id": cid, "fields": fields})
        out = {"id": cid, "sheet": self.sheet(cid)}
        if same:
            out["note"] = f"{', '.join(same)} {'have' if len(same) > 1 else 'has'} the same name: names may repeat, ids don't."
        return out

    def _t_change_id(self, a: dict) -> dict:
        from plastico import store
        store.check_id(a["new_id"], "character")
        if a["id"] not in {c["id"] for c in self.cast()["characters"]}:
            raise ValueError(f"No character {a['id']} (cast_list lists them).")
        return self.change_id(a["id"], a["new_id"])

    def trash(self) -> list[dict]:
        out = []
        t = self.ctx.data_dir / ".trash"
        for d in sorted(t.iterdir(), reverse=True) if t.is_dir() else []:
            for f in sorted(d.glob("*.json")):
                sh = self._read(f) or {}
                out.append({"id": f.stem, "name": sh.get("name", ""), "deleted": d.name, "here": self._file(f.stem).exists()})
        return out

    def _t_restore(self, a: dict) -> dict:
        if not a.get("id"):
            return {"trash": self.trash()}
        hit = next((x for x in self.trash() if x["id"] == a["id"] and (not a.get("deleted") or x["deleted"] == a["deleted"])), None)
        if hit is None:
            raise ValueError(f"No sheet {a['id']} in the trash (character_restore with no id lists it).")
        if hit["here"]:
            raise ValueError(f"There is a character {a['id']} already: change their id first, then restore.")
        src = self.ctx.data_dir / ".trash" / hit["deleted"]
        d = self._read(src / f"{a['id']}.json") or {}
        shutil.move(str(src / f"{a['id']}.json"), str(self._file(a["id"])))
        for p in d.get("pictures") or []:
            pf = src / str(p.get("file", ""))
            if isinstance(p, dict) and FILE_RE.match(str(p.get("file", ""))) and pf.exists():
                self.files_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(pf), str(self.files_dir / pf.name))
        out = {"restored": a["id"], "name": hit["name"]}
        if self._world() is not None and a["id"] not in {c for c, _ in self._world().get("people") or []}:
            new = self.adopt(a["id"], hit["name"])["id"]
            out["in_world"] = new
            out["note"] = "Back in the world's list; put them in scenes again (world_place_character)."
        self.ctx.core.settle(self.id, character=a["id"], restored=True)
        return out

    def _t_update(self, a: dict) -> dict:
        cid, fields = a["id"], dict(a.get("fields") or {})
        self.check_fields(cid, fields)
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
                  "them about. importance: " + "|".join(IMPORTANCE) + "; status: " + "|".join(STATUSES) + " (Idea, Written, "
                  "In game); color: #rrggbb. Everything is checked first: nothing is set if one field is wrong."}
        return titled([
            Tool("cast_list", "The cast (the player first): each character's id, name, role, importance, logline, tags, "
                 "status, the acts and charts they are in, whether the world and the game have them, and how many puzzle "
                 "steps they are in. Filter by query or act; compact: fewer fields; limit/offset for a big cast.",
                 schema({"query": S, "act": S, "compact": {"type": "boolean"}, "limit": {"type": "integer"}, "offset": {"type": "integer"}}),
                 self._t_cast, read_only=True),
            Tool("character_get", "One character in full: their sheet, where the world puts them in each act and state, "
                 "their puzzle steps and what they give, and what the linked game has for them (where its connector found them, "
                 "portraits, dialogues).",
                 schema({"id": S}, ("id",)), self._t_get, read_only=True),
            Tool("character_new", "A new character: in the world's list (so Plastico can place them) with a sheet, filled "
                 "with `fields` if given. Always a new one (names may repeat); id: the id to give them (refused if taken), "
                 "else made from the name.", schema({"name": S, "id": S, "fields": fields}, ("name",)), self._t_new),
            Tool("character_change_id", "Gives a character a new id, and every reference follows: the world (who is where), "
                 "puzzle steps, their sheet and the relations naming them.", schema({"id": S, "new_id": S}, ("id", "new_id")),
                 self._t_change_id),
            Tool("character_restore", "Puts a removed character's sheet (and pictures) back from the trash, and back in the "
                 "world's list. With no id: lists the trash.", schema({"id": S, "deleted": S}), self._t_restore),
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
            "character_remove": ("Took out a character", "id"), "relations_all": ("Read the relations", ""),
            "character_change_id": ("Changed a character's id", "id"), "character_restore": ("Restored a character", "id")})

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
        if len(rest) == 3 and rest[0] == "game" and method == "GET":    # a conversation figure from the game
            cid, name = rest[1], rest[2]
            godot = (self._world() or {}).get("godot", "")
            g = (self.ctx.optional("world.game_characters") or {}).get(cid) or {}
            if not godot or not ID_RE.match(cid) or not PORTRAIT_RE.match(name) or name not in (g.get("portraits") or []):
                return h._err(404, "no such picture")
            f = (Path(godot).expanduser() / str(g.get("portrait_dir", "")).removeprefix("res://") / name).resolve()
            if not f.is_relative_to(Path(godot).expanduser().resolve()) or not f.is_file():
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
        return with_suite_look(html)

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
