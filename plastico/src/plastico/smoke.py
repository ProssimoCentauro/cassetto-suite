"""Runs a game's own test scene headless (the scene its connector or link settings name), after a build: import,
then run with a time limit. The game's user data (saves, settings) is copied first and put back exactly as it
was afterwards, since a test that changes scenes may save over the player's files. One run at a time; the app
polls `status()`.

Pass = the run exits with 0 and prints no SCRIPT ERROR / ERROR: lines. A line such as "12 checks, 0 failed" is
read when the test prints one.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .connectors.godot_files import editor_open, godot_command, res_to_path, user_data_dirs

_lock = threading.Lock()
_state: dict = {"running": False}
MAX_USERDATA = 200 * 1024 * 1024
_SUMMARY = re.compile(r"(\d+)\s+checks?,\s*(\d+)\s+failed", re.I)


def status() -> dict:
    with _lock:
        return dict(_state)


def _size(d: Path) -> int:
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())


def start(project: Path, scene: str = "") -> dict:
    project = Path(project).resolve()
    with _lock:
        if _state.get("running"):
            return dict(_state)
        if not scene:
            return {"running": False, "error": "No test scene is set for this game: name one in the link settings (smoke_test)."}
        if not res_to_path(project, scene).is_file():
            return {"running": False, "error": f"The test scene {scene} isn't in the game."}
        if editor_open(project):
            return {"running": False, "error": "The game's editor has it open: close it first (the test re-imports the project)."}
        cmd = godot_command()
        if not cmd:
            return {"running": False, "error": "No godot command was found on this computer (put godot on the PATH or set CASSETTO_GODOT)."}
        for d in user_data_dirs(project):
            if d.is_dir() and _size(d) > MAX_USERDATA:
                return {"running": False, "error": f"The game's user data ({d}) is over {MAX_USERDATA // 2**20} MB, too big to keep "
                        "a copy of while the test runs: run the test yourself."}
        _state.clear()
        _state.update({"running": True, "project": str(project), "scene": scene, "started": int(time.time() * 1000), "step": "Importing"})
    threading.Thread(target=_run, args=(project, cmd, scene), daemon=True).start()
    return status()


def _keep(project: Path) -> tuple[Path, list[tuple[Path, Path | None]]]:
    keep = Path(tempfile.mkdtemp(prefix="cassetto-userdata-"))
    kept = []
    for i, d in enumerate(user_data_dirs(project)):
        if d.is_dir():
            dst = keep / str(i)
            shutil.copytree(d, dst)
            kept.append((d, dst))
        else:
            kept.append((d, None))
    return keep, kept


def _put_back(kept) -> None:
    for d, copy in kept:
        if copy is None:
            if d.exists():          # made by the test: it wasn't there before
                shutil.rmtree(d, ignore_errors=True)
            continue
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(copy, d)


def _run(project: Path, cmd: list[str], scene: str) -> None:
    result: dict = {}
    keep, kept = _keep(project)
    try:
        subprocess.run([*cmd, "--headless", "--path", str(project), "--import"], cwd=project,
                       capture_output=True, text=True, timeout=900, encoding="utf-8", errors="replace")
        with _lock:
            _state["step"] = "Running the test"
        try:
            p = subprocess.run([*cmd, "--headless", "--path", str(project), scene], cwd=project,
                               capture_output=True, text=True, timeout=240, encoding="utf-8", errors="replace")
            out, code = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired as e:
            def text(x):
                return x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "")
            out, code = text(e.stdout) + text(e.stderr), 124
        m = _SUMMARY.search(out)
        fails = [l.strip() for l in out.splitlines() if l.strip().startswith("FAIL")]
        errors = [l.strip() for l in out.splitlines() if "SCRIPT ERROR" in l or l.startswith("ERROR:")]
        result = {"exit": code, "checks": int(m.group(1)) if m else None, "failed": int(m.group(2)) if m else None,
                  "fails": fails[:200], "errors": errors[:200], "log_tail": out.splitlines()[-40:],
                  "timed_out": code == 124,
                  "passed": code == 0 and not errors and (m is None or m.group(2) == "0")}
    except Exception as e:  # noqa: BLE001 - reported to the app
        result = {"passed": False, "error": str(e)}
    finally:
        _put_back(kept)
        shutil.rmtree(keep, ignore_errors=True)
        with _lock:
            _state.update(result)
            _state["running"] = False
            _state["finished"] = int(time.time() * 1000)
