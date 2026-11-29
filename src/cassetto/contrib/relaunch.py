"""Trying a contribution's version in Cassetto itself: Cassetto restarts on the contribution's code, and back.

Restarting goes through a small launcher that runs the normal version's code (`cassetto relaunch-watch`), so a
contribution that doesn't start can't leave the person without a Cassetto:

    1. The panel's Try (a click): the worktree's environment is made (`uv sync`), the handoff file is written, the
       launcher is started on its own (detached), and this Cassetto closes as its window's close button does.
    2. The launcher waits until this Cassetto has exited and freed its port, starts the other version with
       CASSETTO_RELAUNCH=1, and waits until it answers. If it exits or doesn't answer in time, the launcher starts
       the normal version again, which says why (and where the log is).
    3. Back to the normal version (the strip's button, in the contribution's version): the same, the other way.

    <config>/relaunch.json   the handoff: what to start, how the normal version was started, who started it
    <config>/logs/           what each restart printed

The environment variable, not a command line option, tells the new process it was restarted: a contribution's code
from before this feature still starts (it just doesn't know it is being tried). Only worktrees of the contribution
workspace can be started, and only contributions it lists: the agent never gives a command or a path.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from ..paths import config_dir
from .workspace import ContribError, Workspace

FORMAT = "cassetto.relaunch"
VERSION = 1
ENV = "CASSETTO_RELAUNCH"
EXIT_TIMEOUT = 30.0        # seconds the launcher waits for the Cassetto that asked to close
START_TIMEOUT = 120.0      # seconds the new one has to answer (its first start compiles and opens a window)
SYNC_TIMEOUT = 900         # seconds `uv sync` may take (the first one downloads the native window's libraries)

LAUNCH: dict = {}          # how this Cassetto was started: app.run fills it (window, port)
TRYING: dict = {}          # filled when this Cassetto is a contribution's version being tried (the handoff)
ARRIVAL: dict = {}         # what the panel says once after a restart: {"text", "level"}


def trying() -> dict | None:
    """What the pages show while this is a contribution's version being tried (None in the normal version)."""
    return {k: TRYING.get(k) for k in ("contrib", "branch", "dirty")} if TRYING else None


# --- the handoff file ---
def handoff_path() -> Path:
    return config_dir() / "relaunch.json"


def read_handoff() -> dict | None:
    try:
        d = json.loads(handoff_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("format") != FORMAT or d.get("version") != VERSION:
        return None
    if d.get("mode") not in ("contrib", "back") or not isinstance(d.get("target"), dict) or not isinstance(d.get("back"), dict):
        return None
    if not all(isinstance(x.get("argv"), list) and x["argv"] and all(isinstance(a, str) for a in x["argv"])
               for x in (d["target"], d["back"])):
        return None
    return d


def write_handoff(d: dict) -> None:
    p = handoff_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"format": FORMAT, "version": VERSION, **d}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def clear_handoff() -> None:
    try:
        handoff_path().unlink()
    except OSError:
        pass


def new_log() -> Path:
    d = config_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d / time.strftime("relaunch-%Y%m%d-%H%M%S.log")


# --- the commands ---
def this_command() -> list[str]:
    """What starts this same Cassetto again: the packaged executable, or this Python with `-m cassetto`."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "cassetto"]


def has_desktop() -> bool:
    """This Cassetto has the native window's libraries: the contribution's version gets them too."""
    return importlib.util.find_spec("webview") is not None


def uv() -> str:
    return shutil.which("uv") or ""


def contrib_argv(uv_exe: str, worktree: Path, desktop: bool) -> list[str]:
    return [uv_exe, "run", "--directory", str(worktree), *(["--extra", "desktop"] if desktop else []), "cassetto"]


def sync_argv(uv_exe: str, worktree: Path, desktop: bool) -> list[str]:
    return [uv_exe, "sync", "--directory", str(worktree), *(["--extra", "desktop"] if desktop else [])]


def app_args(project: str, window: str, port: int) -> list[str]:
    return ["app", project, "--window", window, "--port", str(port)]


def clean_env(relaunched: bool = False) -> dict:
    """This process's environment for the other version: without its virtual environment (uv would warn, or use the
    wrong one), with CASSETTO_RELAUNCH only when that process is the restart."""
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", ENV, "PYTHONHOME", "PYTHONPATH")}
    if relaunched:
        env[ENV] = "1"
    return env


def worktree_of(ws: Workspace, cid: str) -> tuple[dict, Path]:
    """The contribution and its worktree, if it is one of the workspace's (a path outside it is refused)."""
    c = ws.get(cid)
    if c.get("status") == "closed":
        raise ContribError(f"The contribution on {c['branch']} is closed.")
    work = (ws.root / "work").resolve()
    wt = Path(c.get("worktree") or "").resolve()
    if wt.parent != work or not (wt / "pyproject.toml").is_file():
        raise ContribError(f"The contribution's copy of the code isn't in Cassetto's workspace ({work}): it can't be "
                           "started from here.")
    return c, wt


