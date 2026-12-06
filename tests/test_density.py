"""The editor's type and density: every font size in the suite's stylesheets is on one scale, controls, rows and
bands take their size from the density tokens (compact by default, comfortable in Settings), and the brand's face
is for the brand only. (The browser test is in test_suite_e2e.py.)"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "web" / "shared"
STYLESHEETS = ["web/shell/shell.css", "web/shared/agent-panel.css", "web/shared/module.css", "web/shared/controls.css",
               "web/shared/tokens.css", "characters/app.css", "assets/app.css", "board/app.css", "story/app.css",
               "plastico/web/app.css", "puzzle-charts/index.html"]   # retro.css is the retro themes' own look
SCALE = {11, 12, 13, 15, 20}
# drawn more than read: the welcome's title and a character's big initials
EXEMPT = {".welcome h1": 30, ".av.big": 46}


def css_of(rel: str) -> str:
    t = (ROOT / rel).read_text(encoding="utf-8")
    if rel.endswith(".html"):
        t = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", t, re.S))
    return t


def rules(css: str):
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        yield m.group(1).strip(), m.group(2)


def merged(css: str) -> dict[str, str]:
    """Every rule of a selector, its bodies joined (a selector can have a rule of its own and more in @media)."""
    out: dict[str, str] = {}
    for sel, body in rules(css):
        out[sel] = out.get(sel, "") + ";" + body
    return out


def font_sizes(body: str) -> list[float]:
    sizes = [float(v) for v in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", body)]
    sizes += [float(v) for v in re.findall(r"font:(?:\s*(?:italic|normal|[1-9]00))*\s+(\d+(?:\.\d+)?)px", body)]
    return sizes


def test_every_font_size_is_on_the_scale():
    off = []
    for rel in STYLESHEETS:
        for sel, body in rules(css_of(rel)):
            for s in font_sizes(body):
                if s in SCALE or EXEMPT.get(sel.split(",")[-1].strip()) == s:
                    continue
                off.append(f"{rel}: {sel} {s:g}px")
    assert not off, "font sizes off the scale (11, 12, 13, 15, 20):\n" + "\n".join(off)


def test_the_density_tokens_and_the_option():
    tokens = (SHARED / "tokens.css").read_text(encoding="utf-8")
    for k, v in {"--h-ctl": "24px", "--h-ctl-s": "20px", "--h-row": "22px", "--h-bar": "36px", "--h-head": "38px"}.items():
        assert re.search(rf"{k}:{v}[;}}]", tokens), f"compact {k} is not {v}"
    comfy = re.search(r':root\[data-density="comfortable"\]\{(.*?)\}', tokens, re.S).group(1)
    for k in ("--h-ctl", "--h-ctl-s", "--h-row", "--h-bar", "--h-head"):
        assert k + ":" in comfy, f"comfortable leaves out {k}"
    theme = (SHARED / "theme.js").read_text(encoding="utf-8")
    assert "density: ['cassetto:density', 'density', ['compact', 'comfortable'], 'compact']" in theme
    shell = (ROOT / "web" / "shell" / "shell.js").read_text(encoding="utf-8")
    assert "setThemeOpt('density', v)" in shell


def test_buttons_rows_and_bands_take_their_size_from_the_density():
    sized = {
        "web/shared/controls.css": [".btn", ".btn.small", "select.txt"],
        "web/shared/module.css": [".in-cassetto .btn", ".in-cassetto .btn.small", ".in-cassetto .head", ".in-cassetto .viewbar"],
        "web/shell/shell.css": [".btn", ".btn.small", ".tn", ".tabs", ".chip", ".bar-icon"],
    }
    for rel, sels in sized.items():
        found = merged(css_of(rel))
        for sel in sels:
            assert sel in found, f"{rel}: no rule {sel}"
            h = re.search(r"(?:^|;)height:([^;]+)", found[sel])  # the first height the selector sets
            assert h and "var(--h-" in h.group(1), f"{rel}: {sel} has height {h and h.group(1)}, not a density token"
    grid = merged(css_of("web/shell/shell.css"))[".suite"]
    assert "grid-template-rows:var(--h-bar)" in grid


def test_the_brand_face_is_for_the_brand_only():
    for rel in STYLESHEETS:
        if rel in ("web/shared/tokens.css", "plastico/web/app.css", "puzzle-charts/index.html"):
            continue    # tokens.css sets --f-brand; Plastico and Puzzle Charts keep Bricolage when on their own
        assert "Bricolage" not in css_of(rel), f"{rel} names Bricolage"
    shell = merged(css_of("web/shell/shell.css"))
    assert "var(--f-brand)" in shell[".brand-name"] and "var(--f-brand)" in shell[".welcome h1"]
    tokens = css_of("web/shared/tokens.css")
    assert re.search(r"--f-display:var\(--f-ui\)", tokens)
    assert ":root.in-cassetto{--f-display:var(--f-ui)}" in css_of("web/shared/module.css")
