"""The Assets module: every file of the linked game (through its connector) and of the project's own library, what
uses what, the world's scenes they are in, what is written about them, and changing the files with every reference
following and undo. Games here are small Godot games made in a temporary folder (never a real one)."""
from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest


def _png(w=8, h=8, color=(200, 40, 40, 255)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def _noise(w=48, h=48) -> bytes:
    """A picture over 1 KB (the duplicates check skips tiny files), always the same."""
    from PIL import Image
    import random
    rnd = random.Random(7)
    buf = io.BytesIO()
    Image.frombytes("RGB", (w, h), bytes(rnd.randrange(256) for _ in range(w * h * 3))).save(buf, "PNG")
    return buf.getvalue()


def _w(root: Path, rel: str, data) -> None:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data) if isinstance(data, bytes) else f.write_text(data, encoding="utf-8")


def make_game(root: Path) -> Path:
    """An ordinary Godot 4 game: a level whose scene uses a backdrop (by path and uid), a coin piece using its picture
    by uid only, a sound its script preloads, a picture nothing uses, and a picture the level names that isn't there."""
    _w(root, "project.godot", 'config_version=5\n\n[application]\n\nconfig/name="Coins"\nrun/main_scene="uid://lvl1"\n'
       'config/features=PackedStringArray("4.4")\n')
    _w(root, "levels/level_1.tscn",
       '[gd_scene format=3 uid="uid://lvl1"]\n\n'
       '[ext_resource type="Script" path="res://levels/level_1.gd" id="1"]\n'
       '[ext_resource type="Texture2D" uid="uid://bgtex" path="res://art/bg.png" id="2"]\n'
       '[ext_resource type="PackedScene" path="res://pieces/coin.tscn" id="3"]\n'
       '[ext_resource type="Texture2D" path="res://art/gone.png" id="4"]\n\n'
       '[node name="Level1" type="Node2D"]\nscript = ExtResource("1")\n\n'
       '[node name="Bg" type="Sprite2D" parent="."]\ntexture = ExtResource("2")\n\n'
       '[node name="Coin" parent="." instance=ExtResource("3")]\n')
    _w(root, "levels/level_1.gd", 'extends Node2D\nconst JUMP := preload("res://sfx/jump.ogg")\n'
       'func next(n):\n\tget_tree().change_scene_to_file("res://levels/level_%d.tscn" % n)\n')
    _w(root, "pieces/coin.tscn", '[gd_scene format=3 uid="uid://coin1"]\n\n[ext_resource type="Texture2D" uid="uid://cointex" id="1"]\n\n'
       '[node name="Coin" type="Sprite2D"]\ntexture = ExtResource("1")\n')
    for name, uid, color in (("bg", "bgtex", (20, 90, 160, 255)), ("coin", "cointex", (230, 200, 30, 255)), ("unused", "unusedtex", (1, 2, 3, 255))):
        _w(root, f"art/{name}.png", _png(16, 16, color))
        _w(root, f"art/{name}.png.import", f'[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\nuid="uid://{uid}"\n'
           f'path="res://.godot/imported/{name}.png-0.ctex"\n\n[deps]\n\nsource_file="res://art/{name}.png"\n')
    _w(root, "sfx/jump.ogg", b"OggS" + bytes(range(256)) * 8)
    _w(root, ".godot/imported/bg.png-0.ctex", b"x" * 100)
    _w(root, "addons/thing/icon.png", _png())
    return root


@pytest.fixture
def game(home):
    return make_game(home / "games" / "coins")


@pytest.fixture
def assets(core, home, game):
    core.create_project(home / "projects" / "Coins", "Coins", {"plastico": {"game": str(game)}})
    return core.modules["assets"]


def by(m):
    return {a["key"]: a for a in m.assets()}


