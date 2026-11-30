"""The game connectors: each kind of game is read for what it is, says what it can't read, and is built into only
by a connector that knows how (in temp copies, checking the files before and after, and undo)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from game_fixtures import (CUSTOM_MAPPING, files_of, make_custom_framework, make_generic_2d, make_generic_3d,  # noqa: E402
                           make_godot3, make_popochiu)

from plastico import apply, connectors, link, store  # noqa: E402


@pytest.fixture()
def worlds(tmp_path, monkeypatch):
    import plastico
    monkeypatch.setattr(plastico, "WORLDS", tmp_path / "worlds")
    monkeypatch.setattr(apply, "BACKUPS", tmp_path / "backups")
    (tmp_path / "worlds").mkdir()
    return tmp_path / "worlds"


def _linked(path: Path, **link_settings) -> dict:
    w = store.create("T", str(path))
    w["link"].update(link_settings)
    return store.save(w)


def test_detection_picks_the_connector_that_knows_the_game(tmp_path):
    assert connectors.detect(make_generic_2d(tmp_path / "g2"))[0]["id"] == "godot-generic"
    assert connectors.detect(make_popochiu(tmp_path / "po"))[0]["id"] == "popochiu"
    cu = make_custom_framework(tmp_path / "cu")
    assert connectors.detect(cu)[0]["id"] == "godot-generic"              # no mapping yet: only the generic reader
    assert connectors.detect(cu, {"mapping": CUSTOM_MAPPING})[0]["id"] == "godot-custom"
    assert connectors.detect(tmp_path / "nothing") == []
    con, ch = connectors.choose(cu, {"connector": "popochiu"})            # chosen by hand: kept, and said so
    assert con.id == "popochiu" and ch["chosen_by"] == "set" and "doesn't recognise" in ch["note"]
    con, ch = connectors.choose(cu, {"connector": "unity-thing"})
    assert con.id == "godot-generic" and "doesn't have" in ch["note"]


def test_an_ordinary_2d_game_is_read_with_what_it_cannot_follow(tmp_path):
    g = connectors.get("godot-generic").scan(make_generic_2d(tmp_path / "g"), {})
    assert set(g["scenes"]) == {"menu", "level_1", "level_2"}            # pieces (coin) and add-ons aren't places
    assert g["start"] == "menu"
    pairs = {(e["from"], e["to"]) for e in g["exits"]}
    assert ("menu", "level_1") in pairs and ("level_1", "level_2") in pairs
    assert g["scenes"]["menu"]["kind_hint"] == "UI" and g["scenes"]["level_1"]["kind_hint"] == "2D"
    assert any("level_1.gd" in u for u in g["unread"])                    # the computed path is said, not guessed
    assert any("autoload" in u.lower() or "game.gd" in u for u in g["unread"])
    assert g["partial"]


def test_a_3d_game_joined_by_exported_packed_scenes(tmp_path):
    g = connectors.get("godot-generic").scan(make_generic_3d(tmp_path / "g"), {})
    assert set(g["scenes"]) == {"hall", "crypt"}
    assert {(e["from"], e["to"], e["via"]) for e in g["exits"]} >= {("hall", "crypt", "property"), ("crypt", "hall", "property")}
    assert g["scenes"]["hall"]["kind_hint"] == "3D"


def test_a_godot_3_project_is_read_and_warned_about(tmp_path):
    g = connectors.get("godot-generic").scan(make_godot3(tmp_path / "g"), {})
    assert {"main", "world"} <= set(g["scenes"])
    assert any(p["level"] == "warn" and "Godot 3" in p["text"] for p in g["problems"])
    assert g["partial"]


def test_a_read_only_connector_never_builds(tmp_path, worlds):
    game = make_generic_2d(tmp_path / "g")
    before = files_of(game)
    w = _linked(game)
    r = link.read(w, fresh=True)
    store.reconcile(w, r["game"])
    w["scenes"].append({**w["scenes"][0], "id": "boss", "name": "Boss", "x": 90, "z": 90})
    w = store.save(w)
    cap = link.capabilities(w)
    assert cap["build"]["on"] is False and "never writes" in cap["build"]["reason"]
    p = apply.plan(w, r["game"], settings=link.settings_of(w))
    assert p["changes"] == [] and p["build"]["on"] is False               # nothing offered that can't be built
    with pytest.raises(Exception):
        apply.build(game, w, r["game"], ["create_scene:boss"], {}, settings=link.settings_of(w))
    assert files_of(game) == before


def test_popochiu_rooms_exits_characters_and_items(tmp_path):
    g = connectors.get("popochiu").scan(make_popochiu(tmp_path / "g"), {})
    assert set(g["scenes"]) == {"house", "garden"} and g["start"] == "house"
    assert {(e["from"], e["to"]) for e in g["exits"]} == {("house", "garden"), ("garden", "house")}
    assert g["scenes"]["house"]["kind"] == "outside" and g["scenes"]["garden"]["kind"] == "inside"
    assert set(g["characters"]) == {"goddiu", "popsy"} and g["scenes"]["house"]["people"] == {"any": ["popsy"]}
    assert g["items"] == ["key"] and g["flags"] == ["door_open"]
    assert connectors.get("popochiu").builds == ()


def test_a_custom_mapping_is_checked_and_guessed(tmp_path):
    m, errs = connectors.clean_mapping({"scenes": ["levels/*.tscn"], "scene_id": "nope", "foo": 1, "target_is": "packed"})
    assert m == {"target_is": "packed"} and len(errs) == 3                 # nothing wrong is kept or changed
    guess = connectors.suggest(make_custom_framework(tmp_path / "g"))
    gm = guess["mapping"]
    assert gm["scene_id"] == "folder" and gm["exit_node"] == {"script": "res://engine/portal.gd"}
    assert gm["exit_property"] == "to" and gm["target_is"] == "id" and gm["change_call"] == "World.travel("
    assert gm["template"] == "res://engine/templates/room_template.tscn"
    assert gm["states"] == {"from": "const", "file": "res://engine/story.gd", "name": "CHAPTERS"}
    assert guess["evidence"]


def test_a_custom_framework_is_read_and_built_through_its_mapping(tmp_path, worlds):
    game = make_custom_framework(tmp_path / "g")
    g = connectors.get("godot-custom").scan(game, {"mapping": CUSTOM_MAPPING})
    assert set(g["scenes"]) == {"piazza", "caffe", "campanile"} and g["start"] == "piazza"
    assert {(e["from"], e["to"], e["via"]) for e in g["exits"]} == {
        ("piazza", "caffe", "exit"), ("caffe", "piazza", "exit"), ("piazza", "campanile", "script")}
    assert g["phases"] == ["prologue", "storm", "dawn"] and set(g["characters"]) == {"nonna"}
    assert g["items"] == ["bell_key"] and g["flags"] == ["rang_bell"]

    w = _linked(game, mapping=CUSTOM_MAPPING)
    res = link.refresh(w["id"])
    assert res["capabilities"]["connector"]["id"] == "godot-custom" and res["capabilities"]["build"]["on"]
    w = store.load(w["id"])
    piazza = next(s for s in w["scenes"] if s["id"] == "piazza")
    w["scenes"].append({**piazza, "id": "torre_nuova", "name": "Torre nuova", "x": piazza["x"] + 40, "status": "ready", "charts": []})
    w["links"].append({"id": "l_x", "from": "campanile", "to": "torre_nuova", "status": "ready", "lock": None, "open": [],
                       "via": "", "notes": "", "delete": False})
    w = store.save(w)
    before = files_of(game)
    r = link.read(w, fresh=True)
    p = apply.plan(w, r["game"], settings=link.settings_of(w))
    ids = [c["id"] for c in p["changes"] if not c.get("blocked")]
    assert {c["op"] for c in p["changes"]} == {"create_scene", "add_exit"}
    report = apply.build(game, w, r["game"], ids, {}, settings=link.settings_of(w))
    assert report["recorded"]
    made = (game / "maps" / "torre_nuova" / "room.tscn").read_text(encoding="utf-8")
    assert 'name="TorreNuova"' in made and "uid://tmpl1" not in made
    camp = (game / "maps" / "campanile" / "room.tscn").read_text(encoding="utf-8")
    assert 'parent="Portals"' in camp and 'to = "torre_nuova"' in camp and 'path="res://engine/portal.gd"' in camp
    g2 = connectors.get("godot-custom").scan(game, {"mapping": CUSTOM_MAPPING})         # read back the same way
    assert ("campanile", "torre_nuova") in {(e["from"], e["to"]) for e in g2["exits"]} and "torre_nuova" in g2["scenes"]
    apply.undo_last(w["id"])
    assert files_of(game) == before


def test_a_custom_mapping_without_a_template_reads_but_does_not_build(tmp_path, worlds):
    game = make_custom_framework(tmp_path / "g")
    m = {k: v for k, v in CUSTOM_MAPPING.items() if k != "template"}
    w = _linked(game, mapping=m)
    cap = link.capabilities(w)
    assert cap["read"]["scenes"] == 3 and cap["build"]["on"] is False and "template" in cap["build"]["reason"]


def test_find_games_skips_hidden_and_reports_the_connector(tmp_path):
    make_generic_2d(tmp_path / "a" / "plat")
    make_popochiu(tmp_path / "a" / "b" / "popo")
    make_generic_3d(tmp_path / ".cache" / "dun")
    found = connectors.find_games([tmp_path], depth=3)
    assert {(g["name"], g["connector"]) for g in found["games"]} == {("Platformer", "godot-generic"), ("Popo Quest", "popochiu")}
    assert connectors.find_games([tmp_path], depth=1)["games"] == []


# --- the game's files as assets (Cassetto's Assets module) -------------------------------------------------------

def test_every_godot_connector_can_change_files_and_the_base_only_reads():
    from plastico.connectors.base import Connector
    for c in connectors.REGISTRY:
        assert set(c.asset_ops) == {"put", "move", "delete"} and list(c.info()["asset_ops"]) == list(c.asset_ops)
        rules = c.asset_rules()
        assert ".godot" in rules["skip_dirs"] and ".import" in rules["sidecars"] and rules["kinds"][".tscn"] == "scene"
    base = Connector()
    assert base.asset_ops == () and base.asset_write_check(Path("."))[0] is False
    with pytest.raises(NotImplementedError):
        base.asset_put(Path("."), "a.png", b"", None)
    ctx = {"files": {"art/a.png", "lvl/b.png", "lvl/c.json"}, "uids": {}, "names": {"a.png": ["art/a.png"], "b.png": ["lvl/b.png"]}}
    assert base.asset_resolve("art/a.png", "lvl/c.json", ctx) == ("art/a.png", False)
    assert base.asset_resolve("b.png", "lvl/c.json", ctx) == ("lvl/b.png", False)       # beside the file naming it
    assert base.asset_resolve("x/a.png", "lvl/c.json", ctx) == ("art/a.png", False)     # a unique file name
    assert base.asset_resolve("gone.png", "lvl/c.json", ctx) == ("", False)             # never called missing: only a guess


def test_godot_reads_paths_and_uids_and_says_what_isnt_there(tmp_path):
    from plastico.connectors.godot_assets import GodotAssets
    g = GodotAssets()
    scan = g.asset_scan("levels/level_1.tscn", '[gd_scene format=3 uid="uid://lvl"]\n[ext_resource path="res://art/a.png" id="1"]\n'
                        '[ext_resource uid="uid://tex" path="res://art/b.png::1" id="2"]\n')
    assert scan == {"uid": "uid://lvl", "refs": ["res://art/a.png", "res://art/b.png::1", "uid://tex"]}
    assert g.asset_scan("art/a.png.import", 'uid="uid://aaa"\nsource_file="res://art/a.png"\n') == {"uid": "uid://aaa", "refs": []}
    ctx = {"files": {"art/a.png", "art/b.png"}, "uids": {"uid://tex": "art/b.png"}, "names": {}}
    r = lambda t: g.asset_resolve(t, "levels/level_1.tscn", ctx)
    assert r("res://art/b.png::1") == ("art/b.png", False) and r("uid://tex") == ("art/b.png", False)
    assert r("res://art/gone.png") == ("", True)
    for made_in_code in ("res://levels/level_%d.tscn", "res://art/{name}.png", "res://art/*.png", "res://.godot/imported/a.ctex",
                         "res://addons/x/y.png", "res://art/", "uid://unknown"):
        assert r(made_in_code) == ("", False), made_in_code


def test_godot_move_rewrites_every_path_and_undo_puts_back_every_byte(tmp_path, monkeypatch):
    game = make_generic_2d(tmp_path / "game")
    (game / "art").mkdir()
    (game / "art/coin.png").write_bytes(b"\x89PNG fake")
    (game / "art/coin.png.import").write_text('[remap]\nuid="uid://coin"\npath="res://.godot/imported/coin.png-1.ctex"\n\n'
                                              '[deps]\nsource_file="res://art/coin.png"\n', encoding="utf-8")
    (game / "pieces/coin.tscn").write_text('[gd_scene format=3]\n\n[ext_resource type="Texture2D" path="res://art/coin.png" id="1"]\n'
                                           '[ext_resource type="Texture2D" path="res://art/coin.png.bak" id="2"]\n\n[node name="Coin" type="Area2D"]\n', encoding="utf-8")
    before = files_of(game)
    c = connectors.get("godot-generic")
    monkeypatch.setattr(apply, "BACKUPS", tmp_path / "backups")
    bk = apply.Backup(game, "assets")
    changed = c.asset_move(game, [("art/coin.png", "art/pickups/coin_gold.png")], {"art/coin.png": ["pieces/coin.tscn"]}, bk)
    bk.finish({"op": "move", "text": "moved"})
    t = (game / "pieces/coin.tscn").read_text(encoding="utf-8")
    assert 'path="res://art/pickups/coin_gold.png"' in t and 'path="res://art/coin.png.bak"' in t    # a longer name isn't touched
    assert 'source_file="res://art/pickups/coin_gold.png"' in (game / "art/pickups/coin_gold.png.import").read_text(encoding="utf-8")
    assert set(changed) >= {"pieces/coin.tscn", "art/pickups/coin_gold.png", "art/pickups/coin_gold.png.import"}
    assert not (game / "art/coin.png").exists() and not (game / "art/coin.png.import").exists()
    apply.undo_last("assets")
    assert files_of(game) == before and not (game / "art/pickups").exists()


def test_godot_refuses_to_change_files_while_the_editor_is_open(tmp_path, monkeypatch):
    from plastico.connectors import godot_assets
    game = make_popochiu(tmp_path / "game")
    monkeypatch.setattr(godot_assets, "editor_open", lambda p: True)
    ok, why = connectors.get("popochiu").asset_write_check(game)
    assert not ok and "editor has it open" in why


def test_another_godot_open_does_not_count_as_this_game_open(tmp_path):
    """A game in a folder called "g" counted as open whenever any Godot ran ("g" is in "godot-bin"), so builds were
    refused: only a whole path to the game, or Godot's working folder, says it is the game's."""
    from plastico.connectors.godot_files import godot_holds
    game = tmp_path / "g"
    game.mkdir()
    (game / "project.godot").write_text("", encoding="utf-8")
    other = tmp_path / "the-going-game"
    other.mkdir()
    exe = "/app/bin/godot-bin"
    assert not godot_holds([exe, "--path", str(other), "--editor"], tmp_path, game)
    assert not godot_holds([exe, "--path", str(other), "--scene", "res://g/room.tscn"], other, game)
    assert godot_holds([exe, "--path", str(game), "--editor"], tmp_path, game)
    assert godot_holds([exe, "--path", str(game) + "/", "-e"], tmp_path, game)
    assert godot_holds([exe, "--path=" + str(game)], tmp_path, game)
    assert godot_holds([exe, "--path", "g", "-e"], tmp_path, game)                   # relative to its folder
    assert godot_holds([exe, str(game / "project.godot")], tmp_path, game)
    assert godot_holds([exe, "-e"], game, game)                                     # from the Project Manager
    assert godot_holds(["flatpak", "run", "org.godotengine.Godot", "--path", str(game)], tmp_path, game)
    assert not godot_holds([exe, "--headless", "--path", str(game)], tmp_path, game)   # a test run
    assert not godot_holds(["node", "godot-mcp"], game, game)                       # not Godot
