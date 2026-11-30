"""The shell's Files panel: the linked game's folder, read one folder at a time, found by name, opened with the
computer's program. Read only, for any engine, any script, and nothing outside the game's folder."""
from __future__ import annotations

import json
import os
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import ROOT

sys.path.insert(0, str(ROOT / "plastico" / "tests"))
from game_fixtures import files_of, make_generic_2d  # noqa: E402


def _game(home: Path) -> Path:
    """A Godot platformer with art and sound under names in several scripts, and the engine's hidden cache."""
    g = make_generic_2d(home / "game")
    for rel, data in (("art/héros.png", b"\x89PNG" + b"0" * 2000), ("art/Ёлка.ogg", b"OggS"), ("art/木の家.glb", b"glTF"),
                      ("art/🎲 dice.json", b"{}"), ("art/sub/deep_Hero_walk.png", b"x"), (".godot/editor/cache.cfg", b"x"),
                      ("README.md", b"# hi"), ("tools/build.bat", b"echo"), ("empty/.keep", b"")):
        f = g / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    return g


@pytest.fixture
def linked(core, home, monkeypatch):
    """A project linked to the game; every program Cassetto would start is recorded instead."""
    from cassetto.integrations import game_files
    g = _game(home)
    core.create_project(home / "p", "P", {"plastico": {"godot": str(g)}})
    started = []
    monkeypatch.setattr(game_files, "_launch", lambda cmd, path: started.append((cmd, path)))
    return core, g, started


def test_no_game_linked_says_so(core, home):
    from cassetto.integrations import game_files
    r = game_files.list_folder(core, "")
    assert r["linked"] is False and r["entries"] == [] and "isn't linked to a game" in r["why"]
    core.create_project(home / "p", "P", {})
    r = game_files.list_folder(core, "")
    assert r["linked"] is False and "isn't linked" in r["why"]
    assert game_files.find(core, "hero")["hits"] == []
    with pytest.raises(game_files.GameFilesError, match="isn't linked"):
        game_files.open_path(core, "README.md")


def test_one_folder_at_a_time_folders_first_hidden_counted(linked):
    from cassetto.integrations import game_files
    core, g, _ = linked
    before = files_of(g)
    top = game_files.list_folder(core, "")
    assert top["found"] and top["name"] == "Platformer" and top["path"] == ""
    names = [e["name"] for e in top["entries"]]
    assert names[:8] == ["addons", "art", "autoload", "empty", "levels", "pieces", "tools", "ui"]  # folders first, by name
    assert names[8:] == ["project.godot", "README.md"] and top["hidden"] == 1                    # .godot left out
    readme = top["entries"][-1]
    assert readme == {"name": "README.md", "path": "README.md", "dir": False, "kind": "text", "size": 4,
                      "modified": readme["modified"]} and readme["modified"] > 0
    art = game_files.list_folder(core, "art")
    kinds = {unicodedata.normalize("NFC", e["name"]): (e["kind"], e["path"]) for e in art["entries"]}
    assert kinds["sub"] == ("folder", "art/sub")
    assert kinds["héros.png"][0] == "image" and kinds["Ёлка.ogg"][0] == "audio" and kinds["木の家.glb"][0] == "model"
    assert kinds["🎲 dice.json"] == ("data", "art/🎲 dice.json")
    assert game_files.list_folder(core, "art/sub")["entries"][0]["path"] == "art/sub/deep_Hero_walk.png"
    assert game_files.list_folder(core, "art\\sub")["path"] == "art/sub"                       # Windows' separator too
    assert game_files.list_folder(core, "empty")["entries"] == [] and game_files.list_folder(core, "empty")["hidden"] == 1
    assert files_of(g) == before                                                                  # nothing written


def test_a_huge_folder_is_counted_past_the_limit(linked, monkeypatch):
    from cassetto.integrations import game_files
    core, g, _ = linked
    for i in range(30):
        (g / "levels" / f"extra_{i:02}.tscn").write_text("", encoding="utf-8")
    monkeypatch.setattr(game_files, "MAX_ENTRIES", 10)
    r = game_files.list_folder(core, "levels")
    assert len(r["entries"]) == 10 and r["more"] == 23


def test_nothing_outside_the_game_folder(linked, home):
    from cassetto.integrations import game_files
    core, g, started = linked
    (home / "secret.txt").write_text("no", encoding="utf-8")
    for bad in ("..", "../secret.txt", "art/../../secret.txt", str(home / "secret.txt"), "/etc"):
        with pytest.raises(game_files.GameFilesError):
            game_files.list_folder(core, bad)
        with pytest.raises(game_files.GameFilesError):
            game_files.open_path(core, bad, "show")
    with pytest.raises(game_files.GameFilesError, match="is a file"):
        game_files.list_folder(core, "README.md")
    with pytest.raises(game_files.GameFilesError, match="no folder"):
        game_files.list_folder(core, "nowhere")
    assert started == []


