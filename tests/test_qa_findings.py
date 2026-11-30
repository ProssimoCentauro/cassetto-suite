"""One regression test per finding of the black-box QA (the number is the finding's). Each runs against a temp
project (tests/conftest.py), never the person's own, and builds only into temp copies of small games."""
from __future__ import annotations

import json
import sys
import time

import pytest

from conftest import ROOT, make_godot_game

sys.path.insert(0, str(ROOT / "plastico" / "tests"))
from game_fixtures import CUSTOM_MAPPING, make_custom_framework, make_generic_3d  # noqa: E402


def T(core, _tool, **args):
    return core.call_tool(_tool, args)


@pytest.fixture(autouse=True)
def with_core_tools(core):
    from cassetto.core.tools import core_tools
    core.extra_tools = core_tools(core)       # as the app's server adds them


@pytest.fixture
def p(core, home):
    core.create_project(home / "p", "P", {})
    return core


@pytest.fixture
def linked(core, home):
    game = make_godot_game(home / "game")
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    core.game_dir = game
    return core


def world(core):
    return json.loads((core.project.path / "plastico" / "world.json").read_text(encoding="utf-8"))


def two_acts(core):
    T(core, "world_edit_part", part="act", id="2", fields={"name": "Two"})


# 1 -------------------------------------------------------------------------------------------------------------
def test_01_a_build_that_changes_nothing_is_not_recorded(tmp_path, monkeypatch):
    from plastico import apply
    monkeypatch.setattr(apply, "BACKUPS", tmp_path / "backups")
    game = tmp_path / "g"
    game.mkdir()
    (game / "a.txt").write_text("same", encoding="utf-8")
    bk = apply.Backup(game, "w")
    bk.touch(game / "a.txt")                        # touched, written back the same
    bk.touch(game / "never_made.txt")               # touched, then the build stopped before writing it
    assert bk.finish({"built": []}) is False
    assert apply.last_backup("w") is None and not (tmp_path / "backups" / "w").exists()
    bk = apply.Backup(game, "w")
    bk.touch(game / "a.txt")
    (game / "a.txt").write_text("changed", encoding="utf-8")
    assert bk.finish({"built": ["x"]}) is True and apply.last_backup("w")


# 2, 3 ----------------------------------------------------------------------------------------------------------
def test_03_locks_and_open_states_are_plan_only(linked):
    T(linked, "world_edit_part", part="group", id="weather", fields={"name": "Weather", "acts": ["1"]})
    T(linked, "world_edit_part", part="state", id="rain", fields={"group": "weather"})
    T(linked, "world_set_way", **{"from": "square", "to": "shop", "fields": {"lock": {"needs": "key", "type": "item"}, "open": ["rain"]}})
    T(linked, "world_set_scene", id="shop", fields={"open": ["rain"]})
    out = T(linked, "world_pending_build")
    assert all(c["op"] in ("create_scene", "add_exit", "remove_exit", "delete_scene", "manual") for c in out["changes"])
    kinds = {(x.get("kind") or x.get("what"), x.get("scene") or x.get("from")) for x in out["plan_only"]}
    assert len(out["plan_only"]) >= 3 and all(x.get("reason") for x in out["plan_only"]), kinds


# 4 -------------------------------------------------------------------------------------------------------------
def test_04_set_scene_makes_the_scene_with_the_id_given(p):
    out = T(p, "world_set_scene", id="tower_top", fields={"name": "Top of the tower"})
    assert out["scene"]["id"] == "tower_top" and out["scene"]["name"] == "Top of the tower"
    with pytest.raises(ValueError, match="can't be a scene's id"):
        T(p, "world_set_scene", id="Tower Top!", fields={"name": "X"})


# 5 -------------------------------------------------------------------------------------------------------------
def test_05_names_may_repeat_and_never_return_an_existing_one(p):
    a = T(p, "world_set_scene", fields={"name": "Hall"})["scene"]["id"]
    out = T(p, "world_set_scene", fields={"name": "hall"})
    assert a == "hall" and out["scene"]["id"] == "hall_2" and any("same name" in n for n in out["notes"])
    c1 = T(p, "character_new", name="Ada")["id"]
    c2 = T(p, "character_new", name="Ada")
    assert c1 == "ada" and c2["id"] == "ada_2" and "same name" in c2["note"]
    with pytest.raises(ValueError, match="already"):
        T(p, "character_new", name="Another", id="ada")


