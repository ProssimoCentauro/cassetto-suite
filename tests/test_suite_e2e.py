"""The suite in a real browser: the shell, both modules, the link between them, saving and reopening.

Needs Playwright and Chrome (or Playwright's Chromium); skipped otherwise.
    uv run --group dev pytest tests/test_suite_e2e.py
Screenshots go to $CASSETTO_SHOTS when it is set.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
from test_contrib import github  # noqa: E402,F401 - the fake GitHub, for /contribute in the browser

CHROME = shutil.which("google-chrome") or shutil.which("chromium") or ""
SHOTS = os.environ.get("CASSETTO_SHOTS", "")


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))


@pytest.fixture
def server(home):
    from cassetto.core.modules import Core
    from cassetto.core.server import serve_in_thread
    from cassetto.modules import all_modules
    started = []

    def start():
        core = Core(all_modules())
        srv = serve_in_thread(core, 0)
        started.append((core, srv))
        return core, srv
    yield start
    for core, srv in started:
        core.close_project()
        srv.shutdown()
        srv.server_close()


@pytest.fixture
def browser():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=CHROME or None, args=[
                "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--no-proxy-server"])
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no browser for Playwright: {e}")
        yield b
        b.close()


def open_shell(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(url)
    return page, errors


def frame(page, mid):
    page.wait_for_function(f"!!document.querySelector('iframe[src=\"/m/{mid}/\"]')")
    for _ in range(100):
        f = next((f for f in page.frames if f.url.endswith(f"/m/{mid}/")), None)
        if f:
            return f
        page.wait_for_timeout(100)
    raise AssertionError(f"no frame for {mid}")


def tree_tool(page, row, last=False):
    """Clicks a tool of a project tree row ("+", "…"), which shows while the mouse is on the row. The tree may draw
    itself again just then (a chart was made, a module loaded), and Chromium doesn't count a row drawn again as hovered
    until the mouse moves: so move off, back on, and click again until it takes."""
    for _ in range(20):
        page.mouse.move(1, 1)
        row.first.hover()
        tool = row.first.locator(".tn-tool")
        try:
            (tool.last if last else tool.first).click(timeout=1000)
            return
        except pw.Error:
            continue
    raise AssertionError("the tree row's tools never showed")


# read as Cassetto reads them: the server may be saving one just then, and Windows refuses to open it in that moment
def charts_on_disk(project: Path) -> list[dict]:
    from plastico.files import read_json
    return [read_json(f) for f in sorted((project / "puzzles" / "charts").glob("*.json"))]


def world_on_disk(project: Path) -> dict:
    from plastico.files import read_json
    return read_json(project / "plastico" / "world.json")


def on_grid(s: dict) -> bool:
    return all(float(c - n / 2).is_integer() and float(c + n / 2).is_integer() for c, n in ((s["x"], s["w"]), (s["z"], s["d"])))


def wait_saved(page):
    page.wait_for_function("document.querySelector('#status-text').textContent === 'Saved'")
    page.wait_for_timeout(700)


def add_scene(pl, name, inside=""):
    """Plastico's Add scene dialog: a name, and an act or a scene to put it in."""
    pl.click("#btn-add")
    pl.wait_for_selector("#f-new-name")
    pl.fill("#f-new-name", name)
    if inside:
        pl.select_option("#f-new-parent", inside)
        assert pl.eval_on_selector("input[name=where][value=parent]", "e => e.checked")
    text = pl.text_content("#f-new-where")
    pl.click("#f-new-go")
    pl.wait_for_function(f"document.querySelector('#f-name') && document.querySelector('#f-name').value === {json.dumps(name)}")
    pl.press("#f-name", "Tab")          # the name sets the id
    return text


def tree_rows(page):
    return page.eval_on_selector_all("#tree-body .tn", "rs => rs.map(r => [r.className.split(' ')[1], parseInt(r.style.paddingLeft), r.querySelector('.nm').textContent])")


def test_the_suite_end_to_end(server, browser, home):
    core, srv = server()
    page, errors = open_shell(browser, srv.url)

    # 1. no project yet: the welcome screen; make one
    page.wait_for_selector("#welcome:not([hidden])")
    shot(page, "01-welcome")
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Lighthouse Island")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    project = home / "projects" / "Lighthouse Island"
    assert (project / "cassetto.json").is_file()
    page.wait_for_selector("#tree:not([hidden]) .tn.act")

    # 2. scenes through the Add scene dialog: two in act 1, one inside the lighthouse
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    assert "Outside" not in pl.text_content("#btn-add")
    t = add_scene(pl, "Harbour")
    assert "It goes in: Act 1 › Harbour" in t
    pl.wait_for_function("document.querySelector('#f-id').value === 'harbour'")
    pl.press("#f-name", "Escape")
    add_scene(pl, "Lighthouse")
    pl.wait_for_function("document.querySelector('#f-id').value === 'lighthouse'")
    t = add_scene(pl, "Lamp room", inside="lighthouse")
    assert "Act 1 › Lighthouse › Lamp room" in t
    pl.wait_for_function("document.querySelector('#f-id').value === 'lamp_room'")
    wait_saved(page)
    w = world_on_disk(project)
    by = {s["id"]: s for s in w["scenes"]}
    assert w["v"] == 4 and by["lamp_room"]["parent"] == "lighthouse" and by["lamp_room"]["act"] == "1"
    assert all(on_grid(s) for s in w["scenes"])
    lh, lr = by["lighthouse"], by["lamp_room"]
    assert lr["z"] > lh["z"]          # below its parent on the map (touching it when that edge is free: tests/model.test.mjs)
    # the tree: Act 1 › Harbour, Lighthouse › Lamp room (nested one level deeper)
    page.wait_for_function("[...document.querySelectorAll('#tree-body .tn .nm')].some(n => n.textContent === 'Lamp room')")
    rows = tree_rows(page)
    depth = {name: pad for _, pad, name in rows}
    assert depth["Lamp room"] > depth["Lighthouse"] > depth["Act 1"]
    shot(page, "02-scenes-and-tree")

    # 3. a new chart from the lighthouse's panel: made in Puzzle Charts, put with the scene, opened there
    page.click("#tree .tn.scene >> text=Lighthouse")
    pl.wait_for_function("document.querySelector('#f-id') && document.querySelector('#f-id').value === 'lighthouse'")
    pl.click("text=New chart for this scene")
    page.wait_for_function("document.querySelector('.tab[aria-selected=true]').textContent.includes('Puzzle Charts')")
    pz = frame(page, "puzzles")
    pz.wait_for_function("document.querySelector('#f-chart-name') && document.querySelector('#f-chart-name').value === 'Lighthouse'")
    pz.fill("#f-chart-name", "Light the lamp")
    pz.wait_for_selector(".linkrow.scenes >> text=Lighthouse")          # the chart knows its scene
    wait_saved(page)
    ch = charts_on_disk(project)
    assert len(ch) == 1 and ch[0]["name"] == "Light the lamp"
    cid = next(f.stem for f in (project / "puzzles" / "charts").glob("*.json"))
    assert {s["id"]: s for s in world_on_disk(project)["scenes"]}["lighthouse"]["charts"] == [cid]

    # 4. put the same chart with the harbour too: one chart, under its act and under the two scenes in the tree
    page.click("#tree .tn.scene >> text=Harbour")
    page.wait_for_function("document.querySelector('.tab[aria-selected=true]').textContent.includes('Plastico')")
    pl.wait_for_function("document.querySelector('#f-id') && document.querySelector('#f-id').value === 'harbour'")
    pl.select_option("#f-add-chart", cid)
    pl.wait_for_selector("#scene-charts >> text=Light the lamp")
    wait_saved(page)
    page.wait_for_function("[...document.querySelectorAll('#tree-body .tn.chart .nm')].filter(n => n.textContent === 'Light the lamp').length === 3")
    assert len(charts_on_disk(project)) == 1
    shot(page, "03-one-chart-two-scenes")
    # a chart entry in the tree opens that chart
    page.click("#tree-body .tn.chart >> nth=0")
    page.wait_for_function("document.querySelector('.tab[aria-selected=true]').textContent.includes('Puzzle Charts')")
    pz.wait_for_function("document.querySelector('#f-chart-name').value === 'Light the lamp'")
    # and from a scene's panel too
    page.click("#tree .tn.scene >> text=Harbour")
    pl.wait_for_selector("#scene-charts >> text=Light the lamp")
    pl.click("#scene-charts .go")
    page.wait_for_function("document.querySelector('.tab[aria-selected=true]').textContent.includes('Puzzle Charts')")

    # 5. take it off the harbour: the chart stays in the project and with the lighthouse
    page.click("#tree .tn.scene >> text=Harbour")
    pl.wait_for_function("document.querySelector('#f-id').value === 'harbour'")
    pl.click("#scene-charts .x")
    pl.wait_for_selector("#scene-charts li", state="detached")
    wait_saved(page)
    by = {s["id"]: s for s in world_on_disk(project)["scenes"]}
    assert by["harbour"]["charts"] == [] and by["lighthouse"]["charts"] == [cid] and len(charts_on_disk(project)) == 1
    # in the tree: under its act, and under the lighthouse
    page.wait_for_function("[...document.querySelectorAll('#tree-body .tn.chart .nm')].filter(n => n.textContent === 'Light the lamp').length === 2")

    # 6. resizing keeps the edges on the grid and refuses to cover a neighbour
    page.click("#tree .tn.scene >> text=Harbour")
    pl.wait_for_function("document.querySelector('#f-id').value === 'harbour'")
    pl.fill("#f-w", "9")
    pl.press("#f-w", "Tab")
    wait_saved(page)
    by = {s["id"]: s for s in world_on_disk(project)["scenes"]}
    assert by["harbour"]["w"] == 9 and on_grid(by["harbour"])
    # dragging a scene: it lands with its edges on the grid lines, nothing overlapped
    lab = pl.locator(".lab[data-id='harbour'] .lab-name")
    box = lab.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] + 90, steps=8)
    page.mouse.move(box["x"] + 137, box["y"] + 151, steps=8)
    page.mouse.up()
    wait_saved(page)
    w = world_on_disk(project)
    by = {s["id"]: s for s in w["scenes"]}
    assert (by["harbour"]["x"], by["harbour"]["z"]) != (12.0, 0.0) and all(on_grid(s) for s in w["scenes"])
    from cassetto import paths  # noqa: F401  (the model's overlap rule, from Python: footprints share no area)
    boxes = [(s["x"] - s["w"] / 2, s["x"] + s["w"] / 2, s["z"] - s["d"] / 2, s["z"] + s["d"] / 2) for s in w["scenes"] if s["floor"] == 0]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert not (a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3]), (a, b)

    # 7. a step placed in the lighthouse follows its renaming; the tree follows too
    page.click("#tree .tn.chart >> text=Light the lamp")
    pz.wait_for_selector(".node")
    pz.locator("body").press("f")          # fit the chart to the screen
    pz.click(".node")
    pz.wait_for_selector("#f-scene")
    pick(page, pz, "#f-scene", "lighthouse")
    wait_saved(page)
    page.click("#tree .tn.scene >> text=Lighthouse")
    pl.wait_for_function("document.querySelector('#f-id').value === 'lighthouse'")
    pl.fill("#f-name", "Old lighthouse")
    pl.press("#f-name", "Tab")
    pl.wait_for_function("document.querySelector('#f-id').value === 'old_lighthouse'")
    page.wait_for_selector("#tree .tn.scene >> text=Old lighthouse")
    for _ in range(50):
        if all(n["scene"] == "old_lighthouse" for c in charts_on_disk(project) for n in c["nodes"] if n["scene"]):
            break
        page.wait_for_timeout(100)
    assert [n["scene"] for c in charts_on_disk(project) for n in c["nodes"] if n["scene"]] == ["old_lighthouse"]
    wait_saved(page)
    by = {s["id"]: s for s in world_on_disk(project)["scenes"]}
    assert by["lamp_room"]["parent"] == "old_lighthouse" and by["old_lighthouse"]["charts"] == [cid]

    # 8. a scene the world doesn't have, typed in Where: it is added to the chart's act, so no link breaks
    page.click("#tree .tn.chart >> text=Light the lamp")
    pz.wait_for_selector(".node")
    pz.locator("body").press("f")
    pz.click(".node")
    pick(page, pz, "#f-scene", "cellar", expect="Add the scene “Cellar” to act 1")
    pz.wait_for_function("document.querySelector('#f-scene').textContent.trim() === 'Cellar'")
    wait_saved(page)
    cellar = next(s for s in world_on_disk(project)["scenes"] if s["id"] == "cellar")
    assert cellar["act"] == "1" and cellar["status"] == "idea"
    assert [n["scene"] for c in charts_on_disk(project) for n in c["nodes"] if n["scene"]] == ["cellar"]
    assert page.is_hidden("#btn-links")

    # 9. keyboard: modules and the tree
    page.keyboard.press("Control+1")
    page.wait_for_function("document.querySelector('.tab[aria-selected=true]').textContent.includes('Plastico')")
    page.keyboard.press("Control+b")
    page.wait_for_selector("#tree", state="hidden")
    page.keyboard.press("Control+b")
    page.wait_for_selector("#tree:not([hidden])")

    # 10. close, then reopen from the recent list: the same tree, associations and all
    wait_saved(page)
    before = tree_rows(page)
    page.click("#btn-project")
    page.click("text=Close the project")
    page.wait_for_selector("#welcome:not([hidden])")
    page.click(".recent >> text=Lighthouse Island")
    page.wait_for_selector("#welcome", state="hidden")
    page.wait_for_function("[...document.querySelectorAll('#tree-body .tn .nm')].some(n => n.textContent === 'Lamp room')")
    page.wait_for_timeout(500)
    assert tree_rows(page) == before
    assert not [e for e in errors if "favicon" not in e], errors
    page.close()

    # 11. a new app (a fresh core and server) opens the same project from disk
    core.close_project()
    core2, srv2 = server()
    core2.open_project(project)
    page2, errors2 = open_shell(browser, srv2.url)
    page2.wait_for_selector("#welcome", state="hidden")
    page2.wait_for_function("[...document.querySelectorAll('#tree-body .tn .nm')].some(n => n.textContent === 'Lamp room')")
    assert tree_rows(page2) == before
    page2.click("#tree .tn.scene >> text=Old lighthouse")
    pl2 = frame(page2, "plastico")
    pl2.wait_for_selector("#scene-charts >> text=Light the lamp")
    shot(page2, "04-reopened")
    assert not [e for e in errors2 if "favicon" not in e], errors2


