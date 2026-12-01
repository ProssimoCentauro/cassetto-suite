"""Saves while another program has the file open, which Windows refuses to replace, and reads while it is replaced,
which Windows refuses too: each waits a little and gets there, or says why it couldn't. What was saved stays whole, and
a read that was refused is never an empty file. Elsewhere the refusal is made up, so it is tested on every system."""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from plastico import files, store

from cassetto.core import project as projects
from cassetto.core import settings
from cassetto.core.agent import registry


def refusal(code=32):
    e = PermissionError(13, "The file is being used by another process")
    e.winerror = code
    return e


@pytest.fixture
def busy(monkeypatch):
    """busy(n): the next n times a file is put in place are refused (None: all of them). `.times` counts them."""
    real = os.replace

    def set_(n, code=32):
        set_.times = 0

        def replace(a, b, **kw):
            if n is None or set_.times < n:
                set_.times += 1
                raise refusal(code)
            return real(a, b, **kw)
        monkeypatch.setattr(os, "replace", replace)
    return set_


@pytest.fixture
def first_refused(monkeypatch):
    """The first time a file is put in place is refused; the event says it happened, so that save is waiting."""
    real, happened = os.replace, threading.Event()

    def replace(a, b, **kw):
        if not happened.is_set():
            happened.set()
            raise refusal()
        return real(a, b, **kw)

    def start():
        monkeypatch.setattr(os, "replace", replace)
        return happened
    return start


@pytest.fixture
def game(core, home):
    core.create_project(home / "projects" / "Città Ёлка 箱", "Città")
    core.modules["production"].add([{"title": "First"}], "todo")
    core.modules["puzzles"].write("c1", {"name": "First", "nodes": [], "edges": []})
    core.modules["characters"].write("elda", {"summary": "First"})
    core.modules["assets"].save_meta({"files": {"library:a.png": {"notes": "First"}}, "planned": {}})
    settings.save_keys({"shell.find": ["Ctrl+K"]})
    return core


def world_save(core):
    root = core.modules["plastico"].ctx.data_dir
    store.save({**store.load("world", root), "name": "Second 箱"}, root=root)


SAVES = {
    "project": (lambda c: c.project.path / "cassetto.json", lambda c: c.project.rename("Second 箱")),
    "settings": (lambda c: settings.keys_path(), lambda c: settings.save_keys({"shell.find": ["Ctrl+J"]})),
    "world": (lambda c: c.project.path / "plastico" / "world.json", world_save),
    "chart": (lambda c: c.modules["puzzles"]._file("c1"),
              lambda c: c.modules["puzzles"].write("c1", {"name": "Second 箱", "nodes": [], "edges": []})),
    "character": (lambda c: c.modules["characters"]._file("elda"),
                  lambda c: c.modules["characters"].write("elda", {"summary": "Second 箱"})),
    "board": (lambda c: c.modules["production"].file,
              lambda c: c.modules["production"].add([{"title": "Second 箱"}], "todo")),
    "assets": (lambda c: c.modules["assets"].meta_file,
               lambda c: c.modules["assets"].save_meta({"files": {"library:a.png": {"notes": "Second 箱"}}, "planned": {}})),
}


def leftovers(f: Path) -> list[str]:
    return [p.name for p in f.parent.iterdir() if p.name.endswith(".tmp")]


@pytest.mark.parametrize("what", SAVES)
def test_a_save_waits_for_a_busy_file(game, busy, what):
    where, save = SAVES[what]
    f = where(game)
    before = f.read_bytes()
    busy(3)
    save(game)
    assert busy.times == 3 and f.read_bytes() != before and json.loads(f.read_text(encoding="utf-8"))
    assert leftovers(f) == []


@pytest.mark.parametrize("what", SAVES)
def test_a_file_that_stays_busy_keeps_what_it_held(game, busy, monkeypatch, what):
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    where, save = SAVES[what]
    f = where(game)
    before = f.read_bytes()
    busy(None)
    with pytest.raises(files.FileBusy, match=f"Can't save {f.name}: another program is using it"):
        save(game)
    assert busy.times > 1 and f.read_bytes() == before and leftovers(f) == []


def test_only_a_busy_file_is_waited_for(tmp_path, busy):
    f = tmp_path / "a.json"
    files.save_file(f, "one")
    busy(None, code=112)          # the disk is full: waiting wouldn't help
    with pytest.raises(PermissionError):
        files.save_file(f, "two")
    assert busy.times == 1 and f.read_text(encoding="utf-8") == "one" and leftovers(f) == []


