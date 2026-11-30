"""The agent panel's server side, against a fake ACP agent (tests/fake_acp_agent.py) that uses Cassetto's real MCP
server: a conversation, permissions, modes, cancelling, signing in, loading a session, the project closing."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

FAKE = str(Path(__file__).with_name("fake_acp_agent.py"))


def until(fn, timeout=20.0, what="it"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.03)
    raise AssertionError(f"waited for {what}")


@pytest.fixture
def app(core, home, monkeypatch):
    from cassetto.core.agent import registry
    from cassetto.core.server import Server
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    srv = Server(("127.0.0.1", 0), core)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    core.create_project(home / "projects" / "Town", "Town")
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake", "command": sys.executable, "args": [FAKE]}]})
    yield srv
    srv.agent.disconnect()
    srv.shutdown()


def items(host, typ=None):
    return [i for i in host.items if typ is None or i["type"] == typ]


def ready(host):
    return host.status == "ready"


def answer_text(host):
    return "".join(i["text"] for i in items(host, "agent"))


def test_a_conversation_streams_and_switches_modes(app):
    host = app.agent
    host.prompt("hello there")             # the first message starts the agent
    until(lambda: ready(host) and "Hello! I can see your project." in answer_text(host), what="the answer")
    assert items(host, "user")[0]["text"] == "hello there"
    assert items(host, "thought")[0]["text"] == "They said hello."
    assert len(items(host, "agent")) == 1   # the pieces make one message
    assert host.agent["id"] == "fake" and host.mcp == ["cassetto"]
    assert host.modes["currentModeId"] == "ask"
    host.set_mode("auto")
    assert host.modes["currentModeId"] == "auto"
    with pytest.raises(ValueError):
        host.set_mode("nope")
    # pages follow it by long polling: what changed after the last number seen
    r = host.wait(0, host.epoch, 0)
    assert r["reset"] is False and {i["type"] for i in r["items"]} >= {"user", "thought", "agent"}
    assert host.wait(r["seq"], host.epoch, 0)["items"] == []
    assert host.wait(r["seq"], "old", 0)["reset"] is True


def test_the_agent_changes_the_project_only_when_allowed(app, core):
    host = app.agent
    host.prompt("edit")
    perm = until(lambda: next((i for i in items(host, "permission") if i["state"] == "pending"), None), what="the question")
    assert [o["optionId"] for o in perm["options"]] == ["yes", "no"]
    seq = core.events.seq
    host.answer(perm["id"], "yes")
    until(lambda: ready(host) and "Made it." in answer_text(host), what="the change")
    plumbing, tool = items(host, "tool")
    assert plumbing["hidden"] and not tool.get("hidden")          # ToolSearch: nothing for the person
    assert tool["status"] == "completed" and tool["kind"] == "edit"
    # said for people: what it did, to what, and where to see it
    assert (tool["label"], tool["target"], tool["effect"]) == ("Changed a scene", "Fake agent room", "change")
    assert tool["show"]["module"] == "plastico" and tool["show"]["target"]["scene"]
    assert tool["result"].startswith("{\n") and '"name": "Fake agent room"' in tool["result"]
    w = core.call("world.catalog")
    assert any(s[1] == "Fake agent room" for s in w["scenes"])
    assert any(e["type"] == "world.changed" for e in core.events.since(seq))    # the pages reload
    with pytest.raises(ValueError):
        host.answer(perm["id"], "yes")       # answered already

    host.prompt("edit")
    perm = until(lambda: next((i for i in items(host, "permission") if i["state"] == "pending"), None), what="the question")
    host.answer(perm["id"], "no")
    until(lambda: ready(host) and "I left it." in answer_text(host), what="the refusal")
    assert sum(1 for s in core.call("world.catalog")["scenes"] if s[1] == "Fake agent room") == 1


def test_cancel_stops_a_turn_and_messages_wait_their_turn(app):
    host = app.agent
    host.prompt("hello")
    until(lambda: ready(host), what="the agent")
    host.prompt("slow")
    until(lambda: host.status == "busy", what="busy")
    host.prompt("second")                     # written while it works: sent after
    assert host.meta()["queued"] == 1
    host.cancel()                             # stopping drops what was waiting too
    until(lambda: ready(host) and any(i["text"] == "Stopped." for i in items(host, "notice")), what="stopped")
    assert host.meta()["queued"] == 0
    host.prompt("plan")
    until(lambda: ready(host) and items(host, "plan"), what="the plan")
    assert [e["status"] for e in items(host, "plan")[0]["entries"]] == ["completed", "in_progress", "pending"]


def test_what_is_on_screen_goes_with_a_message(app, core):
    host = app.agent
    core.on_screen = {"module": "plastico", "act": "1", "states": {}, "selected": {"scene": "square", "scene_name": "Square"}}
    assert host.context_text() == '[Cassetto: project "Town"; looking at Plastico; act 1; scene square (Square)]'
    host.prompt("echo")
    until(lambda: "(with context)" in answer_text(host), what="the echo")
    host.prompt("echo again", context=False)
    until(lambda: "You said: echo again" in answer_text(host) and ready(host), what="the second echo")
    assert "echo again (with context)" not in answer_text(host)
    assert items(host, "user")[0]["context"].startswith("[Cassetto:")
    assert items(host, "user")[0]["label"] == "Plastico · Act 1 · Square"
    assert items(host, "user")[1]["label"] == ""


def test_the_agent_gets_cassettos_tools(app):
    host = app.agent
    host.prompt("tools")
    until(lambda: "Tools:" in answer_text(host) and ready(host), what="the tools")
    names = answer_text(host)
    for t in ("cassetto_project", "world_overview", "chart_edit", "character_update"):
        assert t in names


def test_signing_in_then_the_waiting_message_is_sent(app):
    from cassetto.core.agent import registry
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake", "command": sys.executable, "args": [FAKE],
                                                "env": {"FAKE_AGENT_AUTH": "1"}}]})
    host = app.agent
    host.prompt("hello")
    until(lambda: host.status == "auth", what="the sign-in")
    assert host.auth_methods[0]["id"] == "fake-login"
    host.authenticate("fake-login")
    until(lambda: ready(host) and "Hello!" in answer_text(host), what="the answer after signing in")


def test_a_conversation_is_kept_and_loaded_again(app, core, home):
    from cassetto.core.agent import registry
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake", "command": sys.executable, "args": [FAKE],
                                                "env": {"FAKE_AGENT_LOAD": "1"}}]})
    host = app.agent
    host.prompt("hello")
    until(lambda: ready(host) and "Hello!" in answer_text(host), what="the answer")
    sid = host.session_id
    store = home / "config" / "agent" / f"{core.project.id}.json"

    def saved_answer():      # the turn's end is saved just after it says ready: wait for it, don't race it
        try:
            d = json.loads(store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return d if any(i["type"] == "agent" for i in d.get("items") or []) else None
    saved = until(saved_answer, what="the conversation saved")
    assert saved["session"] == sid
    host.disconnect()
    assert host.status == "off" and items(host, "agent")        # still shown
    host.connect()                         # the agent can load sessions: it tells the conversation again
    until(lambda: ready(host), what="the load")
    assert host.session_id == sid
    old = items(host, "user")
    assert [i["text"] for i in old] == ["an old question"]          # without what Cassetto told the agent
    assert old[0]["label"] == "Plastico · Act 1 · Night time"
    assert answer_text(host) == "an old answer"
    epoch = host.epoch
    host.new_conversation()
    until(lambda: ready(host), what="the new session")
    assert host.epoch != epoch and host.items == [] and host.session_id != sid


def test_closing_the_project_stops_the_agent(app, core):
    host = app.agent
    host.prompt("hello")
    until(lambda: ready(host), what="the agent")
    proc = host.conn.proc
    core.close_project()
    until(lambda: proc.poll() is not None, what="the agent to stop")
    assert host.status == "off"


def test_an_agent_that_dies_is_reported(app):
    host = app.agent
    host.prompt("hello")
    until(lambda: ready(host), what="the agent")
    host.conn.proc.kill()
    until(lambda: host.status == "error", what="the error")
    assert "stopped" in host.error


def test_http_routes(app):
    base = f"http://127.0.0.1:{app.server_address[1]}"

    def req(method, path, body=None):
        r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                   headers={"X-Cassetto": "1", "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=10) as res:
            return json.loads(res.read())
    st = req("GET", "/api/agent/settings")
    assert st["settings"]["agent"] == "fake"
    assert next(a for a in st["agents"] if a["id"] == "fake")["ready"]
    assert st["cassetto_mcp"]["name"] == "cassetto"
    req("POST", "/api/core/screen", {"module": "characters", "selected": {"character": "player"}})
    assert app.core.on_screen["module"] == "characters"
    req("POST", "/api/agent/prompt", {"text": "hello"})
    until(lambda: ready(app.agent) and "Hello!" in answer_text(app.agent), what="the answer")
    r = req("GET", "/api/agent/events?after=0&wait=0")
    assert r["meta"]["status"] == "ready" and r["items"]
    t = req("POST", "/api/core/tools/cassetto_on_screen", {"arguments": {}})
    assert t["result"]["selected"] == {"character": "player"}


def test_mcp_server_over_stdio(app, core):
    port = app.server_address[1]
    p = subprocess.Popen([sys.executable, "-m", "cassetto.mcp", "--port", str(port)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True, cwd=str(Path(__file__).parents[1] / "src"), encoding="utf-8", errors="replace")

    def rpc(i, method, params=None):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())
    try:
        init = rpc(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})["result"]
        assert init["protocolVersion"] == "2025-06-18" and init["capabilities"] == {"tools": {"listChanged": False}}
        tools = {t["name"]: t for t in rpc(2, "tools/list")["result"]["tools"]}
        assert tools["world_overview"]["annotations"]["readOnlyHint"] is True
        assert tools["world_delete_scene"]["annotations"]["destructiveHint"] is True
        r = rpc(3, "tools/call", {"name": "world_set_scene", "arguments": {"fields": {"name": "Lighthouse", "notes": "x"}}})["result"]
        assert r["isError"] is False and json.loads(r["content"][0]["text"])["scene"]["id"] == "lighthouse"
        r = rpc(4, "tools/call", {"name": "world_set_scene", "arguments": {"fields": {"bogus": 1}, "id": "lighthouse"}})["result"]
        assert r["isError"] is True and "Unknown fields bogus" in r["content"][0]["text"]
        r = rpc(5, "tools/call", {"name": "nope"})["result"]
        assert r["isError"] is True
        assert rpc(6, "resources/list")["error"]["code"] == -32601
        core.close_project()
        r = rpc(7, "tools/call", {"name": "world_overview"})["result"]
        assert r["isError"] is True and "No project" in r["content"][0]["text"]
        assert rpc(8, "tools/call", {"name": "cassetto_project"})["result"]["isError"] is False
    finally:
        p.stdin.close()
        p.wait(5)


def test_mcp_server_without_cassetto():
    from cassetto.mcp import Cassetto, handle
    app = Cassetto(1)          # nothing listens there
    r = handle({"id": 1, "method": "tools/list"}, app)["result"]["tools"]
    assert [t["name"] for t in r] == ["cassetto_project"]
    r = handle({"id": 2, "method": "tools/call", "params": {"name": "cassetto_project"}}, app)["result"]
    assert r["isError"] and "isn't running" in r["content"][0]["text"]
    assert handle({"method": "notifications/initialized"}, app) is None


def test_agents_to_pick_from_and_mcp_servers_found(home, monkeypatch):
    from cassetto.core.agent import registry
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))         # Path.home() on Windows
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {
        "godot": {"type": "stdio", "command": "npx", "args": ["-y", "@coding-solo/godot-mcp"], "env": {"GODOT_PATH": "/x/godot"}},
        "web": {"type": "http", "url": "https://example.com/mcp"}}}), encoding="utf-8")
    found = registry.import_mcp()
    assert [m["name"] for m in found] == ["godot"] and found[0]["env"] == {"GODOT_PATH": "/x/godot"}
    ids = [a["id"] for a in registry.agents()]
    assert ids[:3] == ["claude-acp", "codex-acp", "gemini"]
    missing = registry.launch({"id": "x", "name": "X", "command": "surely-not-installed-agent"})
    assert missing["argv"] == [] and "isn't installed" in missing["how"]
    s = registry.save({"agent": "gemini", "mcp": [{"name": "cassetto", "command": "x"}, {"name": "godot", "command": "npx",
                                                                                         "args": ["a"], "env": {"BAD NAME": "1"}}]})
    assert [m["name"] for m in s["mcp"]] == ["godot"] and s["mcp"][0]["env"] == {}     # Cassetto's own is always given
    servers, skipped = registry.mcp_servers({**s, "mcp": [{**s["mcp"][0], "command": "surely-not-installed"}]}, 9999)
    assert servers[0]["name"] == "cassetto" and servers[0]["args"][-2:] == ["--port", "9999"]
    assert skipped and "isn't installed" in skipped[0]
    assert all(isinstance(e, dict) and set(e) == {"name", "value"} for sv in servers for e in sv["env"])


def test_the_agent_picked_is_named_and_gets_ready_by_itself_once(app):
    host = app.agent
    assert host.status == "off" and host.meta()["agent"]["name"] == "Fake"     # named before it runs
    host.connect(auto=True)                  # the panel is on screen
    until(lambda: ready(host), what="the agent")
    host.disconnect()
    host.connect(auto=True)                  # stopped: it stays stopped until the person writes
    assert host.status == "off"
    host.prompt("hello")
    until(lambda: ready(host) and "Hello!" in answer_text(host), what="the answer")


def test_tool_calls_are_recognised_however_agents_name_them():
    from cassetto.core.agent.session import _label_of, _split_user, _which_tool
    assert _which_tool("mcp__cassetto__chart_get") == ("cassetto", "chart_get")
    assert _which_tool("cassetto: chart_get") == ("cassetto", "chart_get")
    assert _which_tool("chart_get (cassetto MCP Server)") == ("cassetto", "chart_get")
    assert _which_tool("Read ~/game/player.gd") == ("", "")
    assert _split_user("You are working inside Cassetto, blah. Keep answers short: the panel is narrow.\n"
                       "[Cassetto: project \"P\"; looking at Characters]\nhi") == ("hi", '[Cassetto: project "P"; looking at Characters]')
    assert _label_of('[Cassetto: project "P"; looking at Puzzle Charts; states game: midnight; chart a1 (Act 1)]') == \
        "Puzzle Charts · Midnight · Act 1"
