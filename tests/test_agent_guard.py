"""While the linked game's editor has the game open, the agent doesn't change the game: it is told with each message
to ask the person first, a change it tries anyway (its own file tools, a command, another MCP server) is refused or
stops its turn, and the panel asks the person to close the editor. Reading, and Cassetto's own project, stay free."""
from __future__ import annotations

from pathlib import Path

import pytest

from cassetto.core.agent import game_guard as G
from test_agent import answer_text, app, items, ready, until  # noqa: F401  (the app fixture)

WHY = "Godot has this game open (its editor, or the game running)"


@pytest.fixture
def held(monkeypatch, tmp_path):
    """A linked game folder, held by its editor until state["held"] is False."""
    from cassetto.integrations import game as game_link
    game = tmp_path / "game"
    game.mkdir()
    (game / "a.txt").write_text("a", encoding="utf-8")
    state = {"held": True, "game": game}
    monkeypatch.setattr(game_link, "in_use", lambda core: WHY if state["held"] else "")
    monkeypatch.setattr(game_link, "game_folder", lambda core: game)
    return state


def test_what_counts_as_changing_the_game(tmp_path):
    game = tmp_path / "game"
    (game / "scenes").mkdir(parents=True)
    other = tmp_path / "elsewhere"
    ch = lambda tool, cwd=game, server="", name="": G.changes_game(tool, game, cwd, server, name)  # noqa: E731
    # the agent's own file tools
    assert ch({"kind": "edit", "locations": [{"path": str(game / "scenes/a.tscn")}]}) == "scenes/a.tscn"
    assert ch({"kind": "edit", "rawInput": {"file_path": "scenes/a.tscn"}})            # relative: in its working folder
    assert ch({"kind": "delete", "locations": [{"path": str(game / "x.gd")}]})
    assert not ch({"kind": "edit", "locations": [{"path": str(other / "notes.md")}]})   # elsewhere: fine
    assert not ch({"kind": "read", "locations": [{"path": str(game / "x.gd")}]})        # reading: fine
    # commands in the game's folder that write
    for cmd in ("sed -i 's/a/b/' scenes/a.tscn", "mv a.gd b.gd", "echo x > scenes/a.tscn", "rm -rf .godot",
                f"cp /tmp/x {game}/y", "git checkout -- scenes", "cat a | tee b"):
        assert ch({"kind": "execute", "rawInput": {"command": cmd}}), cmd
    for cmd in ("ls scenes", "grep -rn door scenes", "cat a.gd 2>&1", "git status", "echo hi > /dev/null",
                "cat > /tmp/notes.txt", f"godot --headless --path {game} --quit"):
        assert not ch({"kind": "execute", "rawInput": {"command": cmd}}), cmd
    # another MCP server's tools that write, on this game
    assert ch({"kind": "other", "rawInput": {"projectPath": str(game), "scenePath": "a.tscn"}}, server="godot", name="save_scene")
    assert not ch({"kind": "other", "rawInput": {"projectPath": str(game)}}, server="godot", name="get_project_info")
    assert not ch({"kind": "other", "rawInput": {"projectPath": str(other)}}, server="godot", name="save_scene")
    # Cassetto's own tools check the game themselves
    assert not ch({"kind": "edit", "locations": [{"path": str(game / "a")}]}, server="cassetto", name="world_build")


def test_each_message_says_to_ask_first_and_the_panel_says_so_once(app, held):  # noqa: F811
    host = app.agent
    host.prompt("noted?")
    until(lambda: ready(host) and "noted=True" in answer_text(host), what="the note")
    host.prompt("noted?")
    until(lambda: answer_text(host).count("noted=True") == 2, what="the note again")
    assert len([i for i in items(host, "notice") if "Godot has this game open" in i["text"]]) == 1
    assert all("Cassetto note" not in i["text"] for i in items(host, "user"))     # not shown as the person's words
    held["held"] = False
    host.prompt("noted?")
    until(lambda: "noted=False" in answer_text(host), what="no note once it is closed")