# 6 -------------------------------------------------------------------------------------------------------------
def test_06_ids_are_transliterated_and_a_fallback_is_said(p):
    assert T(p, "world_set_scene", fields={"name": "Caffè Città"})["scene"]["id"] == "caffe_citta"
    assert T(p, "world_set_scene", fields={"name": "Площадь"})["scene"]["id"] == "ploshchad"
    assert T(p, "world_set_scene", fields={"name": "Αγορά"})["scene"]["id"] == "agora"
    out = T(p, "world_set_scene", fields={"name": "広場 🌸"})
    assert out["scene"]["id"] == "scene_1" and out["scene"]["name"] == "広場 🌸" and any("scene_1" in n for n in out["notes"])
    assert T(p, "character_new", name="Žofie")["id"] == "zofie"


# 7 -------------------------------------------------------------------------------------------------------------
def test_07_changing_ids_carries_every_reference(p):
    two_acts(p)
    T(p, "world_add", scenes=[{"name": "Gate"}, {"name": "Yard"}, {"name": "Shed", "fields": {"parent": "yard"}}],
      ways=[{"from": "gate", "to": "yard", "fields": {"lock": {"needs": "key", "type": "item", "where": "shed"}}}, {"from": "yard", "to": "gate"}])
    T(p, "world_set_structure", start="yard", acts=[{"id": "1", "name": "", "start": "yard"}, {"id": "2", "name": "Two", "start": ""}])
    cid = T(p, "chart_new", name="Key", act=1)["id"]
    T(p, "chart_edit", id=cid, steps=[{"id": "s1", "title": "Find the key", "scene": "shed", "kind": "item", "gid": "key"}])
    out = T(p, "world_change_scene_id", id="shed", new_id="tool_shed")
    assert out["world"]["locks"] == 1 and out["steps"]["steps"] == 1
    out = T(p, "world_change_scene_id", id="yard", new_id="courtyard")
    assert out["world"] == {"ways": 2, "inside": 1, "starts": 2, "locks": 0}
    w = world(p)
    assert w["start"] == "courtyard" and next(s for s in w["scenes"] if s["id"] == "tool_shed")["parent"] == "courtyard"
    assert {(l["from"], l["to"], l["id"]) for l in w["links"]} == {("gate", "courtyard", "l_gate_courtyard"), ("courtyard", "gate", "l_courtyard_gate")}
    T(p, "character_new", name="Bo")
    T(p, "world_place_character", character="bo", scene="gate")
    assert T(p, "character_change_id", id="bo", new_id="bo_the_dog")["id"] == "bo_the_dog"
    assert next(s for s in world(p)["scenes"] if s["id"] == "gate")["people"] == {"any": ["bo_the_dog"]}


def test_07_a_scene_the_game_has_keeps_its_id(linked):
    with pytest.raises(ValueError, match="The game has shop"):
        T(linked, "world_change_scene_id", id="shop", new_id="store")


# 8 -------------------------------------------------------------------------------------------------------------
def test_08_names_have_a_length_limit(p):
    with pytest.raises(ValueError, match="up to 120"):
        T(p, "world_set_scene", fields={"name": "x" * 121})
    with pytest.raises(ValueError, match="up to 120"):
        T(p, "character_new", name="y" * 500)
    with pytest.raises(ValueError, match="needs a name"):
        T(p, "world_set_scene", fields={"name": "   "})


# 9 -------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fields,msg", [
    ({"kind": "cave"}, "kind is how"), ({"status": "done"}, "status is"), ({"w": 0}, "whole number"),
    ({"w": 2.5}, "whole number"), ({"x": float("inf")}, "a number"), ({"parent": "hall"}, "inside itself"),
    ({"area": "nowhere"}, "No area"), ({"open": ["noon"]}, "isn’t a state"), ({"setting": "space"}, "setting is"),
    ({"act": "9"}, "No act"), ({"people": {"any": ["ghost"]}}, "no character"), ({"colour": 1}, "Unknown fields")])