def test_shell_reports_a_project_it_cannot_open(server, browser, home):
    core, srv = server()
    bad = home / "broken"
    bad.mkdir()
    (bad / "cassetto.json").write_text('{"format": "cassetto.project", "version": 42}', encoding="utf-8")
    page, _ = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("text=Open a project…")
    page.fill(".picker-path input", str(bad))
    page.press(".picker-path input", "Enter")
    page.click("text=Open this project")
    page.wait_for_selector(".toast.bad >> text=newer Cassetto")
    assert core.project is None


def test_a_new_chart_from_a_scene_is_the_one_that_opens(server, browser, home):
    """Puzzle Charts already showing another chart: "New chart for this scene" must open the new one,
    every time, even though Puzzle Charts hears about it after it is asked to show it."""
    core, srv = server()
    core.create_project(home / "p", "P")
    from plastico import store
    root = core.project.path / "plastico"
    w = store.load("world", root)
    w["scenes"] = [{"id": f"room_{i}", "name": f"Room {i}", "kind": "inside", "x": 3 + 7 * i, "z": 2} for i in range(4)]
    store.save(w, root=root)
    old = core.call("puzzles.create_chart", "An old chart")
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree:not([hidden]) .tn.chart")
    page.click("#tree .tn.chart >> text=An old chart")          # Puzzle Charts loaded, showing the old chart
    pz = frame(page, "puzzles")
    pz.wait_for_function("document.querySelector('#f-chart-name') && document.querySelector('#f-chart-name').value === 'An old chart'")
    pl = frame(page, "plastico")
    for i in range(4):
        page.click(f"#tree .tn.scene >> text=Room {i}")
        pl.wait_for_function(f"document.querySelector('#f-id') && document.querySelector('#f-id').value === 'room_{i}'")
        pl.click("text=New chart for this scene")
        page.wait_for_function("document.querySelector('.tab[aria-selected=true]').textContent.includes('Puzzle Charts')")
        pz.wait_for_function(f"document.querySelector('#f-chart-name') && document.querySelector('#f-chart-name').value === 'Room {i}'", timeout=8000)
        for _ in range(40):                     # the pin is saved a moment after the chart shows
            cid = {s["id"]: s for s in store.load("world", root)["scenes"]}[f"room_{i}"]["charts"]
            if cid:
                break
            page.wait_for_timeout(100)
        assert len(cid) == 1 and cid[0] != old
    assert not pz.is_visible("text=That chart isn’t in this project any more")
    assert not [e for e in errors if "favicon" not in e], errors


def test_add_scene_inside_lists_only_the_act_on_screen(server, browser, home):
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Two Acts")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    project = home / "projects" / "Two Acts"
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    add_scene(pl, "Harbour")
    pl.press("#f-name", "Escape")
    add_scene(pl, "Lighthouse")
    pl.press("#f-name", "Escape")
    add_scene(pl, "Lamp room", inside="lighthouse")
    wait_saved(pl)
    page.close()

    # the lighthouse (and the lamp room inside it) move to a second act
    core.close_project()
    w = world_on_disk(project)
    w["acts"].append({"id": "2", "name": "", "start": ""})
    for s in w["scenes"]:
        if s["id"] in ("lighthouse", "lamp_room"):
            s["act"] = "2"
    (project / "plastico" / "world.json").write_text(json.dumps(w), encoding="utf-8")
    core.open_project(project)

    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    page.wait_for_selector("#tree-body .tn.act >> text=Act 2")
    pl.wait_for_function("window.plastico && window.plastico.S.world && window.plastico.S.world.acts.length === 2")

    def parents(act=""):
        pl.click("#btn-add")
        pl.wait_for_selector("#f-new-parent")
        if act:     # the act chosen in the dialog
            pl.select_option("#f-new-act", act)
        ids = pl.eval_on_selector_all("#f-new-parent option", "os => os.map(o => o.value)")
        pl.click(".modal-foot >> text=Cancel")
        return ids

    page.click("#tree-body .tn.act >> text=Act 2")
    assert parents() == ["lamp_room", "lighthouse"]
    page.click("#tree-body .tn.act >> text=Act 1")
    assert parents() == ["harbour"]
    # every act on screen: still one act's scenes, the act chosen in the dialog
    page.click("#tree-body .tn.every")
    assert parents() == ["harbour"]
    assert parents(act="2") == ["lamp_room", "lighthouse"]
    assert not errors, errors


def test_export_and_import_a_project_from_the_menu(server, browser, home):
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Ferry")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    add_scene(pl, "Dock")
    pl.press("#f-name", "Escape")

    # Export: the menu, a path, the file (the scene just added saved first)
    out = home / "Ferry export.cassetto"
    page.click("#btn-project")
    page.click("#menu-project >> text=Export the project…")
    page.fill("#f-export-path", str(out))
    page.click("#f-export-go")
    page.wait_for_selector("#toast >> text=Exported to")
    assert out.is_file()

    # Import it back from the welcome screen: a new folder next to the first, opened
    page.click("#btn-project")
    page.click("#menu-project >> text=Close the project")
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("#welcome >> text=Import a project…")
    page.fill("#f-import-path", str(out))
    page.click("#f-import-go")
    page.wait_for_selector("#welcome", state="hidden")
    page.wait_for_function("document.querySelector('#proj-name').textContent === 'Ferry'")
    assert core.project.path == (home / "projects" / "Ferry 2").resolve()
    assert [s["id"] for s in world_on_disk(core.project.path)["scenes"]] == ["dock"]
    assert not errors, errors


def test_keyboard_shortcuts_are_set_in_the_settings(server, browser, home):
    """Settings › Keyboard shortcuts: record new keys, settle a clash, use them in a module, keep them."""
    core, srv = server()
    core.create_project(home / "projects" / "Keys", "Keys", {})
    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    keys = lambda where, aid: where.evaluate(f"CassettoKeys.keys({json.dumps(aid)})")  # noqa: E731
    on_disk = lambda: json.loads((home / "config" / "keybindings.json").read_text(encoding="utf-8"))["bindings"]  # noqa: E731

    def saved(want, timeout=5.0):
        """The keys reach the disk a moment after the page has them: wait for them, not for a fixed time."""
        import time
        end, got = time.monotonic() + timeout, None
        while time.monotonic() < end:
            try:
                got = on_disk()
                if got == want:
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        assert got == want

    # Ctrl+, opens the settings, from the module page too; the shortcuts are listed by where they work
    pl.click("#stage", position={"x": 40, "y": 300})
    pl.press("body", "Control+,")
    page.wait_for_selector(".modal-box.settings .kb-row")
    assert page.text_content(".set-tab[aria-current=true]").startswith("Keyboard shortcuts")
    assert [h.strip() for h in page.eval_on_selector_all(".kb-sec-h h4", "hs => hs.map(h => h.textContent)")] == ["Everywhere", "Plastico", "Puzzle Charts", "Characters", "Assets", "Board", "Story"]
    shot(page, "20-settings-keys")

    # search by name, then by pressing the keys
    page.fill(".kb-search input", "scene add")
    assert page.eval_on_selector_all(".kb-row:not(.fixed) .kb-label", "ls => ls.map(l => l.textContent)") == ["Add a scene"]
    page.click(".kb-find")
    page.keyboard.press("Control+Z")
    assert page.input_value(".kb-search input") == "Ctrl+Z"
    assert page.eval_on_selector_all(".kb-row .kb-label", "ls => ls.map(l => l.textContent)") == ["Undo", "Undo", "Undo the last change to the files", "Undo"]

    # give "Add a scene" the key G instead of N
    page.fill(".kb-search input", "add a scene")
    page.click('.kb-row[data-id="plastico.add"] .kc-main')
    page.wait_for_selector(".keycap.rec")
    page.keyboard.down("Shift"); page.wait_for_timeout(50)
    assert "⇧" in page.text_content(".keycap.rec") or "Shift" in page.text_content(".keycap.rec")    # held keys show as they're pressed
    page.keyboard.up("Shift")
    page.keyboard.press("g")
    page.wait_for_selector('.kb-row[data-id="plastico.add"].changed')
    assert keys(page, "plastico.add") == ["G"] and keys(pl, "plastico.add") == ["G"]   # the module page has it at once
    saved({"plastico.add": ["G"]})

    # a key that works everywhere needs Ctrl or Alt; Ctrl+B is the tree's: take it, after asking
    page.fill(".kb-search input", "next theme")
    page.click('.kb-row[data-id="suite.theme"] .kc-empty')
    page.keyboard.press("q")
    assert "need Ctrl or Alt" in page.text_content('.kb-row[data-id="suite.theme"] .kb-note.bad')
    page.keyboard.press("Control+b")
    page.wait_for_selector('.kb-row[data-id="suite.theme"] .kb-note.warn')
    assert "Show or hide the project tree" in page.text_content(".kb-note.warn")
    page.click(".kb-note.warn >> text=Use it here")
    page.wait_for_function("CassettoKeys.keys('suite.theme')[0] === 'Ctrl+B'")
    assert keys(page, "suite.tree") == []
    shot(page, "21-settings-moved")

    # Esc closes; the new keys work in Plastico, the old ones don't
    page.keyboard.press("Escape")
    page.wait_for_selector("#modal", state="hidden")
    pl.click("#stage", position={"x": 40, "y": 300})
    pl.press("body", "n")
    pl.wait_for_timeout(200)
    assert not pl.is_visible("#f-new-name")
    pl.press("body", "g")
    pl.wait_for_selector("#f-new-name")
    pl.press("#f-new-name", "Escape")
    assert pl.get_attribute("#btn-add", "title").endswith("(G)")
    assert page.eval_on_selector_all("#tabs .tab", "ts => ts.map(t => t.title)") == ["Plastico (Ctrl+1)", "Puzzle Charts (Ctrl+2)", "Characters (Ctrl+3)", "Assets (Ctrl+4)", "Board (Ctrl+5)", "Story (Ctrl+6)"]
    assert page.locator("#tabs kbd").count() == 0      # the keys on the tabs only when asked for (Settings › Appearance)
    before = page.evaluate("CassettoTheme.get()")
    pl.press("body", "Control+b")                      # now the theme's, not the tree's
    page.wait_for_function(f"CassettoTheme.get() !== {json.dumps(before)}")
    assert page.is_visible("#tree")

    # kept: a new window reads them from the server
    page.reload()
    pl = frame(page, "plastico")
    page.wait_for_function("CassettoKeys.keys('plastico.add')[0] === 'G'")
    pl.wait_for_function("window.CassettoKeys && CassettoKeys.keys('plastico.add')[0] === 'G'")

    # Reset all asks once more, then puts every default back
    page.click("#btn-settings")
    page.wait_for_selector(".modal-box.settings .kb-row")
    assert page.text_content(".set-tab[data-pane=keys] .set-badge") == "3"
    page.click("text=Reset all")
    assert "Reset 3 changes?" in page.text_content(".set-foot")
    page.click("text=Reset 3 changes?")
    page.wait_for_function("CassettoKeys.changes() === 0")
    assert keys(page, "suite.tree") == ["Ctrl+B"] and keys(pl, "plastico.add") == ["N"]
    saved({})
    page.click(".set-tab >> text=Appearance")
    page.wait_for_selector(".theme-card")
    shot(page, "22-settings-look")
    assert not errors, errors


def pick(page, fr, sel, text, expect=None):
    """Choose in one of Puzzle Charts' pick lists (Where, Who) by typing, as a person would."""
    fr.click(sel)
    fr.wait_for_selector(".pick-pop .pick-q")
    page.keyboard.type(text)
    if expect:
        fr.wait_for_selector(f".pick-pop .pick-opt.on:has-text('{expect}')")
    page.keyboard.press("Enter")
    fr.wait_for_selector(".pick-pop", state="detached")