def test_reads_the_game_by_kind_with_what_uses_what(assets, game):
    a = by(assets)
    assert "game/art/bg.png" in a and "game/sfx/jump.ogg" in a and "game/levels/level_1.tscn" in a
    assert not any(k.endswith((".import", ".uid")) or "/.godot/" in k or "addons/" in k for k in a)   # the engine's own files
    assert a["game/art/bg.png"]["kind"] == "image" and a["game/art/bg.png"]["w"] == 16
    assert a["game/sfx/jump.ogg"]["kind"] == "audio" and a["game/levels/level_1.tscn"]["kind"] == "scene"
    assert a["game/levels/level_1.gd"]["kind"] == "script" and a["game/project.godot"]["kind"] == "data"
    # uses, by path, by uid only, and from code
    assert a["game/levels/level_1.tscn"]["uses"] == ["game/levels/level_1.gd", "game/art/bg.png", "game/pieces/coin.tscn"]
    assert a["game/art/coin.png"]["used_by"] == ["game/pieces/coin.tscn"]
    assert a["game/sfx/jump.ogg"]["used_by"] == ["game/levels/level_1.gd"]
    # the world's scene, and everything it uses down through its pieces
    sid = a["game/levels/level_1.tscn"]["scene"]
    assert sid and sid in a["game/art/coin.png"]["scenes"] and sid in a["game/sfx/jump.ogg"]["scenes"]
    checks = {c["id"]: c for c in assets.checks()}
    assert checks["missing"]["names"] == ["res://art/gone.png"]          # named, not there (a path made in code isn't)
    assert "game/art/unused.png" in checks["unused"]["keys"] and "game/art/bg.png" not in checks["unused"]["keys"]
    assert assets.summary_iface()["missing"] == 1
    fr = assets.for_refs([f"scene:{sid}"])[f"scene:{sid}"]
    assert {x["key"] for x in fr} >= {"game/art/bg.png", "game/art/coin.png", "game/sfx/jump.ogg"}


def test_move_follows_every_reference_and_undo_puts_it_back(assets, game):
    assets.set_meta(["game/art/bg.png"], {"status": "draft", "tags": ["backdrop"]})
    before = (game / "levels/level_1.tscn").read_text(encoding="utf-8")
    out = assets.move("game", [["art/bg.png", "art/backdrops/bg_day.png"]])
    assert out["references_changed"] == ["levels/level_1.tscn"]
    t = (game / "levels/level_1.tscn").read_text(encoding="utf-8")
    assert 'path="res://art/backdrops/bg_day.png"' in t and "res://art/bg.png" not in t
    assert (game / "art/backdrops/bg_day.png.import").is_file() and not (game / "art/bg.png.import").exists()
    assert 'source_file="res://art/backdrops/bg_day.png"' in (game / "art/backdrops/bg_day.png.import").read_text(encoding="utf-8")
    a = by(assets)
    assert a["game/art/backdrops/bg_day.png"]["status"] == "draft" and a["game/art/backdrops/bg_day.png"]["tags"] == ["backdrop"]
    assert a["game/art/backdrops/bg_day.png"]["used_by"] == ["game/levels/level_1.tscn"]
    assert assets.last_change()["op"] == "move"
    assets.undo()
    assert (game / "levels/level_1.tscn").read_text(encoding="utf-8") == before
    assert (game / "art/bg.png").is_file() and (game / "art/bg.png.import").is_file() and not (game / "art/backdrops").exists()
    assert by(assets)["game/art/bg.png"]["status"] == "draft"         # what was written about it came back too
    with pytest.raises(ValueError, match="no change"):
        assets.undo()


def test_refuses_what_would_break_or_isnt_a_path(assets, game):
    for bad in ("../x.png", "/abs.png", "art/.hidden.png", "art/noext", "a//b.png", "art/x?.png", " art/x.png"):
        with pytest.raises(ValueError):
            assets.put("game", bad, b"x")
    with pytest.raises(ValueError, match="already"):
        assets.put("game", "art/bg.png", _png())
    with pytest.raises(ValueError, match="isn't the game's assets"):
        assets.put("game", "addons/x.png", _png())
    with pytest.raises(ValueError, match="engine's own"):
        assets.put("game", "art/bg.png.import", b"x")
    with pytest.raises(ValueError, match="extension"):
        assets.move("game", [["art/bg.png", "art/bg.jpg"]])
    with pytest.raises(ValueError, match="already"):
        assets.move("game", [["art/bg.png", "art/coin.png"]])
    with pytest.raises(ValueError, match="scene .* of the world"):
        assets.move("game", [["levels/level_1.tscn", "levels/first.tscn"]])
    with pytest.raises(ValueError, match="used by levels/level_1.tscn"):
        assets.delete("game", ["art/bg.png"])
    with pytest.raises(ValueError, match="scene .* of the world"):
        assets.delete("game", ["levels/level_1.tscn"])
    assert (game / "art/bg.png").is_file()                            # nothing refused was written
    out = assets.delete("game", ["art/bg.png"], force=True)
    assert out["left_broken"] == {"art/bg.png": ["levels/level_1.tscn"]} and not (game / "art/bg.png.import").exists()
    assert "res://art/bg.png" in {c["id"]: c for c in assets.checks()}["missing"]["names"]
    assets.undo()
    assert (game / "art/bg.png").is_file() and (game / "art/bg.png.import").is_file()