def test_09_scene_fields_are_checked(p, fields, msg):
    T(p, "world_set_scene", fields={"name": "Hall"})
    before = world(p)["scenes"]
    with pytest.raises(ValueError, match=msg):
        T(p, "world_set_scene", id="hall", fields={"name": "Changed", **fields})
    assert world(p)["scenes"] == before                    # all or nothing: the name didn't change either


def test_09_a_scene_cant_be_inside_one_of_its_own(p):
    T(p, "world_add", scenes=[{"name": "A"}, {"name": "B", "fields": {"parent": "a"}}])
    with pytest.raises(ValueError, match="inside a"):
        T(p, "world_set_scene", id="a", fields={"parent": "b"})


# 10 ------------------------------------------------------------------------------------------------------------
def test_10_way_fields_are_checked_and_ways_across_acts_said(p):
    two_acts(p)
    T(p, "world_add", scenes=[{"name": "A"}, {"name": "B"}, {"name": "C", "act": "2"}])
    with pytest.raises(ValueError, match="lock.type"):
        T(p, "world_set_way", **{"from": "a", "to": "b", "fields": {"lock": {"needs": "key", "type": "spell"}}})
    with pytest.raises(ValueError, match="isn’t a state"):
        T(p, "world_set_way", **{"from": "a", "to": "b", "fields": {"open": ["night"]}})
    with pytest.raises(ValueError, match="one scene to another"):
        T(p, "world_set_way", **{"from": "a", "to": "a"})
    assert not any(l["from"] == "a" and l["to"] == "b" for l in world(p)["links"])        # nothing half made
    out = T(p, "world_set_way", **{"from": "b", "to": "c"})
    assert any("from act 1 to act 2" in n for n in out["notes"])
    with pytest.raises(ValueError, match="no way"):
        T(p, "world_remove_way", **{"from": "c", "to": "b"})


# 11 ------------------------------------------------------------------------------------------------------------
def test_11_placing_in_an_unknown_state_is_refused(p):
    T(p, "world_set_scene", fields={"name": "Hall"})
    T(p, "character_new", name="Ada")
    with pytest.raises(ValueError, match="isn’t a state of act 1"):
        T(p, "world_place_character", character="ada", scene="hall", states=["night"])
    assert T(p, "world_place_character", character="ada", scene="hall")["added_in"] == ["any"]


# 12 ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("args,msg", [
    ({"acts": [{"name": "No id"}]}, "every act needs one"), ({"acts": [{"id": "1"}, {"id": "1"}]}, "Two acts"),
    ({"acts": []}, "at least one act"), ({"areas": [{"id": "dock", "color": "blue"}]}, "color is a whole number"),
    ({"groups": [{"id": "a", "acts": ["1"], "states": [{"id": "x"}]}, {"id": "b", "acts": ["1"], "states": [{"id": "x"}]}]}, "Two states"),
    ({"start": "nowhere"}, "isn't a scene"), ({"acts": "1"}, "array")])
def test_12_structure_is_checked(p, args, msg):
    with pytest.raises(ValueError, match=msg):
        T(p, "world_set_structure", **args)


def test_12_deleting_the_start_says_the_world_has_no_start(p):
    T(p, "world_set_scene", fields={"name": "Hall"})
    T(p, "world_set_structure", start="hall")
    out = T(p, "world_delete_scene", id="hall")
    assert world(p)["start"] == "" and any("no start" in n for n in out["notes"])