def test_plastico_and_puzzle_charts_as_one(server, browser, home):
    """0.2: the act on screen, scene names, centred tabs, charts under the scenes their steps are in, one step
    count, adding to the world what a step names, the locks a step opens."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from test_links import _setup
    core, srv = server()
    _, pub, alley, pinned, key = _setup(core, home)
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree:not([hidden]) .tn.chart")

    # a test build says so, and the module tabs sit in the middle of the bar
    assert page.is_visible("#brand-test") and page.title().endswith("(test)")
    mid = page.evaluate("(() => { const r = document.querySelector('#tabs').getBoundingClientRect(); return r.left + r.width / 2 - innerWidth / 2; })()")
    assert abs(mid) <= 2, mid

    # the tree: "The key" under the pub (2 steps there) and the alley; the pinned chart under the alley; none loose
    rows = tree_rows(page)
    names = [r[2] for r in rows]
    assert "Charts with no scene yet" not in names
    i_pub, i_alley = names.index("Pub"), names.index("Alley")
    assert rows[i_pub + 1][:1] == ["chart"] and rows[i_pub + 1][2] == "The key"
    assert page.text_content(f"#tree-body .tn[data-key='chart:pub:{key}'] .ct") == "2"
    under_alley = [r[2] for r in rows[i_alley + 1:i_alley + 3]]
    assert under_alley == ["Planned for the alley", "The key"]

    # Plastico, act 1 on screen: Add scene doesn't ask for the act again
    pl = frame(page, "plastico")
    pl.wait_for_selector("#loading", state="hidden")
    page.click("#tree-body .tn.act")
    pl.wait_for_function("[...document.querySelectorAll('.filter.on')].some(b => b.textContent.includes('Act 1'))")
    pl.click("#btn-add")
    pl.wait_for_selector("#f-new-name")
    assert pl.is_hidden("#f-new-act")
    assert "Straight in Act 1" in pl.text_content(".modal-box .choices")
    pl.fill("#f-new-name", "Cellar")
    pl.click("#f-new-go")
    pl.wait_for_function("document.querySelector('#f-name') && document.querySelector('#f-name').value === 'Cellar'")
    wait_saved(page)
    assert next(s for s in world_on_disk(core.project.path)["scenes"] if s["name"] == "Cellar")["act"] == "1"
    page.keyboard.press("Escape")

    # scene names: never on top of each other; off leaves a dot per scene
    pl.wait_for_timeout(600)
    boxes = pl.evaluate("""[...document.querySelectorAll('.lab:not(.mini) .lab-card, .badge')]
        .map(e => e.getBoundingClientRect()).filter(r => r.width).map(r => [r.left, r.top, r.right, r.bottom])""")
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            p, q = boxes[a], boxes[b]
            assert not (p[0] < q[2] - 1 and q[0] < p[2] - 1 and p[1] < q[3] - 1 and q[1] < p[3] - 1), (p, q)
    pl.click("#v-names")
    pl.wait_for_function("[...document.querySelectorAll('.lab:not(.sel)')].every(l => l.classList.contains('mini'))")
    assert pl.get_attribute("#v-names", "aria-pressed") == "false"
    pl.click("#v-names")
    pl.wait_for_function("[...document.querySelectorAll('.lab')].some(l => !l.classList.contains('mini'))")

    # the pub's panel: one list of its charts, each with the steps placed there
    page.click("#tree-body .tn.scene >> text=Pub")
    pl.wait_for_selector("#scene-charts-sec")
    sec = pl.text_content("#scene-charts-sec")
    assert "The key" in sec and "2 steps here, of 4" in sec and "Ask Elda" in sec

    # broken links: add the stationmaster to the world in one click; the steps follow
    page.wait_for_selector("#btn-links:not([hidden])")
    assert page.text_content("#btn-links").startswith("3 broken links")
    page.click("#btn-links")
    page.click("#menu-links .link-fix:has-text('stationmaster') >> text=Add to the characters")
    page.wait_for_function("document.querySelector('#btn-links').textContent.startsWith('1 broken link')")
    assert {"id": "stationmaster", "name": "Stationmaster"} in world_on_disk(core.project.path)["people"]
    # ... and goes where the steps have them, so Plastico shows them there
    alley_now = next(s for s in world_on_disk(core.project.path)["scenes"] if s["id"] == "alley")
    assert all("stationmaster" in ids for ids in alley_now["people"].values()) and alley_now["people"]

    # Puzzle Charts: Who shows the name, and the key's step says which lock it opens
    pl.click("#scene-charts-sec li.link >> text=Ask Elda")
    pz = frame(page, "puzzles")
    pz.wait_for_function("document.querySelector('#f-who') && document.querySelector('#f-who').textContent.trim() === 'Elda'")
    # Where offers the chart's act first, its scenes by name
    pz.click("#f-scene")
    assert pz.text_content(".pick-pop .pick-head").startswith("Act 1")
    opts = pz.locator(".pick-pop .pick-opt .po-label").all_inner_texts()
    assert opts[:4] == ["Any scene", "Alley", "Cellar", "Pub"], opts
    page.keyboard.press("Escape")
    pz.wait_for_selector(".pick-pop", state="detached")
    # the world doesn't put Elda in the Pub: the step says so, and puts her there in one click
    assert "doesn’t put Elda in Pub in any state" in pz.text_content("#f-not-there")
    pz.click("#f-put-there")
    pz.wait_for_selector("#f-not-there", state="detached")
    pub_now = next(s for s in world_on_disk(core.project.path)["scenes"] if s["id"] == "pub")
    assert pub_now["people"] == {"any": ["elda"]}               # the step names no state: always
    # ... and Who now lists her first, as someone in the Pub
    pz.click("#f-who")
    heads = pz.eval_on_selector_all(".pick-pop .pick-head", "hs => hs.map(h => h.textContent)")
    assert heads[0].startswith("In Pub"), heads
    page.keyboard.press("Escape")
    page.click("#tree-body .tn.scene >> text=Pub")
    pl.click("#scene-charts-sec li.link >> text=The key")
    pz.wait_for_selector("#f-opens")
    assert "Pub → Alley" in pz.text_content("#f-opens")
    # the station step: the scene is missing, and can be added from the step
    pz.evaluate("(() => { const n = [...document.querySelectorAll('#nodes > div')].find(e => e.textContent.includes('Ask the stationmaster')); n.dispatchEvent(new MouseEvent('pointerdown', {bubbles: true, button: 0})); n.dispatchEvent(new MouseEvent('pointerup', {bubbles: true, button: 0})); n.click(); })()")
    pz.wait_for_selector("#f-add-scene")
    pz.click("#f-add-scene")
    page.wait_for_function("document.querySelector('#btn-links').hidden")
    assert any(s["id"] == "station" for s in world_on_disk(core.project.path)["scenes"])
    # the new Station doesn't have the stationmaster: the step says where the world has him, and moves there
    pz.wait_for_selector("#f-not-there")
    assert "The world puts Stationmaster in Alley." in pz.text_content("#f-not-there")
    assert pz.text_content("#f-move-there") == "Move the step to Alley"
    pz.click("#f-move-there")
    pz.wait_for_selector("#f-not-there", state="detached")
    assert pz.text_content("#f-scene").strip() == "Alley"
    assert not errors, errors


def test_the_act_on_screen_is_the_same_in_every_module(server, browser, home):
    """An act picked in Plastico opens that act's chart in Puzzle Charts: a fresh one when it has none, saved
    with its first change. Opening a chart moves Plastico to its act. Both lists keep the acts apart."""
    core, srv = server()
    core.create_project(home / "acts", "Acts")
    from plastico import store
    root = core.project.path / "plastico"
    w = store.load("world", root)
    w["acts"] = [{"id": "1", "name": "Arrival", "start": ""}, {"id": "2", "name": "Keep the change", "start": ""}]
    w["scenes"] = [{"id": "pub", "name": "Pub", "kind": "inside", "act": "1", "x": 3, "z": 2}]
    store.save(w, root=root)
    core.call("puzzles.create_chart", "The key", 1)
    on_disk = lambda: sorted((c["name"], c["act"]) for c in charts_on_disk(core.project.path))  # noqa: E731
    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    page.wait_for_selector("#tree-body .tn.act >> text=Act 2")
    # no column of acts in Plastico, nor of charts in Puzzle Charts: the tree is the way around
    assert pl.is_hidden("#side")
    # the tree: every act first, then each act with its charts under "Act charts", before its scenes
    page.wait_for_selector("#tree:not([hidden]) .tn.chart")
    names = [r[2] for r in tree_rows(page)]
    assert names[:5] == ["Every act", "Act 1 · Arrival", "Act charts", "The key", "Pub"], names

    page.click("#tree-body .tn.act >> text=Act 2")
    page.wait_for_selector("#tree-body .tn.act.cur >> text=Act 2")
    page.click("#tabs >> text=Puzzle Charts")
    pz = frame(page, "puzzles")
    pz.wait_for_function("document.querySelector('#f-chart-name') && document.querySelector('#f-chart-name').value === 'Act 2'")
    assert pz.eval_on_selector("#f-chart-act", "s => s.value") == "2"
    assert pz.is_hidden("#side") and pz.is_visible("#btn-new")     # New chart is in the header here
    assert on_disk() == [("The key", 1)]           # only looked at: nothing saved
    pz.fill("#f-chart-name", "The bank job")
    for _ in range(60):
        if on_disk() == [("The bank job", 2), ("The key", 1)]:
            break
        page.wait_for_timeout(100)
    assert on_disk() == [("The bank job", 2), ("The key", 1)]
    page.wait_for_function("[...document.querySelectorAll('#tree-body .tn')].some(r => r.textContent.startsWith('The bank job'))")
    names = [r[2] for r in tree_rows(page)]
    assert names[names.index("Act 2 · Keep the change") + 1:][:2] == ["Act charts", "The bank job"], names

    # a chart of act 1 opened here: Plastico shows act 1 too
    page.click("#tree-body .tn.chart >> text=The key")
    page.wait_for_selector("#tree-body .tn.act.cur >> text=Act 1")
    assert pl.evaluate("window.plastico.S.ui.act") == "1"
    # every act in Plastico stays every act when a chart opens
    page.click("#tree-body .tn.every")
    page.wait_for_selector("#tree-body .tn.every.cur")
    page.click("#tree-body .tn.chart >> text=The bank job")
    pz.wait_for_function("document.querySelector('#f-chart-name').value === 'The bank job'")
    assert pl.evaluate("window.plastico.S.ui.act") == "all" and not page.query_selector("#tree-body .tn.act.cur:not(.every)")
    assert not errors, errors


def test_dragging_in_the_tree_moves_scenes_and_charts(server, browser, home):
    """The project tree as Godot's scene tree: drag a scene into another scene or into an act, a chart into
    another act or onto a scene. Each move is saved by the module that owns it."""
    from plastico import store
    core, srv = server()
    core.create_project(home / "drag", "Drag")
    root = core.project.path / "plastico"
    w = store.load("world", root)
    w["acts"] = [{"id": "1", "name": "", "start": ""}, {"id": "2", "name": "", "start": ""}]
    w["scenes"] = [{"id": "pub", "name": "Pub", "kind": "inside", "act": "1", "x": 3, "z": 2},
                   {"id": "cellar", "name": "Cellar", "kind": "inside", "act": "1", "x": 15, "z": 2}]
    store.save(w, root=root)
    cid = core.call("puzzles.create_chart", "The key", 1)
    scenes = lambda: {s["id"]: s for s in world_on_disk(core.project.path)["scenes"]}  # noqa: E731
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree:not([hidden]) .tn.chart")
    frame(page, "plastico").wait_for_selector("#loading", state="hidden")
    page.wait_for_timeout(500)          # the tree settles once Plastico has loaded
    # every branch has its guide line
    assert page.evaluate("getComputedStyle(document.querySelector('#tree-body ul ul > li'), '::before').borderLeftWidth") == "1px"

    def drag(what, onto):
        page.drag_and_drop(f"#tree-body .tn[data-key='{what}']", f"#tree-body .tn[data-key='{onto}']")

    def until(check):
        for _ in range(80):
            if check():
                page.wait_for_timeout(600)     # and the tree has drawn it
                return
            page.wait_for_timeout(100)
        assert check()

    # a scene dropped on another goes inside it
    drag("scene:cellar", "scene:pub")
    until(lambda: scenes()["cellar"]["parent"] == "pub")
    page.wait_for_function("(() => { const r = document.querySelector(\"#tree-body .tn[data-key='scene:cellar']\"); return r && r.closest('ul').closest('li').querySelector('.tn').dataset.key === 'scene:pub'; })()")
    # a scene can't go inside a scene that is in it
    drag("scene:pub", "scene:cellar")
    page.wait_for_timeout(500)
    assert scenes()["pub"]["parent"] == ""
    # a scene dropped on an act goes straight into it, with what is inside it
    drag("scene:pub", "act:2")
    until(lambda: scenes()["pub"]["act"] == "2" and scenes()["cellar"]["act"] == "2")
    drag("scene:cellar", "act:1")
    until(lambda: scenes()["cellar"]["act"] == "1" and scenes()["cellar"]["parent"] == "")
    # a chart dropped on another act moves there, under its "Act charts"
    page.wait_for_selector(f"#tree-body .tn[data-key='chart:act1:{cid}']")
    drag(f"chart:act1:{cid}", "act:2")
    until(lambda: charts_on_disk(core.project.path)[0]["act"] == 2)
    page.wait_for_selector(f"#tree-body .tn[data-key='chart:act2:{cid}']")
    # a chart dropped on a scene is pinned there; from there onto another scene, it moves its pin
    drag(f"chart:act2:{cid}", "scene:pub")
    until(lambda: scenes()["pub"]["charts"] == [cid])
    page.wait_for_selector(f"#tree-body .tn[data-key='chart:pub:{cid}']")
    drag(f"chart:pub:{cid}", "scene:cellar")
    until(lambda: scenes()["cellar"]["charts"] == [cid] and scenes()["pub"]["charts"] == [])
    assert not errors, errors


def test_states_change_who_is_there_and_which_charts_are_active(server, browser, home):
    """Groups of states: "Weather" holds for acts 1 and 2 (rain falls on both), "Story" for act 1. The tree lists
    them and picks the state on screen for every module; a chart can be off in a state (from Plastico's scene
    panel or Puzzle Charts); people follow the states."""
    from plastico import store
    core, srv = server()
    core.create_project(home / "fallout", "Fallout")
    root = core.project.path / "plastico"
    coffee = core.call("puzzles.create_chart", "Coffee machine", 1)
    w = store.load("world", root)
    w["acts"].append({"id": "2", "name": "", "start": ""})
    w["groups"] = [{"id": "weather", "name": "Weather", "acts": ["1", "2"], "states": [{"id": "sun", "name": "Sun"}, {"id": "rain", "name": "Rain"}]},
                   {"id": "story", "name": "Story", "acts": ["1"], "states": [{"id": "before", "name": "Before the fallout"}, {"id": "after", "name": "After the fallout"}]}]
    w["people"] = [{"id": "wife", "name": "Wife"}]
    w["scenes"] = [{"id": "home", "name": "Home", "kind": "inside", "act": "1", "x": 3, "z": 2,
                    "people": {"before": ["wife"]}, "charts": [coffee]},
                   {"id": "shop", "name": "Shop", "kind": "inside", "act": "2", "x": 20, "z": 2}]
    store.save(w, root=root)
    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    pl.wait_for_selector("#loading", state="hidden")
    page.wait_for_selector("#tree:not([hidden]) .tn.state")
    # the tree: each act's groups with their states, the first of each on screen
    names = [r[2] for r in tree_rows(page)]
    assert names[:8] == ["Every act", "Act 1", "Weather", "Sun", "Rain", "Story", "Before the fallout", "After the fallout"], names
    assert names[names.index("Act 2"):][:4] == ["Act 2", "Weather", "Sun", "Rain"], names
    assert "cur" in page.get_attribute("#tree-body .tn[data-key='state:1:before']", "class")
    # rain picked under act 1: it rains on act 2 too, and Plastico shows it
    page.click("#tree-body .tn[data-key='state:1:rain']")
    page.wait_for_selector("#tree-body .tn.state.cur[data-key='state:2:rain']")
    pl.wait_for_function("[...document.querySelectorAll('#phases button')].some(b => b.textContent === 'Rain' && b.getAttribute('aria-pressed') === 'true')")
    # Plastico's panel of the scene: the wife is there before (in the rain too), and the chart can be turned off after
    page.click("#tree-body .tn.scene >> text=Home")
    pl.wait_for_selector("#scene-charts .chart-states")
    assert "Wife" in pl.text_content(".lab-people")
    page.wait_for_timeout(700)                                       # the panel settles (it redraws as the module reloads)
    pl.click("#scene-charts .chart-states >> text=After the fallout")
    for _ in range(60):
        if charts_on_disk(core.project.path)[0].get("states") == ["before"]:
            break
        page.wait_for_timeout(100)
    assert charts_on_disk(core.project.path)[0]["states"] == ["before"]
    # the tree picks "after" for every module: Plastico shows it, the wife isn't there, the chart is off
    page.wait_for_timeout(500)
    page.click("#tree-body .tn[data-key='state:1:after']")
    pl.wait_for_function("[...document.querySelectorAll('#phases button')].some(b => b.textContent === 'After the fallout' && b.getAttribute('aria-pressed') === 'true')")
    pl.wait_for_function("!document.querySelector('.lab-people')")
    pl.wait_for_selector("#scene-charts li.chart-here.off")
    page.wait_for_selector(f"#tree-body .tn.chart.off[data-key='chart:home:{coffee}']")
    # back to "before" from Plastico's own buttons: the tree follows
    pl.click("#phases >> text=Before the fallout")
    page.wait_for_selector("#tree-body .tn.state.cur[data-key='state:1:before']")
    page.wait_for_selector(f"#tree-body .tn.chart:not(.off)[data-key='chart:home:{coffee}']")
    # Puzzle Charts: the chart's Active in, and a step only in a state the chart is off in is flagged
    page.click(f"#tree-body .tn[data-key='chart:home:{coffee}']")
    pz = frame(page, "puzzles")
    pz.wait_for_selector("#f-chart-states")
    assert pz.get_attribute("#f-chart-states [data-state='after']", "aria-pressed") == "false"
    pz.click("#f-chart-states [data-state='after']")                  # on again in every state
    for _ in range(60):
        if charts_on_disk(core.project.path)[0].get("states") == []:
            break
        page.wait_for_timeout(100)
    assert charts_on_disk(core.project.path)[0]["states"] == []
    # World settings: a third state of the story, and the story shared with act 2 as well
    page.click("#tabs >> text=Plastico")
    pl.click("#btn-more")
    pl.click("#menu-more >> text=World settings")
    pl.click(".group-edit[data-group='story'] >> text=+ State")
    page.keyboard.type("Years later")                                  # the new state's name is selected, ready to type over
    pl.click(".group-edit[data-group='story'] .group-head >> text=Act 2")
    pl.click(".modal-foot >> text=Save")
    story = lambda: next(g for g in store.load("world", root)["groups"] if g["id"] == "story")  # noqa: E731
    for _ in range(60):
        if len(story()["states"]) == 3 and story()["acts"] == ["1", "2"]:
            break
        page.wait_for_timeout(100)
    assert [s["name"] for s in story()["states"]] == ["Before the fallout", "After the fallout", "Years later"] and story()["acts"] == ["1", "2"]
    page.wait_for_selector("#tree-body .tn.state >> text=Years later")
    page.wait_for_selector("#tree-body .tn[data-key='stategroup:2:story']")
    assert not errors, errors


def test_seen_from_above_every_picture_lies_on_its_block(server, browser, home):
    """Pictures mode: an indoor room's picture stands like a postcard; in Map view, or with the camera turned
    to look down, it lies on its room like an outdoor scene's on its plate, and stands again when tilted."""
    from PIL import Image
    from plastico import store
    core, srv = server()
    core.create_project(home / "pics", "Pics")
    root = core.project.path / "plastico"
    w = store.load("world", root)
    w["scenes"] = [{"id": "square", "name": "Square", "kind": "outside", "act": "1", "x": 6, "z": 3.5},
                   {"id": "pub", "name": "Pub", "kind": "inside", "act": "1", "x": 22, "z": 2}]
    store.save(w, root=root)
    files = store.files_dir("world", root)
    files.mkdir(parents=True, exist_ok=True)
    for sid, colour in (("square", (90, 120, 160)), ("pub", (160, 110, 70))):   # a sketch for each
        Image.new("RGB", (320, 180), colour).save(files / f"{sid}.jpg", "JPEG")
    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    # "#loading" also counts as hidden while the frame isn't laid out yet, before Plastico's script has run: wait
    # for the page itself (a slow machine, such as CI, got there first and found no window.plastico)
    pl.wait_for_function("window.plastico && window.plastico.S.world && window.plastico.view.objs.has('pub')")
    pl.click("text=Pictures")
    how = """id => { const o = window.plastico.view.objs.get(id); return o ? (o.flat ? 'flat' : o.card ? 'card' : 'none') : 'gone'; }"""
    pl.wait_for_function(f"({how})('pub') === 'card'")
    assert pl.evaluate(f"({how})('square')") == "flat"
    pl.click("#z-top")                                        # the map: straight down
    pl.wait_for_function(f"({how})('pub') === 'flat'")
    pl.click("#z-top")                                        # tilted again: the postcard is back
    pl.wait_for_function(f"({how})('pub') === 'card'")
    pl.wait_for_function("!window.plastico.view.anim")      # the camera has settled
    turn = "phi => { const v = window.plastico.view; v.restoreCamera({ ...v.cameraState(), phi }); }"
    pl.evaluate(f"({turn})(0.2)")                              # turned by hand to look down
    pl.wait_for_function(f"({how})('pub') === 'flat'")
    pl.evaluate(f"({turn})(0.37)")                             # a little less steep: no flicker, still flat
    pl.wait_for_timeout(300)
    assert pl.evaluate(f"({how})('pub')") == "flat"
    pl.evaluate(f"({turn})(0.8)")
    pl.wait_for_function(f"({how})('pub') === 'card'")
    assert pl.evaluate(f"({how})('square')") == "flat"
    assert not errors, errors


