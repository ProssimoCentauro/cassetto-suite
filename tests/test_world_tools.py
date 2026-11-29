"""The agents' world tools, against every kind of game link: each says what it changed or refused, never builds
what its connector can't, and a world with no game, or a game Cassetto only partly understands, still works.
Each finding of the black-box QA has a test here (the number is the finding's)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from conftest import ROOT, make_godot_game

sys.path.insert(0, str(ROOT / "plastico" / "tests"))
from game_fixtures import CUSTOM_MAPPING, files_of, make_custom_framework, make_generic_2d  # noqa: E402


def T(core, name, **args):
    return core.call_tool(name, args)


@pytest.fixture
def empty(core, home):
    core.create_project(home / "p", "P", {})
    return core


@pytest.fixture
def router(core, home):
    game = make_godot_game(home / "game")
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    core.game = game
    return core


# --- step 1: what the link can do, said per game ---

def test_pending_build_with_no_game_says_so(empty):
    out = T(empty, "world_pending_build")
    assert out["changes"] == [] and out["build"]["on"] is False and out["note"]


def test_a_scenerouter_game_lists_what_it_can_build_each_ready_or_not(router):
    T(router, "world_set_scene", fields={"name": "Cellar", "status": "ready"})
    T(router, "world_set_way", **{"from": "shop", "to": "cellar"})
    out = T(router, "world_pending_build")
    assert out["connector"]["id"] == "scenerouter" and out["build"]["on"]
    by = {c["op"]: c for c in out["changes"]}
    # the little game has no template scene to copy: said, not offered as ready
    assert not by["create_scene"]["ready"] and "interior_location" in by["create_scene"]["reason"]
    assert by["create_scene"]["status"] == "ready"
    assert by["add_exit"]["ready"] and by["add_exit"]["reason"] == "" and by["add_exit"]["status"] == "idea"


def test_a_read_only_game_offers_nothing_to_build_and_says_why(core, home):
    game = make_generic_2d(home / "plat")
    before = files_of(game)
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    T(core, "world_set_scene", fields={"name": "Boss level"})
    out = T(core, "world_pending_build")
    assert out["connector"]["id"] == "godot-generic" and out["build"]["on"] is False
    assert out["changes"] == [] and "never writes" in out["note"]
    with pytest.raises(ValueError, match="doesn't build into this game"):
        T(core, "world_build")
    assert files_of(game) == before
    from cassetto.integrations import game as game_link
    st = game_link.status(core)
    assert st["read"]["level"] == "partial" and st["read"]["unread_count"] >= 1


def test_refresh_and_link_say_what_they_did(core, home):
    game = make_custom_framework(home / "citta")
    core.create_project(home / "p", "P", {"plastico": {"godot": str(game)}})
    first = T(core, "world_refresh_from_game")          # no mapping yet: the generic reader, read only
    assert first["connector"]["id"] == "godot-generic" and first["build"]["on"] is False
    guess = T(core, "world_guess_mapping")
    assert guess["mapping"]["exit_property"] == "to"
    with pytest.raises(ValueError, match="nothing was changed"):
        T(core, "world_link", mapping={"scenes": "maps"})
    with pytest.raises(ValueError, match="No connector"):
        T(core, "world_link", connector="unreal")
    out = T(core, "world_link", connector="godot-custom", mapping=CUSTOM_MAPPING)
    assert out["connector"]["id"] == "godot-custom" and out["build"]["on"]
    assert any("Added" in x for x in out["merged"]) or out["changed"]
    ids = {s for s, _ in core.call("world.catalog")["scenes"]}
    assert {"piazza", "caffe", "campanile"} <= ids
    w = json.loads((home / "p" / "plastico" / "world.json").read_text())
    assert w["link"]["connector"] == "godot-custom" and w["link"]["mapping"]["exit_property"] == "to"
