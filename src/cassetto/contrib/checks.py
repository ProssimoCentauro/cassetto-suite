"""The checks every contribution passes before its pull request: one list, in pyproject.toml, for everyone.

    [[tool.cassetto.checks]]
    name = "lint"                         # what the person reads
    run = ["uv", "run", "--group", "dev", "ruff", "check", "."]
    cwd = "."                             # optional, inside the repository
    needs = "uv"                          # optional: the program it needs; without it the check says so and fails

`python -m cassetto.contrib.checks` runs them in the current folder (the CI does exactly this), and Cassetto's
contribution tools run the same command in the contribution's workspace. Commands are argument lists, never a shell
line, so they run the same on Windows, macOS and Linux.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

TAIL = 4000           # characters of a check's output kept for the person and the agent
TIMEOUT = 1800        # seconds a check may take


def load(root: Path) -> list[dict]:
    try:
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"Couldn't read {root / 'pyproject.toml'}: {e}") from e
    raw = ((data.get("tool") or {}).get("cassetto") or {}).get("checks") or []
    out = []
    for i, c in enumerate(raw):
        if not isinstance(c, dict) or not isinstance(c.get("run"), list) or not c["run"] or \
                not all(isinstance(x, str) for x in c["run"]):
            raise ValueError(f"tool.cassetto.checks[{i}] needs run = [\"program\", \"argument\", …].")
        cwd = str(c.get("cwd") or ".")
        if Path(cwd).is_absolute() or ".." in Path(cwd).parts:
            raise ValueError(f"tool.cassetto.checks[{i}].cwd is a folder inside the repository (not {cwd!r}).")
        out.append({"name": str(c.get("name") or c["run"][0]), "run": c["run"], "cwd": cwd,
                    "needs": str(c.get("needs") or c["run"][0])})
    if not out:
        raise ValueError("pyproject.toml lists no [[tool.cassetto.checks]].")
    return out


def run(root: Path, which=shutil.which, env: dict | None = None) -> dict:
    """Runs every check (all of them, even after one fails, so the person sees everything at once)."""
    root = Path(root)
    results = []
    for c in load(root):
        t0 = time.monotonic()
        exe = which(c["needs"])
        if not exe:
            results.append({"name": c["name"], "ok": False, "seconds": 0,
                            "output": f"{c['needs']} isn't installed on this computer, so this check can't run."})
            continue
        argv = [which(c["run"][0]) or c["run"][0], *c["run"][1:]]
        try:
            p = subprocess.run(argv, cwd=root / c["cwd"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=TIMEOUT, env={**os.environ, **(env or {})})
            out, ok = (p.stdout + ("\n" + p.stderr if p.stderr.strip() else "")).strip(), p.returncode == 0
        except subprocess.TimeoutExpired:
            out, ok = f"It took more than {TIMEOUT // 60} minutes: stopped.", False
        except OSError as e:
            out, ok = f"Couldn't run {' '.join(c['run'])}: {e}", False
        results.append({"name": c["name"], "ok": ok, "seconds": round(time.monotonic() - t0, 1),
                        "command": " ".join(c["run"]), "output": out[-TAIL:]})
    return {"ok": all(r["ok"] for r in results), "checks": results}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cassetto.contrib.checks", description="Runs the contribution checks.")
    ap.add_argument("--json", action="store_true", help="print the results as JSON")
    a = ap.parse_args(argv)
    try:
        res = run(Path.cwd())
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res))
    else:
        for r in res["checks"]:
            print(f"{'ok  ' if r['ok'] else 'FAIL'} {r['name']} ({r['seconds']}s)")
            if not r["ok"]:
                print("    " + r["output"].replace("\n", "\n    "))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