def test_nothing_is_written_while_the_editor_has_the_game(assets, game, monkeypatch):
    from plastico.connectors import godot_assets
    monkeypatch.setattr(godot_assets, "editor_open", lambda p: True)
    with pytest.raises(ValueError, match="editor has it open"):
        assets.put("game", "art/new.png", _png())
    assert assets.index()["write"]["game"]["on"] is False
    assets.put("library", "concept/new.png", _png())                  # the library isn't the game's


def test_put_and_replace_with_names_in_any_script(assets, game):
    for name in ("art/café_crème.png", "art/日本/桜.png", "art/Привет 🙂.png"):
        assets.put("game", name, _png())
        assert (game / name).is_file()
    assets.put("game", "art/日本/桜.png", _png(32, 32), replace=True)
    assert by(assets)["game/art/日本/桜.png"]["w"] == 32
    with pytest.raises(ValueError, match="no art/none.png"):
        assets.put("game", "art/none.png", _png(), replace=True)
    out = assets.move("game", [["art/Привет 🙂.png", "art/日本/Привет 🙂.png"]])
    assert out["moved"] == [{"from": "art/Привет 🙂.png", "to": "art/日本/Привет 🙂.png"}]


def test_the_library_works_without_a_game(core, home):
    core.create_project(home / "projects" / "Plan", "Plan")
    m = core.modules["assets"]
    ix = m.index()
    assert ix["linked"] is False and ix["write"]["library"]["on"] and not ix["write"]["game"]["on"]
    with pytest.raises(ValueError, match="No game is linked"):
        m.put("game", "a.png", _png())
    m.put("library", "refs/mood.png", _noise())
    m.put("library", "refs/copy.png", _noise())                       # the same content twice
    dup = {c["id"]: c for c in m.checks()}["duplicates"]
    assert dup["groups"] == [["library/refs/copy.png", "library/refs/mood.png"]]
    m.move("library", [["refs/mood.png", "mood/board.png"]])
    assert (m.lib_dir / "mood/board.png").is_file() and not (m.lib_dir / "refs/mood.png").exists()
    m.delete("library", ["mood/board.png"])
    m.undo()
    assert (m.lib_dir / "mood/board.png").is_file()
    # undoing an add takes away the folders it made, all the way up (a regression: one stayed behind)
    m.put("library", "deep/ünï/日本/a.png", _png())
    m.undo()
    assert not (m.lib_dir / "deep").exists() and m.lib_dir.is_dir()


def test_what_is_written_is_checked_and_links_follow_ids(assets, game, core):
    sid = by(assets)["game/levels/level_1.tscn"]["scene"]
    with pytest.raises(ValueError, match="status is"):
        assets.set_meta(["game/art/bg.png"], {"status": "done"})
    with pytest.raises(ValueError, match="No scene 'nowhere'"):
        assets.set_meta(["game/art/bg.png"], {"links": ["scene:nowhere"]})
    with pytest.raises(ValueError, match="isn't a link"):
        assets.set_meta(["game/art/bg.png"], {"links": ["kitchen"]})
    with pytest.raises(ValueError, match="Unknown fields"):
        assets.set_meta(["game/art/bg.png"], {"colour": "red"})
    with pytest.raises(ValueError, match="No asset"):
        assets.set_meta(["game/art/nope.png"], {"status": "final"})
    assert by(assets)["game/art/bg.png"]["status"] == ""               # nothing refused was kept
    assets.set_meta(["game/art/unused.png"], {"links": [f"scene:{sid}"], "origin": "third"})
    assert "game/art/unused.png" not in {c["id"]: c for c in assets.checks()}.get("unused", {"keys": []})["keys"]
    assert "game/art/unused.png" in {c["id"]: c for c in assets.checks()}["licence"]["keys"]   # someone else's, no licence
    p = assets.plan("", {"name": "Night backdrop", "links": [f"scene:{sid}"]})["id"]
    with pytest.raises(ValueError, match="status is"):
        assets.plan(p, {"status": "half"})
    # a scene's new id reaches the links (as Plastico asks when an id changes)
    core.call("assets.rename_ref", "scene", sid, "first_level")
    assert by(assets)["game/art/unused.png"]["links"] == ["scene:first_level"]
    assert assets.planned()[0]["links"] == ["scene:first_level"]
    assets.plan(p, remove=True)
    assert assets.planned() == []