def test_the_tree_is_the_way_around_the_modules(server, browser, home):
    """No column of acts in Plastico, of charts in Puzzle Charts or of characters in Characters: the tree finds,
    adds (a scene or a chart in an act, a character), picks out an area and groups the cast; the keys that were
    in the columns open from the stage's corner. Characters shows a sheet or the relations, nothing else."""
    from plastico import store
    core, srv = server()
    core.create_project(home / "tree", "Tree")
    root = core.project.path / "plastico"
    w = store.load("world", root)
    w["acts"] = [{"id": "1", "name": "Arrival", "start": ""}, {"id": "2", "name": "", "start": ""}]
    w["areas"] = [{"id": "docks", "name": "The docks", "color": 2}]
    w["scenes"] = [{"id": "pub", "name": "Pub", "kind": "inside", "act": "1", "x": 3, "z": 2, "area": "docks"},
                   {"id": "bank", "name": "Bank", "kind": "inside", "act": "1", "x": 12, "z": 2}]
    w["people"] = [{"id": "elda", "name": "Elda, the vendor"}]
    store.save(w, root=root)
    core.modules["characters"].write("elda", {"role": "Informant", "tags": ["market"]})
    core.modules["puzzles"].write("loop", {"name": "Loop", "act": 1, "nodes": [{"id": "a", "kind": "action", "title": "A"}, {"id": "b", "kind": "action", "title": "B"}],
                                           "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]})
    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    page.wait_for_selector("#tree-body .tn.area")
    pl.wait_for_function("window.plastico && window.plastico.S.world")
    assert pl.is_hidden("#side")

    # a chart with steps that need each other is marked
    assert page.is_visible("#tree-body .tn.chart:has(.mk.bad) >> text=Loop")
    # the area picks out its scenes in Plastico; picked again, lets go
    page.click("#tree-body .tn.area >> text=The docks")
    pl.wait_for_function("window.plastico.S.ui.area === 'docks'")
    page.click("#tree-body .tn.area >> text=The docks")
    pl.wait_for_function("window.plastico.S.ui.area === ''")
    # Plastico's key, from the corner of the stage
    pl.click("#z-key")
    assert pl.is_visible("#keycard #key-pop li")
    pl.click("#z-key")
    assert pl.is_hidden("#keycard")

    # Find: the rows that match, and the way down to them
    page.keyboard.press("Control+k")
    page.keyboard.type("pub")
    hits = page.eval_on_selector_all("#tree-body .tn.hit", "rs => rs.map(r => r.querySelector('.nm').textContent)")
    assert hits == ["Pub"], hits
    assert page.is_hidden("#tree-body .tn.scene >> text=Bank")
    page.keyboard.press("Escape")
    assert page.is_visible("#tree-body .tn.scene >> text=Bank")

    # an act's "+": a new chart for act 2 opens in Puzzle Charts
    tree_tool(page, page.locator("#tree-body .tn.act:not(.every)", has_text="Act 2"))
    page.click("#tree-pop .mi >> text=New puzzle chart for act 2")
    pz = frame(page, "puzzles")
    pz.wait_for_function("document.querySelector('#cur-name b') && document.querySelector('#cur-name b').textContent === 'Act 2'")   # a new chart, its end goal picked
    assert pz.is_hidden("#side") and pz.is_visible("#btn-new")
    pz.click("#z-key")
    assert pz.is_visible("#keycard #legend-pop li")
    page.keyboard.press("Escape")

    # the cast: grouped by role in the tree, a new character from its "+"
    tree_tool(page, page.locator("#tree-body .tn.group.cast"))
    page.click("#tree-pop .mi >> text=By role")
    page.wait_for_selector("#tree-body .tn.castgroup >> text=Informant")
    groups = page.eval_on_selector_all("#tree-body .tn.castgroup .nm", "rs => rs.map(r => r.textContent)")
    assert groups == ["Protagonist", "Informant"], groups
    tree_tool(page, page.locator("#tree-body .tn.group.cast"), last=True)
    ch = frame(page, "characters")
    ch.wait_for_selector("#modal:not([hidden]) input")
    ch.fill("#modal input", "Max, the night porter")
    ch.click("#modal .btn.primary")
    ch.wait_for_function("document.querySelector('.name-in') && document.querySelector('.name-in').value === 'Max, the night porter'")
    page.wait_for_selector("#tree-body .tn.person.sel >> text=Max")
    assert ch.eval_on_selector_all("#views-seg button", "bs => bs.map(b => b.dataset.view)") == ["sheet", "relations"]
    assert not ch.query_selector("#cast-list") and not ch.query_selector("#v-board") and not ch.query_selector("#v-schedule")
    # a character picked in the tree opens their sheet
    page.click("#tree-body .tn.person >> text=Elda")
    ch.wait_for_function("document.querySelector('.name-in').value === 'Elda, the vendor'")
    assert not errors, errors


def test_the_relations_are_a_map_and_a_grid_beside_a_panel(server, browser, home):
    """Relations: the map draws who is what to whom; a relation whose other side is known but not written is
    listed, and one click writes it on the other sheet (the two then draw as one line). A relation can hold in some
    acts only; the act on screen hides the others. The grid's empty square starts a new relation, the panel adds
    it, and Remove takes it off the sheet."""
    import time
    from plastico import store
    core, srv = server()
    core.create_project(home / "rel", "Rel")
    root = core.project.path / "plastico"
    w = store.load("world", root)
    w["acts"] = [{"id": "1", "name": "", "start": ""}, {"id": "2", "name": "", "start": ""}]
    w["people"] = [{"id": "elda", "name": "Elda"}, {"id": "grondo", "name": "Grondo"}, {"id": "max", "name": "Max"}]
    store.save(w, root=root)
    chm = core.modules["characters"]
    chm.write("elda", {"relations": [{"to": "grondo", "kind": "parent of", "note": "", "acts": ["2"]}]})

    def until(check, what):
        for _ in range(60):
            if check():
                return
            time.sleep(0.1)
        raise AssertionError(what)

    page, errors = open_shell(browser, srv.url + "#module=characters")
    ch = frame(page, "characters")
    ch.wait_for_selector(".hero")
    ch.click("#views-seg button[data-view='relations']")
    ch.wait_for_selector(".rel-map .lab")
    assert ch.eval_on_selector_all(".rel-map .lab text", "ts => ts.map(t => t.textContent)") == ["parent of"]
    assert ch.eval_on_selector_all(".rel-map .n", "ns => ns.map(n => n.dataset.id)") == ["elda", "grondo"]   # only the linked, at first

    # the other side, written with one click: the same acts, one line for the two
    ch.click(".rel-panel .fix .btn >> text=Add “child of”")
    until(lambda: (chm.sheet("grondo") or {}).get("relations") == [{"to": "elda", "kind": "child of", "note": "", "acts": ["2"]}], "child of on Grondo's sheet")
    ch.wait_for_function("[...document.querySelectorAll('.rel-map .lab text')].map(t => t.textContent).join() === 'parent of · child of'")
    assert not ch.query_selector(".rel-panel .fix")

    # the act on screen: in act 1 they are nothing to each other yet
    ch.select_option(".act-pick select", "1")
    ch.wait_for_selector(".rel-stage .blank")
    ch.select_option(".act-pick select", "all")
    ch.wait_for_selector(".rel-map .lab")

    # the grid: Max's row, Elda's column, a new relation
    ch.click(".rel-bar .seg button >> text=Grid")
    ch.click(".rel-bar .btn >> text=Whole cast")
    ch.click(".rel-grid .cell[aria-label='Say what Max is to Elda']")
    ch.wait_for_selector(".rp-relhead >> text=New relation")
    ch.fill("#rp-kind", "works for")
    assert "Max works for Elda" in ch.text_content(".rp-sentence")
    assert ch.is_visible(".kinds")                    # the usual kinds are open for a new relation
    ch.click(".acts-pick button >> text=Act 1")
    ch.click(".rp-foot .btn.primary")
    until(lambda: (chm.sheet("max") or {}).get("relations") == [{"to": "elda", "kind": "works for", "note": "", "acts": ["1"]}], "works for on Max's sheet")
    ch.wait_for_selector(".rel-grid .cell.has.on >> text=works for")

    # removed, then put back
    ch.click(".rp-foot .btn.danger")
    until(lambda: (chm.sheet("max") or {}).get("relations") == [], "removed from Max's sheet")
    ch.click("#toast button >> text=Undo")
    until(lambda: len((chm.sheet("max") or {}).get("relations") or []) == 1, "put back on Max's sheet")
    assert not errors, errors


def test_the_agent_panel_works_beside_every_module(server, browser, home, monkeypatch):
    """The agent panel: the shell's dock on the right, hidden until asked for, the same in every module; it follows
    the module on screen; a change the agent makes shows at once; never inside a module page."""
    import sys
    from cassetto.core.agent import registry
    monkeypatch.setenv("HOME", str(home))
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake agent", "command": sys.executable,
                                                "args": [str(Path(__file__).with_name("fake_acp_agent.py"))]}]})
    core, srv = server()
    core.create_project(home / "p", "P")
    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    pl.wait_for_selector("#insp .insp-head")
    assert page.is_hidden("#agent-dock") and page.get_attribute("#btn-agent", "aria-pressed") == "false"
    assert pl.locator(".ag-panel").count() == 0     # never in a module page
    page.keyboard.press("Control+l")                # Write to the agent: the dock opens, the message box takes the keys
    page.wait_for_selector("#agent-dock .ag-panel")
    assert page.get_attribute("#btn-agent", "aria-pressed") == "true"
    page.wait_for_function("document.activeElement && document.activeElement.classList.contains('ag-input')")
    box = page.eval_on_selector("#agent-dock", "e => { const r = e.getBoundingClientRect(); return [Math.round(r.right), Math.round(r.width)] }")
    assert box == [page.evaluate("innerWidth"), 380]  # on the right edge, beside the module
    page.wait_for_selector(".ag-state.ready")       # the agent picked gets ready by itself, named in the header
    assert page.text_content(".ag-head .ag-name") == "Fake agent"
    page.wait_for_selector(".ag-ex")                 # nothing said yet: things to ask, for this module
    assert "Which scenes can’t the player reach yet?" in page.text_content(".ag-examples")
    assert "Plastico" in page.text_content(".ag-ctx")

    page.fill(".ag-input", "hello")
    page.press(".ag-input", "Enter")
    page.wait_for_selector(".ag-reply >> text=Hello! I can see your project.")
    assert page.text_content(".ag-reply").strip() and page.locator(".ag-turn .ag-from >> text=Fake agent").count() == 1
    assert page.eval_on_selector(".ag-pill select", "e => [...e.options].map(o => o.value)") == ["ask", "auto"]
    shot(page, "agent-1-plastico")

    page.fill(".ag-input", "edit")
    page.press(".ag-input", "Enter")
    page.wait_for_selector(".ag-perm.pending")
    page.click(".ag-perm.pending .ag-btn.primary")   # Allow
    page.wait_for_selector(".ag-reply >> text=Made it.")
    assert page.text_content(".ag-tool.change .ag-tool-title") == "Changed a sceneFake agent room"
    assert page.locator(".ag-tool .ag-tool-title >> text=ToolSearch").count() == 0
    page.wait_for_function("[...document.querySelectorAll('#tree-body .tn .nm')].some(n => n.textContent === 'Fake agent room')")
    assert any(s["name"] == "Fake agent room" for s in world_on_disk(home / "p")["scenes"])

    page.fill(".ag-input", "half written")
    page.keyboard.press("Control+3")              # the same panel beside Characters, following it
    ch = frame(page, "characters")
    ch.wait_for_function("window.cassetto && document.querySelector('#v-sheet').childElementCount > 0")
    page.wait_for_function("document.querySelector('.ag-ctx').textContent.includes('Characters')")
    assert page.input_value(".ag-input") == "half written" and page.is_visible(".ag-reply >> text=Made it.")
    page.keyboard.press("Control+2")
    frame(page, "puzzles")
    shot(page, "agent-2-puzzles")

    page.click(".ag-tool.change .ag-go")             # what the agent changed, shown where it lives
    pl.wait_for_function("document.querySelector('#f-name') && document.querySelector('#f-name').value === 'Fake agent room'")
    page.click(".ag-fold")                           # hidden: the module has the room
    page.wait_for_selector("#agent-dock", state="hidden")
    assert page.get_attribute("#btn-agent", "aria-pressed") == "false"
    page.click("#btn-agent")
    page.wait_for_selector("#agent-dock .ag-panel")
    page.keyboard.press("Control+Shift+L")
    page.wait_for_selector("#agent-dock", state="hidden")

    # Puzzle Charts on its own (as the claude.ai artifact runs it) has no panel
    solo = browser.new_page()
    solo.goto(srv.url + "m/puzzles/")
    solo.wait_for_timeout(800)
    assert solo.locator(".ag-panel").count() == 0
    assert not [e for e in errors if "favicon" not in e], errors


