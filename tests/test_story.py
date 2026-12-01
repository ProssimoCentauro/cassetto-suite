"""The Story module: the game state registry, conversations, their checks, the links with the world, the puzzle
charts and the cast, and the whole-game simulation with its journeys."""
from __future__ import annotations

import json

import pytest


def _setup(core, home):
    """A pub and an alley in act 1 (day and night), and a cellar in act 2. The way pub → alley is locked by the
    cellar_key; Elda is in the pub at night, Grondo always. A chart: ask Elda, then the key, then the goal."""
    from plastico import store
    core.create_project(home / "p", "P")
    root = core.modules["plastico"].ctx.data_dir
    w = store.load("world", root)
    w["acts"] = [{"id": "1", "name": "Arrival"}, {"id": "2", "name": "Below"}]
    w["groups"] = [{"id": "time", "name": "Time", "acts": ["1"], "states": [{"id": "day", "name": "Day"}, {"id": "night", "name": "Night"}]}]
    w["scenes"] = [{"id": "pub", "name": "Pub", "act": "1", "people": {"night": ["elda"], "any": ["grondo"]}},
                   {"id": "alley", "name": "Alley", "act": "1"},
                   {"id": "cellar", "name": "Cellar", "act": "2"}]
    w["links"] = [{"id": "l1", "from": "pub", "to": "alley", "status": "idea", "lock": {"needs": "cellar_key", "type": "item"}},
                  {"id": "l2", "from": "alley", "to": "pub", "status": "idea", "lock": None},
                  {"id": "l3", "from": "alley", "to": "cellar", "status": "idea", "lock": {"needs": "door_open", "type": "flag"}}]
    w["people"] = [{"id": "elda", "name": "Elda, the vendor"}, {"id": "grondo", "name": "Grondo, pub owner"}]
    w["start"] = "pub"
    store.save(w, root=root)
    core.modules["puzzles"].write("c1", {"name": "The key", "act": 1, "nodes": [
        {"id": "a", "kind": "action", "title": "Ask Elda about the cellar", "scene": "pub", "who": "elda", "when": "night", "gid": ""},
        {"id": "b", "kind": "item", "title": "The cellar key", "scene": "pub", "who": "elda", "gid": "cellar_key"},
        {"id": "g", "kind": "goal", "title": "Into the alley", "scene": "alley", "gid": ""}],
        "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "g"}]})
    return core.modules["story"]


def _talk(story):
    """Elda's conversation: a greeting, a choice (ask about the cellar / leave), and the key given."""
    return story._t_conv_new({"name": "Elda at night", "act": "1", "scene": "pub", "when": "night", "who": ["elda"], "nodes": [
        {"id": "n1", "kind": "line", "who": "elda", "text": "Late for a stroll, isn’t it?", "next": "n2"},
        {"id": "n2", "kind": "choice", "options": [
            {"text": "What’s down in the cellar?", "next": "n3"},
            {"text": "Goodnight.", "next": "n9"}]},
        {"id": "n3", "kind": "line", "who": "elda", "text": "Take this, and don’t tell Grondo.", "do": "give(cellar_key); trust += 1", "next": "n9"},
        {"id": "n9", "kind": "end"}]})


def test_the_registry_says_who_sets_and_reads_each_id(core, home):
    story = _setup(core, home)
    r = story.registry()
    assert r["vars"] == []
    und = {u["id"]: u for u in r["undefined"]}
    assert und["cellar_key"]["kind"] == "item" and und["door_open"]["kind"] == "flag"
    assert [x["where"] for x in und["cellar_key"]["read_by"]] == ["lock"] and [x["where"] for x in und["cellar_key"]["set_by"]] == ["step"]
    out = story.adopt()
    assert {m["id"]: m["kind"] for m in out["made"]} == {"cellar_key": "item", "door_open": "flag"}
    story.define([{"id": "trust", "kind": "var", "type": "int"}])
    _talk(story)
    reg = {v["id"]: v for v in story.registry()["vars"]}
    assert [x["where"] for x in reg["cellar_key"]["set_by"]] == ["line", "step"]
    assert reg["trust"]["set_by"] and reg["trust"]["read_by"]       # trust += 1 reads it too
    checks = story.checks()
    heads = {(c["head"], c.get("var")) for c in checks}
    assert ("Never set", "door_open") in heads              # the cellar's lock: nothing sets it
    assert not any(c["level"] == "error" for c in checks), checks


def test_registry_entries_are_checked_not_guessed(core, home):
    story = _setup(core, home)
    for bad, msg in [({"id": "x", "kind": "thing"}, "kind is flag, item or var"),
                     ({"id": "x", "kind": "flag", "type": "int"}, "type can't be set"),
                     ({"id": "x", "kind": "var", "type": "enum"}, "lists its values"),
                     ({"id": "x", "kind": "var", "type": "int", "default": 1.5}, "whole number"),
                     ({"id": " x", "kind": "flag"}, "no spaces"), ({"id": "a`b", "kind": "flag"}, "no backticks"),
                     ({"id": "x", "kind": "item", "default": -1}, "fewer than 0"), ({"id": "x", "colour": "red"}, "Unknown fields")]:
        with pytest.raises(ValueError, match=msg):
            story.define([bad])
    assert story.registry_raw() == []           # all or nothing
    story.define([{"id": "ключ", "kind": "flag"}, {"id": "鍵 🔑", "kind": "item"}, {"id": "mood", "kind": "var", "type": "enum", "values": ["calm", "angry"]}])
    reg = {v["id"]: v for v in story.registry_raw()}
    assert reg["mood"]["default"] == "calm" and reg["鍵 🔑"]["default"] == 0 and reg["ключ"]["default"] is False


def test_conversations_are_checked_against_the_world_and_the_cast(core, home):
    story = _setup(core, home)
    story.adopt()
    story.define([{"id": "trust", "kind": "var", "type": "int"}])
    _talk(story)
    assert [c for c in story.checks(conv="elda_at_night") if c["level"] != "info"] == []
    # Grondo speaks at night: he is always in the pub, fine. Elda in the day isn't.
    story._t_conv_edit({"id": "elda_at_night", "when": "day"})
    nt = [c for c in story.checks(conv="elda_at_night") if c["head"] == "Not there then"]
    assert nt and nt[0]["who"] == "elda" and nt[0]["fix"] == {"action": "place", "who": "elda", "scene": "pub", "when": "day"}
    story._t_conv_edit({"id": "elda_at_night", "when": "night"})
    with pytest.raises(ValueError, match="isn't a node of this conversation"):
        story._t_conv_edit({"id": "elda_at_night", "nodes": [{"id": "n4", "text": "x", "next": "nowhere"}]})
    with pytest.raises(ValueError, match="isn't a character"):
        story._t_conv_edit({"id": "elda_at_night", "nodes": [{"id": "n4", "who": "bob", "text": "x"}]})
    story._t_conv_edit({"id": "elda_at_night", "nodes": [{"id": "n4", "who": "elda", "text": "Lost line", "if": "has(lamp)", "next": "n9"}]})
    heads = {c["head"] for c in story.checks(conv="elda_at_night")}
    assert {"Lines nothing leads to", "Condition with a mistake"} <= heads
    bad = next(c for c in story.checks(conv="elda_at_night") if c["head"] == "Condition with a mistake")
    assert bad["node"] == "n4" and "No item called lamp" in bad["text"] and bad["at"] == 4


def test_a_step_points_at_a_line_and_the_link_is_checked(core, home):
    story = _setup(core, home)
    _talk(story)
    pz = core.modules["puzzles"]
    pz._t_edit({"id": "c1", "steps": [{"id": "a", "talk": "elda_at_night.n3"}]})
    assert next(n for n in pz.charts()["charts"][0]["nodes"] if n["id"] == "a")["talk"] == "elda_at_night.n3"
    with pytest.raises(ValueError, match="isn't a conversation or a line"):
        pz._t_edit({"id": "c1", "steps": [{"id": "a", "talk": "elda_at_night.n77"}]})
    assert story.node_info("elda_at_night.n3")["who"] == "elda"
    story.remove_conversation("elda_at_night")
    assert any(c["head"] == "Step points at no conversation" for c in story.checks())


def test_renames_reach_every_module(core, home):
    story = _setup(core, home)
    story.adopt()
    story.define([{"id": "trust", "kind": "var", "type": "int"}])
    _talk(story)
    story._t_conv_edit({"id": "elda_at_night", "if": "visits(pub) > 0 and not has(cellar_key)"})
    out = story.rename_var("cellar_key", "Schlüssel 🔑")
    assert out["locks"] == 1 and out["steps"] == 1 and out["conversations"] == 1
    c = story.conversation("elda_at_night")
    assert c["if"] == "visits(pub) > 0 and not has(`Schlüssel 🔑`)"
    assert next(n for n in c["nodes"] if n["id"] == "n3")["do"].startswith("give(`Schlüssel 🔑`)")
    assert core.call("world.catalog")["locks"][0]["needs"] == "Schlüssel 🔑"
    assert any(n["gid"] == "Schlüssel 🔑" for n in core.call("puzzles.charts")["charts"][0]["nodes"])
    # a scene's new id, through Plastico's tool
    core.call_tool("world_change_scene_id", {"id": "pub", "new_id": "tavern"})
    c = story.conversation("elda_at_night")
    assert c["scene"] == "tavern" and c["if"].startswith("visits(tavern)")
    # a character's new id, through Characters
    core.modules["characters"].change_id("elda", "elda_v")
    c = story.conversation("elda_at_night")
    assert c["who"] == ["elda_v"] and {n["who"] for n in c["nodes"] if n["kind"] == "line"} == {"elda_v"}
    assert story.checks(conv="elda_at_night") == [] or all(i["level"] == "info" for i in story.checks(conv="elda_at_night"))


def test_agent_tools_validate_and_say_what_changed(core, home):
    story = _setup(core, home)
    names = {t.name for t in core.tools()}
    assert {"state_list", "state_define", "conversation_new", "conversation_edit", "story_check", "simulate", "journey_save", "game_dialogues", "dialogue_import"} <= names
    out = core.call_tool("conversation_new", {"name": "Grondo’s welcome", "scene": "pub", "act": "1", "nodes": [
        {"kind": "line", "who": "grondo", "text": "Welcome!", "next": "n2"}, {"id": "n2", "kind": "end"}]})
    assert out["id"] == "grondo_s_welcome" and out["made"] == ["n1", "n2"]
    with pytest.raises(ValueError, match="No scene"):
        core.call_tool("conversation_new", {"name": "x", "scene": "moon"})
    with pytest.raises(ValueError, match="Unknown argument"):
        core.call_tool("conversation_edit", {"id": "grondo_s_welcome", "colour": "red"})
    out = core.call_tool("conversation_edit", {"id": "grondo_s_welcome", "remove_nodes": ["n2"]})
    assert "1 link to the removed nodes went with them." in out["notes"]
    core.call_tool("conversation_delete", {"id": "grondo_s_welcome"})
    assert core.call_tool("conversation_restore", {})["trash"][0]["id"] == "grondo_s_welcome"
    core.call_tool("conversation_restore", {"id": "grondo_s_welcome"})
    assert story.conversation("grondo_s_welcome") is not None
    lst = core.call_tool("state_list", {})
    assert lst["vars"] == [] and {u["id"] for u in lst["undefined"]} == {"cellar_key", "door_open"}
    assert core.call("dialogue.lines", "grondo")["lines"] == 1


def test_the_simulation_plays_the_design_through(core, home):
    story = _setup(core, home)
    story.adopt()
    story.define([{"id": "trust", "kind": "var", "type": "int"}])
    _talk(story)
    core.modules["puzzles"]._t_edit({"id": "c1", "steps": [{"id": "a", "talk": "elda_at_night.n3"}]})
    from cassetto.modules.story_sim import Refused, World, run, step
    W = World(story)
    st = W.start()
    assert st["at"] == "pub" and st["states"] == {"time": "day"} and st["vals"]["cellar_key"] == 0
    with pytest.raises(Refused, match="locked: needs cellar_key"):
        step(W, st, {"do": "walk", "scene": "alley"})
    with pytest.raises(Refused, match="only in night"):
        step(W, st, {"do": "talk", "conv": "elda_at_night"})
    r = run(W, {}, [{"do": "set_state", "group": "time", "state": "night"}, {"do": "talk", "conv": "elda_at_night"},
                    {"do": "choose", "option": 0}, {"do": "walk", "scene": "alley"}])
    assert r["ok"], r
    evs = [e for x in r["trace"] for e in x["events"]]
    assert [e["text"] for e in evs if e["t"] == "line"] == ["Late for a stroll, isn’t it?", "Take this, and don’t tell Grondo."]
    assert {"t": "change", "id": "cellar_key", "before": 0, "after": 1} in evs
    done = [e["title"] for e in evs if e["t"] == "step"]
    assert done == ["Ask Elda about the cellar", "The cellar key"]     # played its line; the player has what it gives
    assert r["state"]["at"] == "alley" and r["state"]["vals"]["trust"] == 1
    # the goal has no game id and no line: the player does it by hand, where it happens
    st, ev = step(W, r["state"], {"do": "step", "chart": "c1", "step": "g"})
    assert ev[0]["goal"] is True and "c1:g" in st["done"]
    with pytest.raises(Refused, match="done already"):
        step(W, st, {"do": "step", "chart": "c1", "step": "g"})
    r2 = run(W, {}, [{"do": "set_state", "group": "time", "state": "night"}, {"do": "talk", "conv": "elda_at_night"},
                     {"do": "choose", "option": 1}, {"do": "walk", "scene": "alley"}])
    assert not r2["ok"] and r2["failed_at"] == 3 and "cellar_key" in r2["why"]


def test_a_journey_breaks_when_an_edit_breaks_the_design(core, home):
    story = _setup(core, home)
    story.adopt()
    story.define([{"id": "trust", "kind": "var", "type": "int"}])
    _talk(story)
    acts = [{"do": "set_state", "group": "time", "state": "night"}, {"do": "talk", "conv": "elda_at_night"},
            {"do": "choose", "option": 0}, {"do": "walk", "scene": "alley"}]
    out = core.call_tool("journey_save", {"name": "Key route", "actions": acts})
    assert out["id"] == "key_route" and out["expect"]["at"] == "alley"
    assert core.call_tool("journey_check", {})["broken"] == 0
    # Elda now gives nothing: the journey breaks, and the story's checks say where
    story._t_conv_edit({"id": "elda_at_night", "nodes": [{"id": "n3", "do": "trust += 1"}]})
    r = core.call_tool("journey_check", {})
    assert r["broken"] == 1 and "At action 4 (walk to alley)" in r["journeys"][0]["broken"]
    assert any(c["head"] == "Journey broken" for c in story.checks())
    with pytest.raises(ValueError, match="doesn't play to the end"):
        core.call_tool("journey_save", {"name": "Bad", "actions": acts})


def test_the_page_data_and_the_api(core, home):
    story = _setup(core, home)
    _talk(story)
    d = story.page_data()
    assert [c["id"] for c in d["conversations"]] == ["elda_at_night"]
    assert d["world"]["scenes"][0] == ["pub", "Pub", "1"] and d["ctx"]["groups"] == {"time": ["day", "night"]}
    assert any(c["id"] == "elda" for c in d["cast"])
    assert d["charts"][0]["steps"][0]["id"] == "a"
    assert json.dumps(d, ensure_ascii=False)        # JSON all the way


def test_story_works_without_a_world(core, home):
    """A project whose Plastico is missing: the registry and conversations still work, nothing is checked against
    a world that isn't there."""
    story = _setup(core, home)
    from cassetto.core.modules import MissingInterface
    real = core.call

    def no_world(name, *a, **k):
        if name.startswith("world.") or name.startswith("puzzles."):
            raise MissingInterface(name)
        return real(name, *a, **k)
    core.call = no_world
    try:
        story.define([{"id": "flag_a", "kind": "flag"}])
        _talk(story)
        assert story.registry()["vars"][0]["id"] == "flag_a"
        assert not [c for c in story.checks(conv="elda_at_night") if c["level"] == "error" and "scene" in c["text"].lower()]
    finally:
        core.call = real


def test_nodes_an_agent_gives_no_place_are_laid_out_left_to_right(core, home):
    """An agent's conversation has no x/y: its nodes go right of the node that leads to them, as the page reads it,
    never one on another. Nodes the page placed stay where they are."""
    story = _setup(core, home)
    _talk(story)
    c = story.conversation("elda_at_night")
    at = {n["id"]: (n["x"], n["y"]) for n in c["nodes"]}
    assert len(set(at.values())) == len(at)                              # no two cards in one place
    assert at["n1"][0] < at["n2"][0] < at["n3"][0] and at["n3"][0] <= at["n9"][0]
    assert at["n3"][1] != at["n9"][1]                                    # the choice's two options one under the other
    nodes = [dict(n) for n in c["nodes"]]
    nodes[0]["x"], nodes[0]["y"] = 500, 700
    nodes.append({"id": "n4", "kind": "line", "who": "elda", "text": "One more."})
    nodes[2]["next"] = "n4"
    d = story.write_conversation("elda_at_night", {**c, "nodes": nodes})
    at2 = {n["id"]: (n["x"], n["y"]) for n in d["nodes"]}
    assert at2["n1"] == (500, 700) and at2["n9"] == at["n9"]             # placed by hand: kept
    assert at2["n4"][0] > at2["n3"][0] and at2["n4"] not in [v for k, v in at2.items() if k != "n4"]


def test_a_step_is_linked_to_a_line_from_story_and_puzzle_charts_keeps_it(core, home):
    story = _setup(core, home)
    _talk(story)
    out = core.call("puzzles.set_step_talk", "c1", "a", "elda_at_night.n3", caller="story")
    assert out == {"chart": "c1", "step": "a", "talk": "elda_at_night.n3"}
    steps = {n["id"]: n for n in core.modules["puzzles"]._doc("c1")["nodes"]}
    assert steps["a"]["talk"] == "elda_at_night.n3"
    with pytest.raises(ValueError, match="No step zz"):
        core.call("puzzles.set_step_talk", "c1", "zz", "elda_at_night", caller="story")
    # playing the line now does the step
    from cassetto.modules.story_sim import World, run
    r = run(World(story), {"states": {"time": "night"}}, [{"do": "talk", "conv": "elda_at_night"}, {"do": "choose", "option": 0}])
    assert r["ok"] and "c1:a" in r["state"]["done"]


def test_a_deleted_conversation_comes_back_and_lines_are_counted_per_character(core, home):
    story = _setup(core, home)
    _talk(story)
    lines = story.lines_of("elda")
    assert lines["lines"] == 2 and [x["id"] for x in lines["conversations"]] == ["elda_at_night"]
    assert lines["sample"][0]["text"].startswith("Late for a stroll")
    story.remove_conversation("elda_at_night")
    assert story.conv_list() == []
    assert story._t_conv_restore({"id": "elda_at_night"})["restored"] == "elda_at_night"
    assert [c["id"] for c in story.conv_list()] == ["elda_at_night"]
    with pytest.raises(ValueError, match="already"):
        story.remove_conversation("elda_at_night")
        _talk(story)
        story._t_conv_restore({"id": "elda_at_night"})


def _game_with_dialogues(core, home):
    """A linked game with its framework's own dialogue file (the shopkeeper's) and two Yarn files that jump into each
    other, one of them using what Cassetto can't say."""
    from conftest import make_godot_game
    game = make_godot_game(home / "game")
    (game / "characters" / "shopkeeper" / "shopkeeper.json").write_text(json.dumps({
        "start": {"speaker": "shopkeeper", "text": "Hello.", "choices": [
            {"text": "What do you sell?", "goto": "sell"}, {"text": "The key?", "goto": "key", "if": "met"},
            {"text": "Leave.", "goto": "END"}]},
        "sell": {"speaker": "shopkeeper", "text": "Keys.", "set": ["met"], "goto": "start"},
        "key": {"text": "Give it.", "give": "key", "event": "ring_bell", "goto": "END"}}), encoding="utf-8")
    (game / "dialogue").mkdir()
    (game / "dialogue" / "night.yarn").write_text("""title: Night
---
<<declare $coins = 3>>
Shopkeeper: Closed!
<<if $coins gt 2 and visited("Shop")>>
    Shopkeeper: Fine, come in.
    <<jump Inside>>
<<endif>>
Stranger: Psst.
===
""", encoding="utf-8")
    (game / "dialogue" / "inside.yarn").write_text("title: Inside\n---\nShopkeeper: Quick.\n<<set $coins to $coins - 1>>\n===\n",
                                                   encoding="utf-8")
    (game / "scenes" / "shop" / "shop.gd").write_text('extends InteriorLocation\nconst TALK = "res://dialogue/night.yarn"\n',
                                                      encoding="utf-8")
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    core.modules["characters"].adopt("shopkeeper")
    return core.modules["story"], game


def test_the_game_s_dialogue_files_are_listed_and_imported(core, home):
    story, game = _game_with_dialogues(core, home)
    from cassetto.modules.story_import import game_dialogues, import_dialogues
    gd = game_dialogues(story)
    files = {f["file"]: f for f in gd["files"]}
    assert set(files) == {"characters/shopkeeper/shopkeeper.json", "dialogue/night.yarn", "dialogue/inside.yarn"}
    assert files["characters/shopkeeper/shopkeeper.json"]["format"] == "SceneRouter dialogue (JSON)"
    assert files["dialogue/night.yarn"]["scenes"] == ["shop"] and all(f["status"] == "new" for f in files.values())
    assert files["dialogue/night.yarn"]["problems"] == 1 and "visited" in files["dialogue/night.yarn"]["problem"][0]
    out = import_dialogues(story)
    assert {r["file"] for r in out["imported"]} == set(files) and not out["skipped"]
    ids = {r["file"]: r["id"] for r in out["imported"]}
    shop = story.conversation(ids["characters/shopkeeper/shopkeeper.json"])
    by = {n["id"]: n for n in shop["nodes"]}
    assert shop["status"] == "built" and shop["source"]["file"] == "characters/shopkeeper/shopkeeper.json"
    assert shop["source"]["laid"] is False                             # the page lays it out the first time it opens
    assert by["start"]["who"] == "shopkeeper" and by["key"]["who"] == "player" and by["key"]["do"] == "give(key)"
    assert "ring_bell" in by["key"]["notes"] and shop["who"] == ["shopkeeper"]
    night = story.conversation(ids["dialogue/night.yarn"])
    nb = {n["id"]: n for n in night["nodes"]}
    assert night["scene"] == "shop"                                    # the scene's script names the file
    # visited("Shop") isn't Cassetto's: the way keeps its words in the notes, the condition is said to be lost
    br = next(n for n in night["nodes"] if n["kind"] == "branch")
    assert br["options"][0]["if"] == "" and 'visited("Shop")' in br["notes"]
    assert any("visited" in p for r in out["imported"] for p in r["problems"])
    jump = next(n for n in night["nodes"] if n["kind"] == "jump")
    assert jump["to"] == f"{ids['dialogue/inside.yarn']}.inside"     # Yarn's titles are the whole game's
    assert any(n["who"] == "stranger" for n in nb.values()) and out["speakers_not_in_cast"] == {"Stranger": ["dialogue/night.yarn"]}
    reg = {v["id"]: v for v in story.registry_raw()}
    assert reg["met"]["kind"] == "flag" and reg["key"]["kind"] == "item"
    assert reg["coins"]["kind"] == "var" and reg["coins"]["type"] == "int" and reg["coins"]["default"] == 3
    # what was imported checks clean of expression mistakes
    assert not [c for c in story.checks() if c["head"] == "Condition with a mistake"], [c for c in story.checks() if c["level"] == "error"]
    # imported again: nothing happens without update; the list says it's there
    again = import_dialogues(story)
    assert not again["imported"] and len(again["skipped"]) == 3
    assert {f["status"] for f in game_dialogues(story)["files"]} == {"imported"}


def test_a_dialogue_file_changed_in_the_game_is_read_again_keeping_what_was_done_here(core, home):
    from cassetto.modules.story_import import game_dialogues, import_dialogues
    story, game = _game_with_dialogues(core, home)
    import_dialogues(story, ["characters/shopkeeper/shopkeeper.json"])
    cid = next(iter(story.conversations()))
    c = story.conversation(cid)
    c["name"] = "The shopkeeper, by day"
    next(n for n in c["nodes"] if n["id"] == "sell").update(x=999, y=-40)
    story.write_conversation(cid, c)
    assert story.conversation(cid)["source"]["laid"] is False         # not laid out on the page yet
    c["source"]["laid"] = True                                         # now it is
    story.write_conversation(cid, c)
    f = game / "characters" / "shopkeeper" / "shopkeeper.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["sell"]["text"] = "Keys, and locks."
    f.write_text(json.dumps(d), encoding="utf-8")
    st = next(x for x in game_dialogues(story)["files"] if x["file"] == "characters/shopkeeper/shopkeeper.json")
    assert st["status"] == "changed" and st["conversation"] == cid
    assert "changed in the game" in import_dialogues(story, [st["file"]])["skipped"][0]["why"]
    out = import_dialogues(story, [st["file"]], update=True)
    assert [r["id"] for r in out["updated"]] == [cid]
    c = story.conversation(cid)
    sell = next(n for n in c["nodes"] if n["id"] == "sell")
    assert sell["text"] == "Keys, and locks." and (sell["x"], sell["y"]) == (999, -40) and c["name"] == "The shopkeeper, by day"
    assert c["source"]["laid"] is True                                 # every node kept its place: nothing to lay out
    d["bye"] = {"speaker": "shopkeeper", "text": "Bye."}
    d["sell"]["goto"] = "bye"
    f.write_text(json.dumps(d), encoding="utf-8")
    import_dialogues(story, [st["file"]], update=True)
    assert story.conversation(cid)["source"]["laid"] is False         # a new node: laid out again on the page
    d["bye"]["text"] = "Goodbye."
    f.write_text(json.dumps(d), encoding="utf-8")
    import_dialogues(story, [st["file"]], update=True)
    assert story.conversation(cid)["source"]["laid"] is False         # read again before it was laid out: still the guess
    assert any(t["id"] == cid for t in story.trash())                  # the one before is in the trash
    with pytest.raises(ValueError, match="nope.yarn"):
        import_dialogues(story, ["nope.yarn"])


def test_a_jump_waiting_for_a_file_is_joined_when_that_file_comes_in(core, home):
    from cassetto.modules.story_import import import_dialogues
    story, game = _game_with_dialogues(core, home)
    out = import_dialogues(story, ["dialogue/night.yarn"])
    assert any("Inside" in p for p in out["imported"][0]["problems"])
    jump = next(n for n in story.conversation("night")["nodes"] if n["kind"] == "jump")
    assert jump["to"] == "" and "Inside" in jump["notes"]
    assert story.conversation("night")["source"]["waiting"] == {jump["id"]: "Inside"}
    out = import_dialogues(story, ["dialogue/inside.yarn"])
    assert out["jumps_joined"] == [{"conversation": "night", "node": jump["id"], "to": "inside.inside"}]
    night = story.conversation("night")
    assert next(n for n in night["nodes"] if n["id"] == jump["id"])["to"] == "inside.inside" and night["source"]["waiting"] == {}
    assert not [c for c in story.checks(conv="night") if c["head"] == "Jump to nothing"]


def test_a_speaker_the_game_has_but_the_world_doesn_t_list_yet_is_in_the_cast(core, home):
    """Regression: the check knew only the world's people, while the speaker picker (and the import) offer the whole
    cast Characters has: someone only the game has was flagged as not in the cast."""
    from cassetto.modules.story_import import import_dialogues
    story, game = _game_with_dialogues(core, home)
    import_dialogues(story, ["characters/shopkeeper/shopkeeper.json"])
    from plastico import store
    root = core.modules["plastico"].ctx.data_dir
    w = store.load("world", root)
    w["people"] = []                                # the world forgets them; the game still has them
    store.save(w, root=root)
    assert not [c for c in story.checks(conv="shopkeeper") if c["head"] == "Speaker not in the cast"]
    story._t_conv_edit({"id": "shopkeeper", "nodes": [{"id": "start", "who": "shopkeeper"}]})     # the game's: fine
    c = story.conversation("shopkeeper")
    c["nodes"][0]["who"] = "nobody_at_all"
    story.write_conversation("shopkeeper", c)
    assert [c for c in story.checks(conv="shopkeeper") if c["head"] == "Speaker not in the cast"]
    with pytest.raises(ValueError, match="isn't a character of the cast"):
        story._t_conv_edit({"id": "shopkeeper", "nodes": [{"id": "start", "who": "nobody_at_all"}]})


def test_without_a_linked_game_the_import_says_so(core, home):
    from cassetto.modules.story_import import game_dialogues, import_dialogues
    story = _setup(core, home)
    gd = game_dialogues(story)
    assert gd["files"] == [] and "isn't linked" in gd["error"]
    with pytest.raises(ValueError, match="isn't linked"):
        import_dialogues(story)


def test_a_branch_takes_the_first_way_that_holds(core, home):
    story = _setup(core, home)
    story.define([{"id": "gold", "kind": "var", "type": "int", "default": 5}])
    story._t_conv_new({"name": "Gate", "nodes": [
        {"id": "b", "kind": "branch", "options": [{"text": "", "if": "gold > 9", "next": "rich"},
                                                  {"text": "", "if": "gold > 3", "next": "ok"}], "next": "poor"},
        {"id": "rich", "kind": "line", "text": "Rich.", "next": "e"}, {"id": "ok", "kind": "line", "text": "Fine.", "next": "e"},
        {"id": "poor", "kind": "line", "text": "Poor.", "next": "e"}, {"id": "e", "kind": "end"}], "start": "b"})
    from cassetto.modules.story_sim import World
    w = World(story)
    st, ev = w.start(), []
    w.play(st, ev, "gate", "b")
    assert [e["text"] for e in ev if e.get("t") == "line"] == ["Fine."]
    c = story.conversation("gate")
    assert next(n for n in c["nodes"] if n["id"] == "b")["options"][0]["do"] == ""
    # regression: an agent's edit to a branch that doesn't send its ways keeps them
    story._t_conv_edit({"id": "gate", "nodes": [{"id": "b", "if": "gold > 0"}]})
    assert len(next(n for n in story.conversation("gate")["nodes"] if n["id"] == "b")["options"]) == 2
    assert not [x for x in story.checks(conv="gate") if x["level"] == "error"]


def test_cards_an_agent_adds_without_a_place_cover_no_other_card(core, home):
    """place_nodes: a node that comes without x/y goes under the one leading to it, moved right past any card there
    (an end reached from two lines landed on a sibling's card)."""
    story = _setup(core, home)
    _talk(story)
    c = story.conversation("elda_at_night")
    tall = lambda n: 150 if n["kind"] == "line" else 70 + 32 * len(n["options"]) if n["kind"] in ("choice", "branch") else 80  # noqa: E731
    ns = c["nodes"]
    hit = [(a["id"], b["id"]) for i, a in enumerate(ns) for b in ns[i + 1:]
           if abs(a["x"] - b["x"]) < 230 and a["y"] < b["y"] + tall(b) and b["y"] < a["y"] + tall(a)]
    assert not hit, (hit, [(n["id"], n["x"], n["y"]) for n in ns])


def test_a_line_that_gives_a_lock_s_key_answers_where_is_the_key(core, home):
    """Plastico's "Where is the key?" counts a conversation that gives the key (state.givers): set in a scene, the key
    is there (and the other lock checks see it); set nowhere in particular, it is still given."""
    story = _setup(core, home)
    plastico = core.modules["plastico"]

    def where():
        return [i for i in plastico.checks() if i["head"] == "Where is the key?" and "door_open" in i["text"]]
    assert where()                                  # the alley → cellar lock: nothing gives door_open yet
    story._t_conv_new({"name": "Grondo", "scene": "alley", "act": "1", "nodes": [
        {"id": "n1", "kind": "line", "who": "grondo", "text": "Open it.", "do": "set(door_open)", "next": "e"},
        {"id": "e", "kind": "end"}]})
    assert story.givers()["door_open"] == [{"conv": "grondo", "name": "Grondo", "node": "n1", "scene": "alley"}]
    assert not where()
    story._t_conv_edit({"id": "grondo", "scene": "", "act": ""})
    assert not where()                              # anywhere: still given
    # setting it false, or taking it, gives nothing
    story._t_conv_edit({"id": "grondo", "nodes": [{"id": "n1", "do": "door_open = false; take(cellar_key)"}]})
    assert where() and "door_open" not in story.givers() and "cellar_key" not in story.givers()


def test_the_agent_s_core_tools_know_story(core, home):
    """cassetto_show opens a conversation, a node in it or an id of the game state (checked first); cassetto_search
    finds conversations, their lines and options, and the game state's ids; the context names the conversation."""
    from cassetto.core.agent.session import MODULE_NAMES
    from cassetto.core.tools import core_tools
    story = _setup(core, home)
    _talk(story)
    story.define([{"id": "met_elda", "kind": "flag", "name": "Elda knows the player"}])
    core.extra_tools = core_tools(core)
    shown = core.call_tool("cassetto_show", {"module": "story", "conversation": "elda_at_night", "node": "n2"})
    assert shown["target"] == {"conversation": "elda_at_night", "node": "n2"}
    assert core.call_tool("cassetto_show", {"module": "story", "var": "met_elda"})["target"] == {"var": "met_elda"}
    for bad, msg in (({"conversation": "nope"}, "No conversation nope"), ({"conversation": "elda_at_night", "node": "zz"}, "No node zz"),
                     ({"node": "n2"}, "give conversation too"), ({"var": "nope"}, "No nope in the game state")):
        with pytest.raises(ValueError, match=msg):
            core.call_tool("cassetto_show", {"module": "story", **bad})
    with pytest.raises(ValueError, match="Story's"):
        core.call_tool("cassetto_show", {"module": "plastico", "conversation": "elda_at_night"})
    hits = core.call_tool("cassetto_search", {"query": "stroll"})["hits"]
    assert any(h["kind"] == "line" and h["conversation"] == "elda_at_night" for h in hits)
    assert any(h["kind"] == "conversation" for h in core.call_tool("cassetto_search", {"query": "elda night"})["hits"])
    assert any(h["kind"] == "game state" and h["var"] == "met_elda" for h in core.call_tool("cassetto_search", {"query": "knows"})["hits"])
    assert MODULE_NAMES["story"] == "Story"


def test_auto_arrange_is_kept_per_conversation_and_checked(core, home):
    """Auto-arrange (the page lays the conversation out after every change) is a conversation's own: on for new and
    imported ones, off for one that never said (its cards stay where they were put), and only true or false."""
    story = _setup(core, home)
    made = core.call_tool("conversation_new", {"name": "Quick chat", "nodes": [{"id": "a", "kind": "end"}]})
    assert story.conversation(made["id"])["auto"] is True
    old = story.write_conversation("old_one", {"name": "Old one", "nodes": [{"id": "a", "kind": "end", "x": 40, "y": 70}]})
    assert old["auto"] is False and old["nodes"][0]["x"] == 40           # placed by hand before: stays so
    core.call_tool("conversation_edit", {"id": made["id"], "auto": False})
    assert story.conversation(made["id"])["auto"] is False
    with pytest.raises(ValueError, match="auto"):
        core.call_tool("conversation_edit", {"id": made["id"], "auto": "yes"})
    assert story.conversation(made["id"])["auto"] is False


def test_imported_conversations_are_auto_arranged_and_reading_again_keeps_the_choice(core, home):
    from cassetto.modules.story_import import import_dialogues
    story, game = _game_with_dialogues(core, home)
    import_dialogues(story)
    assert story.conversation("night")["auto"] is True
    core.call_tool("conversation_edit", {"id": "night", "auto": False})
    (game / "dialogue" / "night.yarn").write_text((game / "dialogue" / "night.yarn").read_text(encoding="utf-8") + "\n",
                                                  encoding="utf-8")
    import_dialogues(story, update=True)
    assert story.conversation("night")["auto"] is False                  # the person's choice, not the import's