def test_suggestions_say_what_has_no_picture_yet(core, home):
    from plastico import store
    core.create_project(home / "projects" / "S", "S")
    root = core.modules["plastico"].ctx.data_dir
    w = store.load("world", root)
    w["scenes"] = [{"id": "pub", "name": "Pub", "act": "1"}]
    w["people"] = [{"id": "elda", "name": "Elda"}]
    store.save(w, root=root)
    core.modules["puzzles"].write("c1", {"name": "C", "act": 1, "nodes": [{"id": "a", "kind": "item", "title": "Key", "gid": "key"}], "edges": []})
    m = core.modules["assets"]
    refs = {s["ref"] for s in m.suggestions(m.assets(), m._project())}
    assert {"scene:pub", "character:elda", "item:key"} <= refs
    m.put("library", "icons/key.png", _png())
    s = next(x for x in m.suggestions(m.assets(), m._project()) if x["ref"] == "item:key")
    assert s["maybe"] == "library/icons/key.png"                       # a picture with its name: offered, not assumed
    m.set_meta(["library/icons/key.png"], {"links": ["item:key"]})
    m.plan("", {"name": "Pub backdrop", "links": ["scene:pub"]})
    refs = {s["ref"] for s in m.suggestions(m.assets(), m._project())}
    assert "item:key" not in refs and "scene:pub" not in refs and "character:elda" in refs
    # a character's id changing in Characters reaches the links
    m.set_meta(["library/icons/key.png"], {"links": ["item:key", "character:elda"]})
    core.modules["characters"].change_id("elda", "elda_v")
    assert by(m)["library/icons/key.png"]["links"] == ["item:key", "character:elda_v"]


def test_agent_tools_and_showing(assets, core):
    from cassetto.core.tools import core_tools
    core.extra_tools = core_tools(core)
    out = core.call_tool("assets_list", {"kind": "image", "src": "game"})
    assert out["total"] == 3 and all(set(x) <= {"key", "kind", "size", "status", "wh", "used_by", "scenes", "tags"} for x in out["assets"])
    with pytest.raises(ValueError, match="kind is one of"):
        core.call_tool("assets_list", {"kind": "sprite"})
    g = core.call_tool("asset_get", {"key": "game/art/coin.png"})
    assert g["used_by"] == ["game/pieces/coin.tscn"]
    core.call_tool("asset_update", {"keys": ["game/art/bg.png", "game/art/coin.png"], "add_tags": ["level1"], "fields": {"status": "final"}})
    assert {k for k, a in by(assets).items() if "level1" in a["tags"] and a["status"] == "final"} == {"game/art/bg.png", "game/art/coin.png"}
    assert core.call_tool("assets_list", {"tag": "level1"})["total"] == 2
    ch = core.call_tool("assets_checks", {})
    assert {c["id"] for c in ch["checks"]} >= {"missing", "unused"}
    assert core.call_tool("cassetto_show", {"module": "assets", "asset": "game/art/bg.png"})["target"] == {"asset": "game/art/bg.png"}
    with pytest.raises(ValueError, match="No asset"):
        core.call_tool("cassetto_show", {"module": "assets", "asset": "game/art/none.png"})
    with pytest.raises(ValueError, match="doesn't show asset"):
        core.call_tool("cassetto_show", {"module": "plastico", "asset": "game/art/bg.png"})
    hits = core.call_tool("cassetto_search", {"query": "level1"})["hits"]
    assert {h.get("asset") for h in hits} >= {"game/art/bg.png"}
    core.call_tool("asset_delete", {"src": "game", "paths": ["art/unused.png"]})
    assert core.call_tool("assets_undo", {})["undone"].startswith("Deleted art/unused.png")
    assert "CC" not in core.call_tool("assets_credits", {})["markdown"]