def test_a_read_only_file_is_refused_at_once(tmp_path, busy, monkeypatch):
    f = tmp_path / "a.json"
    files.save_file(f, "one")
    monkeypatch.setattr(os, "access", lambda p, mode, **kw: False)
    busy(None, code=5)
    with pytest.raises(PermissionError):
        files.save_file(f, "two")
    assert busy.times == 1 and f.read_text(encoding="utf-8") == "one"


def test_saves_of_one_file_keep_their_order(tmp_path, first_refused):
    """A save that waits isn't overtaken by a later one, which it would then overwrite."""
    f = tmp_path / "a.json"
    files.save_file(f, "zero")
    waiting = first_refused()
    one = threading.Thread(target=files.save_file, args=(f, "one"))
    one.start()
    assert waiting.wait(10)
    files.save_file(f, "two")
    one.join(10)
    assert f.read_text(encoding="utf-8") == "two" and leftovers(f) == []


def test_two_saves_of_the_world_from_one_version_conflict_even_while_one_waits(game, first_refused):
    root = game.modules["plastico"].ctx.data_dir
    w = store.load("world", root)
    waiting = first_refused()
    one = threading.Thread(target=store.save, args=({**w, "name": "One"}, w["rev"], root))
    one.start()
    assert waiting.wait(10)
    with pytest.raises(store.Conflict):
        store.save({**w, "name": "Two"}, w["rev"], root)
    one.join(10)
    assert store.load("world", root)["name"] == "One"


# --- reads ---

@pytest.fixture
def unreadable(monkeypatch):
    """unreadable(file, n): the next n times the file is opened are refused, as on Windows (None: all of them)."""
    real = Path.read_bytes
    monkeypatch.setattr(files, "WINDOWS", True)

    def set_(file, n):
        set_.times = 0

        def read_bytes(self):
            if self == file and (n is None or set_.times < n):
                set_.times += 1
                raise PermissionError(13, "Permission denied", str(self))
            return real(self)
        monkeypatch.setattr(Path, "read_bytes", read_bytes)
    return set_


READS = {
    "project": lambda c: projects.load(c.project.path).name,
    "settings": lambda c: settings.load_keys(),
    "world": lambda c: store.load("world", c.modules["plastico"].ctx.data_dir)["name"],
    "chart": lambda c: c.modules["puzzles"].docs(),
    "character": lambda c: c.modules["characters"].sheet("elda"),
    "board": lambda c: c.modules["production"].board(),
    "assets": lambda c: c.modules["assets"].meta(),
}


@pytest.mark.parametrize("what", READS)
def test_a_read_waits_for_a_busy_file(game, unreadable, what):
    f, want = SAVES[what][0](game), READS[what](game)
    unreadable(f, 3)
    assert READS[what](game) == want and unreadable.times == 3


@pytest.mark.parametrize("what", READS)
def test_a_file_that_cant_be_read_isnt_an_empty_one(game, unreadable, monkeypatch, what):
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    f = SAVES[what][0](game)
    unreadable(f, None)
    with pytest.raises((files.FileBusy, projects.ProjectError, ValueError), match=f"Can't read {f.name}: another program"):
        READS[what](game)


CHANGES = {
    "assets": lambda c: c.modules["assets"].plan(fields={"name": "Second"}),
    "character": lambda c: c.modules["characters"].write("elda", {"summary": "Second"}),
    "board": lambda c: c.modules["production"].add([{"title": "Second"}], "todo"),
    "world": lambda c: store.undo("world", c.modules["plastico"].ctx.data_dir),
    "settings": lambda c: settings.save_keys({"shell.find": ["Ctrl+J"]}),
}


@pytest.mark.parametrize("what", CHANGES)
def test_a_change_never_writes_over_what_couldnt_be_read(game, unreadable, monkeypatch, what):
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    f = SAVES[what][0](game)
    before = f.read_bytes()
    with monkeypatch.context():
        unreadable(f, None)
        with pytest.raises((files.FileBusy, ValueError), match="another program is using it"):
            CHANGES[what](game)
    unreadable(f, 0)
    assert f.read_bytes() == before


