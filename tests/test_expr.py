"""Cassetto's condition and effect language (core/expr.py), and its twin for the pages (web/shared/expr.js):
the same grammar, the same errors in the same words and places, the same results."""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from cassetto.core import expr as E

HERE = Path(__file__).parent

VARS = {
    "key": {"kind": "item"}, "coin": {"kind": "item"},
    "gate_open": {"kind": "flag"}, "met_elda": {"kind": "flag"},
    "gold": {"kind": "var", "type": "int"}, "trust": {"kind": "var", "type": "float"},
    "nick": {"kind": "var", "type": "string"}, "mood": {"kind": "var", "type": "enum", "values": ["calm", "angry"]},
    "ключ": {"kind": "flag"}, "鍵": {"kind": "item"}, "Ölfass": {"kind": "var", "type": "int"},
    "has-key 🔑": {"kind": "flag"},
}
CTX = {"vars": VARS, "scenes": ["pub", "alley", "café"], "conversations": {"elda": ["n1", "n2"]},
       "groups": {"time": ["day", "night"]}, "acts": ["1", "2"]}
STATE = {"vals": {"key": 1, "coin": 0, "gate_open": False, "met_elda": True, "gold": 3, "trust": 0.5, "nick": "Bo",
                  "mood": "calm", "ключ": True, "鍵": 2, "Ölfass": 7, "has-key 🔑": False},
         "visits": {"pub": 2, "café": 1}, "seen": ["elda", "elda.n1"], "act": "1", "states": {"time": "night"}}

GOOD_IF = [
    "has(key) and visits(pub) > 1", "not gate_open", "!gate_open && met_elda || false", "gold * 2 + 1 >= 7",
    "trust / 2 < 0.3", "nick == \"Bo\"", "mood != 'angry'", "state(time) == \"night\"", "act() == \"1\"",
    "seen(elda.n1) and not seen(elda.n2)", "count(鍵) == 2 and ключ", "Ölfass - -3 == 10", "`has-key 🔑` or has(key)",
    "visits(café) == 1", "(gold > 1) == true", "not gold == 3", "", "  ", "1 + 2 * 3 == 7", "-(gold) < 0",
]
GOOD_DO = [
    "set(gate_open)", "unset(met_elda); gold += 2", "give(key)\ngive(coin, 3)\ntake(鍵, 2)", "trust = 1", "trust -= 0.25",
    "nick = \"Bob\"", "mood = \"angry\"", "set(`has-key 🔑`);", "", "gold = gold * 2 ; Ölfass = 0",
]
BAD_IF = [
    "has(key", "gate_open = true", "gold + 1", "set(gate_open)", "unknown_flag", "has(gate_open)", "mood == \"furious\"",
    "state(time) == \"noon\"", "state(weather) == \"rain\"", "visits(moon) > 0", "seen(bob)", "seen(elda.n9)",
    "nick > 1", "gold and met_elda", "gold == \"three\"", "3abc", "\"open", "`closed", "``", "gate_open; met_elda",
    "fly(away)", "has()", "gold @ 2", "gold ==", "and gold", "-nick == 1", "not gold", "a.", "count(\"key\") > 0 or )",
    "gold > 1 met_elda",
]
BAD_DO = [
    "gold", "set(gold)", "give(gate_open)", "gold = 1.5", "gold += \"x\"", "nick += 1", "key = 3", "mood = \"sad\"",
    "give(key, 1.5)", "give()", "set(gate_open) set(met_elda)", "trust = \"x\"", "nobody = 1", "met_elda = 1",
    "has(key)",
]
RUNTIME = [("take(coin)", "do"), ("gold / (gold - 3) > 1", "if")]


def _cases() -> list[dict]:
    out = []
    for srcs, mode in ((GOOD_IF, "if"), (BAD_IF, "if"), (GOOD_DO, "do"), (BAD_DO, "do")):
        out += [{"src": s, "mode": mode, "ctx": CTX, "state": STATE} for s in srcs]
    out += [{"src": s, "mode": m, "ctx": CTX, "state": STATE} for s, m in RUNTIME]
    out += [{"src": s, "mode": "if", "ctx": None, "state": None} for s in ("anything_at_all > 2", "visits(x) and seen(y)")]
    return out


