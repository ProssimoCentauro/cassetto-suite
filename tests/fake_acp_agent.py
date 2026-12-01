"""A tiny ACP agent for the tests: speaks the Agent Client Protocol on stdin/stdout like a real one, and uses the
MCP servers it is given (Cassetto's), so the tests go through the whole way an agent works with a project.

What it does with a message:
  "hello …"   streams a short answer (a thought, then the text in pieces)
  "edit"      asks permission for a tool call; allowed, it makes a scene through Cassetto's MCP server
  "write <path>"   edits a file as an agent's own Edit tool does: asks first; allowed, writes "changed" into it
  "write! <path>"  the same without asking (a mode that never asks): says it runs, writes a moment later unless cancelled
  "noted?"   says whether a [Cassetto note: …] came with the message
  "plan"      sends a plan of three steps
  "slow"      keeps working until it is cancelled
  "tools"     lists the MCP tools it got, in its answer
  "where"     says its working folder, and whether the contribute skill and rules came with the first message
  "make <n>"  contributes, as the contribute skill says: contrib_start, a new docs/<n>.md, contrib_commit, contrib_check
  "try"       contrib_try (offers the person to restart Cassetto on the contribution's code)
  "open the pull request"   contrib_prepare_pr (what Cassetto sends when the person presses the button)
  anything else: says it back
Set FAKE_AGENT_AUTH=1 to make it ask for a sign-in first, FAKE_AGENT_LOAD=1 to let it load sessions.
"""
import json
import os
import subprocess
import sys
import threading
import time

OUT = sys.stdout
LOCK = threading.Lock()
pending: dict = {}
next_id = [1000]
sessions: dict = {}
signed_in = [os.environ.get("FAKE_AGENT_AUTH") != "1"]
cancelled = set()


def send(msg):
    with LOCK:
        OUT.write(json.dumps(msg) + "\n")
        OUT.flush()


def update(sid, u):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": u}})


def ask(method, params):
    """A request to the client; waits for its answer."""
    next_id[0] += 1
    mid = next_id[0]
    ev = threading.Event()
    pending[mid] = [ev, None]
    send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
    ev.wait(60)
    return pending.pop(mid)[1]