def test_the_worlds_redo_isnt_forgotten(game, unreadable, monkeypatch):
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    root = game.modules["plastico"].ctx.data_dir
    world_save(game)
    world_save(game)
    assert store.undo("world", root)["done"]
    f = root / ".history" / "world" / "undo-state.json"
    unreadable(f, None)
    rev = store.load("world", root)["rev"]
    with pytest.raises(files.FileBusy):
        store.undo("world", root)
    assert store.load("world", root)["rev"] == rev
    unreadable(f, 0)
    assert store.redo("world", root)["done"]


def test_the_recent_projects_stay_and_the_project_opens(game, home, unreadable, monkeypatch):
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    path, f = game.project.path, home / "config" / "recent.json"
    game.close_project()
    before = f.read_bytes()
    unreadable(f, None)
    assert game.open_project(path).path == path
    with pytest.raises(files.FileBusy):
        projects.forget(str(path))
    unreadable(f, 0)
    assert f.read_bytes() == before


def test_the_agents_settings_arent_shown_empty_to_be_saved(home, unreadable, monkeypatch):
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    registry.save({"agent": "fake"})
    unreadable(registry.path(), None)
    with pytest.raises(files.FileBusy):
        registry.load(to_change=True)
    unreadable(registry.path(), 2)
    assert registry.load()["agent"] == "fake"


def test_a_folder_or_a_refusal_elsewhere_isnt_waited_for(tmp_path, unreadable, monkeypatch):
    f = tmp_path / "a.json"
    files.save_file(f, "one")
    monkeypatch.setattr(files, "WINDOWS", False)
    unreadable(f, None)
    with pytest.raises(PermissionError) as e:
        files.read_file(f)
    assert unreadable.times == 1 and not isinstance(e.value, files.FileBusy)


def test_a_read_waits_for_a_save_in_progress(tmp_path, first_refused):
    f = tmp_path / "a.json"
    files.save_file(f, "one")
    waiting = first_refused()
    t = threading.Thread(target=files.save_file, args=(f, "two"))
    t.start()
    assert waiting.wait(10)
    assert files.read_file(f) == b"two"
    t.join(10)


def test_reads_and_saves_at_once(tmp_path):
    f = tmp_path / "a.json"
    files.save_file(f, json.dumps({"n": 0, "x": "y" * 20000}))
    stop, failed = threading.Event(), []

    def reader():
        while not stop.is_set():
            try:
                assert f.exists() and len(files.read_json(f)["x"]) == 20000
            except Exception as e:  # noqa: BLE001
                failed.append(e)
                return
    ts = [threading.Thread(target=reader) for _ in range(3)]
    for t in ts:
        t.start()
    try:
        for n in range(100):
            files.save_file(f, json.dumps({"n": n, "x": "y" * 20000}))
    finally:
        stop.set()
        for t in ts:
            t.join(10)
    assert not failed, failed
    assert files.read_json(f)["n"] == 99 and leftovers(f) == []


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to replace a file that is open")
def test_windows_itself(tmp_path):
    f = tmp_path / "città.json"
    files.save_file(f, "one")
    opened = threading.Event()

    def read():
        with open(f, encoding="utf-8"):
            opened.set()
            time.sleep(0.3)
    t = threading.Thread(target=read)
    t.start()
    assert opened.wait(10)
    files.save_file(f, "two")
    t.join()
    assert f.read_text(encoding="utf-8") == "two" and leftovers(f) == []


def test_the_page_is_told_why(game, busy, monkeypatch):
    from cassetto.core.server import serve_in_thread
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    root = game.modules["plastico"].ctx.data_dir
    srv = serve_in_thread(game, 0)

    def refused(method, path, body):
        r = urllib.request.Request(srv.url + path, data=json.dumps(body).encode(), method=method,
                                   headers={"X-Cassetto": "1", "Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r, timeout=10)
        return e.value.code, json.loads(e.value.read())["error"]
    try:
        w = store.load("world", root)
        busy(None)
        for method, path, body, name in (
                ("PUT", "api/core/settings/keys", {"bindings": {"shell.find": ["Ctrl+J"]}}, "keybindings.json"),
                ("POST", "api/production/add", {"cards": [{"title": "Second"}], "column": "todo"}, "board.json"),
                ("PUT", "api/worlds/world", {"world": {**w, "name": "Second"}, "rev": w["rev"]}, "world.json")):
            code, error = refused(method, path, body)
            assert code == 503 and error.startswith(f"Can't save {name}: another program is using it")
    finally:
        srv.shutdown()
        srv.server_close()
