"""The Editor theme and the suite's one set of tokens: tokens.css holds the colours for the shell and every module
page, Editor is the default, its contrasts hold, and the modules that only run inside Cassetto take their tokens
and controls from /shared instead of a copy each. (The browser test is in test_suite_e2e.py.)"""
from __future__ import annotations

import re
from pathlib import Path

from test_retro_themes import READ_BY_3D, TOKENS

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "web" / "shared"
TOKENS_CSS = (SHARED / "tokens.css").read_text(encoding="utf-8")
THEME_JS = (SHARED / "theme.js").read_text(encoding="utf-8")
SHELL_JS = (ROOT / "web" / "shell" / "shell.js").read_text(encoding="utf-8")
SUITE_ONLY = ("characters", "assets", "board", "story")


def editor_tokens() -> dict[str, str]:
    m = re.search(r':root:root\[data-theme="editor"\]\{(.*?)\}', TOKENS_CSS, re.S)
    assert m, "no Editor block in tokens.css"
    return {k: v.strip() for k, v in re.findall(r"(--[a-z0-9-]+):([^;]+?)(?:;|$)", m.group(1))}


def luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_editor_sets_every_token_the_modules_read_and_the_3d_view_can_read_them():
    t = editor_tokens()
    missing = [k for k in TOKENS + ["--sel", "--sel-ink", "--sel-quiet"] if k not in t]
    assert not missing, f"Editor leaves out {missing}"
    for k in READ_BY_3D:
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}|rgba?\([^)]*\)", t[k]), f"Editor {k}: {t[k]} is not hex or rgb(a)"
    assert "color-scheme:dark" in re.search(r':root:root\[data-theme="editor"\]\{(.*?)\}', TOKENS_CSS, re.S).group(1)


def test_editor_is_neutral_grey_and_its_contrasts_hold():
    t = editor_tokens()
    for k in ("--paper", "--surface", "--surface-2", "--ink", "--muted", "--line"):
        h = t[k].lstrip("#")
        assert h[0:2] == h[2:4] == h[4:6], f"{k} {t[k]} is not a neutral grey"
    # three layers, darkest the canvas
    assert luminance(t["--paper"]) < luminance(t["--surface"]) < luminance(t["--surface-2"])
    assert contrast(t["--ink"], t["--surface"]) >= 7
    assert contrast(t["--muted"], t["--surface"]) >= 4.5
    assert contrast(t["--muted"], t["--surface-2"]) >= 4.5
    # the selection: seen against the panel (WCAG 1.4.11, 3:1), its text readable (4.5:1), the quiet one quieter
    assert contrast(t["--sel"], t["--surface"]) >= 3
    assert contrast(t["--sel-ink"], t["--sel"]) >= 4.5
    assert contrast(t["--sel-quiet"], t["--surface"]) < contrast(t["--sel"], t["--surface"])


def test_every_theme_has_a_selection():
    # a theme without its own --sel gets the one derived from its ink, on :root
    assert re.search(r"(?m)^:root\{--sel:color-mix\(", TOKENS_CSS)


def test_editor_is_the_default_and_the_shell_offers_it():
    base = re.findall(r"'([a-z]+)'", re.search(r"const BASE = \[([^\]]+)\]", THEME_JS).group(1))
    assert base[0] == "editor" and {"system", "light", "dark", "oled"} <= set(base)
    assert re.search(r"const DEFAULT = 'editor';", THEME_JS)
    assert "THEMES.includes(t) ? t : DEFAULT" in THEME_JS
    assert re.search(r"BASE_THEMES = \{ editor: \['Editor',", SHELL_JS)
    assert re.search(r"\n    editor: \{ p: '#1E1E1E', s: '#282828'", SHELL_JS)


def test_the_shell_takes_its_tokens_from_tokens_css():
    html = (ROOT / "web" / "shell" / "index.html").read_text(encoding="utf-8")
    assert html.index("/shared/tokens.css") < html.index("/shell/shell.css")
    css = (ROOT / "web" / "shell" / "shell.css").read_text(encoding="utf-8")
    assert not re.search(r"--paper:|--surface:|--ink:", css), "shell.css sets tokens of its own again"


def test_the_suite_only_modules_have_no_copy_of_the_tokens_or_the_controls():
    controls = (SHARED / "controls.css").read_text(encoding="utf-8")
    assert re.search(r"(?m)^\.btn\{", controls)
    for mid in SUITE_ONLY:
        css = (ROOT / mid / "app.css").read_text(encoding="utf-8")
        assert not re.search(r"--paper:|--surface:|--ink:", css), f"{mid}/app.css sets the colour tokens again"
        assert not re.search(r"(?m)^\.btn\{", css), f"{mid}/app.css has its own .btn again"
        html = (ROOT / mid / "index.html").read_text(encoding="utf-8")
        assert html.index("/shared/controls.css") < html.index('href="app.css"'), mid


def test_every_module_page_gets_tokens_css_first_in_its_head():
    from cassetto.core.modules import with_suite_look

    page = with_suite_look('<!doctype html><html><head>\n<meta charset="utf-8">\n<link rel="stylesheet" href="app.css">'
                           "</head><body><p>x</p></body></html>")
    assert page.index("/shared/tokens.css") < page.index('href="app.css"') < page.index("/shared/module.css")
    assert page.count("/shared/tokens.css") == 1
    assert page.index("<head>") < page.index("/shared/tokens.css")
    # a page without a <head> still gets it, first
    assert with_suite_look("<p>x</p>").startswith('<link rel="stylesheet" href="/shared/tokens.css">')