# --- starting a process on its own ---
def spawn(argv: list[str], cwd: str, env: dict, log: Path) -> subprocess.Popen:
    """Starts `argv` detached from this process (it outlives it), its output in `log`."""
    out = open(log, "ab")      # noqa: SIM115 (the child keeps it)
    kw: dict = {"cwd": cwd, "env": env, "stdin": subprocess.DEVNULL, "stdout": out, "stderr": subprocess.STDOUT,
                "close_fds": True}
    try:
        if os.name == "nt":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            try:     # out of a job that would end it with its parent, when the job lets it
                return subprocess.Popen(argv, creationflags=flags | 0x01000000, **kw)     # CREATE_BREAKAWAY_FROM_JOB
            except OSError:
                return subprocess.Popen(argv, creationflags=flags, **kw)
        return subprocess.Popen(argv, start_new_session=True, **kw)
    finally:
        out.close()


def _port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # this computer: never through a proxy


def answers(port: int) -> bool:
    """A Cassetto answers on this port."""
    try:
        with _DIRECT.open(f"http://127.0.0.1:{port}/api/core/state", timeout=1.5) as r:
            d = json.loads(r.read().decode("utf-8"))
            return isinstance(d, dict) and "app" in d
    except (OSError, ValueError):
        return False


def running(pid: int) -> bool:
    """Process `pid` hasn't exited. The pid is the Cassetto that wrote the handoff moments ago, so this asks only
    whether it runs, not what it is (a lock's pid, read later, needs that: core.project._pid_alive)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5     # access denied: it runs, as someone else
        try:
            code = wintypes.DWORD()
            return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259     # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                            # exited, but not yet reaped by its parent (Linux)
        return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def wait_gone(pid: int, port: int, timeout: float = EXIT_TIMEOUT) -> bool:
    """Waits until process `pid` has exited and `port` is free. False if it is still there after `timeout`."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not running(pid) and not _port_busy(port):
            return True
        time.sleep(0.3)
    return False


def _say(log: Path, text: str) -> None:
    try:
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"[cassetto relaunch {time.strftime('%H:%M:%S')}] {text}\n")
    except OSError:
        pass


def watch(start_timeout: float = START_TIMEOUT, exit_timeout: float = EXIT_TIMEOUT) -> int:
    """The launcher (`cassetto relaunch-watch`): waits for the Cassetto that asked to close, starts the version the
    handoff names, and starts the normal one again if that one doesn't come up."""
    h = read_handoff()
    if h is None:
        return 1
    log = Path(h.get("log") or new_log())
    port = int(h.get("port") or 0)
    if not wait_gone(int(h.get("parent_pid") or 0), port, exit_timeout):
        _say(log, "The Cassetto that asked for the restart is still running: nothing started.")
        clear_handoff()
        return 1
    t = h["target"]
    _say(log, f"Starting: {' '.join(t['argv'])}")
    try:
        p = spawn(t["argv"], t.get("cwd") or str(Path.home()), clean_env(relaunched=True), log)
    except OSError as e:
        p, why = None, f"it couldn't be started ({e})"
    else:
        why = ""
        end = time.monotonic() + start_timeout
        while time.monotonic() < end:
            if answers(port):
                _say(log, "It answers: done.")
                return 0
            if p.poll() is not None:
                why = f"it stopped as it started (exit code {p.returncode})"
                break
            time.sleep(0.5)
        else:
            why = f"it didn't answer in {int(start_timeout)} seconds"
            p.kill()
    _say(log, f"It didn't start: {why}.")
    if h["mode"] != "contrib":       # the normal version itself didn't start: nothing else to fall back to
        return 1
    b = h["back"]
    argv = [*b["argv"], *app_args(str(h.get("project") or ""), str(h.get("window") or "auto"), port)]
    write_handoff({**{k: v for k, v in h.items() if k not in ("format", "version")}, "mode": "back",
                   "failed": f"The contribution's version didn't start: {why}. What it printed is in {log}.",
                   "target": {"argv": argv, "cwd": b.get("cwd", "")}})
    _say(log, f"Starting the normal version again: {' '.join(argv)}")
    try:
        spawn(argv, b.get("cwd") or str(Path.home()), clean_env(relaunched=True), log)
    except OSError as e:
        _say(log, f"The normal version couldn't be started either ({e}).")
        return 1
    return 0


# --- what a starting Cassetto finds ---
def arrived(relaunched: bool) -> None:
    """Called by app.run as it starts. A restart (CASSETTO_RELAUNCH=1) reads the handoff: the contribution's version
    remembers it is being tried; the normal version says it is back (or why the other didn't start) and forgets it.
    A plain start forgets a handoff left by a restart that ended long ago."""
    TRYING.clear()
    ARRIVAL.clear()
    h = read_handoff()
    if not relaunched or h is None:
        if h is not None:
            clear_handoff()
        return
    if h["mode"] == "contrib":
        TRYING.update(h)
        ARRIVAL.update(text=f"Restarted on the version of the contribution on {h.get('branch', '')}"
                            + (", with its changes not committed yet" if h.get("dirty") else "")
                            + ". Try it, then press Back to the normal version in the strip at the top.", level="info",
                       project=h.get("project", ""), note="[Cassetto: Cassetto restarted on this contribution's version "
                                                          "(its worktree's code); the person is trying it now.]")
    else:
        ARRIVAL.update(text=h.get("failed") or "Back on the normal version of Cassetto.",
                       level="warn" if h.get("failed") else "info", project=h.get("project", ""),
                       note="[Cassetto: Cassetto is back on its normal version"
                            + (" (the contribution's version didn't start)" if h.get("failed") else "") + ".]")
        clear_handoff()
