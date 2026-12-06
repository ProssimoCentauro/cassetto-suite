"""Undo and redo in every module: each has both actions with the usual keys, a text field keeps its own Ctrl+Z, and
the shell hands them to the module on screen. (The browser test is in test_suite_e2e.py; Assets' redo on the server
is in test_assets.py.)"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS_JS = (ROOT / "web" / "shared" / "keys.js").read_text(encoding="utf-8")
SCOPES = ("plastico", "puzzles", "characters", "assets", "production", "story")


def test_every_module_has_undo_and_redo_with_the_usual_keys():
    for scope in SCOPES:
        assert re.search(rf"\['{scope}\.undo', '[^']+', \['Ctrl\+Z'\]", KEYS_JS), f"{scope} has no undo on Ctrl+Z"
        assert re.search(rf"\['{scope}\.redo', '[^']+', \['Ctrl\+Shift\+Z', 'Ctrl\+Y'\]", KEYS_JS), f"{scope} has no redo"


def test_a_text_field_keeps_its_own_undo():
    for page in ("characters/app.js", "story/app.js", "assets/app.js"):
        js = (ROOT / page).read_text(encoding="utf-8")
        assert re.search(r"typing\(e\.target\) && \(/\\\.\(undo\|redo\)\$/\.test\(id\)", js), f"{page}: Ctrl+Z in a field isn't the field's"


def test_the_shell_hands_undo_to_the_module_on_screen():
    js = (ROOT / "web" / "shell" / "shell.js").read_text(encoding="utf-8")
    assert "function forwardUndo(e)" in js and "if (forwardUndo(e)) return true;" in js


def test_story_and_characters_keep_steps_and_say_what_they_undo():
    for page in ("characters/app.js", "story/app.js"):
        js = (ROOT / page).read_text(encoding="utf-8")
        for what in ("function remember(", "function describe(", "function travel(", "Undone", "Redone", "#btn-redo"):
            assert what in js or what.strip("#") in js, f"{page} has no {what}"
