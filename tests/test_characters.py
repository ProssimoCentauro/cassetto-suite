"""The Characters module: the cast is the world's people plus the player, each with a sheet of their own, and
what Plastico, Puzzle Charts and the Godot game say about them. Ids and names stay the world's: changing them
here reaches every module."""
from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest

from conftest import make_godot_game


def _world(core):
    return json.loads((core.project.path / "plastico" / "world.json").read_text(encoding="utf-8"))


def _setup(core, home):
    """A pub and an alley in act 1 (morning and night), Elda and Grondo, and a chart with their steps."""
    from plastico import store
    core.create_project(home / "p", "P")
    root = core.modules["plastico"].ctx.data_dir
    w = store.load("world", root)
    w["groups"] = [{"id": "time", "name": "Time", "acts": ["1"], "states": [{"id": "morning", "name": "Morning"}, {"id": "night", "name": "Night"}]}]
    w["scenes"] = [{"id": "pub", "name": "Pub", "act": "1", "people": {"night": ["elda"], "any": ["grondo"]}},
                   {"id": "alley", "name": "Alley", "act": "1"}]
    w["people"] = [{"id": "elda", "name": "Elda, the vendor"}, {"id": "grondo", "name": "Grondo, pub owner"}]
    store.save(w, root=root)
    core.modules["puzzles"].write("c1", {"name": "Act 1", "act": 1, "nodes": [
        {"id": "a", "kind": "action", "title": "Ask Elda about the man", "scene": "pub", "who": "elda", "when": "night"},
        {"id": "b", "kind": "item", "title": "The newspaper", "scene": "pub", "who": "elda", "when": "morning"},
        {"id": "c", "kind": "action", "title": "Show Grondo what Elda wrote", "scene": "pub", "who": "grondo", "when": ""},
        {"id": "g", "kind": "subgoal", "title": "Know where the man went", "scene": "", "who": "", "when": ""},
        {"id": "z", "kind": "action", "title": "Walk", "scene": "", "who": "player", "when": ""}],
        "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "g"}, {"from": "c", "to": "g"}]})
    return core.modules["characters"]


def test_the_cast_is_the_world_s_people_and_the_player_with_what_the_others_say(core, home):
    ch = _setup(core, home)
    cast = ch.cast()
    assert [c["id"] for c in cast["characters"]] == ["player", "elda", "grondo"]
    elda = next(c for c in cast["characters"] if c["id"] == "elda")
    assert elda["in_world"] and elda["sheet"] is None and elda["written"] == 0
    assert elda["where"] == {"1": {"night": ["pub"]}}
    assert elda["acts"] == ["1"] and elda["charts"] == ["c1"] and elda["scenes"] == ["pub"]
    assert [s["title"] for s in elda["steps"]] == ["Ask Elda about the man", "The newspaper"]
    assert elda["gives"] == ["The newspaper"]
    asked, paper = elda["steps"]
    assert asked["leads_to"] == ["Know where the man went"] and asked["not_there"] is False
    assert paper["not_there"] is True               # in the pub only at night, and the paper is in the morning
    assert [m["step"] for m in elda["mentions"]] == ["c"]   # Grondo's step names her
    grondo = next(c for c in cast["characters"] if c["id"] == "grondo")
    assert grondo["where"] == {"1": {"morning": ["pub"], "night": ["pub"]}} and grondo["steps"][0]["not_there"] is False
    player = cast["characters"][0]
    assert player["player"] and [s["step"] for s in player["steps"]] == ["z"] and player["where"] == {}
    assert cast["acts"] == [["1", ""]] and ["pub", "Pub", "1"] in cast["scenes"]
    # the other modules get the short part (the shell's tree)
    short = core.call("characters.cast")["characters"]
    assert [(c["id"], c["steps"]) for c in short] == [("player", 1), ("elda", 2), ("grondo", 1)]


def test_a_sheet_keeps_only_what_it_knows(core, home):
    ch = _setup(core, home)
    d = ch.write("elda", {"role": "Informant", "tags": ["Town", "", 3], "arc": {"1": "Sells news", "2": "  "},
                         "relations": [{"to": "grondo", "kind": "friend of", "note": "old"}, {"kind": "no one"}],
                         "pictures": [{"file": "../../etc/passwd"}, {"file": "elda-0123abcd.png", "caption": "Pose"}],
                         "evil": "<script>", "v": 99})
    assert d["v"] == 1 and "evil" not in d and d["tags"] == ["Town"] and d["arc"] == {"1": "Sells news"}
    assert d["relations"] == [{"to": "grondo", "kind": "friend of", "note": "old"}]
    assert d["pictures"] == [{"file": "elda-0123abcd.png", "caption": "Pose"}]
    assert ch.sheet("elda")["role"] == "Informant" and ch.cast()["characters"][1]["written"] > 0
    with pytest.raises(ValueError):
        ch.write("../x", {})
    # a sheet from a newer Cassetto, or a damaged one, is left alone and reported
    (ch.sheets_dir / "zed.json").write_text('{"v": 9}', encoding="utf-8")
    (ch.sheets_dir / "bad.json").write_text("{nope", encoding="utf-8")
    assert set(ch.sheets()) == {"elda"} and len(ch.problems()) == 2


def test_a_relation_may_hold_only_in_some_acts(core, home):
    """A rival in act 1 can be an ally by act 3: a relation keeps the acts it holds in, once each, and none means
    the whole story (no "acts" key at all)."""
    ch = _setup(core, home)
    d = ch.write("elda", {"relations": [{"to": "grondo", "kind": "rival of", "acts": ["1", 1, "", True, None, {"x": 1}]},
                                        {"to": "grondo", "kind": "ally of", "acts": ["3"]},
                                        {"to": "player", "kind": "owes", "acts": "2"}]})
    assert d["relations"] == [{"to": "grondo", "kind": "rival of", "note": "", "acts": ["1"]},
                              {"to": "grondo", "kind": "ally of", "note": "", "acts": ["3"]},
                              {"to": "player", "kind": "owes", "note": ""}]


def test_new_character_joins_the_world_with_an_empty_sheet(core, home):
    ch = _setup(core, home)
    cid = ch.new_character("Ezio, at the coffee shop")
    assert cid == "ezio_at_the_coffee_shop" or cid.startswith("ezio")
    assert {"id": cid, "name": "Ezio, at the coffee shop"} in _world(core)["people"]
    assert ch.sheet(cid)["status"] == "idea"
    assert ch.set_name(cid, "Ezio, the barista") == {"id": cid, "name": "Ezio, the barista"}
    assert {"id": cid, "name": "Ezio, the barista"} in _world(core)["people"]
    with pytest.raises(ValueError):
        ch.new_character("  ")


def test_a_new_id_reaches_the_world_the_steps_the_sheet_and_the_relations(core, home):
    ch = _setup(core, home)
    ch.write("elda", {"role": "Informant"})
    ch.write("grondo", {"relations": [{"to": "elda", "kind": "friend of"}]})
    with pytest.raises(ValueError, match="can't be a character's id"):     # refused, not tidied into another id
        ch.change_id("elda", "Elda Vendor")
    r = ch.change_id("elda", "elda_vendor")
    assert r == {"id": "elda_vendor", "steps": 2, "charts": 1}
    w = _world(core)
    assert {"id": "elda_vendor", "name": "Elda, the vendor"} in w["people"]
    assert next(s for s in w["scenes"] if s["id"] == "pub")["people"]["night"] == ["elda_vendor"]
    chart = json.loads((core.project.path / "puzzles" / "charts" / "c1.json").read_text(encoding="utf-8"))
    assert [n["who"] for n in chart["nodes"][:2]] == ["elda_vendor", "elda_vendor"]
    assert ch.sheet("elda") is None and ch.sheet("elda_vendor")["role"] == "Informant"
    assert ch.sheet("grondo")["relations"][0]["to"] == "elda_vendor"
    assert not core.call("puzzles.references")["missing_people"]
    with pytest.raises(ValueError, match="already"):
        ch.change_id("elda_vendor", "grondo")
    with pytest.raises(ValueError, match="player"):
        ch.change_id("player", "hero")


def test_plastico_world_settings_renames_reach_the_steps_and_sheets(core, home):
    """Plastico's page changes an id in its World settings, then asks the others to follow."""
    ch = _setup(core, home)
    ch.write("grondo", {"role": "Ally"})
    core.call("world.change_person_id", "grondo", "grondo_2")
    assert core.call("puzzles.rename_person", "grondo", "grondo_2") == {"steps": 1, "charts": 1}
    assert core.call("characters.rename_person", "grondo", "grondo_2") == {"sheets": 1}
    assert ch.sheet("grondo_2")["role"] == "Ally"
    assert next(c for c in ch.cast()["characters"] if c["id"] == "grondo_2")["steps"][0]["step"] == "c"


def test_removing_a_character_takes_them_out_of_the_world_and_trashes_the_sheet(core, home):
    ch = _setup(core, home)
    ch.write("elda", {"notes": "keep me"})
    r = ch.remove("elda")
    assert r == {"removed": True, "steps": 2}
    w = _world(core)
    assert all(p["id"] != "elda" for p in w["people"])
    assert next(s for s in w["scenes"] if s["id"] == "pub")["people"]["night"] == []
    assert ch.sheet("elda") is None and list((ch.ctx.data_dir / ".trash").rglob("elda.json"))
    # the steps still name her: a broken link, never rewritten away
    assert {m["who"] for m in core.call("puzzles.references")["missing_people"]} == {"elda"}
    with pytest.raises(ValueError):
        ch.remove("player")


def test_a_sheet_without_a_world_entry_is_adopted_with_its_id(core, home):
    ch = _setup(core, home)
    ch.write("shira", {"name": "Shira, Cucio's cat", "role": "Pet"})
    shira = next(c for c in ch.cast()["characters"] if c["id"] == "shira")
    assert not shira["in_world"] and shira["name"] == "Shira, Cucio's cat"
    assert ch.adopt("shira") == {"id": "shira", "name": "Shira, Cucio's cat"}
    assert {"id": "shira", "name": "Shira, Cucio's cat"} in _world(core)["people"]
    assert next(c for c in ch.cast()["characters"] if c["id"] == "shira")["in_world"]


def test_the_game_s_figures_and_conversations_are_read(core, home):
    game = make_godot_game(home / "game")
    d = game / "characters" / "shopkeeper"
    (d / "portrait_talk_0.png").write_bytes(b"x")
    (d / "portrait_idle.png").write_bytes(b"x")
    (d / "shopkeeper.json").write_text(json.dumps({
        "start": {"speaker": "shopkeeper", "text": "Hello.", "choices": [
            {"text": "What do you sell?", "goto": "sell"}, {"text": "The key?", "goto": "key", "if": "met"},
            {"text": "Leave.", "goto": "END"}]},
        "sell": {"speaker": "shopkeeper", "text": "Keys.", "set": ["met", "asked"], "goto": "start"},
        "key": {"speaker": "player", "text": "Give.", "give": "key", "goto": "END"}}), encoding="utf-8")
    (game / "characters" / "ghost").mkdir()
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    cast = core.modules["characters"].cast()
    shop = next(c for c in cast["characters"] if c["id"] == "shopkeeper")
    # the world doesn't list them yet (a project just linked to the game), but the game has them: in the cast
    assert not shop["in_world"] and shop["in_game"] and shop["portraits"] == ["portrait_idle.png", "portrait_talk_0.png"]
    dlg = shop["dialogues"][0]
    assert dlg["file"] == "shopkeeper.json" and dlg["lines"] == 2 and dlg["sample"] == ["Hello.", "Keys."]
    assert dlg["topics"] == [{"text": "What do you sell?", "if": []}, {"text": "The key?", "if": ["met"]}]
    assert dlg["sets"] == ["asked", "met"] and dlg["needs"] == ["met"] and dlg["gives"] == ["key"] and dlg["speakers"] == ["player"]
    # the game was read when the project opened: its scenes are in the world, and the shop has the shopkeeper
    assert shop["where"] == {"1": {"day": ["shop"], "night": ["shop"]}}
    assert any("characters/shopkeeper/" in f for f in shop["found_in_game"])
    ghost = next(c for c in cast["characters"] if c["id"] == "ghost")
    assert ghost["in_game"] and not ghost["in_world"] and not ghost["dialogues"]
    # adding them to the world keeps the game's id
    assert core.modules["characters"].adopt("shopkeeper")["id"] == "shopkeeper"
    assert {"id": "shopkeeper", "name": "Shopkeeper"} in _world(core)["people"]


def test_the_page_pictures_and_api_over_http(core, home):
    from PIL import Image

    from cassetto.core.server import serve_in_thread
    _setup(core, home)
    srv = serve_in_thread(core, 0)

    def call(method, path, body=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(f"{srv.url}{path}", method=method, data=data, headers={"Content-Type": ctype, "X-Cassetto": "1"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read(), r.headers.get("Content-Type")
        except urllib.error.HTTPError as e:
            return e.code, e.read(), ""
    try:
        st, html, _ = call("GET", "m/characters/")
        assert st == 200 and b"/shared/cassetto-bridge.js" in html and b'src="app.js"' in html
        st, body, _ = call("GET", "api/characters/cast")
        assert st == 200 and [c["id"] for c in json.loads(body)["characters"]] == ["player", "elda", "grondo"]
        # a picture with see-through parts stays a PNG, made smaller; anything else is refused
        img = Image.new("RGBA", (2400, 1200), (200, 10, 10, 128))
        buf = io.BytesIO(); img.save(buf, "PNG")
        st, body, _ = call("PUT", "api/characters/pictures/elda", raw=buf.getvalue(), ctype="image/png")
        name = json.loads(body)["file"]
        assert st == 200 and name.startswith("elda-") and name.endswith(".png")
        st, data, ct = call("GET", f"api/characters/files/{name}?w=200")
        assert st == 200 and ct == "image/png" and Image.open(io.BytesIO(data)).width == 200
        assert call("PUT", "api/characters/pictures/elda", raw=b"not a picture", ctype="image/png")[0] == 400
        assert call("GET", "api/characters/files/..%2Fsheets%2Felda.json")[0] == 404
        # the sheet saves, and the rename goes everywhere
        st, body, _ = call("PUT", "api/characters/sheets/elda", {"role": "Informant", "pictures": [{"file": name, "caption": ""}]})
        assert st == 200 and json.loads(body)["sheet"]["pictures"][0]["file"] == name
        st, body, _ = call("POST", "api/characters/rename", {"old": "elda", "new": "elda2"})
        assert st == 200 and json.loads(body)["id"] == "elda2"
        assert call("POST", "api/characters/rename", {"old": "elda2", "new": "grondo"})[0] == 400
        assert json.loads(call("POST", "api/characters/new", {"name": "Britta"})[1])["id"] == "britta"
        st, body, _ = call("GET", "api/characters/cast")
        assert [c["id"] for c in json.loads(body)["characters"]] == ["player", "elda2", "grondo", "britta"]
    finally:
        core.close_project()
        srv.shutdown()
        srv.server_close()


def test_the_tree_gets_what_it_groups_the_cast_by_the_areas_and_the_deadlocks(core, home):
    """The project tree has no Characters list or Plastico column beside it: it groups the cast itself (role,
    importance, act, chart, tag, status), lists the areas, and marks charts with steps that need each other."""
    from plastico import store
    ch = _setup(core, home)
    ch.write("elda", {"role": "Informant", "importance": "supporting", "status": "written", "tags": ["market"]})
    elda = next(c for c in core.call("characters.cast")["characters"] if c["id"] == "elda")
    assert (elda["role"], elda["importance"], elda["status"], elda["tags"]) == ("Informant", "supporting", "written", ["market"])
    assert elda["acts"] == ["1"] and elda["charts"] == ["c1"]
    assert next(c for c in core.call("characters.cast")["characters"] if c["id"] == "grondo")["status"] == "idea"

    root = core.modules["plastico"].ctx.data_dir
    w = store.load("world", root)
    w["areas"] = [{"id": "old_town", "name": "Old town", "color": 3}, {"id": "port", "name": "Port", "color": 1}]
    w["scenes"][0]["area"] = "old_town"
    store.save(w, root=root)
    cat = core.call("world.catalog")
    assert cat["areas"] == [{"id": "old_town", "name": "Old town", "color": 3, "scenes": 1}, {"id": "port", "name": "Port", "color": 1, "scenes": 0}]
    assert {q["id"]: q["area"] for q in cat["hierarchy"]} == {"pub": "old_town", "alley": ""}

    assert core.call("puzzles.charts")["charts"][0]["deadlocks"] == 0
    core.modules["puzzles"].write("c2", {"name": "Stuck", "act": 1, "nodes": [{"id": x, "kind": "action", "title": x} for x in "abcde"],
                                         "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"},        # one loop
                                                   {"from": "c", "to": "d"}, {"from": "d", "to": "e"}, {"from": "e", "to": "c"},   # another
                                                   {"from": "a", "to": "c"}]})
    stuck = next(c for c in core.call("puzzles.charts")["charts"] if c["id"] == "c2")
    assert stuck["deadlocks"] == 2