def test_files_attached_in_the_agent_panel(server, browser, home, monkeypatch, tmp_path):
    """The paperclip: files picked (a browser has no system dialog, so their bytes go to Cassetto), shown as chips with
    a thumbnail for a picture, one taken off again, sent with the message (a message of files alone too), and shown
    under it; the chip above the text says what goes with the message as the server sends it."""
    import base64
    import sys
    from cassetto.core.agent import registry
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / "cache"))
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake agent", "command": sys.executable,
                                                "args": [str(Path(__file__).with_name("fake_acp_agent.py"))]}]})
    png = tmp_path / "photo.png"
    png.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))
    (tmp_path / "clip.mp4").write_bytes(b"\x00" * 80)
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")
    core, srv = server()
    core.create_project(home / "p", "P")
    page, errors = open_shell(browser, srv.url)
    frame(page, "plastico").wait_for_selector("#insp .insp-head")
    page.keyboard.press("Control+l")
    page.wait_for_selector(".ag-state.ready")
    page.wait_for_function("document.querySelector('.ag-ctx').textContent.includes('Plastico')")
    assert page.get_attribute(".ag-attach", "aria-label") == "Attach photos, videos or files"
    # the message box built while the panel was hidden still shows its lines once it opens (it was cut to a sliver)
    assert page.eval_on_selector(".ag-input", "e => e.getBoundingClientRect().height") >= 34
    with page.expect_file_chooser() as fc:
        page.click(".ag-attach")
    fc.value.set_files([str(png), str(tmp_path / "clip.mp4"), str(tmp_path / "notes.txt")])
    page.wait_for_function("document.querySelectorAll('.ag-atts .ag-file:not(.wait)').length === 3")
    page.wait_for_function("document.querySelector('.ag-atts .ag-file.image img').naturalWidth > 0")   # its thumbnail
    assert page.locator(".ag-atts .ag-file.video svg.ag-file-ic").count() == 1
    shot(page, "agent-attach-1-picked")
    page.click(".ag-atts .ag-file.file .ag-file-x")      # one taken off again
    page.wait_for_function("document.querySelectorAll('.ag-atts .ag-file').length === 2")
    page.fill(".ag-input", "")
    page.click(".ag-send")                                # files alone are a message
    page.wait_for_selector(".ag-reply >> text=Got")
    page.wait_for_function("document.querySelector('.ag-reply').textContent.includes('clip.mp4')")   # it comes in pieces
    reply = page.text_content(".ag-reply")
    assert "link photo.png image/png" in reply and "link clip.mp4 video/mp4" in reply and "notes.txt" not in reply
    assert page.locator(".ag-reply em").count() == 0     # the underscores in the paths aren't italics
    assert page.is_hidden(".ag-atts")
    assert page.locator(".ag-user .ag-user-files .ag-file").count() == 2 and page.locator(".ag-user .ag-bubble").count() == 0
    page.wait_for_function("document.querySelector('.ag-user .ag-file.image img') && document.querySelector('.ag-user .ag-file.image img').naturalWidth > 0")
    shot(page, "agent-attach-2-sent")
    assert not [e for e in errors if "favicon" not in e], errors


def test_contribute_from_the_panel_in_a_browser(server, browser, home, monkeypatch, tmp_path, github):  # noqa: F811
    """/contribute as a person meets it: the strip under the header, Keep changing and Open the pull request under each
    answer, the pull request shown to confirm, and the link once it is open (dry: tests/fake_gh.py and local repos)."""
    import sys
    from test_contrib import make_ws, prs
    from cassetto.core.agent import registry
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake agent", "command": sys.executable,
                                                "args": [str(Path(__file__).with_name("fake_acp_agent.py"))]}]})
    core, srv = server()
    srv.agent.ws = make_ws(tmp_path, github)
    core.create_project(home / "p", "P")
    page, errors = open_shell(browser, srv.url)
    frame(page, "plastico").wait_for_selector("#insp .insp-head")
    page.keyboard.press("Control+l")
    page.wait_for_selector("#agent-dock .ag-panel")
    page.fill(".ag-input", "/con")
    page.wait_for_selector(".ag-slash:not([hidden]) >> text=/contribute")     # Cassetto's own command is offered
    page.fill(".ag-input", "/contribute")
    page.press(".ag-input", "Enter")
    page.wait_for_selector(".ag-cbar:not([hidden]) >> text=Contributing to Cassetto", timeout=30000)
    page.wait_for_selector(".ag-reply >> text=You said: i'd like to contribute to cassetto.", timeout=30000)
    nxt = page.wait_for_selector(".ag-next")
    assert [b.strip() for b in nxt.query_selector_all("button") and [x.text_content() for x in nxt.query_selector_all("button")]] == \
        ["Keep changing", "Open the pull request"]
    shot(page, "contribute-1-started")

    page.click(".ag-next >> text=Keep changing")
    page.wait_for_function("document.activeElement && document.activeElement.classList.contains('ag-input')")
    page.fill(".ag-input", "make browser-note")
    page.press(".ag-input", "Enter")
    page.wait_for_selector(".ag-reply >> text=Done:", timeout=60000)
    page.wait_for_selector(".ag-cbar >> text=contrib/docs/browser-note")
    assert page.locator(".ag-next").count() == 1                              # under the latest answer only

    page.click(".ag-next >> text=Open the pull request")
    pub = page.wait_for_selector(".ag-publish.pending", timeout=60000)
    assert "docs: add the browser-note note" in pub.text_content() and "Checks: quick passed" in pub.text_content()
    assert prs(github) == []
    shot(page, "contribute-2-confirm")
    page.check(".ag-publish.pending input[type=checkbox]")                    # as a draft
    page.click(".ag-publish.pending >> text=Push and open the pull request")
    page.wait_for_selector(".ag-publish.done >> text=Opened as a draft:", timeout=60000)
    page.wait_for_selector(".ag-cbar-pr")
    assert prs(github)[0]["draft"] and prs(github)[0]["head"] == "alice:contrib/docs/browser-note"
    shot(page, "contribute-3-opened")

    page.click(".ag-cbar >> text=Leave")
    page.wait_for_selector(".ag-cbar", state="hidden")
    assert not [e for e in errors if "favicon" not in e], errors


