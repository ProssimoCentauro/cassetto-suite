"""The status bar: at the bottom of the shell, sized by the density, holding what was in the top bar (saved, the
linked game, broken links); the pages tell it what the mouse and the keys do (cassetto.hint) and what is picked
(cassetto.selection), which do nothing on a page opened on its own. (The browser test is in test_suite_e2e.py.)"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_status_bar_is_at_the_bottom_with_what_was_in_the_top_bar():
    html = (ROOT / "web" / "shell" / "index.html").read_text(encoding="utf-8")
    bar = re.search(r'<header class="bar">(.*?)</header>', html, re.S).group(1)
    foot = re.search(r'<footer class="statusbar" id="statusbar">(.*?)</footer>', html, re.S).group(1)
    for id_ in ("status", "btn-godot", "btn-links", "sb-hints", "sb-sel", "sb-agent"):
        assert f'id="{id_}"' in foot, id_
        assert f'id="{id_}"' not in bar, id_
    tokens = (ROOT / "web" / "shared" / "tokens.css").read_text(encoding="utf-8")
    assert "--h-status:22px" in tokens and re.search(r'data-density="comfortable"\]\{[^}]*--h-status:26px', tokens)
    css = (ROOT / "web" / "shell" / "shell.css").read_text(encoding="utf-8")
    assert "grid-template-rows:var(--h-bar) auto minmax(0,1fr) var(--h-status)" in css


def test_pages_tell_the_status_bar_and_do_nothing_on_their_own():
    bridge = (ROOT / "web" / "shared" / "cassetto-bridge.js").read_text(encoding="utf-8")
    assert "hint() {}, selection() {}" in bridge
    pages = ["plastico/web/js/main.js", "puzzle-charts/index.html", "story/app.js", "board/app.js", "assets/app.js", "characters/app.js"]
    for p in pages:
        js = (ROOT / p).read_text(encoding="utf-8")
        assert "CS.hint(" in js and "CS.selection(" in js, p


def test_inside_cassetto_the_stages_have_no_help_line_of_their_own():
    css = (ROOT / "web" / "shared" / "module.css").read_text(encoding="utf-8")
    assert ".in-cassetto .hint,.in-cassetto .stage-hint{display:none!important}" in css
    main = (ROOT / "plastico" / "web" / "js" / "main.js").read_text(encoding="utf-8")
    assert "if (CS && CS.hint) return;" in main.split("section('Keys')")[0][-400:]