class Mcp:
    """One MCP server the client gave us (stdio)."""

    def __init__(self, spec):
        env = {**os.environ, **{e["name"]: e["value"] for e in spec.get("env") or []}}
        self.p = subprocess.Popen([spec["command"], *spec.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, env=env, encoding="utf-8", errors="replace")
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}})

    def rpc(self, method, params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())["result"]

    def call(self, name, args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        return r["content"][0]["text"], r.get("isError")


def say(sid, text, mid="m1"):
    for i in range(0, len(text), 6):
        update(sid, {"sessionUpdate": "agent_message_chunk", "messageId": mid, "content": {"type": "text", "text": text[i:i + 6]}})


def prompt(mid, p):
    sid = p["sessionId"]
    text = " ".join(b.get("text", "") for b in p["prompt"] if b.get("type") == "text")
    last = [b.get("text", "") for b in p["prompt"]][-1].strip().lower()
    s = sessions[sid]
    s["turns"] += 1
    if s["turns"] == 1:
        s["first"] = text
    msg = f"m{s['turns']}"
    stop = "end_turn"
    files = [b for b in p["prompt"] if b.get("type") in ("image", "resource_link")]
    if files:       # attached files: says what came, as an agent would look at them
        got = [f"image {b['mimeType']} {len(b['data'])} {b.get('uri', '')}" if b["type"] == "image"
               else f"link {b['name']} {b['mimeType']} {b['uri']}" for b in files]
        say(sid, "Got " + " | ".join(got), msg)
    elif last.startswith("hello"):
        update(sid, {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "They said hello."}})
        say(sid, "Hello! I can see your project.", msg)
    elif last == "edit":
        # as Claude Code does: it looks its tools up first (plumbing), then calls Cassetto's by their MCP names
        tid0 = f"ts{s['turns']}"
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": tid0, "title": "ToolSearch", "kind": "other", "status": "completed",
                     "rawInput": {"query": "select:mcp__cassetto__world_set_scene"}})
        args = {"fields": {"name": "Fake agent room", "act": "1"}}
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": "t1", "title": "mcp__cassetto__world_set_scene", "kind": "other",
                     "status": "pending", "rawInput": args})
        r = ask("session/request_permission", {"sessionId": sid, "toolCall": {"toolCallId": "t1", "title": "Make a scene"},
                                                "options": [{"optionId": "yes", "name": "Allow", "kind": "allow_once"},
                                                            {"optionId": "no", "name": "Reject", "kind": "reject_once"}]})
        out = (r or {}).get("outcome") or {}
        if out.get("outcome") == "selected" and out.get("optionId") == "yes":
            update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "t1", "status": "in_progress"})
            res, err = s["mcp"]["cassetto"].call("world_set_scene", args)
            update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "t1", "status": "failed" if err else "completed",
                         "rawOutput": [{"type": "text", "text": res}],
                         "content": [{"type": "content", "content": {"type": "text", "text": res[:200]}}]})
            say(sid, "Made it." if not err else "It failed: " + res, msg)
        else:
            update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": "t1", "status": "failed"})
            say(sid, "All right, I left it." if out.get("outcome") == "selected" else "Cancelled.", msg)
    elif last.startswith("write ") or last.startswith("write! "):
        path, asks = last.split(" ", 1)[1].strip(), last.startswith("write ")
        tid = f"w{s['turns']}"
        update(sid, {"sessionUpdate": "tool_call", "toolCallId": tid, "title": f"Edit {path}", "kind": "edit", "status": "pending",
                     "locations": [{"path": path}], "rawInput": {"file_path": path, "old_string": "a", "new_string": "b"}})
        ok = True
        if asks:
            r = ask("session/request_permission", {"sessionId": sid, "toolCall": {"toolCallId": tid, "title": f"Edit {path}", "kind": "edit",
                                                    "locations": [{"path": path}], "rawInput": {"file_path": path}},
                                                    "options": [{"optionId": "yes", "name": "Allow", "kind": "allow_once"},
                                                                {"optionId": "no", "name": "Reject", "kind": "reject_once"}]})
            out = (r or {}).get("outcome") or {}
            ok = out.get("outcome") == "selected" and out.get("optionId") == "yes"
        else:
            update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tid, "status": "in_progress"})
            for _ in range(10):
                if sid in cancelled:
                    break
                time.sleep(0.05)
            ok = sid not in cancelled
        if ok:
            with open(os.path.join(s["cwd"], path), "w", encoding="utf-8") as f:
                f.write("changed")
            update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tid, "status": "completed"})
            say(sid, "Wrote it.", msg)
        else:
            update(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tid, "status": "failed"})
            if sid in cancelled:
                cancelled.discard(sid)
                stop = "cancelled"
            else:
                say(sid, "Refused, so I stopped.", msg)
    elif last == "noted?":
        say(sid, "noted=" + str("[Cassetto note:" in text), msg)
    elif last == "plan":
        update(sid, {"sessionUpdate": "plan", "entries": [{"content": c, "priority": "medium", "status": st} for c, st in
                                                           (("Read the world", "completed"), ("Add the scene", "in_progress"),
                                                            ("Check the charts", "pending"))]})
        say(sid, "Planned.", msg)
    elif last == "slow":
        for _ in range(200):
            if sid in cancelled:
                break
            time.sleep(0.05)
        cancelled.discard(sid)
        stop = "cancelled"
    elif last == "tools":
        names = [t["name"] for t in s["mcp"]["cassetto"].rpc("tools/list", {})["tools"]]
        say(sid, "Tools: " + ", ".join(names), msg)
    elif last == "where":
        bare = os.environ.get("GH_CONFIG_DIR", "").endswith("agent-gh") and "GH_TOKEN" not in os.environ             and os.environ.get("GIT_CONFIG_VALUE_0") == "" and "CASSETTO_CONTRIB_PUSH" not in os.environ
        say(sid, f"cwd={s['cwd']} skill={'contrib_prepare_pr' in s['first']} rules={'agent-rules' not in s['first'] and 'One pull request, one change' in s['first']} "
                 f"credentials={'none' if bare else 'yes'}", msg)
    elif last.startswith("make "):
        # a contribution, as the contribute skill says: agree the scope, change a file, commit, check
        name = last[5:].strip()
        mcp = s["mcp"]["cassetto"]
        res, err = mcp.call("contrib_start", {"kind": "docs", "name": name, "scope": f"Add a short note called {name}."})
        if not err:
            os.makedirs(os.path.join(s["cwd"], "docs"), exist_ok=True)
            with open(os.path.join(s["cwd"], "docs", f"{name}.md"), "w", encoding="utf-8") as f:
                f.write(f"# {name}\n\nA note.\n")
            res, err = mcp.call("contrib_commit", {"message": f"docs: add the {name} note"})
        while not err:
            res, err = mcp.call("contrib_check", {"wait": 30})
            if '"running": true' not in res:
                break
        say(sid, ("Done: " if not err else "It failed: ") + res[:300], msg)
    elif last == "try":
        res, err = s["mcp"]["cassetto"].call("contrib_try", {})
        say(sid, ("Offered." if not err else "It failed: ") + res[:300], msg)
    elif last == "open the pull request":
        st, err = s["mcp"]["cassetto"].call("contrib_status", {})
        name = json.loads(st)["branch"].rsplit("/", 1)[-1] if not err else "x"
        res, err = s["mcp"]["cassetto"].call("contrib_prepare_pr", {
            "title": f"docs: add the {name} note", "what": f"A new note, docs/{name}.md.",
            "why": "The tests need a reason that is long enough.", "how_to_try": "Open docs/ and read the note."})
        say(sid, ("Shown." if not err else "It failed: ") + res[:300], msg)
    else:
        say(sid, "You said: " + last + (" (with context)" if "[Cassetto:" in text else ""), msg)
    send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": stop}})