def test_the_game_files_sit_under_the_tree(server, browser, home, monkeypatch):
    """The left column holds the project tree and, under it, the linked game's folder: folders open one at a time,
    a file is found by name and opened with the computer's program (recorded here, never started), a bar shares the
    column and either part folds. Nothing in the game is written."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plastico" / "tests"))
    from game_fixtures import files_of, make_generic_2d

    from cassetto.integrations import game_files
    started = []
    monkeypatch.setattr(game_files, "_launch", lambda cmd, path: started.append(path))
    game = make_generic_2d(home / "game")
    (game / "art").mkdir()
    (game / "art" / "héros.png").write_bytes(b"\x89PNG")
    (game / "art" / "Ёлка.ogg").write_bytes(b"OggS")
    before = files_of(game)
    core, srv = server()
    core.create_project(home / "files", "Files", {"plastico": {"godot": str(game)}})
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree-body .tn.act")
    page.wait_for_selector("#files-body .tn.gf-folder >> text=art")
    top = page.eval_on_selector_all("#files-body > ul > li > .tn .nm", "ns => ns.map(n => n.textContent)")
    assert top[:2] == ["addons", "art"] and top[-1] == "project.godot", top
    # the tree's own rows stay the tree's
    assert page.eval_on_selector_all("#tree-body .tn.gf", "rs => rs.length") == 0

    page.click("#files-body .tn.gf-folder >> text=art")
    page.wait_for_selector("#files-body .tn.gf-image >> text=héros.png")
    assert page.is_visible("#files-body .tn.gf-audio >> text=Ёлка.ogg")
    page.dblclick("#files-body .tn.gf-image >> text=héros.png")
    page.wait_for_function("document.querySelector('#toast').textContent.includes('Opened')")
    assert started == [(game / "art" / "héros.png").resolve()]

    # find by name, anywhere in the game
    page.fill("#files-q", "ЁЛКА")
    page.wait_for_selector("#files-body .tn.gf-audio .in >> text=art")
    assert page.eval_on_selector_all("#files-body .tn", "rs => rs.length") == 1
    page.press("#files-q", "Escape")
    page.wait_for_selector("#files-body .tn.gf-folder >> text=levels")
    shot(page, "game-files")

    # the bar shares the column; each part folds, the other takes the room
    tree_h = lambda: page.eval_on_selector("#tree-part", "e => e.getBoundingClientRect().height")  # noqa: E731
    h0 = tree_h()
    bar = page.locator("#side-split").bounding_box()
    page.mouse.move(bar["x"] + 50, bar["y"] + 3)
    page.mouse.down()
    page.mouse.move(bar["x"] + 50, bar["y"] - 200, steps=5)
    page.mouse.up()
    assert tree_h() < h0 - 150
    page.click("#fold-files")
    assert page.is_hidden("#files-q") and page.is_hidden("#side-split") and tree_h() > h0
    page.reload()
    page.wait_for_selector("#tree-body .tn.act")
    assert page.is_hidden("#files-q")                     # remembered
    page.click("#fold-files")
    page.wait_for_selector("#files-body .tn.gf-image >> text=héros.png")   # and the folder it had open
    page.click("#fold-tree")
    assert page.is_hidden("#tree-q") and page.is_visible("#files-q")
    page.click("#fold-tree")
    assert files_of(game) == before
    assert errors == [], errors


def test_try_the_contribution_s_version_in_a_browser(server, browser, home, monkeypatch, tmp_path, github):  # noqa: F811
    """Trying a contribution's version as a person meets it: the agent's offer under its answer, Restart on this version,
    then (in the contribution's version) the strip at the top with Back to the normal version. Nothing really restarts:
    the launcher and the quit are caught."""
    import sys
    from test_contrib import make_ws
    from cassetto.contrib import relaunch
    from cassetto.core.agent import registry
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for d in (relaunch.TRYING, relaunch.ARRIVAL, relaunch.LAUNCH):
        d.clear()
    spawned, quits = [], []
    monkeypatch.setattr(relaunch, "uv", lambda: "uv")
    monkeypatch.setattr(relaunch, "sync_argv", lambda uv, wt, desktop: [sys.executable, "-c", "print('synced')"])
    monkeypatch.setattr(relaunch, "spawn", lambda argv, cwd, env, log: spawned.append(argv))
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake agent", "command": sys.executable,
                                                "args": [str(Path(__file__).with_name("fake_acp_agent.py"))]}]})
    core, srv = server()
    srv.agent.ws = make_ws(tmp_path, github)
    core.create_project(home / "p", "P")
    core.on_quit = lambda: quits.append(1)
    page, errors = open_shell(browser, srv.url)
    frame(page, "plastico").wait_for_selector("#insp .insp-head")
    assert page.is_hidden("#trybar")                                          # the normal version: no strip
    page.keyboard.press("Control+l")
    page.wait_for_selector("#agent-dock .ag-panel")
    for text, answer in (("/contribute", "You said: i'd like to contribute to cassetto."), ("make browser-try", "Done:"),
                         ("try", "Offered.")):
        page.fill(".ag-input", text)
        page.press(".ag-input", "Enter")
        page.wait_for_selector(f".ag-reply >> text={answer}", timeout=60000)
    card = page.wait_for_selector(".ag-try.pending")
    assert "Try this version in Cassetto" in card.text_content() and "contrib/docs/browser-try" in card.text_content()
    assert page.locator(".ag-next").count() == 0                              # the offer first, then the two buttons
    shot(page, "try-1-offer")
    page.click(".ag-try.pending >> text=Restart on this version")
    page.wait_for_selector(".ag-try.restarting", timeout=60000)
    page.wait_for_function("true")
    assert spawned == [[*relaunch.this_command(), "relaunch-watch"]] and quits

    relaunch.arrived(True)                     # as the contribution's version starts: the handoff is the one written
    page.reload()
    bar = page.wait_for_selector("#trybar:not([hidden])")
    assert "You’re trying the contribution on contrib/docs/browser-try" in bar.text_content()
    shot(page, "try-2-strip")
    spawned.clear()
    page.click("#trybar >> text=Back to the normal version")
    page.wait_for_selector("#trybar >> text=Going back…")
    assert spawned == [[*relaunch.this_command(), "relaunch-watch"]] and relaunch.read_handoff()["mode"] == "back"
    assert not [e for e in errors if "favicon" not in e], errors
    for d in (relaunch.TRYING, relaunch.ARRIVAL, relaunch.LAUNCH):
        d.clear()


def test_retro_themes_are_picked_in_their_own_settings_section(server, browser, home):
    """Settings › Retro themes: nine themes as cards, the fonts, the screen effects and Phosphor's colour. A choice
    reaches the shell and every module page at once (the tokens there change too), and the usual themes take it back."""
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Retro Island")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    token = "n => getComputedStyle(document.documentElement).getPropertyValue(n).trim()"

    # the theme menu in the top bar leads there
    page.click("#btn-theme")
    page.click("#menu-theme >> text=Retro themes…")
    page.wait_for_selector(".set-tab[data-pane=retro][aria-current=true]")
    cards = page.eval_on_selector_all(".theme-card", "bs => bs.map(b => b.dataset.theme)")
    assert cards == ["cartridge", "pocket", "quest", "arcade", "tape", "beige", "onebit", "homepage", "phosphor"]
    shot(page, "40-retro-themes")

    page.click(".theme-card[data-theme=phosphor]")
    page.wait_for_selector(".theme-card[data-theme=phosphor][aria-checked=true]")
    for doc in (page, pl):
        doc.wait_for_function("document.documentElement.dataset.theme === 'phosphor'")
        assert doc.evaluate(token, "--paper") == "#0B0A07" and doc.evaluate(token, "--ink") == "#FFB000"
        assert doc.evaluate(token, "--f-ui").startswith('"VT323"')
    assert page.evaluate("localStorage.getItem('cassetto:theme')") == "phosphor"

    # Phosphor's colour, then the fonts and the effects off: every page follows
    page.click(".set-seg-btn[data-phosphor=green]")
    page.wait_for_selector(".set-seg-btn[data-phosphor=green][aria-checked=true]")
    pl.wait_for_function("getComputedStyle(document.documentElement).getPropertyValue('--ink').trim() === '#33FF66'")
    page.click(".set-switch:has(input[data-opt=fonts])")
    page.click(".set-switch:has(input[data-opt=effects])")
    for doc in (page, pl):
        doc.wait_for_function("document.documentElement.dataset.retroFonts === 'off' && document.documentElement.dataset.retroFx === 'off'")
        assert "VT323" not in doc.evaluate(token, "--f-ui")
    assert page.evaluate("getComputedStyle(document.body, '::after').content") in ("none", "normal")
    shot(page, "41-retro-plain")

    # Appearance says a retro theme is on, and a usual theme takes it back everywhere
    page.click(".set-tab[data-pane=look]")
    assert "Now: Phosphor, a retro theme." in page.text_content(".set-retro-link")
    page.click(".theme-card[data-theme=light]")
    for doc in (page, pl):
        doc.wait_for_function("document.documentElement.dataset.theme === 'light'")
        assert doc.evaluate(token, "--paper") == "#E8EDF0"
    page.click(".set-retro-link >> text=Retro themes…")
    page.wait_for_selector(".set-tab[data-pane=retro][aria-current=true]")
    assert page.eval_on_selector_all(".theme-card[aria-checked=true]", "bs => bs.length") == 0
    assert not errors, errors


def test_story_plays_a_line_that_does_a_step_and_the_other_modules_show_it(server, browser, home):
    """Story in the suite: a conversation with Elda in the pub, one of its lines a puzzle step. Played through in
    Story, the step lights up in Puzzle Charts; Puzzle Charts keeps the step's line when the chart is edited there;
    Plastico's scene and Characters' sheet list the conversation; the project tree has it."""
    import test_story as T
    core, srv = server()
    story = T._setup(core, home)
    story.adopt()
    story.define([{"id": "trust", "kind": "var", "type": "int"}])
    T._talk(story)
    core.call("puzzles.set_step_talk", "c1", "a", "elda_at_night.n3", caller="test")
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree:not([hidden]) .tn.conv >> text=Elda at night")
    page.click("#tree .tn.conv >> text=Elda at night")
    st = frame(page, "story")
    st.wait_for_function("document.querySelectorAll('.g-card').length === 4")
    st.click(".g-card[data-id='n3'] .nd-t")
    st.wait_for_selector("#insp >> text=Ask Elda about the cellar")         # the step that is this line
    shot(page, "40-story-graph")
    # play it: night, talk, ask about the cellar
    st.click("#views-seg button[data-view='play']")
    st.wait_for_selector("#v-play aside select")
    st.select_option("#v-play aside select", "night")
    st.get_by_role("button", name="Elda at night").click()
    st.get_by_role("button", name="What’s down in the cellar?").click()
    st.wait_for_selector("#v-play .ev.step >> text=Ask Elda about the cellar")
    assert st.input_value("#v-play .val.changed input") == "1"
    shot(page, "41-story-play")
    # Puzzle Charts shows what Play did, and keeps the step's line through its own edits
    page.click("#tree .tn.chart >> text=The key")
    pz = frame(page, "puzzles")
    pz.wait_for_selector(".node.sim-done[data-id='a']")
    pz.click(".node[data-id='a']")
    assert pz.input_value("#f-talk") == "elda_at_night.n3"
    pz.fill("#f-title", "Ask Elda, at night")
    page.wait_for_function("!document.querySelector('#status') || !/Not saved|Saving/.test(document.querySelector('#status').textContent)")
    page.wait_for_timeout(1200)
    steps = {n["id"]: n for n in core.modules["puzzles"]._doc("c1")["nodes"]}
    assert steps["a"]["title"] == "Ask Elda, at night" and steps["a"]["talk"] == "elda_at_night.n3"
    # Plastico's pub and Characters' Elda list the conversation
    page.click("#tree .tn.scene >> text=Pub")
    pl = frame(page, "plastico")
    pl.wait_for_selector("#scene-talks >> text=Elda at night")
    page.click("#tree .tn.person >> text=Elda")
    ch = frame(page, "characters")
    ch.wait_for_selector(".card >> text=Conversations · Story")
    ch.wait_for_selector(".card >> text=Elda at night")
    assert not [e for e in errors if "favicon" not in e], errors


def test_story_imports_the_conversations_the_game_already_has(server, browser, home):
    """A linked game with dialogue files (its framework's own JSON and two Yarn files): Story offers them, imports the
    ones picked, and an imported conversation says which file it came from and can be read again from it."""
    import test_story as T
    core, srv = server()
    story, game = T._game_with_dialogues(core, home)
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree:not([hidden])")
    page.click("#tabs >> text=Story")
    st = frame(page, "story")
    st.get_by_role("button", name="Import from the game…").click()
    st.wait_for_selector(".imp-row >> text=dialogue/night.yarn")
    assert st.locator(".imp-row input:checked").count() == 3
    st.locator(".imp-row", has_text="inside.yarn").locator("input").uncheck()
    st.locator(".imp-row", has_text="night.yarn").locator("summary").click()       # its problems, before importing
    st.wait_for_selector(".imp-pr >> text=visited")
    assert st.locator(".imp-row", has_text="night.yarn").locator("input").is_checked()
    shot(page, "45-story-import")
    st.click("#modal-box .btn.primary")
    st.wait_for_selector("#toast >> text=2 conversations imported", timeout=10000)
    assert set(story.conversations()) == {"night", "shopkeeper"}
    st.select_option("#conv-pick select", "night")
    st.wait_for_selector("#insp >> text=dialogue/night.yarn")
    st.wait_for_selector(".g-card .k-branch")
    # opened for the first time, an imported conversation is laid out (the importer only guessed), once, quietly
    for _ in range(40):
        if story.conversation("night")["source"]["laid"]:
            break
        page.wait_for_timeout(100)
    assert story.conversation("night")["source"]["laid"] is True
    st.wait_for_selector("#toast >> text=2 conversations imported")      # the import's summary stays the toast
    boxes = st.evaluate("[...document.querySelectorAll('.g-card')].map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })")
    assert len(boxes) > 3 and not [1 for i, a in enumerate(boxes) for b in boxes[i + 1:]
                                   if a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]]
    st.get_by_role("button", name="Read it again from the game").click()
    st.get_by_role("button", name="Read it again: its nodes become the file’s. Sure?").click()
    st.wait_for_selector("#toast >> text=read again")
    assert any(t["id"] == "night" for t in story.trash())
    assert story.conversation("night")["source"]["laid"] is True        # read again, every node kept its place
    shot(page, "46-story-imported")
    assert not errors, errors


def test_typing_a_name_in_the_game_state_keeps_the_focus_through_its_save(server, browser, home):
    """Game state: a name typed in two bursts, with a save (and the reload after it) in between, keeps the focus and
    every letter; a number typed but not committed yet survives the reload too."""
    import test_story as T
    core, srv = server()
    story = T._setup(core, home)
    T._talk(story)
    story.adopt()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree:not([hidden])")
    page.click("#tabs >> text=Story")
    st = frame(page, "story")
    st.wait_for_selector(".g-card")                 # the page is up (its buttons work once it has drawn)
    st.click("#views-seg button[data-view='state']")
    st.click("tr[data-id='cellar_key'] input[data-f='name']")
    page.keyboard.type("The key to")
    page.wait_for_timeout(1400)                     # saved and reloaded: the table was drawn again
    assert st.evaluate("document.activeElement.dataset.f + ':' + document.activeElement.closest('tr').dataset.id") == "name:cellar_key"
    page.keyboard.type(" the cellar")
    page.wait_for_timeout(1400)
    assert next(v for v in story.registry_raw() if v["id"] == "cellar_key")["name"] == "The key to the cellar"
    st.click("tr[data-id='cellar_key'] input[data-f='name']")
    page.keyboard.type("!")                         # a save is coming; meanwhile a start value is typed, not committed
    st.click("tr[data-id='cellar_key'] input[data-f='start']")
    page.keyboard.press("Control+a")
    page.keyboard.type("3")
    page.wait_for_timeout(1400)
    assert st.input_value("tr[data-id='cellar_key'] input[data-f='start']") == "3"
    page.keyboard.press("Tab")
    page.wait_for_timeout(1400)
    assert next(v for v in story.registry_raw() if v["id"] == "cellar_key")["default"] == 3
    assert not errors, errors


def test_the_agent_sees_cassetto_when_the_eye_lets_it(server, browser, home, monkeypatch, tmp_path):
    """The eye above the agent panel: on, the agent's cassetto_screenshot gets a picture of the window (in a browser
    the shell draws itself and the module on screen, Plastico's 3D view too) and the panel shows it; off, it is refused."""
    import base64
    import threading
    from cassetto.core.screenshot import NotShared
    monkeypatch.setenv("HOME", str(home))
    import test_story as T
    core, srv = server()
    T._setup(core, home)
    page, errors = open_shell(browser, srv.url)
    pl = frame(page, "plastico")
    pl.wait_for_selector("#insp .insp-head")
    page.keyboard.press("Control+l")
    page.wait_for_selector("#agent-dock .ag-panel")
    page.wait_for_function("document.querySelector('.ag-ctx').getAttribute('aria-pressed') === 'true'")
    for _ in range(50):                              # the panel tells the server the eye is on
        if srv.screen.shared:
            break
        page.wait_for_timeout(100)
    assert srv.screen.shared
    got = {}
    t = threading.Thread(target=lambda: got.update(r=core.call_tool("cassetto_screenshot", {})))
    t.start()
    while t.is_alive():                              # the page draws while the tool waits (the browser needs the turns)
        page.wait_for_timeout(100)
    t.join()
    png = base64.b64decode(got["r"]["_image"]["data"])
    assert png.startswith(b"\x89PNG") and got["r"]["width"] == 1440 and got["r"]["height"] == 900
    (tmp_path / "seen.png").write_bytes(png)
    shown = page.wait_for_selector(".ag-shot img")
    page.wait_for_function("document.querySelector('.ag-shot img').naturalWidth > 0")
    assert "looked at your screen" in page.text_content(".ag-shot figcaption")
    shot(page, "50-agent-screenshot")
    # what the agent saw isn't blank: Plastico's page (and its 3D view) was drawn in it. The colours are counted at
    # 5 bits a channel: the default theme is in neutral greys, which 4 bits fold into a handful of values
    seen = page.evaluate("""async (src) => { const im = new Image(); im.src = src; await im.decode();
        const c = document.createElement('canvas'); c.width = im.width; c.height = im.height; const g = c.getContext('2d'); g.drawImage(im, 0, 0);
        const d = g.getImageData(0, 0, c.width, c.height).data; const colours = new Set();
        for (let i = 0; i < d.length; i += 4 * 97) colours.add((d[i] >> 3) * 1024 + (d[i + 1] >> 3) * 32 + (d[i + 2] >> 3));
        return colours.size; }""", shown.get_attribute("src"))
    assert seen > 20, seen
    page.click(".ag-ctx")                            # the eye off: refused
    for _ in range(50):
        if not srv.screen.shared:
            break
        page.wait_for_timeout(100)
    with pytest.raises(NotShared):
        core.call_tool("cassetto_screenshot", {})
    assert "can’t see your screen" in page.text_content(".ag-ctx")
    assert not errors, errors


def test_the_panel_asks_to_close_the_game_s_editor_before_the_agent_changes_the_game(server, browser, home, monkeypatch, tmp_path):
    """The game's editor has the game open: the panel says the agent was told to ask first; an edit of the game's files
    anyway is refused, and a card asks the person to close the editor; "It's closed: go on" only works once it is."""
    import sys
    from cassetto.core.agent import registry
    from cassetto.integrations import game as game_link
    monkeypatch.setenv("HOME", str(home))
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake agent", "command": sys.executable,
                                                "args": [str(Path(__file__).with_name("fake_acp_agent.py"))]}]})
    game = tmp_path / "game"
    game.mkdir()
    (game / "a.txt").write_text("a", encoding="utf-8")
    held = {"on": True}
    monkeypatch.setattr(game_link, "in_use", lambda core: "Godot has this game open (its editor, or the game running)" if held["on"] else "")
    monkeypatch.setattr(game_link, "game_folder", lambda core: game)
    core, srv = server()
    core.create_project(home / "p", "P")
    page, errors = open_shell(browser, srv.url)
    frame(page, "plastico").wait_for_selector("#insp .insp-head")
    page.keyboard.press("Control+l")
    page.wait_for_selector(".ag-state.ready")
    page.fill(".ag-input", f"write {game / 'a.txt'}")
    page.keyboard.press("Enter")
    page.wait_for_selector(".ag-notice.warn >> text=The agent was told not to change the game")
    card = page.wait_for_selector(".ag-hold.pending")
    assert "Cassetto said no to the agent" in card.text_content() and "a.txt" in card.text_content()
    page.wait_for_selector(".ag-reply >> text=Refused, so I stopped.")
    assert (game / "a.txt").read_text(encoding="utf-8") == "a"
    shot(page, "51-agent-game-held")
    page.click(".ag-hold >> text=It’s closed: go on")          # not closed yet: it says so, the card stays
    page.wait_for_timeout(500)
    assert page.locator(".ag-hold.pending").count() == 1
    held["on"] = False
    page.click(".ag-hold >> text=It’s closed: go on")
    page.wait_for_selector(".ag-hold.done >> text=Closed: the agent went on.")
    page.wait_for_selector(".ag-user >> text=It's closed now")
    assert not [e for e in errors if "400" not in e], errors     # the 400: "still open", said to the person


