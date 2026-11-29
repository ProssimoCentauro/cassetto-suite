"""Trying a contribution's version in Cassetto (cassetto.contrib.relaunch): the commands, the handoff file, the
launcher that waits for the old Cassetto and falls back to the normal version, and what a restarted Cassetto finds.
Every process here is a small Python stand-in: no Cassetto is restarted, nothing reaches the network."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from cassetto.contrib import relaunch
from cassetto.contrib.workspace import ContribError

PY = sys.executable


@pytest.fixture(autouse=True)
def clean(home):
    for d in (relaunch.TRYING, relaunch.ARRIVAL, relaunch.LAUNCH):
        d.clear()
    yield
    for d in (relaunch.TRYING, relaunch.ARRIVAL, relaunch.LAUNCH):
        d.clear()


def until(fn, timeout=20.0, what="it"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    raise AssertionError(f"timed out waiting for {what}")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def handoff(tmp_path, **over) -> dict:
    d = {"mode": "contrib", "contrib": "c1", "branch": "contrib/feat/x", "dirty": False, "project": str(tmp_path / "Town"),
         "window": "none", "port": free_port(), "parent_pid": 0, "at": 0, "log": str(tmp_path / "relaunch.log"),
         "target": {"argv": [PY, "-c", "pass"], "cwd": str(tmp_path)},
         "back": {"argv": [PY, "-c", "pass"], "cwd": str(tmp_path)}}
    d.update(over)
    return d


def test_the_commands():
    wt = Path("work") / "abc"
    assert relaunch.contrib_argv("uv", wt, True) == ["uv", "run", "--directory", str(wt), "--extra", "desktop", "cassetto"]
    assert relaunch.contrib_argv("uv", wt, False) == ["uv", "run", "--directory", str(wt), "cassetto"]
    assert relaunch.sync_argv("uv", wt, False) == ["uv", "sync", "--directory", str(wt)]
    assert relaunch.app_args("/p/Città", "chrome", 8767) == ["app", "/p/Città", "--window", "chrome", "--port", "8767"]


def test_the_command_that_starts_this_cassetto_again(monkeypatch):
    assert relaunch.this_command() == [PY, "-m", "cassetto"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)          # the packaged app: its own executable
    monkeypatch.setattr(sys, "executable", "/opt/Cassetto/Cassetto")
    assert relaunch.this_command() == ["/opt/Cassetto/Cassetto"]


def test_the_other_version_gets_a_clean_environment(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere/.venv")
    monkeypatch.setenv(relaunch.ENV, "1")
    env = relaunch.clean_env()
    assert "VIRTUAL_ENV" not in env and relaunch.ENV not in env and env.get("PATH") == os.environ.get("PATH")
    assert relaunch.clean_env(relaunched=True)[relaunch.ENV] == "1"


def test_the_handoff_file(tmp_path):
    assert relaunch.read_handoff() is None
    relaunch.write_handoff(handoff(tmp_path, branch="contrib/feat/città-🎲"))
    h = relaunch.read_handoff()
    assert h["format"] == relaunch.FORMAT and h["branch"] == "contrib/feat/città-🎲"
    for bad in ({"mode": "anything"}, {"target": {"argv": "uv run"}}, {"back": {"argv": [1, 2]}}, {"target": {"argv": []}}):
        relaunch.write_handoff(handoff(tmp_path, **bad))
        assert relaunch.read_handoff() is None, bad
    relaunch.handoff_path().write_text("{not json", encoding="utf-8")
    assert relaunch.read_handoff() is None
    relaunch.clear_handoff()
    assert not relaunch.handoff_path().exists()


class Ws:
    """The workspace as worktree_of sees it: its folder and its contributions."""

    def __init__(self, root: Path, contribs: dict):
        self.root, self.contribs = root, contribs

    def get(self, cid):
        if cid not in self.contribs:
            raise ContribError(f"There is no contribution {cid}.")
        return self.contribs[cid]


def test_only_the_workspace_s_worktrees_can_be_started(tmp_path):
    root = tmp_path / "contrib"
    good, outside = root / "work" / "a1", tmp_path / "elsewhere"
    for d in (good, outside, root / "work" / "a1" / "deeper"):
        d.mkdir(parents=True)
        (d / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    ws = Ws(root, {"a1": {"branch": "contrib/fix/a", "worktree": str(good)},
                   "a2": {"branch": "contrib/fix/b", "worktree": str(outside)},
                   "a3": {"branch": "contrib/fix/c", "worktree": str(root / "work" / "a1" / "deeper")},
                   "a4": {"branch": "contrib/fix/d", "worktree": str(root / "work" / ".." / ".." / "elsewhere")},
                   "a5": {"branch": "contrib/fix/e", "worktree": str(good), "status": "closed"}})
    assert relaunch.worktree_of(ws, "a1")[1] == good.resolve()
    for cid in ("a2", "a3", "a4", "a5", "nope"):
        with pytest.raises(ContribError):
            relaunch.worktree_of(ws, cid)


def reaped(p: subprocess.Popen) -> subprocess.Popen:
    """The old Cassetto isn't the launcher's child: once it exits nothing waits for it. Here it is the test's, so a
    thread reaps it (else it would linger as a zombie on macOS and Linux)."""
    threading.Thread(target=p.wait, daemon=True).start()
    return p


def test_waiting_for_the_old_cassetto_to_go():
    port = free_port()
    assert not relaunch.running(0) and relaunch.running(os.getpid())
    p = reaped(subprocess.Popen([PY, "-c", "import time; time.sleep(1.5)"]))
    assert relaunch.running(p.pid), f"the process ended at once (exit code {p.poll()})"
    t = time.monotonic()
    assert relaunch.wait_gone(p.pid, port, timeout=20)
    waited = time.monotonic() - t
    assert waited >= 0.8 and p.poll() is not None, f"waited {waited:.3f} s, exit code {p.poll()}"
    assert not relaunch.running(p.pid)
    p = reaped(subprocess.Popen([PY, "-c", "import time; time.sleep(30)"]))
    try:
        assert not relaunch.wait_gone(p.pid, port, timeout=1.0)                       # still there: says so
    finally:
        p.kill()
    with socket.socket() as s:                                                         # gone, but its port is busy
        s.bind(("127.0.0.1", 0))
        s.listen()
        assert not relaunch.wait_gone(0, s.getsockname()[1], timeout=1.0)


def test_a_version_that_doesn_t_start_brings_the_normal_one_back(tmp_path):
    out = tmp_path / "back.json"
    back = [PY, "-c", "import json, os, sys; json.dump({'argv': sys.argv[1:], 'env': os.environ.get('CASSETTO_RELAUNCH')}, "
                      f"open({str(out)!r}, 'w'))"]
    relaunch.write_handoff(handoff(tmp_path, target={"argv": [PY, "-c", "raise SystemExit(3)"], "cwd": str(tmp_path)},
                                   back={"argv": back, "cwd": str(tmp_path)}))
    port = relaunch.read_handoff()["port"]
    assert relaunch.watch(start_timeout=20, exit_timeout=5) == 0
    got = until(lambda: out.is_file() and out.stat().st_size and json.loads(out.read_text(encoding="utf-8")), what="the normal version")
    assert got == {"argv": ["app", str(tmp_path / "Town"), "--window", "none", "--port", str(port)], "env": "1"}
    h = relaunch.read_handoff()
    assert h["mode"] == "back" and "exit code 3" in h["failed"] and h["target"]["argv"] == [*back, *got["argv"]]
    log = Path(h["log"]).read_text(encoding="utf-8")
    assert "It didn't start" in log and "Starting the normal version again" in log


def test_a_version_that_starts_is_left_running(tmp_path):
    port = free_port()
    # a plain TCPServer: http.server.HTTPServer looks up its own name (getfqdn) before it listens, and on macOS
    # runners that alone can take longer than the launcher waits
    serve = ("import http.server, json, socketserver\n"
             "class H(http.server.BaseHTTPRequestHandler):\n"
             "    def do_GET(self):\n"
             "        b = json.dumps({'app': {}}).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)\n"
             "    def log_message(self, *a): pass\n"
             f"s = socketserver.TCPServer(('127.0.0.1', {port}), H); s.timeout = 1\n"
             "import time\nend = time.monotonic() + 60\n"
             "while time.monotonic() < end: s.handle_request()\n")         # answers every probe, for a minute
    out = tmp_path / "back.txt"
    relaunch.write_handoff(handoff(tmp_path, port=port, target={"argv": [PY, "-c", serve], "cwd": str(tmp_path)},
                                   back={"argv": [PY, "-c", f"open({str(out)!r}, 'w').write('back')"], "cwd": str(tmp_path)}))
    assert relaunch.watch(start_timeout=30, exit_timeout=5) == 0
    log = Path(relaunch.read_handoff()["log"]).read_text(encoding="utf-8")
    assert "It answers" in log, log
    assert relaunch.read_handoff()["mode"] == "contrib" and not out.exists()       # kept: the way back needs it


def test_a_restart_that_waited_too_long_starts_nothing(tmp_path):
    p = reaped(subprocess.Popen([PY, "-c", "import time; time.sleep(30)"]))
    try:
        relaunch.write_handoff(handoff(tmp_path, parent_pid=p.pid))
        assert relaunch.watch(start_timeout=5, exit_timeout=1) == 1
        assert relaunch.read_handoff() is None
    finally:
        p.kill()


def test_what_a_starting_cassetto_finds(tmp_path):
    relaunch.write_handoff(handoff(tmp_path, dirty=True))
    relaunch.arrived(False)                    # started by hand: a handoff left behind is forgotten
    assert not relaunch.TRYING and not relaunch.ARRIVAL and relaunch.read_handoff() is None

    relaunch.write_handoff(handoff(tmp_path, dirty=True))
    relaunch.arrived(True)                     # the contribution's version
    assert relaunch.trying() == {"contrib": "c1", "branch": "contrib/feat/x", "dirty": True}
    assert "contrib/feat/x" in relaunch.ARRIVAL["text"] and "not committed" in relaunch.ARRIVAL["text"]
    assert relaunch.read_handoff() is not None  # kept for the way back

    relaunch.write_handoff(handoff(tmp_path, mode="back", failed="The contribution's version didn't start: x."))
    relaunch.arrived(True)                     # the normal version, after one that didn't start
    assert relaunch.trying() is None and relaunch.ARRIVAL["level"] == "warn" and "didn't start" in relaunch.ARRIVAL["text"]
    assert relaunch.read_handoff() is None