def new_session(mid, p, sid=None):
    if not signed_in[0]:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": "Sign in first."}})
        return
    sid = sid or f"s{len(sessions) + 1}"
    sessions[sid] = {"turns": 0, "mcp": {m["name"]: Mcp(m) for m in p.get("mcpServers") or []}, "cwd": p.get("cwd", ""), "first": ""}
    res = {"modes": {"currentModeId": "ask", "availableModes": [{"id": "ask", "name": "Ask"}, {"id": "auto", "name": "Accept edits"}]}}
    if "sessionId" not in p:
        res["sessionId"] = sid
    else:
        # an agent tells the person's messages back with everything that was sent: Cassetto's words and the context too
        for t in ("You are working inside Cassetto, a desktop suite (…). Keep answers short: the panel is narrow.",
                  '[Cassetto: project "Town"; looking at Plastico; act 1; states time: night_time]', "an old question"):
            update(sid, {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": t}})
        att = os.environ.get("FAKE_AGENT_ATTACHED")
        if att:         # the files that went with it: the line naming them, then the file itself
            update(sid, {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": f"[Attached: {att}]"}})
            update(sid, {"sessionUpdate": "user_message_chunk", "content": {"type": "resource_link", "uri": "file://" + att, "name": "x"}})
        update(sid, {"sessionUpdate": "agent_message_chunk", "messageId": "old", "content": {"type": "text", "text": "an old answer"}})
    send({"jsonrpc": "2.0", "id": mid, "result": res})


def main():
    for line in sys.stdin:
        m = json.loads(line)
        if "method" not in m:          # an answer to one of ours
            if m.get("id") in pending:
                pending[m["id"]][1] = m.get("result")
                pending[m["id"]][0].set()
            continue
        method, p, mid = m["method"], m.get("params") or {}, m.get("id")
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": 1, "agentInfo": {"name": "fake", "title": "Fake agent", "version": "1"},
                "agentCapabilities": {"loadSession": os.environ.get("FAKE_AGENT_LOAD") == "1",
                                      "promptCapabilities": {"image": os.environ.get("FAKE_AGENT_IMAGES") == "1"}},
                "authMethods": [{"id": "fake-login", "name": "Sign in"}]}})
        elif method == "authenticate":
            signed_in[0] = True
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif method == "session/new":
            new_session(mid, p)
        elif method == "session/load":
            new_session(mid, p, p["sessionId"])
        elif method == "session/prompt":
            threading.Thread(target=prompt, args=(mid, p), daemon=True).start()
        elif method == "session/cancel":
            cancelled.add(p["sessionId"])
        elif method == "session/set_mode":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
            update(p["sessionId"], {"sessionUpdate": "current_mode_update", "currentModeId": p["modeId"]})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no"}})


if __name__ == "__main__":
    main()
