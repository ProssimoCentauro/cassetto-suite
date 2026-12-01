"""The readers of a game's dialogue files (connectors/dialogue_formats.py): every format becomes the same plain graph,
what can't be carried over is kept in notes and listed, and files that aren't dialogue are left alone."""
from __future__ import annotations

import json
from pathlib import Path

from plastico.connectors import dialogue_formats as D


def _read(tmp_path: Path, name: str, text: str) -> dict:
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return D.read_file(p, name, p.suffix.lower())


def _by(r: dict) -> dict:
    return {n["id"]: n for n in r["nodes"]}


def _follow(r: dict, start: str = "") -> list[str]:
    """The lines' texts along next (first option of a choice, first way of a branch), up to an end."""
    by, out, n, seen = _by(r), [], start or r["start"], set()
    while n and n not in seen:
        seen.add(n)
        x = by[n]
        if x["kind"] == "line":
            out.append(x["text"])
        n = x["options"][0]["next"] if x["kind"] in ("choice", "branch") and x["options"] else x["next"]
    return out


def _ends_everywhere(r: dict) -> None:
    """Nothing is left hanging: every next and option goes to a node of the file (a jump to another file says which)."""
    by = _by(r)
    for n in r["nodes"]:
        for nxt in [n["next"]] + [o["next"] for o in n["options"]]:
            assert not nxt or nxt in by, (n["id"], nxt)
        if n["kind"] in ("line", "hub", "branch"):
            assert n["next"], n
        if n["kind"] == "jump":
            assert n.get("goto_title"), n
        for o in n["options"]:
            assert o["next"], (n["id"], o)


DM = """~ start
Nathan: Hi, I'm Nathan. [if not met]
set met = true
Nathan: What do you want?
- Tell me about the cellar [if has_lamp] => cellar
- Nothing.
\tNathan: Fine.
\t=> END
- Goodbye.
if trust > 2
\tNathan: You're alright.
elif trust == 1
\tNathan: Hm.
else
\tdo call_guard()
=> END

~ cellar
Nathan: It's dark down there.
=> elsewhere
"""


def test_dialogue_manager(tmp_path):
    r = _read(tmp_path, "dialogue/nathan.dialogue", DM)
    assert r["format"] == "Dialogue Manager" and r["titles"] == {"start": "start", "cellar": "cellar"}
    by = _by(r)
    assert by["start"]["who"] == "Nathan" and by["start"]["if"] == "not met"
    hub = by[by["start"]["next"]]
    assert hub["kind"] == "hub" and hub["do"] == "met = true"
    ch = next(n for n in r["nodes"] if n["kind"] == "choice")
    assert [o["text"] for o in ch["options"]] == ["Tell me about the cellar", "Nothing.", "Goodbye."]
    assert ch["options"][0]["if"] == "has_lamp" and ch["options"][0]["next"] == "cellar"
    br = by[ch["options"][2]["next"]]
    assert br["kind"] == "branch" and [w["if"] for w in br["options"]] == ["trust > 2", "trust == 1"]
    assert by[br["next"]]["do"] == "call_guard()"          # the else: Story says the call isn't Cassetto's
    jump = by[by["cellar"]["next"]]
    assert jump["kind"] == "jump" and jump["goto_title"] == "elsewhere"
    _ends_everywhere(r)
    assert r["speakers"] == ["Nathan"] and r["lines"] == 6 and len(r["hash"]) == 40


def test_dialogic_timeline(tmp_path):
    r = _read(tmp_path, "timelines/keeper.dtl", """join Emilio center
Emilio: Hello there!
label menu
- Who are you?
\tEmilio (happy): The keeper.
\tset {Stats.met} = true
\tjump menu
- Where am I? | [if {Stats.met} == true]
\tEmilio: The lighthouse.
- Bye
\t[end_timeline]
if {Stats.met} == true:
\tEmilio: See you.
else:
\tEmilio: Strange one.
jump other_timeline/
""")
    by = _by(r)
    first = by[r["start"]]
    assert first["text"] == "Hello there!" and "join Emilio center" in first["notes"]
    menu = by["menu"]
    assert menu["kind"] == "choice" and menu["options"][1]["if"] == "Stats.met == true"
    keeper = by[menu["options"][0]["next"]]
    assert keeper["who"] == "Emilio" and keeper["text"] == "The keeper."      # the portrait (happy) isn't the speaker
    assert by[keeper["next"]]["do"] == "Stats.met = true" and by[keeper["next"]]["next"] == "menu"
    assert by[menu["options"][2]["next"]]["kind"] == "end"
    _ends_everywhere(r)