# 13 ------------------------------------------------------------------------------------------------------------
def test_13_removing_what_is_used_is_refused_or_carried(p):
    two_acts(p)
    T(p, "world_edit_part", part="area", id="docks", fields={"name": "Docks", "color": 0x3366AA})
    T(p, "world_add", scenes=[{"name": "Pier", "act": "2", "fields": {"area": "docks"}}])
    cid = T(p, "chart_new", name="Boat", act="2")["id"]
    with pytest.raises(ValueError, match="act 2: used by scene pier"):
        T(p, "world_edit_part", part="act", id="2", remove=True)
    with pytest.raises(ValueError, match="into"):
        T(p, "world_edit_part", part="act", id="2", remove=True, mode="carry")
    out = T(p, "world_edit_part", part="act", id="2", remove=True, mode="carry", into="1")
    assert any("are in act 1 now" in n for n in out["notes"]) and any("moved to act 1" in n for n in out["notes"])
    assert next(s for s in world(p)["scenes"] if s["id"] == "pier")["act"] == "1"
    assert T(p, "chart_get", id=cid)["act"] == 1
    out = T(p, "world_edit_part", part="area", id="docks", remove=True, mode="carry")
    assert next(s for s in world(p)["scenes"] if s["id"] == "pier")["area"] == ""


# 14 ------------------------------------------------------------------------------------------------------------
def test_14_charts_are_checked(p):
    T(p, "world_set_scene", fields={"name": "Hall"})
    with pytest.raises(ValueError, match="no act 3"):
        T(p, "chart_new", name="X", act=3)
    c = T(p, "chart_new", name="Door", act="1")
    goal = next(n["id"] for n in c["nodes"] if n["kind"] == "goal")
    T(p, "chart_edit", id=c["id"], steps=[{"id": "a", "title": "Open", "status": "written"}])
    for args, msg in (({"links": [{"from": "a", "to": "a"}]}, "can't need itself"),
                      ({"remove_steps": [goal]}, "end goal can't be removed"),
                      ({"steps": [{"id": "g2", "kind": "goal"}]}, "one end goal"),
                      ({"links": [{"from": goal, "to": "a"}]}, "after the end goal"),
                      ({"steps": [{"id": "a", "status": "ready"}]}, "idea, written, built"),
                      ({"states": None}, "array"), ({"steps": [{"id": "a", "scene": "attic"}]}, "No scene attic"),
                      ({"remove_steps": ["zz"]}, "No step zz"), ({"remove_links": [{"from": "a", "to": goal}]}, "no link")):
        with pytest.raises(ValueError, match=msg):
            T(p, "chart_edit", id=c["id"], **args)
    out = T(p, "chart_edit", id=c["id"], act="1", links=[{"from": "a", "to": goal}], steps=[{"id": "a", "scene": "hall"}])
    assert out["act"] == 1 and {"from": "a", "to": goal} in out["edges"]


# 15 ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("fields,msg", [
    ({"color": "red"}, "colour like"), ({"palette": ["#zzzzzz"]}, "palette"), ({"importance": "huge"}, "importance is"),
    ({"status": "ready"}, "status is idea, written, built"), ({"relations": [{"to": "nobody", "kind": "x"}]}, "No character 'nobody'"),
    ({"relations": [{"to": "ada", "kind": "self"}]}, "someone else"), ({"arc": {"5": "Grows up"}}, "no act 5")])
def test_15_character_fields_are_checked(p, fields, msg):
    T(p, "character_new", name="Ada")
    with pytest.raises(ValueError, match=msg):
        T(p, "character_update", id="ada", fields=fields)


# 16, 26 --------------------------------------------------------------------------------------------------------
def test_16_26_show_only_what_is_there_and_set_act_and_states(p):
    T(p, "world_add", scenes=[{"name": "A"}, {"name": "B"}], ways=[{"from": "a", "to": "b"}])
    T(p, "world_edit_part", part="group", id="time", fields={"name": "Time", "acts": ["1"]})
    T(p, "world_edit_part", part="state", id="night", fields={"group": "time"})
    for args, msg in (({"module": "plastico", "scene": "zzz"}, "No scene zzz"), ({"module": "puzzles", "chart": "c0"}, "No chart"),
                      ({"module": "characters", "character": "ghost"}, "No character ghost"),
                      ({"module": "plastico", "way": {"from": "b", "to": "a"}}, "no way b"),
                      ({"module": "plastico", "act": "4"}, "No act 4"), ({"module": "plastico", "states": {"time": "noon"}}, "isn't a state"),
                      ({"module": "puzzles", "scene": "a"}, "doesn't show scene")):
        with pytest.raises(ValueError, match=msg):
            T(p, "cassetto_show", **args)
    seq = p.events.seq
    out = T(p, "cassetto_show", module="plastico", way={"from": "a", "to": "b"}, act="1", states={"time": "night"})
    assert out["target"] == {"way": {"from": "a", "to": "b"}} and out["states"] == {"time": "night"}
    ev = [e for e in p.events.since(seq) if e["type"] == "agent.show"][-1]
    assert ev["data"]["act"] == "1" and ev["data"]["states"] == {"time": "night"}