def _py(c: dict) -> dict:
    r = E.analyze(c["src"], c["mode"], c["ctx"])
    out = {"ok": r["ok"], "errors": r["errors"], "reads": r["reads"], "writes": r["writes"]}
    if r["ok"] and c["state"]:
        try:
            if c["mode"] == "if":
                out["value"] = E.evaluate(r["ast"], c["state"])
            else:
                st = copy.deepcopy(c["state"])
                out["changes"] = E.apply(r["ast"], st)
                out["vals"] = st["vals"]
        except E.ExprError as e:
            out["runtime"] = e.info()
    return out


@pytest.mark.parametrize("src", GOOD_IF)
def test_good_conditions_pass(src):
    r = E.analyze(src, "if", CTX)
    assert r["ok"], r["errors"]
    assert isinstance(E.evaluate(r["ast"], STATE), bool)


@pytest.mark.parametrize("src", GOOD_DO)
def test_good_effects_pass(src):
    r = E.analyze(src, "do", CTX)
    assert r["ok"], r["errors"]


@pytest.mark.parametrize("src", BAD_IF)
def test_bad_conditions_say_what_and_where(src):
    r = E.analyze(src, "if", CTX)
    assert not r["ok"] and r["errors"]
    for e in r["errors"]:
        assert 0 <= e["at"] <= e["end"] <= len(src) + 1 and e["msg"]


@pytest.mark.parametrize("src", BAD_DO)
def test_bad_effects_say_what_and_where(src):
    r = E.analyze(src, "do", CTX)
    assert not r["ok"] and r["errors"]


def test_reads_and_writes_are_what_the_registry_lists():
    r = E.analyze("has(key) and gold > 1 and not ключ", "if", CTX)
    assert r["reads"] == ["key", "gold", "ключ"] and r["writes"] == []
    r = E.analyze("set(gate_open); gold += 1; give(coin, 2); give(coin)", "do", CTX)
    assert r["writes"] == ["gate_open", "gold", "coin"] and r["reads"] == ["gold"]


def test_errors_point_at_the_wrong_part():
    src = "has(key) and mood == \"furious\""
    e = E.analyze(src, "if", CTX)["errors"][0]
    assert src[e["at"]:e["end"]] == "\"furious\"" and "calm, angry" in e["msg"]
    src = "🔑🔑 ключ == gold"      # positions are characters, emoji included
    e = E.analyze(src, "if", CTX)["errors"][0]
    assert e["at"] == 0 and "means nothing" in e["msg"]
    e = E.analyze("ключ == gold", "if", CTX)["errors"][0]
    assert e["at"] == 0 and e["end"] == 12


def test_effects_run_in_order_and_say_what_changed():
    st = copy.deepcopy(STATE)
    ch = E.apply(E.parse("give(coin, 3); take(coin); gold += 1; set(gate_open)", "do"), st)
    assert [(c["id"], c["before"], c["after"]) for c in ch] == [("coin", 0, 3), ("coin", 3, 2), ("gold", 3, 4), ("gate_open", False, True)]
    with pytest.raises(E.ExprError, match="has 2, not 5"):
        E.apply(E.parse("take(coin, 5)", "do"), st)


def test_nothing_is_guessed_without_a_registry():
    r = E.analyze("whatever > 2 and visits(anywhere) > 0", "if", None)
    assert r["ok"] and r["reads"] == ["whatever"]
    assert not E.analyze("x" * (E.MAX_LEN + 1), "if", None)["ok"]


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed")
def test_the_pages_language_is_the_same():
    cases = _cases()
    js = subprocess.run(["node", str(HERE / "expr_parity.mjs")], input=json.dumps(cases, ensure_ascii=False), capture_output=True,
                        text=True, encoding="utf-8", check=True)
    page = json.loads(js.stdout)
    assert len(page) == len(cases)
    for case, want in zip(cases, page):
        got = json.loads(json.dumps(_py(case)))
        assert got == want, case["src"]