def test_a_link_leading_out_of_the_game_is_refused(linked, home):
    from cassetto.integrations import game_files
    core, g, _ = linked
    (home / "outside").mkdir()
    try:
        os.symlink(home / "outside", g / "elsewhere", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this computer can't make symbolic links")
    with pytest.raises(game_files.GameFilesError, match="outside the game"):
        game_files.list_folder(core, "elsewhere")


def test_find_by_name_in_any_case_and_script(linked):
    from cassetto.integrations import game_files
    core, g, _ = linked
    r = game_files.find(core, "HERO")
    assert [h["path"] for h in r["hits"]] == ["art/sub/deep_Hero_walk.png"]          # héros isn't hero
    assert [h["path"] for h in game_files.find(core, "héros")["hits"]] == ["art/héros.png"]
    decomposed = unicodedata.normalize("NFD", "héros")                                # as macOS writes names
    assert [h["path"] for h in game_files.find(core, decomposed)["hits"]] == ["art/héros.png"]
    assert [h["name"] for h in game_files.find(core, "ёлка")["hits"]] == ["Ёлка.ogg"]
    assert len(game_files.find(core, "木")["hits"]) == 1 and len(game_files.find(core, "🎲")["hits"]) == 1
    hits = game_files.find(core, "level")["hits"]
    assert [h["path"] for h in hits] == ["levels", "levels/level_1.gd", "levels/level_1.tscn", "levels/level_2.tscn"]
    assert game_files.find(core, "cache")["hits"] == []                               # hidden folders aren't searched
    assert game_files.find(core, "  ")["hits"] == []


def test_find_stops_and_says_so(linked, monkeypatch):
    from cassetto.integrations import game_files
    core, g, _ = linked
    monkeypatch.setattr(game_files, "FIND_MAX", 2)
    r = game_files.find(core, "level")
    assert len(r["hits"]) == 2 and r["more"] is True and r["stopped"] is False
    monkeypatch.setattr(game_files, "FIND_LOOK", 3)
    r = game_files.find(core, "zzz")
    assert r["hits"] == [] and r["stopped"] is True


def test_open_and_show_say_what_they_did_and_refuse_programs(linked):
    from cassetto.integrations import game_files
    core, g, started = linked
    r = game_files.open_path(core, "art/héros.png")
    assert r == {"done": "open", "path": "art/héros.png", "text": "Opened “art/héros.png”."}
    assert started[-1][1] == (g / "art" / "héros.png").resolve()
    assert game_files.open_path(core, "levels", "show")["text"] == "Showed “levels” in the file manager."
    with pytest.raises(game_files.GameFilesError, match="is a folder"):
        game_files.open_path(core, "levels")
    with pytest.raises(game_files.GameFilesError, match="would run as a program"):
        game_files.open_path(core, "tools/build.bat")
    assert game_files.open_path(core, "tools/build.bat", "show")["done"] == "show"   # shown, never run
    with pytest.raises(game_files.GameFilesError, match="any more"):
        game_files.open_path(core, "art/gone.png")
    with pytest.raises(game_files.GameFilesError, match="open.*show"):
        game_files.open_path(core, "README.md", "delete")
    assert len(started) == 3


def test_the_command_for_each_system(tmp_path, monkeypatch):
    from cassetto.integrations import game_files
    f = tmp_path / "a b.png"
    assert game_files.command(f, "open", "win32") is None                   # os.startfile
    assert game_files.command(f, "show", "win32") == ["explorer", "/select,", str(f)]
    assert game_files.command(f, "open", "darwin") == ["open", str(f)]
    assert game_files.command(f, "show", "darwin") == ["open", "-R", str(f)]
    assert game_files.command(f, "open", "linux") == ["xdg-open", str(f)]
    monkeypatch.setattr(game_files.shutil, "which", lambda name: None)
    assert game_files.command(f, "show", "linux") == ["xdg-open", str(tmp_path)]
    monkeypatch.setattr(game_files.shutil, "which", lambda name: "/usr/bin/" + name)
    cmd = game_files.command(f, "show", "linux")
    assert cmd[0] == "dbus-send" and f"array:string:{f.as_uri()}" in cmd


def test_a_game_that_went_away_is_reported(linked):
    import shutil

    from cassetto.integrations import game_files
    core, g, _ = linked
    shutil.rmtree(g)
    r = game_files.list_folder(core, "")
    assert r["linked"] is True and r["found"] is False and "isn't at" in r["why"]


def test_the_files_api(linked):
    from cassetto.core.server import serve_in_thread
    core, g, started = linked
    srv = serve_in_thread(core, 0)

    def call(method, path, body=None, header=True):
        req = urllib.request.Request(srv.url.rstrip("/") + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"X-Cassetto": "1"} if header else {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        st, r = call("GET", "/api/core/game-files?path=" + urllib.request.quote("art"))
        assert st == 200 and any(e["name"] == "sub" for e in r["entries"])
        st, r = call("GET", "/api/core/game-files/find?q=" + urllib.request.quote("Ёлка"))
        assert st == 200 and [h["path"] for h in r["hits"]] == ["art/Ёлка.ogg"]
        st, r = call("GET", "/api/core/game-files?path=..")
        assert st == 400 and "isn't a path inside" in r["error"]
        # another site's page can't ask (no body: Windows may drop a refused request's unread body mid-answer)
        st, r = call("POST", "/api/core/game-files/open", header=False)
        assert st == 403 and started == []
        st, r = call("POST", "/api/core/game-files/open", {"path": "README.md"})
        assert st == 200 and r["done"] == "open" and len(started) == 1
        st, r = call("POST", "/api/core/game-files/open", {"path": 3})
        assert st == 400
    finally:
        srv.shutdown()
        srv.server_close()