# 17, 18 --------------------------------------------------------------------------------------------------------
def test_17_18_chart_check_with_an_id_and_what_it_reports(p):
    T(p, "world_edit_part", part="group", id="time", fields={"name": "Time", "acts": ["1"]})
    T(p, "world_edit_part", part="state", id="night", fields={"group": "time"})
    T(p, "world_add", scenes=[{"name": "Pub"}, {"name": "Street"}], ways=[{"from": "pub", "to": "street"}])
    T(p, "character_new", name="Elda")
    T(p, "world_place_character", character="elda", scene="street")
    c = T(p, "chart_new", name="Gossip", act=1)
    T(p, "chart_edit", id=c["id"], steps=[{"id": "t", "title": "Talk to Elda", "scene": "pub", "who": "elda", "when": "night"}])
    empty = T(p, "chart_new", name="Nothing yet", act=1)["id"]
    out = T(p, "chart_check", id=c["id"])                     # used to crash on the "world" key
    assert out["not_there"] and "Elda" in out["not_there"][0]["text"] and out["ok"] is False
    allc = T(p, "chart_check")
    assert any(x["chart"] == empty and "no steps yet" in x["issues"][0] for x in allc["charts"])
    assert allc["no_start"]                                    # the world has no start yet
    with pytest.raises(ValueError, match="No chart"):
        T(p, "chart_check", id="c_nope")


# 19 ------------------------------------------------------------------------------------------------------------
def test_19_step_counts_are_both_given_and_named(p):
    c = T(p, "chart_new", name="Door", act=1)
    T(p, "chart_edit", id=c["id"], steps=[{"id": "s", "kind": "setup", "title": "Locked"}, {"id": "a", "title": "Knock"}])
    row = T(p, "charts_list")["charts"][0]
    assert row["steps"] == 1 and row["nodes"] == 3 and row["goals"] == 1
    got = T(p, "chart_get", id=c["id"])
    assert got["steps"] == 1 and got["all_nodes"] == 3


# 20 ------------------------------------------------------------------------------------------------------------
def test_20_characters_in_the_game_come_from_its_connector(core, home):
    game = make_generic_3d(home / "dungeon")
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    cast = {c["id"]: c for c in T(core, "cast_list")["characters"]}
    assert cast["guard"]["in_game"] and not cast["guard"]["in_world"]
    got = T(core, "character_get", id="guard")
    assert any("characters/guard.tscn" in f or "hall" in f for f in got["found_in_game"])


# 21 ------------------------------------------------------------------------------------------------------------
def test_21_how_a_scene_is_shown_is_apart_from_indoors_or_outdoors(core, home):
    from plastico import store
    v3 = {"v": 3, "id": "world", "name": "Old", "acts": [{"id": "1", "name": "", "start": ""}], "groups": [],
          "scenes": [{"id": "inn", "name": "Inn", "kind": "inside"}, {"id": "moor", "name": "Moor", "kind": "outside"},
                     {"id": "note", "name": "Note", "kind": "closeup"}], "links": []}
    w = store.normalize(v3)
    assert {s["id"]: s["setting"] for s in w["scenes"]} == {"inn": "indoors", "moor": "outdoors", "note": ""} and w["v"] == 4
    core.create_project(home / "p", "P", {})
    T(core, "world_set_scene", fields={"name": "Cave mouth", "kind": "inside", "setting": "outdoors"})
    s = next(s for s in world(core)["scenes"] if s["id"] == "cave_mouth")
    assert s["kind"] == "inside" and s["setting"] == "outdoors"


