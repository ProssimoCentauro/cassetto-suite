"""The Board module: columns and cards, what it refuses, undo, the archive, links that follow ids, a damaged file, the
agent's tools and the HTTP API. Projects are made in a temporary folder."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest


@pytest.fixture
def board(core, home):
    from cassetto.core.tools import core_tools
    core.extra_tools = core_tools(core)       # as the app's server adds them
    core.create_project(home / "projects" / "Game", "Game")
    return core.modules["production"]


def titles(m, column):
    d = m.board()
    return [d["cards"][i]["title"] for c in d["columns"] if c["id"] == column for i in c["cards"]]


def on_disk(m):
    return json.loads(m.file.read_text(encoding="utf-8"))


def test_a_new_board_writes_nothing_until_it_is_used(board):
    assert [c["name"] for c in board.board()["columns"]] == ["Ideas", "To do", "In progress", "To try", "Done"]
    assert not board.file.exists()
    board.add([{"title": "Draw the map"}], "todo")
    assert board.file.name == "board.json" and board.file.parent.name == "production"
    assert [c["title"] for c in on_disk(board)["cards"].values()] == ["Draw the map"]


def test_cards_move_in_order_and_names_in_any_script_work(board):
    a, b, c = board.add([{"title": "Città perduta"}, {"title": "Замок"}, {"title": "城の音楽 🎵", "person": "Žofie 🦊"}], "todo")
    board.move([c], "todo", before=a)
    assert titles(board, "todo") == ["城の音楽 🎵", "Città perduta", "Замок"]
    board.move([b, c], "doing")
    assert titles(board, "doing") == ["Замок", "城の音楽 🎵"] and titles(board, "todo") == ["Città perduta"]
    assert "城の音楽 🎵" in board.file.read_text(encoding="utf-8")
    for bad in (lambda: board.move([a], "nowhere"), lambda: board.move([a, a], "doing"), lambda: board.move(["c0"], "doing"),
                lambda: board.move([a], "doing", before=a), lambda: board.move([a], "doing", before="c0"), lambda: board.move([], "doing")):
        with pytest.raises(ValueError):
            bad()
    assert titles(board, "todo") == ["Città perduta"]


@pytest.mark.parametrize("fields, why", [
    ({"title": "   "}, "can't be empty"), ({"title": 3}, "is text"), ({"title": "x" * 201}, "up to 200"),
    ({"due": "tomorrow"}, "a day such as"), ({"due": "2030-02-31"}, "a day such as"), ({"person": 4}, "is text"),
    ({"labels": ["nope"]}, "No label nope"), ({"labels": ["art", "art"]}, "each once"),
    ({"checklist": [{"text": ""}]}, "can't be empty"), ({"checklist": [{"text": "a", "done": "yes"}]}, "checklist"),
    ({"links": ["scene:nowhere"]}, "Not in the project"), ({"links": ["asset:game/no.png"]}, "Not in the project"),
    ({"links": ["door:x"]}, "isn't a link"), ({"links": ["scene:"]}, "isn't a link"), ({"colour": "red"}, "Unknown fields"),
])
def test_what_is_wrong_is_refused_and_nothing_changes(board, fields, why):
    cid, = board.add([{"title": "A card"}])
    before = board.file.read_bytes()
    with pytest.raises(ValueError, match=why):
        board.update(cid, fields)
    with pytest.raises(ValueError, match=why):      # one wrong card: none of them is added
        board.add([{"title": "Fine"}, {"title": "Bad", **fields}])
    assert board.file.read_bytes() == before


def test_undo_and_redo_every_kind_of_change(board):
    a, b = board.add([{"title": "A"}, {"title": "B"}], "todo")
    states = [json.dumps(board.board())]
    steps = [lambda: board.update(a, {"description": "Text", "labels": ["bug"], "checklist": [{"text": "one", "done": True}]}),
             lambda: board.move([a], "done"), lambda: board.archive([b]), lambda: board.column_add("Polish"),
             lambda: board.column_set("try", {"name": "Playtest"}), lambda: board.column_move("done", "ideas"),
             lambda: board.column_remove("done", "ideas"), lambda: board.label_add("Story", 4), lambda: board.label_remove("bug")]
    for s in steps:
        s()
        states.append(json.dumps(board.board()))
    assert len(set(states)) == len(states)
    for want in reversed(states[:-1]):
        board.undo()
        assert json.loads(json.dumps(board.board())) == json.loads(want) == on_disk(board)
    for want in states[1:]:
        board.undo(redo=True)
        assert on_disk(board) == json.loads(want)
    with pytest.raises(ValueError, match="no change to the board to redo"):
        board.undo(redo=True)
    board.undo()
    board.update(a, {"title": "Another way"})       # a new change: what was undone can't be redone over it
    with pytest.raises(ValueError, match="redo"):
        board.undo(redo=True)


def test_a_change_that_changes_nothing_is_not_a_step(board):
    cid, = board.add([{"title": "A"}])
    n = len(board._undo)
    board.update(cid, {"title": " A "})
    board.column_set("todo", {"done": False})
    assert len(board._undo) == n


def test_the_archive_keeps_cards_and_puts_them_back(board):
    a, b = board.add([{"title": "A"}, {"title": "B"}], "try")
    board.archive([a, b])
    assert titles(board, "try") == [] and set(board.index()["archived"]) == {a, b}
    with pytest.raises(ValueError, match="is archived"):
        board.update(a, {"title": "C"})
    assert board.restore([a]) == {"restored": {a: "try"}}
    board.column_remove("try", "todo")
    assert board.restore([b]) == {"restored": {b: "ideas"}}     # its column is gone: the first one, and it says so
    with pytest.raises(ValueError, match="isn't archived"):
        board.restore([b])


def test_columns_are_never_lost_with_their_cards(board):
    board.add([{"title": "A"}], "todo")
    with pytest.raises(ValueError, match="choose the column"):
        board.column_remove("todo")
    with pytest.raises(ValueError, match="already"):
        board.column_add("IDEAS")
    assert board.column_remove("todo", "done") == {"moved": 1}
    assert titles(board, "done") == ["A"]
    for c in ("ideas", "doing", "try"):
        board.column_remove(c)
    with pytest.raises(ValueError, match="last one"):
        board.column_remove("done")


def test_links_follow_ids_through_every_module_and_through_undo(board, core):
    core.call_tool("world_add", {"scenes": [{"name": "Kitchen", "id": "kitchen"}]})
    core.call_tool("character_new", {"name": "Elda", "id": "elda"})
    chart = core.call("puzzles.create_chart", "The cake", 1)
    assets = core.modules["assets"]
    assets.put("library", "art/cake.txt", b"a cake")
    links = ["scene:kitchen", "character:elda", f"chart:{chart}", "asset:library/art/cake.txt"]
    cid, = board.add([{"title": "Bake", "links": links}])
    old, = board.add([{"title": "Archived", "links": ["scene:kitchen"]}])
    board.archive([old])
    refs = board.refs()
    assert [refs[r]["name"] for r in links] == ["Kitchen", "Elda", "The cake", "cake.txt"] and all(refs[r]["there"] for r in links)
    assert refs["scene:kitchen"]["act"] == "1"
    board.update(cid, {"title": "Bake a cake"})

    core.call_tool("world_change_scene_id", {"id": "kitchen", "new_id": "bakery"})
    core.call_tool("character_change_id", {"id": "elda", "new_id": "zelda"})
    assets.move("library", [["art/cake.txt", "art/pie.txt"]])
    now = ["scene:bakery", "character:zelda", f"chart:{chart}", "asset:library/art/pie.txt"]
    assert board.board()["cards"][cid]["links"] == now and board.board()["cards"][old]["links"] == ["scene:bakery"]
    board.undo()            # the older change is taken back, the new ids stay
    assert board.board()["cards"][cid]["title"] == "Bake" and board.board()["cards"][cid]["links"] == now
    assets.undo()
    assert "asset:library/art/cake.txt" in board.board()["cards"][cid]["links"]

    core.call_tool("world_delete_scene", {"id": "bakery"})      # a link that broke stays, and shows as gone
    assert board.refs()["scene:bakery"]["there"] is False
    board.update(cid, {"links": board.board()["cards"][cid]["links"], "person": "Ada"})
    assert "scene:bakery" in board.board()["cards"][cid]["links"]


def test_finding_what_to_link(board, core):
    core.call_tool("world_add", {"scenes": [{"name": "Old kitchen"}, {"name": "Garden"}]})
    core.modules["assets"].put("library", "art/kitchen.png", b"x")
    assert {x["ref"] for x in board.find_targets("kitchen")} == {"scene:old_kitchen", "asset:library/art/kitchen.png"}
    assert any(x["ref"] == "scene:garden" for x in board.find_targets(""))
    assert not any(x["ref"].startswith("asset:") for x in board.find_targets(""))


@pytest.mark.parametrize("raw", [
    "{oops", "[]", '{"v": 1}', '{"v": 99, "columns": [{"id": "a", "name": "A", "cards": []}], "labels": [], "cards": {}}',
    '{"v": 1, "columns": [{"id": "a", "name": "A", "cards": [3]}], "labels": [], "cards": {}}',
    '{"v": 1, "columns": [{"id": "a", "name": "A", "cards": []}], "labels": [], "cards": {"x": {"title": 4}}}'])
def test_a_file_it_cannot_read_is_said_and_never_written_over(board, core, raw):
    board.file.parent.mkdir(parents=True, exist_ok=True)
    board.file.write_text(raw, encoding="utf-8")
    assert "can't be read" in board.index()["damaged"] and board.summary()["problems"]
    with pytest.raises(ValueError, match="can't be read"):
        board.add([{"title": "A"}])
    assert board.cards() == [] and board.rename_ref("scene", "a", "b")["cards"] == 0
    assert core.call_tool("cassetto_search", {"query": "anything"})["total"] == 0      # the rest of the suite still works
    assert board.file.read_text(encoding="utf-8") == raw


def test_a_file_edited_by_hand_loses_no_card(board, core):
    a, b = board.add([{"title": "A"}, {"title": "B"}], "todo")
    d = on_disk(board)
    d["columns"][1]["cards"] = [a, a, "ghost"]
    d["cards"][a]["mine"] = "kept"
    board.file.write_text(json.dumps(d), encoding="utf-8")
    assert core.check_changes() == ["production"]
    i = board.index()
    assert len(i["problems"]) == 3 and i["undo"] == ""      # the undo's steps were about another board
    assert titles(board, "todo") == ["A"] and titles(board, "ideas") == ["B"]
    board.update(a, {"title": "A2"})
    assert on_disk(board)["cards"][a]["mine"] == "kept"


def test_the_board_is_in_the_exported_project_and_reopens(board, core, home):
    board.add([{"title": "Kept"}], "doing")
    path = core.project.path
    core.close_project()
    core.open_project(path)
    assert titles(core.modules["production"], "doing") == ["Kept"]
    with pytest.raises(ValueError, match="no change"):
        core.modules["production"].undo()


def test_agent_tools(board, core):
    core.call_tool("world_add", {"scenes": [{"name": "Kitchen", "id": "kitchen"}]})
    made = core.call_tool("board_add", {"column": "to do", "cards": [
        {"title": "Draw the kitchen", "labels": ["Art"], "links": ["scene:kitchen"], "person": "Ada", "checklist": [{"text": "walls"}]},
        {"title": "Write the recipe", "column": "Ideas", "due": "2030-01-31"}]})["added"]
    a, b = (x["id"] for x in made)
    got = core.call_tool("board_get", {"column": "To do"})
    assert got["cards"] == [{"id": a, "title": "Draw the kitchen", "column": "To do", "labels": ["Art"], "person": "Ada",
                             "links": ["scene:kitchen"], "checklist": "0/1"}] and got["people"] == ["Ada"]
    for f, want in (({"label": "art"}, [a]), ({"person": "ada"}, [a]), ({"link": "scene:kitchen"}, [a]), ({"query": "recipe"}, [b]), ({"limit": 1}, [b])):
        assert [x["id"] for x in core.call_tool("board_get", f)["cards"]] == want
    assert core.call_tool("board_get", {"limit": 1})["next_offset"] == 1
    assert core.call_tool("board_get", {"card": a})["checklist"] == [{"text": "walls", "done": False}]
    core.call_tool("board_move", {"cards": [b], "column": "To do", "before": a})
    assert titles(board, "todo") == ["Write the recipe", "Draw the kitchen"]
    core.call_tool("board_move", {"cards": [a], "archive": True})
    assert [x["id"] for x in core.call_tool("board_get", {"archived": True})["cards"]] == [a]
    assert core.call_tool("board_move", {"cards": [a], "column": "done"})["back_from_archive"] == [a]
    assert core.call_tool("board_undo", {}) == {"undone": "Moved a card"}
    for name, args in (("board_add", {"cards": [{"title": "X", "labels": ["nope"]}]}), ("board_add", {"cards": ["x"]}), ("board_add", {"cards": []}),
                       ("board_add", {"cards": [{"title": "X"}], "column": "Nope"}), ("board_move", {"cards": [b]}),
                       ("board_move", {"cards": [b], "column": "Done", "archive": True}), ("board_get", {"column": "Nope"}), ("board_get", {"card": "c0"})):
        with pytest.raises(ValueError):
            core.call_tool(name, args)
    hits = core.call_tool("cassetto_search", {"query": "recipe"})["hits"]
    assert [(h["kind"], h["card"], h["column"]) for h in hits] == [("card", b, "To do")]
    assert core.call_tool("cassetto_show", {"module": "production", "card": b})["target"] == {"card": b}
    with pytest.raises(ValueError, match="No card"):
        core.call_tool("cassetto_show", {"module": "production", "card": "c0"})
    with pytest.raises(ValueError, match="doesn't show card"):
        core.call_tool("cassetto_show", {"module": "assets", "card": b})


def test_http(board, core):
    from cassetto.core.server import serve_in_thread
    srv = serve_in_thread(core, 0)

    def req(method, path, body=None, header=True):
        r = urllib.request.Request(srv.url + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json", **({"X-Cassetto": "1"} if header else {})})
        try:
            with urllib.request.urlopen(r, timeout=10) as x:
                return x.status, json.loads(x.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        st, out = req("POST", "api/production/add", {"cards": [{"title": "A"}], "column": "todo"})
        cid, = out["result"]
        assert st == 200 and out["board"]["cards"][cid]["title"] == "A" and out["board"]["undo"] == "Added a card"
        assert any(e["type"] == "production.changed" for e in core.events.since(0))
        assert req("POST", "api/production/update", {"id": cid, "fields": {"title": ""}})[0] == 400
        assert req("POST", "api/production/update", {"id": cid, "fields": None})[0] == 400
        assert req("POST", "api/production/move", {"cards": "x", "column": "done"})[0] == 400
        assert req("POST", "api/production/add", {"cards": [{"title": "B"}]}, header=False)[0] == 403
        assert req("POST", "api/production/nope", {})[0] == 404
        assert req("POST", "api/production/undo", {})[1]["result"] == {"undone": "Added a card"}
        assert req("GET", "api/production/board")[1]["cards"] == {}
        assert req("GET", "api/production/refs") == (200, {"refs": {}})
        # a file that breaks between the page's two reads: both say so the same way, neither is an error
        board.file.write_text("{oops", encoding="utf-8")
        st, out = req("GET", "api/production/refs")
        assert st == 200 and "can't be read" in out["damaged"] and out == req("GET", "api/production/board")[1]
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_big_board_stays_quick(board):
    import time
    ids = []
    for n in range(20):
        ids += board.add([{"title": f"Card {n} {i}"} for i in range(200)], "todo")
    t = time.monotonic()
    for i in ids[:10]:
        board.move([i], "done", before="")
    assert time.monotonic() - t < 10      # seconds for ten changes to 4000 cards, on a slow machine
    assert len(titles(board, "done")) == 10 and len(titles(board, "todo")) == 3990