def test_an_edit_that_asks_is_refused_and_the_panel_asks_to_close_the_editor(app, held):  # noqa: F811
    host = app.agent
    f = held["game"] / "a.txt"
    host.prompt(f"write {f}")
    until(lambda: "Refused, so I stopped." in answer_text(host), what="the refusal")
    assert f.read_text(encoding="utf-8") == "a"
    hold = items(host, "hold")[0]
    assert hold["how"] == "refused" and hold["what"] == "a.txt" and hold["state"] == "pending"
    assert not items(host, "permission")                 # nothing to answer: Cassetto said no itself
    with pytest.raises(ValueError, match="still"):
        host.hold_resume(hold["id"])                     # not closed yet
    held["held"] = False
    host.hold_resume(hold["id"])                         # closed: the agent goes on, told why it was refused
    until(lambda: ready(host) and items(host, "hold")[0]["state"] == "done", what="going on")
    assert any("It's closed" in i["text"] for i in items(host, "user"))


def test_an_edit_that_doesnt_ask_stops_the_turn(app, held):  # noqa: F811
    host = app.agent
    f = held["game"] / "a.txt"
    host.prompt(f"write! {f}")
    until(lambda: items(host, "hold") and ready(host), what="the stop")
    assert f.read_text(encoding="utf-8") == "a" and items(host, "hold")[0]["how"] == "stopped"


def test_outside_the_game_nothing_is_stopped(app, held, tmp_path):  # noqa: F811
    host = app.agent
    f = tmp_path / "notes.txt"
    f.write_text("a", encoding="utf-8")
    host.prompt(f"write {f}")
    perm = until(lambda: next((i for i in items(host, "permission") if i["state"] == "pending"), None), what="the question")
    host.answer(perm["id"], "yes")
    until(lambda: "Wrote it." in answer_text(host), what="the write")
    assert not items(host, "hold")


def test_cassetto_s_own_refusal_says_not_to_work_around_it(app, held, monkeypatch):  # noqa: F811
    import json
    import urllib.error
    import urllib.request

    from cassetto.core.modules import Tool, schema

    def build(a):
        raise ValueError("The game's editor has it open. Close it (editor and game), then build again.")
    app.core.extra_tools = app.core.extra_tools + [Tool("fake_build", "x", schema(), build)]
    req = urllib.request.Request(f"http://127.0.0.1:{app.server_address[1]}/api/core/tools/fake_build", json.dumps({"arguments": {}}).encode(),
                                 method="POST", headers={"Content-Type": "application/json", "X-Cassetto": "1"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=5)
    msg = json.loads(e.value.read())["error"]
    assert "ask the person whether they can close it" in msg and "another MCP server" in msg


def test_cassetto_project_says_the_game_is_held(app, held, monkeypatch):  # noqa: F811
    from cassetto.integrations import game as game_link
    monkeypatch.setattr(game_link, "status", lambda core: {"linked": True, "path": str(held["game"]), "connectors": []})
    g = app.core.call_tool("cassetto_project", {})["game"]
    assert g["in_use"] == WHY and "ask the person" in g["in_use_note"]


def test_a_godot_connector_says_when_its_editor_has_the_game(monkeypatch, tmp_path):
    from plastico.connectors import godot_assets
    from plastico.connectors.base import Connector
    from plastico.connectors.godot_generic import GodotGenericConnector
    monkeypatch.setattr(godot_assets, "editor_open", lambda p: Path(p) == tmp_path)
    assert GodotGenericConnector().in_use(tmp_path).startswith("Godot has this game open")
    assert GodotGenericConnector().in_use(tmp_path / "other") == ""
    assert Connector().in_use(tmp_path) == ""            # a connector that can't tell: never held


def test_a_path_spelled_with_other_case_is_still_the_game_on_a_disk_that_ignores_case(tmp_path):
    """macOS and Windows disks ignore case: /…/Game/A.txt is the game's file even when the game is /…/game."""
    game = tmp_path / "game"
    game.mkdir()
    (game / "a.txt").write_text("a", encoding="utf-8")
    other = tmp_path / "GAME" / "A.TXT"
    if not other.exists():
        pytest.skip("this disk tells case apart")
    assert G.changes_game({"kind": "edit", "locations": [{"path": str(other)}]}, game, None).lower() == "a.txt"
    assert G.changes_game({"kind": "execute", "rawInput": {"command": "rm A.TXT"}}, game, tmp_path / "GAME")