def test_yarn(tmp_path):
    r = _read(tmp_path, "dialogue/elda.yarn", """title: Start
tags: intro
---
<<declare $gold = 0>>
// a comment
Elda: Late for a stroll? #line:a1
-> Ask about the key <<if $trust is 2>>
    Elda: Take it.
    <<set $has_key to true>>
    <<jump Cellar>>
-> Leave
    <<stop>>
<<if $gold gt 3>>
    Elda: Rich, are we?
<<else>>
    Elda: Poor thing.
<<endif>>
Elda: Bye.
===
title: Cellar
---
Narrator: The cellar is cold.
<<wait 2>>
<<jump Elsewhere>>
===
""")
    by = _by(r)
    assert r["titles"] == {"Start": "start", "Cellar": "cellar"} and r["vars"] == {"gold": 0}
    assert by["start"]["text"] == "Late for a stroll?"                       # the line's tags aren't its words
    ch = by[by["start"]["next"]]
    assert ch["options"][0]["if"] == "trust == 2"
    took = by[ch["options"][0]["next"]]
    assert by[took["next"]]["do"] == "has_key = true" and by[took["next"]]["next"] == "cellar"
    br = next(n for n in r["nodes"] if n["kind"] == "branch")
    assert br["options"][0]["if"] == "gold > 3"
    assert _follow(r, br["next"]) == ["Poor thing.", "Bye."]
    assert "<<wait 2>>" in by["cellar"]["notes"]
    assert by[by["cellar"]["next"]]["goto_title"] == "Elsewhere"
    _ends_everywhere(r)


def test_ink(tmp_path):
    r = _read(tmp_path, "story/main.ink", """VAR trust = 0
Hello there. -> intro
=== intro ===
Elda: Late for a stroll?
* [Ask about the key] Tell me about the key.
    ~ trust++
    Elda: Take it.
    -> cellar
* {trust > 1} Trust me.
    Elda: I do.
+ Leave -> END
- Elda: Well then.
-> DONE
=== cellar ===
= stairs
The stairs go down.
-> END
""")
    assert r["vars"] == {"trust": 0} and r["titles"]["cellar"] == "cellar" and r["titles"]["cellar.stairs"] == "cellar"
    ch = next(n for n in r["nodes"] if n["kind"] == "choice")
    assert [o["text"] for o in ch["options"]] == ["Ask about the key", "Trust me.", "Leave"]
    assert ch["options"][1]["if"] == "trust > 1"
    assert _follow(r, ch["options"][0]["next"])[:2] == ["Tell me about the key.", "Take it."]
    assert any(n["do"] == "trust += 1" for n in r["nodes"])
    assert _follow(r, ch["options"][1]["next"]) == ["I do.", "Well then."]     # the gather after the choices
    assert any("once-only" in p for p in r["problems"])
    _ends_everywhere(r)


def test_json_graphs_under_their_usual_names(tmp_path):
    # a dict of nodes
    r = _read(tmp_path, "data/a.json", json.dumps({
        "start": {"character": "Bob", "line": "Hi.", "next": "ask"},
        "ask": {"text": "Well?", "speaker": "Bob", "options": [
            {"label": "Sure", "next": "yes", "condition": "brave"}, {"label": "No", "next": "end"}]},
        "yes": {"text": "Great.", "speaker": "Bob", "set_flag": "agreed", "give_item": {"id": "coin", "count": 2},
                "mood": "happy", "x": 10}}))
    by = _by(r)
    assert by["start"]["who"] == "Bob" and by["start"]["next"] == "ask"
    ask = by[by["ask"]["next"]]
    assert ask["options"][0] == {"text": "Sure", "if": "brave", "do": "", "next": "yes"}
    assert by[ask["options"][1]["next"]]["kind"] == "end"
    assert by["yes"]["do"] == "set(agreed); give(coin, 2)" and "mood: happy" in by["yes"]["notes"]
    _ends_everywhere(r)
    # a list of nodes with ids, inside a container
    r = _read(tmp_path, "data/b.json", json.dumps({"meta": {"v": 1}, "nodes": [
        {"id": 1, "speaker": "Ann", "text": "One.", "next": 2}, {"id": 2, "speaker": "Ann", "text": "Two."}]}))
    assert _follow(r) == ["One.", "Two."] and r["speakers"] == ["Ann"]
    # a list of lines with nothing linking them: one after the other
    r = _read(tmp_path, "data/c.json", json.dumps([{"speaker": "Ann", "text": "One."}, {"speaker": "Ben", "text": "Two."}]))
    assert _follow(r) == ["One.", "Two."]
    # a link to a node the file doesn't have is said, not followed
    r = _read(tmp_path, "data/d.json", json.dumps({"a": {"text": "x", "next": "zz"}, "b": {"text": "y"}}))
    assert any("zz" in p for p in r["problems"])