# 22 ------------------------------------------------------------------------------------------------------------
def test_22_a_big_world_is_quick(p):
    t = time.time()
    scenes = [{"name": f"Room {i}"} for i in range(500)]
    ways = [{"from": f"room_{i}", "to": f"room_{i + 1}"} for i in range(499)]
    out = T(p, "world_add", scenes=scenes, ways=ways)
    assert len(out["scenes"]) == 500 and len(out["ways"]) == 499
    T(p, "world_set_scene", fields={"name": "Room 501"})
    assert time.time() - t < 15
    boxes = {(s["x"], s["z"]) for s in world(p)["scenes"]}
    assert len(boxes) == 501                                   # no two on the same spot


# 23 ------------------------------------------------------------------------------------------------------------
def test_23_reads_are_compact_and_filtered(p):
    two_acts(p)
    T(p, "world_add", scenes=[{"name": f"Room {i}", "act": "1" if i % 2 else "2"} for i in range(30)])
    ov = T(p, "world_overview", act="2", limit=10)
    assert ov["scenes"]["matching"] == 15 and len(ov["scenes"]["rows"]) == 10 and ov["scenes"]["next_offset"] == 10
    assert ov["scenes"]["columns"][0] == "id" and all(r[2] == "2" for r in ov["scenes"]["rows"])
    assert T(p, "world_overview", query="room 1", limit=50)["scenes"]["matching"] == 11
    assert set(T(p, "world_get", part="scenes", ids=["room_3"])) == {"scenes", "rev"}
    with pytest.raises(ValueError, match="part is"):
        T(p, "world_get", part="everything")
    T(p, "character_new", name="Ada")
    assert set(T(p, "cast_list", compact=True)["characters"][1]) == {"id", "name", "role", "importance", "status", "in_world", "in_game", "steps"}
    c = T(p, "chart_new", name="A", act=1)
    assert all("x" not in n for n in T(p, "chart_get", id=c["id"], compact=True)["nodes"])


# 24 ------------------------------------------------------------------------------------------------------------
def test_24_undo_redo_and_the_trash(p):
    T(p, "world_set_scene", fields={"name": "Hall"})
    T(p, "world_set_scene", fields={"name": "Attic"})
    ids = lambda: {s["id"] for s in world(p)["scenes"]}  # noqa: E731
    assert T(p, "world_undo")["done"] and ids() == {"hall"}
    assert T(p, "world_undo")["done"] and ids() == set()
    assert T(p, "world_redo")["done"] and ids() == {"hall"}
    assert T(p, "world_redo")["done"] and ids() == {"hall", "attic"}
    assert T(p, "world_redo")["done"] is False
    T(p, "world_undo")
    T(p, "world_set_scene", fields={"name": "Cellar"})        # a new change: what was undone can't be redone
    assert T(p, "world_redo")["done"] is False and ids() == {"hall", "cellar"}
    c = T(p, "chart_new", name="Lost", act=1)["id"]
    T(p, "chart_delete", id=c)
    assert any(x["id"] == c for x in T(p, "chart_restore")["trash"])
    assert T(p, "chart_restore", id=c)["restored"] == c and T(p, "chart_get", id=c)["name"] == "Lost"
    T(p, "character_new", name="Ada", fields={"role": "Pilot"})
    T(p, "character_remove", id="ada")
    out = T(p, "character_restore", id="ada")
    assert out["restored"] == "ada" and out["in_world"] == "ada" and T(p, "character_get", id="ada")["sheet"]["role"] == "Pilot"


# 25 ------------------------------------------------------------------------------------------------------------
def test_25_the_checks_and_the_smoke_test_for_agents(linked, p=None):
    out = T(linked, "world_check")
    assert set(out["counts"]) == {"error", "warn", "info"} and isinstance(out["issues"], list)
    T(linked, "world_set_scene", fields={"name": "Lonely"})
    assert any("Lonely" in i["text"] for i in T(linked, "world_check", scene="lonely")["issues"])
    with pytest.raises(ValueError, match="No test scene"):
        T(linked, "world_smoke_test", action="start")
    assert T(linked, "world_smoke_test")["running"] is False


