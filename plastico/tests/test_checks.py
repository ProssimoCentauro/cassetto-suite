"""plastico.checks gives the same checks as the page (web/js/model.js checks()), word for word."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from plastico import checks, store

HERE = Path(__file__).parent


def _world(scenes, links, **kw):
    w = {"v": 4, "id": "w", "name": "W", "start": kw.get("start", ""), "acts": kw.get("acts", [{"id": "1", "name": "", "start": ""}]),
         "groups": kw.get("groups", []), "areas": [], "people": kw.get("people", []), "scenes": [], "links": []}
    for i, s in enumerate(scenes):
        w["scenes"].append({"id": s[0], "name": s[0].title(), "kind": "inside", "act": s[1] if len(s) > 1 else "1", "x": i * 10, "z": 0,
                            "w": 6, "d": 4, "status": "idea", "open": s[2] if len(s) > 2 else [], "people": s[3] if len(s) > 3 else {}})
    for l in links:
        w["links"].append({"id": f"l_{l[0]}_{l[1]}", "from": l[0], "to": l[1], "status": "idea", "lock": l[2] if len(l) > 2 else None,
                           "open": l[3] if len(l) > 3 else []})
    return store.normalize(w)


WEATHER = [{"id": "weather", "name": "Weather", "acts": ["1"], "states": [{"id": "sun", "name": "Sun"}, {"id": "rain", "name": "Rain"}]}]
CASES = [
    {"world": _world([("a",), ("b",), ("c",), ("lone",)], [("a", "b"), ("b", "a"), ("b", "c")], start="a"), "game": None, "charts": None},
    {"world": _world([("a",), ("b",), ("k",)], [("a", "b", {"needs": "key", "type": "item", "where": "k"}), ("b", "k"), ("k", "a")], start="a"),
     "game": None, "charts": None},
    {"world": _world([("a",), ("b",)], [("a", "b", {"needs": "gem", "type": "item", "where": ""}), ("b", "a")], start="a"), "game": None, "charts": None},
    {"world": _world([("a", "1", [], {"any": ["eva"]}), ("b", "1", ["rain"], {"sun": ["eva"]})], [("a", "b", None, ["sun"]), ("b", "a")],
                     start="a", groups=WEATHER, people=[{"id": "eva", "name": "Eva"}]), "game": None,
     "charts": {"charts": [{"id": "c1", "name": "Quest", "nodes": [{"id": "n1", "title": "Talk", "scene": "b", "who": "eva", "when": "rain", "kind": "action"},
                                                                    {"id": "n2", "title": "Far", "scene": "nowhere", "kind": "action"}]}]}},
    {"world": _world([("hub",)] + [(f"s{i}",) for i in range(6)], [("hub", f"s{i}") for i in range(6)] + [(f"s{i}", "hub") for i in range(6)],
                     start="hub", acts=[{"id": "1", "name": "", "start": ""}, {"id": "2", "name": "Two", "start": ""}]), "game": None, "charts": None},
    {"world": _world([("a",), ("b",)], [("a", "b"), ("b", "a")], start="a"),
     "game": {"scenes": {"a": {"exists": True, "people": {"any": ["bo"]}}, "b": {"exists": True}},
              "exits": [{"from": "a", "to": "b", "via": "exit", "hotspot": "door", "phases": None}, {"from": "b", "to": "", "via": "exit", "hotspot": "hole", "name": "Hole"}],
              "problems": [{"level": "error", "scene": "a", "text": "a.gd:3 goes to x.tscn, which isn't in the project."}]}, "charts": None},
    # a key a conversation gives: in a scene (it is where the key is: behind its own lock here), or anywhere (no warning)
    {"world": _world([("a",), ("b",), ("k",)], [("a", "b", {"needs": "key", "type": "item", "where": ""}), ("b", "k"), ("k", "a")], start="a"),
     "game": None, "charts": {"charts": [], "sources": {"key": [{"scene": "k", "conv": "c", "name": "Kim at the kiosk", "node": "n2"}]}}},
    {"world": _world([("a",), ("b",)], [("a", "b", {"needs": "gem", "type": "item", "where": ""}), ("b", "a")], start="a"), "game": None,
     "charts": {"charts": [], "sources": {"gem": [{"scene": "", "conv": "c", "name": "Anyone", "node": "n1"}]}}},
]


def test_checks_find_what_they_should():
    heads = [{i["head"] for i in checks.checks(c["world"], c["game"], c["charts"])} for c in CASES]
    assert {"Can’t be reached", "Dead end", "Not joined", "No way back"} <= heads[0]
    assert "Key behind its own lock" in heads[1]
    assert "Where is the key?" in heads[2]
    assert {"Not there then", "Chart place missing"} <= heads[3]
    assert "Hub" in heads[4]
    assert {"In the game", "Leads nowhere yet"} <= heads[5]
    assert "Key behind its own lock" in heads[6] and "Where is the key?" not in heads[6]
    assert "Where is the key?" not in heads[7]


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_checks_say_what_the_page_says():
    js = subprocess.run(["node", str(HERE / "checks_parity.mjs")], input=json.dumps(CASES), capture_output=True, text=True,
                        encoding="utf-8", check=True)
    page = json.loads(js.stdout)
    for case, want in zip(CASES, page):
        got = [{k: i[k] for k in ("level", "head", "text", "scenes", "links")} for i in checks.checks(case["world"], case["game"], case["charts"])]
        assert got == want


def test_checks_are_quick_on_a_big_world():
    import time
    n = 600
    w = _world([(f"s{i}",) for i in range(n)], [(f"s{i}", f"s{i + 1}") for i in range(n - 1)] + [(f"s{i + 1}", f"s{i}") for i in range(n - 1)], start="s0")
    t = time.time()
    out = checks.checks(w)
    assert time.time() - t < 2 and not [i for i in out if i["head"] == "Can’t be reached"]