def test_auto_arrange_lays_a_conversation_out_as_it_is_read(server, browser, home):
    """A conversation with its cards piled up: Auto-arrange lays it out left to right from its start, a choice's
    options leading to cards in the options' order, no card on another, the links routed, and the loop back to the
    choice a tag at its dot ("↩ ask") instead of a line across the graph. A card added follows on its own; moving a
    card by hand turns it off for that conversation (and it says so)."""
    import test_story as T
    core, srv = server()
    story = T._setup(core, home)
    nodes = [
        {"id": "hi", "kind": "line", "who": "elda", "text": "Evening.", "next": "ask"},
        {"id": "ask", "kind": "choice", "options": [{"text": "The train?", "next": "train"}, {"text": "The paper?", "next": "paper"},
                                                    {"text": "Bye.", "next": "bye"}]},
        {"id": "train", "kind": "line", "who": "elda", "text": "Gone at six.", "next": "ask"},
        {"id": "paper", "kind": "line", "who": "elda", "text": "Nothing happened, as ever. Every day the same news.", "next": "ask"},
        {"id": "bye", "kind": "end"},
    ]
    story.write_conversation("piled", {"name": "Piled up", "start": "hi", "auto": False,
                                       "nodes": [{**n, "x": 10 * i, "y": 10 * i} for i, n in enumerate(nodes)]})
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tree:not([hidden])")
    page.click("#tabs >> text=Story")
    st = frame(page, "story")
    st.wait_for_selector(".g-card")
    st.select_option("#conv-pick select", "piled")
    st.wait_for_function("document.querySelectorAll('.g-card').length === 5")
    assert st.get_attribute("#btn-auto", "aria-pressed") == "false"
    assert story.conversation("piled")["nodes"][1]["x"] == 10                # off: nothing moves by itself
    st.click("#btn-auto")
    st.wait_for_selector("#btn-auto[aria-pressed=true]")
    st.wait_for_selector(".g-stub")
    for _ in range(40):
        if story.conversation("piled")["auto"] and story.conversation("piled")["nodes"][1]["x"] != 10:
            break
        page.wait_for_timeout(100)
    box = lambda: st.evaluate("Object.fromEntries([...document.querySelectorAll('.g-card')].map(e => [e.dataset.id, [e.offsetLeft, e.offsetTop, e.offsetWidth, e.offsetHeight]]))")  # noqa: E731
    b = box()
    over = [(i, j) for i in b for j in b if i < j and b[i][0] < b[j][0] + b[j][2] and b[j][0] < b[i][0] + b[i][2]
            and b[i][1] < b[j][1] + b[j][3] and b[j][1] < b[i][1] + b[i][3]]
    assert not over, over
    assert b["hi"][0] < b["ask"][0] < b["train"][0]                           # read left to right from the start
    assert b["train"][1] < b["paper"][1] < b["bye"][1]                        # in the options' order
    assert sorted(st.eval_on_selector_all(".g-stub", "s => s.map(e => e.textContent)")) == ["↩ ask", "↩ ask"]
    assert st.locator(".g-wire:not(.stub)").count() == 4
    ds = st.eval_on_selector_all(".g-wire:not(.stub)", "s => s.map(e => e.getAttribute('d'))")
    assert not [d for d in ds if "C" in d] and any("Q" in d for d in ds), ds   # routed (straight runs, round corners), not curves
    shot(page, "52-story-auto-arranged")
    st.click(".g-stub >> nth=0")                                              # the tag goes to the card
    st.wait_for_selector(".g-card.sel[data-id=ask]")
    # a card added follows: laid out with the rest, nothing covered
    st.click(".g-card[data-id=bye]")
    page.keyboard.press("e")
    st.wait_for_function("document.querySelectorAll('.g-card').length === 6")
    for _ in range(40):
        b = box()
        if not [1 for i in b for j in b if i < j and b[i][0] < b[j][0] + b[j][2] and b[j][0] < b[i][0] + b[i][2]
                and b[i][1] < b[j][1] + b[j][3] and b[j][1] < b[i][1] + b[i][3]]:
            break
        page.wait_for_timeout(100)
    else:
        raise AssertionError(f"cards on cards: {b}")
    # moved by hand: off, and it says so
    card = st.locator(".g-card[data-id=train] .nd-h")
    r = card.bounding_box()
    page.mouse.move(r["x"] + 20, r["y"] + 5)
    page.mouse.down()
    page.mouse.move(r["x"] + 120, r["y"] + 200, steps=8)
    page.mouse.up()
    st.wait_for_selector("#toast >> text=Auto-arrange is off")
    st.wait_for_selector("#btn-auto[aria-pressed=false]")
    for _ in range(40):
        if story.conversation("piled")["auto"] is False:
            break
        page.wait_for_timeout(100)
    assert story.conversation("piled")["auto"] is False


def test_the_board_in_a_browser(server, browser, home):
    """Board: cards are written, dragged, moved with the keys, filled in, linked, filtered, archived and undone; a change
    made by an agent shows at once, and what someone is writing is never taken away by it."""
    core, srv = server()
    core.create_project(home / "projects" / "Harbour", "Harbour")
    core.call_tool("world_add", {"scenes": [{"name": "Café Écluse", "id": "cafe"}]})
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#tabs .tab >> text=Board")
    page.click("#tabs .tab >> text=Board")
    bd = frame(page, "production")
    bd.wait_for_selector(".col")
    assert bd.eval_on_selector_all(".col h3", "hs => hs.map(h => h.textContent)") == ["Ideas", "To do", "In progress", "To try", "Done"]
    column = lambda c: bd.eval_on_selector_all(f'.col[data-col="{c}"] .bcard .ti', "ns => ns.map(n => n.textContent)")  # noqa: E731
    mod = core.modules["production"]

    def shows(c, want):
        bd.wait_for_function("([c, want]) => JSON.stringify([...document.querySelectorAll(`.col[data-col=\"${c}\"] .bcard .ti`)].map(n => n.textContent)) === JSON.stringify(want)", arg=[c, want])

    # written one after the other, without leaving the keyboard
    bd.click('.col[data-col="todo"] .add')
    for t in ("Draw the café", "Écrire le menu", "Music"):
        bd.fill("#new-card", t)
        bd.press("#new-card", "Enter")
        bd.wait_for_selector(f'.bcard >> text="{t}"')
    bd.press("#new-card", "Escape")
    shows("todo", ["Draw the café", "Écrire le menu", "Music"])
    shot(page, "60-board")

    def drag(what, onto, dy):
        """As a hand does it, in steps: one jump from card to column sometimes never drops in headless Chromium."""
        a, b = (bd.locator(x).bounding_box() for x in (what, onto))
        page.mouse.move(a["x"] + 30, a["y"] + 12)
        page.mouse.down()
        page.mouse.move(a["x"] + 40, a["y"] + 16, steps=4)
        page.mouse.move(b["x"] + 100, b["y"] + dy, steps=8)
        page.mouse.move(b["x"] + 102, b["y"] + dy)
        page.mouse.up()

    # dragged to another column, then above a card of it
    drag('.bcard:has-text("Music")', '.col[data-col="doing"]', 30)
    shows("doing", ["Music"])
    drag('.bcard:has-text("Draw")', '.bcard:has-text("Music")', 3)
    shows("doing", ["Draw the café", "Music"])
    assert not bd.query_selector(".drop") and not bd.query_selector(".dragging")

    # picked, and moved with the keys
    bd.click('.bcard:has-text("Draw")')
    bd.wait_for_selector("#insp:not([hidden])")
    bd.press('.bcard:has-text("Draw")', "Alt+ArrowDown")
    shows("doing", ["Music", "Draw the café"])
    bd.press('.bcard:has-text("Draw")', "Alt+ArrowRight")
    shows("try", ["Draw the café"])

    # filled in: a label, a checklist, a past day, a link to a scene
    bd.click('#insp .labels.pick >> text=Art')
    bd.wait_for_selector('.bcard:has-text("Draw") .label >> text=Art')
    for t in ("walls", "lights"):
        bd.fill('[data-f="ck:new"]', t)
        bd.press('[data-f="ck:new"]', "Enter")
    bd.wait_for_selector('.bcard:has-text("Draw") >> text=0/2')
    bd.check('[data-f="ck:0"]')
    bd.wait_for_selector('.bcard:has-text("Draw") >> text=1/2')
    bd.fill('#insp input[type=date]', "2020-01-31")
    bd.wait_for_selector('.bcard:has-text("Draw") .late')
    bd.fill('[data-f="link:new"]', "écluse")
    bd.click('.found >> text=Café Écluse')
    bd.wait_for_selector('.bcard:has-text("Draw") .lk >> text=Café Écluse')
    shot(page, "61-board-card")

    # what is being written stays while an agent changes the board, and is saved by picking another card
    bd.fill('[data-f="description"]', "Half a sen")
    core.call_tool("board_add", {"cards": [{"title": "From the agent"}], "column": "Ideas"})
    shows("ideas", ["From the agent"])
    assert bd.input_value('[data-f="description"]') == "Half a sen"
    bd.click('.bcard:has-text("Music")')       # the click isn't lost to the board drawing itself again
    bd.wait_for_function("document.querySelector('#insp .title').value === 'Music'")
    draw = next(i for i, c in mod.board()["cards"].items() if c["title"] == "Draw the café")
    for _ in range(50):
        if mod.board()["cards"][draw]["description"]:
            break
        page.wait_for_timeout(50)
    assert mod.board()["cards"][draw]["description"] == "Half a sen"

    # filters, and a card shown from elsewhere takes them off when they hide it
    bd.select_option('[aria-label="Label"]', label="Art")
    shows("doing", [])
    assert column("try") == ["Draw the café"] and bd.text_content("#view-note") == "1 of 4 cards"
    music = next(i for i, c in mod.board()["cards"].items() if c["title"] == "Music")
    core.call_tool("cassetto_show", {"module": "production", "card": music})
    shows("doing", ["Music"])
    bd.fill("#q", "lights")
    shows("doing", [])
    bd.click("text=Show every card")
    shows("doing", ["Music"])

    # archived, put back, undone
    bd.click('.bcard:has-text("Music")')
    bd.click("#insp >> text=Archive")
    shows("doing", [])
    bd.click('#views-seg [data-view="archive"]')
    bd.click('.arow:has-text("Music") >> text=Put it back')
    bd.wait_for_selector("text=Nothing archived")
    bd.click('#views-seg [data-view="board"]')
    shows("doing", ["Music"])
    bd.click("#btn-undo")
    shows("doing", [])
    bd.click("#btn-redo")
    shows("doing", ["Music"])

    # columns and labels
    bd.click('.col[data-col="doing"] header button')
    bd.click("#col-menu >> text=Take out the column…")
    bd.select_option("#modal select", label="Done")
    bd.click("#modal .btn.primary")
    shows("done", ["Music"])
    bd.click("text=Add a column")
    bd.fill("#modal input", "Polish ✨")
    bd.press("#modal input", "Enter")
    bd.wait_for_selector('.col h3 >> text=Polish ✨')
    bd.click("#btn-labels")
    bd.fill('[aria-label="A new label"]', "Story")
    bd.press('[aria-label="A new label"]', "Enter")
    bd.wait_for_selector('[aria-label="Name of Story"]')
    shot(page, "62-board-labels")
    bd.click("#modal .btn.primary")

    # a link opens what it names, in its module
    bd.click('.bcard:has-text("Draw")')
    bd.click("#insp .links >> text=Café Écluse")
    page.wait_for_selector('iframe[src="/m/plastico/"]:not([hidden])')
    assert not errors, errors

    # a file that can't be read: said, and nothing offered that would write over it
    mod.file.write_text("{oops", encoding="utf-8")
    page.click("#tabs .tab >> text=Board")
    bd.wait_for_selector("text=The board can’t be read")
    assert bd.is_disabled("#btn-add")
    shot(page, "63-board-damaged")
    assert mod.file.read_text(encoding="utf-8") == "{oops"
    assert not errors, errors


def test_editor_is_the_default_theme_everywhere_and_the_tree_selection_has_two_states(server, browser, home):
    """With no theme chosen, the shell and every module page are in Editor (tokens.css), the modules that only run
    inside Cassetto get the shared controls, and a row picked in the project tree is firm blue while the tree has the
    focus and quiet grey when the focus is elsewhere."""
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    token = "n => getComputedStyle(document.documentElement).getPropertyValue(n).trim()"
    assert page.evaluate("document.documentElement.dataset.theme") == "editor"
    assert page.evaluate(token, "--paper") == "#1E1E1E"
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Grey Island")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    pl.wait_for_function("document.documentElement && document.documentElement.dataset.theme === 'editor'")
    assert pl.evaluate(token, "--surface") == "#282828"       # Plastico's own dark tokens give way to Editor's

    page.click(".tab >> text=Characters")
    ch = frame(page, "characters")
    ch.wait_for_function("document.documentElement && document.documentElement.dataset.theme === 'editor'")
    assert ch.evaluate(token, "--paper") == "#1E1E1E"
    assert ch.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(30, 30, 30)"
    btn = ch.locator(".btn:not(:disabled)").first
    btn.wait_for()
    # .btn comes from /shared/controls.css, loaded with its rules (a plain button has no pointer)
    assert ch.evaluate("[...document.styleSheets].some(s => (s.href || '').endsWith('/shared/controls.css') && s.cssRules.length > 20)")
    assert btn.evaluate("b => getComputedStyle(b).cursor") == "pointer"

    row = page.locator(".tn:has-text('The player')").first
    row.click()
    page.wait_for_selector(".tn.sel:has-text('The player')")
    row.focus()
    bg = "r => getComputedStyle(r).backgroundColor"
    page.wait_for_function("getComputedStyle(document.querySelector('.tn.sel')).backgroundColor === 'rgb(70, 119, 181)'")
    assert row.evaluate("r => getComputedStyle(r.querySelector('.nm')).color") == "rgb(255, 255, 255)"
    shot(page, "70-editor-theme")
    page.evaluate("document.activeElement.blur()")
    assert row.evaluate(bg) == "rgb(62, 62, 62)"
    assert not errors, errors