# 27 ------------------------------------------------------------------------------------------------------------
def test_27_one_act_area_group_or_state_at_a_time(p):
    T(p, "world_edit_part", part="act", id="2", fields={"name": "The storm"})
    T(p, "world_edit_part", part="area", id="old_town", fields={"name": "Old town", "color": 0xAA5500})
    T(p, "world_edit_part", part="group", id="weather", fields={"name": "Weather", "acts": ["1", "2"]})
    T(p, "world_edit_part", part="state", id="sun", fields={"group": "weather"})
    T(p, "world_edit_part", part="state", id="rain", fields={"group": "weather", "name": "Pouring rain"})
    w = world(p)
    assert [a["name"] for a in w["acts"]] == ["", "The storm"]
    assert w["areas"] == [{"id": "old_town", "name": "Old town", "color": 0xAA5500}]
    assert [(s["id"], s["name"]) for s in w["groups"][0]["states"]] == [("sun", "Sun"), ("rain", "Pouring rain")]
    with pytest.raises(ValueError, match="which group"):
        T(p, "world_edit_part", part="state", id="fog", fields={})
    with pytest.raises(ValueError, match="part is"):
        T(p, "world_edit_part", part="mood", id="x")
    T(p, "world_edit_part", part="state", id="rain", remove=True)
    assert [s["id"] for s in world(p)["groups"][0]["states"]] == ["sun"]


# 28 ------------------------------------------------------------------------------------------------------------
def test_28_the_game_s_items_and_flags(core, home):
    game = make_custom_framework(home / "citta")
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    T(core, "world_link", connector="godot-custom", mapping=CUSTOM_MAPPING)
    out = T(core, "world_game_ids")
    assert out["items"] == ["bell_key"] and out["flags"] == ["rang_bell"]


def test_28_a_world_with_no_game_says_so(p):
    with pytest.raises(ValueError, match="isn't linked"):
        T(p, "world_game_ids")


# 29 ------------------------------------------------------------------------------------------------------------
def test_29_search_the_project(p):
    T(p, "world_set_scene", fields={"name": "Lighthouse", "notes": "The keeper hides the brass key here."})
    T(p, "character_new", name="Ada", fields={"role": "Lighthouse keeper"})
    c = T(p, "chart_new", name="Lamp", act=1)["id"]
    T(p, "chart_edit", id=c, steps=[{"id": "k", "title": "Find the brass key", "kind": "item", "gid": "brass_key"}])
    out = T(p, "cassetto_search", query="brass key")
    assert {h["kind"] for h in out["hits"]} == {"scene notes", "step"}
    assert {h["kind"] for h in T(p, "cassetto_search", query="lighthouse")["hits"]} == {"scene", "character"}
    with pytest.raises(ValueError, match="two letters"):
        T(p, "cassetto_search", query="a")


# found while checking the pages: switching the connector left the old read's scenes in the plan as "ready" ---
def test_relinking_drops_what_only_the_old_read_had(core, home):
    game = make_custom_framework(home / "citta")
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    generic = {s["id"] for s in world(core)["scenes"]}          # read by the generic connector: from file names
    assert generic == {"campanile_room", "nonna", "piazza_room", "room", "room_template"}, generic
    T(core, "world_set_scene", fields={"name": "Torre"})
    keep = "nonna"
    T(core, "world_set_scene", id=keep, fields={"notes": "A plan of mine"})
    out = T(core, "world_link", connector="godot-custom", mapping=CUSTOM_MAPPING)
    ids = {s["id"] for s in world(core)["scenes"]}
    assert ids == {"piazza", "caffe", "campanile", "torre", keep}, ids
    assert any(m.startswith("Out of the plan") for m in out["merged"]) and any(m.startswith("Kept as plan") for m in out["merged"])


# found by the final QA: a build on a connector that only reads answered "nothing waiting" instead of refusing ---
def test_build_is_refused_where_the_connector_only_reads(core, home):
    from game_fixtures import files_of, make_generic_2d
    game = make_generic_2d(home / "plat")
    before = files_of(game)
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    T(core, "world_set_scene", fields={"name": "Planned", "status": "ready"})
    with pytest.raises(ValueError, match="doesn't build into this game"):
        T(core, "world_build")
    assert files_of(game) == before
