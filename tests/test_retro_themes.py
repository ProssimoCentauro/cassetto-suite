"""The retro themes: every theme is whole in retro.css, the shell and theme.js agree on them, their fonts are there,
and every module page gets the stylesheet. (The browser test is in test_suite_e2e.py.)"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "web" / "shared"
CSS = (SHARED / "retro.css").read_text(encoding="utf-8")
THEME_JS = (SHARED / "theme.js").read_text(encoding="utf-8")
SHELL_JS = (ROOT / "web" / "shell" / "shell.js").read_text(encoding="utf-8")

# every token some module reads: a retro theme that left one out would show the page's own light value in it
TOKENS = ("--paper --surface --surface-2 --ink --ink-2 --muted --line --line-2 --accent --danger --danger-bg --ok --warn "
          "--warn-bg --scrim --shadow --grid --grid-major --edge --block --a0 --a1 --a2 --a3 --a4 --a5 --a6 --a7 "
          "--k-setup --k-subgoal --k-goal --k-action --k-item --k-combo --k-phase --goal-bg --goal-fg "
          "--t-family --t-warm --t-hostile --t-work --t-other").split()
# what Plastico's 3D view reads and hands to three.js, which takes hex or rgb()/rgba() only
READ_BY_3D = "--paper --ink --ink-2 --muted --edge --danger --accent --block --surface --grid --grid-major".split() + [f"--a{i}" for i in range(8)]


def retro_list():
    m = re.search(r"const RETRO = \[([^\]]+)\]", THEME_JS)
    return re.findall(r"'([a-z]+)'", m.group(1))


def block(theme, extra=""):
    m = re.search(r':root:root\[data-theme="' + theme + r'"\]' + re.escape(extra) + r"\{(.*?)\}", CSS, re.S)
    assert m, f"no token block for {theme}{extra}"
    return dict(re.findall(r"(--[a-z0-9-]+):([^;]+?)(?:;|$)", m.group(1)))


def test_nine_retro_themes_in_theme_js_the_shell_and_the_css():
    retro = retro_list()
    assert retro == ["cartridge", "pocket", "quest", "arcade", "tape", "beige", "onebit", "homepage", "phosphor"]
    for t in retro:
        assert re.search(rf"\n    {t}: \['", SHELL_JS), f"{t} has no name in the shell's RETRO_THEMES"
        assert re.search(rf"\n    {t}: {{ p: '#", SHELL_JS), f"{t} has no card picture in the shell's THEME_LOOK"
        assert f'[data-theme="{t}"]' in CSS


def test_every_retro_theme_sets_every_token_and_the_3d_view_can_read_them():
    for t in retro_list():
        tokens = block(t)
        missing = [k for k in TOKENS if k not in tokens]
        assert not missing, f"{t} leaves out {missing}"
        for k in READ_BY_3D:
            v = tokens[k].strip()
            assert re.fullmatch(r"#[0-9A-Fa-f]{6}|rgba?\([^)]*\)", v), f"{t} {k}: {v} is not hex or rgb(a)"
        assert re.search(r"color-scheme:(light|dark)", re.search(r':root:root\[data-theme="' + t + r'"\]\{(.*?)\}', CSS, re.S).group(1))
    for variant in ("green", "white"):       # Phosphor's other colours change every colour token too
        tokens = block("phosphor", f'[data-phosphor="{variant}"]')
        missing = [k for k in TOKENS if k not in tokens and k != "--scrim"]
        assert not missing, f"phosphor {variant} leaves out {missing}"


def test_the_fonts_the_themes_use_are_there_with_their_licence():
    files = re.findall(r"url\(fonts/([^)]+)\)", CSS)
    assert len(files) == 12
    for f in files:
        assert (SHARED / "fonts" / f).is_file(), f
    lic = (SHARED / "fonts" / "RETRO-FONTS-OFL.txt").read_text(encoding="utf-8")
    for name in ("Press Start 2P", "Pixelify Sans", "Silkscreen", "Orbitron", "Share", "Audiowide", "Courier Prime", "Comic Neue", "VT323"):
        assert name in lic, name
    assert lic.count("SIL OPEN FONT LICENSE") >= 9


def test_the_options_turn_the_fonts_and_effects_off():
    # each theme's fonts are set only while the retro fonts are on, and each screen effect only while effects are on
    for t in retro_list():
        if t == "beige":
            continue
        assert f':root:root[data-theme="{t}"]:not([data-retro-fonts="off"])' in CSS, t
    for fx in re.findall(r"\[data-theme=\"(\w+)\"\][^{]*body:has\(#suite\)::after", CSS):
        assert f'[data-theme="{fx}"]:not([data-retro-fx="off"]) body:has(#suite)::after' in CSS
    for opt in ("'cassetto:retro-fonts'", "'cassetto:retro-fx'", "'cassetto:phosphor'"):
        assert opt in THEME_JS


def test_every_module_page_gets_the_retro_themes_after_the_suite_look():
    from cassetto.core.modules import with_suite_look
    html = with_suite_look("<html><body><p>x</p></body></html>")
    assert html.index("/shared/module.css") < html.index("/shared/retro.css") < html.index("</body>")
    shell = (ROOT / "web" / "shell" / "index.html").read_text(encoding="utf-8")
    assert shell.index("/shell/shell.css") < shell.index("/shared/retro.css")