def test_json_that_isn_t_dialogue_is_left_alone(tmp_path):
    for name, data in (("package.json", {"name": "x", "version": "1", "dependencies": {}}),
                       ("save.json", {"gold": 3, "flags": ["a"]}), ("list.json", [1, 2, 3]),
                       ("items.json", {"key": {"name": "Key", "icon": "key.png"}, "coin": {"name": "Coin"}})):
        assert _read(tmp_path, name, json.dumps(data)) is None, name
    assert _read(tmp_path, "broken.json", "{not json") is None


def test_a_framework_says_how_its_json_is_written(tmp_path):
    fields = {**D.SYN, "who": ("speaker",), "who_default": ("player",), "next": ("goto",), "keep": ("event",)}
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"start": {"text": "Me.", "goto": "b"}, "b": {"speaker": "ann", "text": "Her.", "event": "open_door",
                                                                       "goto": "END"}}), encoding="utf-8")
    r = D.read_file(p, "x.json", ".json", fields, "Some framework")
    by = _by(r)
    assert r["format"] == "Some framework" and by["start"]["who"] == "player"
    assert "event: open_door" in by["b"]["notes"] and by[by["b"]["next"]]["kind"] == "end"


def test_a_game_folder_is_searched_and_what_can_t_be_read_is_listed(tmp_path):
    g = tmp_path / "game"
    (g / "addons" / "dialogue_manager").mkdir(parents=True)
    (g / "addons" / "dialogue_manager" / "example.dialogue").write_text("~ start\nA: from an add-on\n", encoding="utf-8")
    (g / ".godot").mkdir()
    (g / ".godot" / "x.dialogue").write_text("~ start\nA: cached\n", encoding="utf-8")
    (g / "talk").mkdir()
    (g / "talk" / "a.dialogue").write_text("~ start\nÉlodie: Ça va? 你好 👋\n", encoding="utf-8")
    (g / "talk" / "bad.yarn").write_bytes(b"\xff\xfe\x00bad")
    (g / "scenes").mkdir()
    (g / "scenes" / "inn.tscn").write_text('[ext_resource path="res://talk/a.dialogue"]\n', encoding="utf-8")
    r = D.read_game(g)
    assert [c["file"] for c in r["conversations"]] == ["talk/a.dialogue"]
    c = r["conversations"][0]
    assert c["nodes"][0]["who"] == "Élodie" and c["nodes"][0]["text"] == "Ça va? 你好 👋"
    assert [u["file"] for u in r["unread"]] == ["talk/bad.yarn"] and r["unread"][0]["error"]
    assert D.scenes_using(g, {"inn": {"file": str(g / "scenes" / "inn.tscn")}}, ["talk/a.dialogue"]) == {"talk/a.dialogue": ["inn"]}


def test_scenerouter_reads_its_own_dialogue_files(tmp_path):
    from plastico import connectors
    con = connectors.get("scenerouter")
    g = tmp_path / "game"
    (g / "characters" / "elda").mkdir(parents=True)
    (g / "characters" / "elda" / "elda.json").write_text(json.dumps({
        "start": {"speaker": "elda", "text": "Hello.", "choices": [
            {"text": "Key?", "goto": "key", "if": "met"}, {"text": "Who are you?", "goto": "who", "if_not": "met"},
            {"text": "Bye.", "goto": "END"}]},
        "who": {"text": "Who are you?", "set": "met", "goto": "start"},
        "key": {"speaker": "elda", "text": "Here.", "give": "key", "event": "shake", "goto": "END"}}), encoding="utf-8")
    r = con.dialogues(g, {}, {"scenes": {}})
    c = r["conversations"][0]
    assert c["format"] == "SceneRouter dialogue (JSON)"
    by = _by(c)
    assert by["who"]["who"] == "player" and by["who"]["do"] == "set(met)"       # no speaker: the player, as the game says
    ch = by[by["start"]["next"]]
    assert [o["if"] for o in ch["options"]] == ["met", "not (met)", ""]
    assert by["key"]["do"] == "give(key)" and "event: shake" in by["key"]["notes"]
    _ends_everywhere(c)
    # a JSON file elsewhere in the same game is read the common way
    assert con.dialogue_json_fields("data/other.json") is None