def test_http_files_thumbnails_and_uploads(assets, core, game):
    from cassetto.core.server import serve_in_thread
    srv = serve_in_thread(core, 0)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        def req(method, path, body=None, ctype="application/json", header=True):
            r = urllib.request.Request(base + path, data=body, method=method)
            if header:
                r.add_header("X-Cassetto", "1")
            if body is not None:
                r.add_header("Content-Type", ctype)
            return urllib.request.urlopen(r)
        ix = json.loads(req("GET", "/api/assets/index").read())
        assert any(x["key"] == "game/art/bg.png" for x in ix["assets"])
        r = req("GET", "/api/assets/file?key=" + urllib.request.quote("game/art/bg.png") + "&w=64")
        assert r.headers["Content-Type"] == "image/png"
        r = req("GET", "/api/assets/file?key=" + urllib.request.quote("game/sfx/jump.ogg"))
        assert r.headers["Content-Type"] == "audio/ogg"
        with pytest.raises(urllib.error.HTTPError) as e:
            req("GET", "/api/assets/file?key=" + urllib.request.quote("game/../secret.txt"))
        assert e.value.code == 400
        with pytest.raises(urllib.error.HTTPError) as e:
            req("POST", "/api/assets/put?src=game&path=art/x.png", _png(), "application/octet-stream", header=False)
        assert e.value.code == 403
        out = json.loads(req("POST", "/api/assets/put?src=game&path=" + urllib.request.quote("art/new ☕.png"), _png(), "application/octet-stream").read())
        assert out["key"] == "game/art/new ☕.png" and (game / "art/new ☕.png").is_file()
        assert "Assets" in req("GET", "/m/assets/").read().decode()
    finally:
        srv.shutdown()


def test_redo_brings_an_undone_change_back(assets, game, core):
    """Undo keeps what it replaces, so redo does the change again: a move with every reference that followed it and
    what is written about the file; undo takes it back again. A new change ends what can be redone."""
    assets.set_meta(["game/art/bg.png"], {"status": "draft"})
    assets.move("game", [["art/bg.png", "art/backdrops/bg_day.png"]])
    moved = (game / "levels/level_1.tscn").read_text(encoding="utf-8")
    assert assets.next_redo() is None
    assets.undo()
    assert assets.next_redo()["text"] == assets.index()["next"]["text"] != ""
    out = assets.redo()
    assert out["redone"] and (game / "levels/level_1.tscn").read_text(encoding="utf-8") == moved
    assert (game / "art/backdrops/bg_day.png").is_file() and not (game / "art/bg.png").exists()
    assert by(assets)["game/art/backdrops/bg_day.png"]["status"] == "draft"      # what was written follows it again
    assert assets.next_redo() is None
    with pytest.raises(ValueError, match="no change to the files to redo"):
        assets.redo()
    assets.undo()                                    # the redone change can be undone again
    assert (game / "art/bg.png").is_file() and not (game / "art/backdrops").exists()
    # a new change: what was undone can't be redone any more (it would undo the new one)
    assets.put("game", "art/new.png", _png())
    assert assets.next_redo() is None
    with pytest.raises(ValueError, match="no change to the files to redo"):
        assets.redo()


def test_redo_in_the_library_and_for_agents(core, home):
    core.create_project(home / "projects" / "Redo", "Redo")
    m = core.modules["assets"]
    m.put("library", "refs/été.png", _png())
    m.delete("library", ["refs/été.png"])
    m.undo()
    assert (m.lib_dir / "refs/été.png").is_file()
    assert core.call_tool("assets_redo", {})["redone"].startswith("Deleted refs/été.png")
    assert not (m.lib_dir / "refs/été.png").exists()
    m.undo()
    m.undo()                                         # and the add before it
    assert not (m.lib_dir / "refs").exists()
    m.redo()                                         # the add again, then the delete again
    assert (m.lib_dir / "refs/été.png").is_file()
    m.redo()
    assert not (m.lib_dir / "refs/été.png").exists()
