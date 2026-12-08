"""The suite's context menu: every page has /shared/menu.js before its own scripts, every module and the project
tree bind it, and every action a menu names is one of web/shared/keys.js (so the menu can show its keys).
(The browser tests are in test_suite_e2e.py.)"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS_JS = (ROOT / "web" / "shared" / "keys.js").read_text(encoding="utf-8")
PAGES = {
    "shell": ROOT / "web" / "shell" / "shell.js",
    "plastico": ROOT / "plastico" / "web" / "js" / "main.js",
    "puzzles": ROOT / "puzzle-charts" / "index.html",
    "characters": ROOT / "characters" / "app.js",
    "story": ROOT / "story" / "app.js",
    "production": ROOT / "board" / "app.js",
    "assets": ROOT / "assets" / "app.js",
}


def action_ids() -> set[str]:
    return set(re.findall(r"\['([a-z]+\.[A-Za-z0-9.]+)', '", KEYS_JS))


def test_every_menu_action_is_a_known_action():
    known = action_ids()
    for name, path in PAGES.items():
        js = path.read_text(encoding="utf-8")
        # a menu item runs something; the status bar's hints name actions too, but show nothing for one that doesn't exist yet
        used = set(re.findall(r"action: '([a-z]+\.[A-Za-z0-9.]+)'(?=[^{}]*\brun:)", js))
        if "action: `story.${k}`" in js:            # Story's "Add … after it", one per kind of node
            used |= {f"story.{k}" for k in ("line", "choice", "branch", "hub", "jump", "end")}
        unknown = sorted(used - known)
        assert not unknown, f"{name} names actions keys.js doesn't have: {unknown}"


def test_the_new_actions_have_their_keys():
    for action, keys in {"plastico.rename": "['F2']", "puzzles.rename": "['F2']", "characters.rename": "['F2']",
                         "production.rename": "['F2']", "story.rename": "['F2']", "characters.remove": "[]"}.items():
        assert re.search(rf"\['{re.escape(action)}', '[^']+', {re.escape(keys)}", KEYS_JS), action


def test_every_page_binds_the_menu():
    for name, path in PAGES.items():
        assert "CassettoMenu.bind(" in path.read_text(encoding="utf-8"), f"{name} has no context menu"


def test_menu_js_comes_before_the_page_scripts():
    from cassetto.core.modules import with_suite_look

    page = with_suite_look('<html><head><link rel="stylesheet" href="app.css"></head><body><script src="app.js"></script></body></html>')
    assert page.index("/shared/menu.js") < page.index('src="app.js"')
    shell = (ROOT / "web" / "shell" / "index.html").read_text(encoding="utf-8")
    assert shell.index("/shared/menu.js") < shell.index("/shell/shell.js")


def test_the_menu_keeps_the_browser_menu_for_text_fields_only():
    js = (ROOT / "web" / "shared" / "menu.js").read_text(encoding="utf-8")
    assert "document.addEventListener('contextmenu', (e) => { if (!e.defaultPrevented && !editable(e.target)) e.preventDefault(); });" in js
    # a right-button drag opens nothing: the press is compared with the release
    assert "e.buttons & 2" in js and "SLOP" in js