def test_the_density_sizes_every_page_and_settings_switch_it(server, browser, home):
    """Compact by default: 24px buttons in the shell and in the modules (Plastico's own 32px give way inside Cassetto),
    22px rows in the project tree, Plastico's stage and inspector docked edge to edge. Settings › Appearance › Density
    makes it comfortable in the shell and every module page at once."""
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Dense Island")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    height = "e => getComputedStyle(e).height"
    assert page.eval_on_selector("#btn-settings", height) == "24px"
    assert page.eval_on_selector(".tn", height) == "22px"
    assert pl.eval_on_selector("#btn-add", height) == "24px"
    assert pl.eval_on_selector("#stage", "e => [getComputedStyle(e).borderRadius, getComputedStyle(e).borderTopWidth]") == ["0px", "0px"]
    assert pl.eval_on_selector("#insp", "e => getComputedStyle(e).borderLeftWidth") == "1px"
    assert pl.evaluate("getComputedStyle(document.querySelector('.head h1, #cur-name b') || document.body).fontFamily").startswith('"IBM Plex Sans"')

    page.click("#btn-settings")
    page.click(".set-tab[data-pane=look]")
    page.click(".set-seg-btn[data-density=comfortable]")
    page.wait_for_selector(".set-seg-btn[data-density=comfortable][aria-checked=true]")
    for doc in (page, pl):
        doc.wait_for_function("document.documentElement.dataset.density === 'comfortable'")
    assert pl.eval_on_selector("#btn-add", height) == "30px"
    assert page.eval_on_selector(".tn", height) == "26px"
    assert page.evaluate("localStorage.getItem('cassetto:density')") == "comfortable"
    page.click(".set-seg-btn[data-density=compact]")
    pl.wait_for_function("document.documentElement.dataset.density === 'compact'")
    assert pl.eval_on_selector("#btn-add", height) == "24px"
    assert not errors, errors


def open_menu(doc, selector, **kw):
    """Right-clicks something and waits for the suite's context menu; returns its items as [label, keys]."""
    doc.click(selector, button="right", **kw)
    doc.wait_for_selector(".cs-menu")
    return doc.eval_on_selector_all(".cs-menu .cs-mi", "bs => bs.map(b => [b.querySelector('.cs-l').textContent, (b.querySelector('.cs-k') || {}).textContent || ''])")


def test_right_click_menus_in_the_tree_and_plastico(server, browser, home):
    """A right-click on a row of the project tree opens its menu (Open, Rename…, Delete scene, each with its keys),
    and Rename… puts the name in Plastico's panel up for editing. On the space around the rows: what can be made.
    The keyboard opens the same menu (Shift+F10), Escape closes it and gives the row the focus back. In Plastico's 3D
    view a scene's menu, the ground's, and none after a right-button drag (that pans the view). The browser's own menu
    only shows in text fields."""
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Menu Island")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    add_scene(pl, "Harbour")
    page.wait_for_selector(".tn:has-text('Harbour')")

    items = open_menu(page, ".tn:has-text('Harbour')")
    assert items[:3] == [["Open", "Enter"], ["Rename…", "F2"], ["Delete scene", "Delete"]], items
    page.click(".cs-menu >> text=Rename…")
    page.wait_for_selector(".cs-menu", state="detached")
    pl.wait_for_function("document.activeElement && document.activeElement.id === 'f-name'")

    page.locator(".tn:has-text('Harbour')").focus()
    page.keyboard.press("Shift+F10")
    page.wait_for_selector(".cs-menu")
    assert page.evaluate("document.activeElement.querySelector('.cs-l').textContent") == "Open"
    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.querySelector('.cs-l').textContent") == "Rename…"
    page.keyboard.press("Escape")
    page.wait_for_selector(".cs-menu", state="detached")
    assert page.evaluate("document.activeElement.classList.contains('tn') && document.activeElement.textContent.includes('Harbour')")

    empty = open_menu(page, "#tree-body", position={"x": 60, "y": 400})
    assert ["New scene…", "N"] in empty and ["Find in the project", "Ctrl+K"] in empty, empty
    page.keyboard.press("Escape")

    # the browser's own menu: never, except in a text field
    prevented = "s => { const e = new MouseEvent('contextmenu', {bubbles: true, cancelable: true, button: 2}); document.querySelector(s).dispatchEvent(e); return e.defaultPrevented; }"
    assert page.evaluate(prevented, ".brand") is True
    assert page.evaluate(prevented, "#tree-q") is False
    assert pl.evaluate(prevented, "#f-name") is False

    # Plastico: a scene (its name on the map), the ground, and a drag with the right button
    items = open_menu(pl, ".lab[data-id='harbour']")
    assert ["Rename…", "F2"] in items and ["Delete scene", "Delete"] in items, items
    page.keyboard.press("Escape")
    box = pl.eval_on_selector("#stage", "e => { const r = e.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; }")
    x, y = box["x"] + 60, box["y"] + box["h"] - 60
    pl_page = page
    fx = page.eval_on_selector("iframe[src='/m/plastico/']", "f => { const r = f.getBoundingClientRect(); return [r.x, r.y]; }")
    pl_page.mouse.click(fx[0] + x, fx[1] + y, button="right")
    pl.wait_for_selector(".cs-menu")
    ground = pl.eval_on_selector_all(".cs-menu .cs-l", "ls => ls.map(l => l.textContent)")
    assert ground[0] == "Add a scene here…" and "Fit the world to the screen" in ground, ground
    page.keyboard.press("Escape")
    pl.wait_for_selector(".cs-menu", state="detached")
    pl_page.mouse.move(fx[0] + x, fx[1] + y)
    pl_page.mouse.down(button="right")
    pl_page.mouse.move(fx[0] + x + 60, fx[1] + y - 30, steps=6)
    pl_page.mouse.up(button="right")
    pl_page.wait_for_timeout(300)
    assert pl.locator(".cs-menu").count() == 0
    assert not errors, errors


def test_right_click_menus_in_every_module(server, browser, home):
    """Each module's own menu, with each action's keys: Puzzle Charts adds a step where it is asked and renames it;
    Characters renames the character on the sheet; Story adds a node and renames the conversation; Board adds a
    card in the column clicked and offers its moves; Assets adds files. A menu never opens over a module's text
    field, which keeps the browser's (Cut, Copy, Paste)."""
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Menus Everywhere")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    frame(page, "plastico").wait_for_selector("#empty:not([hidden])")
    labels = lambda doc: doc.eval_on_selector_all(".cs-menu .cs-mi", "bs => bs.map(b => [b.querySelector('.cs-l').textContent, (b.querySelector('.cs-k') || {}).textContent || ''])")

    # Puzzle Charts: the empty chart, then a step
    page.click("#tabs >> text=Puzzle Charts")
    pz = frame(page, "puzzles")
    pz.click("#btn-new")
    pz.wait_for_selector(".node")                    # a new chart comes with its end goal
    pz.click("#stage", button="right", position={"x": 300, "y": 300})
    pz.wait_for_selector(".cs-menu")
    items = labels(pz)
    assert ["Add action here", ""] in items and ["Fit the chart to the screen", "F"] in items, items
    pz.click(".cs-menu >> text=Add action here")
    pz.wait_for_function("document.querySelectorAll('.node').length === 2")
    items = open_menu(pz, ".node")
    assert items == [["Rename…", "F2"], ["Delete step", "Delete"]], items
    pz.click(".cs-menu >> text=Rename…")
    pz.wait_for_function("document.activeElement && document.activeElement.id === 'f-title'")
    assert pz.evaluate("s => { const e = new MouseEvent('contextmenu', {bubbles: true, cancelable: true, button: 2}); document.querySelector(s).dispatchEvent(e); return e.defaultPrevented; }", "#f-title") is False

    # Characters: the sheet of the player
    page.click("#tabs >> text=Characters")
    ch = frame(page, "characters")
    ch.wait_for_selector(".name-in")
    items = open_menu(ch, "#v-sheet", position={"x": 20, "y": 20})
    assert ["Rename…", "F2"] in items and ["New character…", "N"] in items, items
    assert ch.eval_on_selector(".cs-mi:has-text('Remove from the cast')", "b => b.disabled")      # the player stays
    ch.click(".cs-menu >> text=Rename…")
    ch.wait_for_function("document.activeElement && document.activeElement.classList.contains('name-in')")

    # Story: a conversation, its first line, then the empty canvas
    page.click("#tabs >> text=Story")
    st = frame(page, "story")
    st.evaluate("""() => fetch('/api/story/new', {method: 'POST', headers: {'X-Cassetto': '1', 'Content-Type': 'application/json'},
                                                    body: JSON.stringify({name: 'At the gate'})})""")
    page.click("#tree .tn.conv >> text=At the gate")
    st.wait_for_selector(".g-card")
    items = open_menu(st, ".g-card")
    assert items[0] == ["Add the next line", "L"] and items[-1] == ["Delete line", "Delete"], items
    page.keyboard.press("Escape")
    gh = st.eval_on_selector(".g-host", "e => [e.clientWidth, e.clientHeight]")
    st.click(".g-host", button="right", position={"x": gh[0] - 80, "y": gh[1] - 80})     # clear of the tools and the card
    st.wait_for_selector(".cs-menu")
    assert ["Rename the conversation…", "F2"] in labels(st)
    st.click(".cs-menu >> text=Add line here")
    st.wait_for_function("document.querySelectorAll('.g-card').length === 2")

    # Board: a card added in the column clicked, then its menu
    page.click("#tabs >> text=Board")
    bd = frame(page, "production")
    bd.wait_for_selector(".col-cards")
    col = bd.eval_on_selector_all(".col[data-col]", "cs => cs.map(c => c.dataset.col)")[1]
    bd.click(f".col-cards[data-col='{col}']", button="right")
    bd.wait_for_selector(".cs-menu")
    assert labels(bd)[0] == ["Add a card here", "N"]
    bd.click(".cs-menu >> text=Add a card here")
    bd.fill("#new-card", "Paint the gate")
    bd.press("#new-card", "Enter")
    bd.wait_for_selector(".bcard:has-text('Paint the gate')")
    assert bd.eval_on_selector(".bcard:has-text('Paint the gate')", "n => n.closest('[data-col]').dataset.col") == col
    items = open_menu(bd, ".bcard:has-text('Paint the gate')")
    assert items[0] == ["Rename…", "F2"] and ["Move to the next column", "Alt+→"] in items and items[-1] == ["Archive", "Delete"], items
    bd.click(".cs-menu >> text=Rename…")
    bd.wait_for_function("document.activeElement && document.activeElement.matches('#insp textarea.title')")

    # Assets: the space around the files
    page.click("#tabs >> text=Assets")
    a = frame(page, "assets")
    a.wait_for_selector("#v-browse")
    items = open_menu(a, "#v-browse", position={"x": 40, "y": 300})
    assert items[0] == ["Add files…", "N"], items
    page.keyboard.press("Escape")
    a.wait_for_selector(".cs-menu", state="detached")
    assert not errors, errors


def test_the_status_bar_says_what_the_mouse_and_keys_do_and_what_is_picked(server, browser, home):
    """The status bar at the bottom of the shell: whether everything is saved (no longer in the top bar), what is
    picked, what the agent does, and what the mouse and the keys do on what is under the pointer, with each action's
    keys as keys.js has them now. Inside Cassetto the stages' own lines of help and Plastico's Keys card are gone."""
    core, srv = server()
    page, errors = open_shell(browser, srv.url)
    page.wait_for_selector("#welcome:not([hidden])")
    assert page.eval_on_selector("#statusbar", "e => getComputedStyle(e).height") == "22px"
    assert page.locator(".bar #status, .bar #btn-godot, .bar #btn-links").count() == 0
    page.click("text=New project")
    page.fill(".modal-box input >> nth=0", "Status Island")
    page.click(".modal-box >> text=Create")
    page.wait_for_selector("#welcome", state="hidden")
    page.wait_for_selector("#statusbar #status-text >> text=Saved")
    pl = frame(page, "plastico")
    pl.wait_for_selector("#empty:not([hidden])")
    assert "Change the keys" not in pl.text_content("#insp") and not pl.is_visible("#hint")
    add_scene(pl, "Harbour")
    page.wait_for_selector("#sb-sel >> text=Scene: Harbour")
    hints = lambda: page.eval_on_selector_all("#sb-hints .sb-h", "hs => hs.map(h => h.textContent)")

    pl.hover(".lab[data-id='harbour']")
    page.wait_for_function("document.querySelector('#sb-hints').textContent.includes('drag: move it')")
    assert "DeleteRemove" in hints() and page.locator("#sb-hints svg[aria-label='Left button']").count() >= 1, hints()
    box = pl.eval_on_selector("#stage", "e => { const r = e.getBoundingClientRect(); return [r.width, r.height]; }")
    pl.hover("#stage", position={"x": 80, "y": box[1] - 140})
    page.wait_for_function("document.querySelector('#sb-hints').textContent.includes('Add a scene')")
    assert "NAdd a scene" in hints() and "FFit" in hints(), hints()

    page.hover(".tn:has-text('Harbour')")            # the project tree has its own
    page.wait_for_function("document.querySelector('#sb-hints').textContent.startsWith('Open')")
    assert "Ctrl+KFind" in hints(), hints()
    page.mouse.move(700, 450)

    page.click("#tabs >> text=Puzzle Charts")
    pz = frame(page, "puzzles")
    pz.click("#btn-new")
    pz.wait_for_selector(".node")
    assert not pz.is_visible("#hint")
    pz.hover(".node")
    page.wait_for_function("document.querySelector('#sb-hints').textContent.includes('double-click: write what happens')")

    page.evaluate("window.cassetto.agentState('busy', 'Working…')")
    page.wait_for_selector("#sb-agent:not([hidden]) >> text=Agent: Working…")
    page.evaluate("window.cassetto.agentState('ready', 'Ready')")
    assert page.is_hidden("#sb-agent")
    shot(page, "71-status-bar")
    assert not errors, errors
