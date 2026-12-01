"""The agent working with the open project: one ACP session at a time, its conversation, and what the panel asks.

The conversation lives here, not in a page: every module's panel draws the same one, so moving from Plastico to
Characters keeps it. Pages follow it by long polling (`wait`), like the project's events: each item of the
conversation carries the sequence number of its last change, so a page asks for what changed after the last one it
saw. A new conversation starts a new `epoch`, and pages that saw an older one draw it all again.

The agent is started when the person first writes (or presses Connect), in the linked game's folder if the
project has one, else the project's; it gets Cassetto's MCP server and the ones set in the panel. It stops when the
project closes or Cassetto quits. The conversation of each project is kept in the config folder
(agent/<project id>.json), so it is there again next time; an agent that can load sessions picks it up where it was.

`/contribute` turns the panel into a contribution to Cassetto itself (cassetto.contrib): the agent is started again in
the contribution's worktree, with the contribute skill and CONTRIBUTING.md's rules instead of the project's preamble,
and a conversation of its own (agent/contrib-<id>.json). Under each of its answers the panel offers "Keep changing"
and "Open the pull request"; publishing happens here, on the person's click, never through the agent.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import threading
import time
from pathlib import Path

from plastico.files import read_json

from ... import __version__
from ...contrib import relaunch
from ...contrib import rules as contrib_rules
from ...contrib.workspace import ContribError, Workspace
from ...paths import config_dir
from ..project import _write_json
from . import attach, game_guard, registry
from .acp import Closed, Connection, RpcError

PROTOCOL = 1
KEEP_ITEMS = 400
TEXT_MAX = 60_000
MODULE_NAMES = {"plastico": "Plastico", "puzzles": "Puzzle Charts", "characters": "Characters", "assets": "Assets",
                "production": "Board", "story": "Story"}
CONTRIBUTE = re.compile(r"^/contribute(?:\s+|$)", re.I)
OWN_COMMANDS = [{"name": "contribute", "description": "Contribute a change to Cassetto: describe it, the agent makes it, "
                 "you open the pull request with one click (no git needed)"}]
CONTRIB_KICKOFF ="I'd like to contribute to Cassetto."
CONTRIB_PR_TEXT = "Open the pull request"
CONTRIB_PR_NOTE = (
    "[Cassetto: the person pressed \"Open the pull request\". Make sure every change is committed (contrib_commit) and "
    "the checks pass on the latest commit (contrib_check), then call contrib_prepare_pr: Cassetto shows them the pull "
    "request to confirm. If something fails, say what in a line or two and fix it first. Never push yourself.]")
INIT_TIMEOUT = 300.0        # npx may download the agent first

PREAMBLE = (
    "You are working inside Cassetto, a desktop suite for designing games (Plastico: the world as a 3D model of "
    "scenes and ways; Puzzle Charts: puzzle dependency charts; Characters: the cast; Assets: the game's files; Story: "
    "conversations and the game state). The person is looking at it "
    "now, and your messages show in a panel beside their work. Cassetto's MCP server (\"cassetto\") reads and "
    "changes their project: call cassetto_project first, change the project through its tools rather than its "
    "files (they see every change at once), and use cassetto_show to point them at something. "
    "{godot}While the game's editor has the game open, Cassetto says so with the person's message (a [Cassetto note: …]): "
    "then don't change the game in any way until they have closed it; ask them first, and never work around it. "
    "Keep answers short: the panel is narrow.")


# Tools agents use to find their other tools or keep their own lists: nothing for the person to see
PLUMBING = {"ToolSearch", "TodoWrite", "TodoRead"}
# what each module's tools work on, to show it
SHOWS = {"plastico": "scene", "puzzles": "chart", "characters": "character"}
_PREAMBLE_RE = re.compile(r"You are working inside Cassetto,.*?Keep answers short: the panel is narrow\.\s*", re.S)
_CONTEXT_RE = re.compile(r"\[Cassetto: [^\]\n]*\]\s*")
_NOTE_RE = re.compile(r"\[Cassetto note: [^\]]*\]\s*")


def _split_user(raw: str) -> tuple[str, str]:
    """A message of the person's as the agent tells it back (loading a conversation): what they wrote, and the
    context that went with it, without Cassetto's words to the agent."""
    raw = _NOTE_RE.sub("", _PREAMBLE_RE.sub("", raw))
    m = _CONTEXT_RE.search(raw)
    ctx = m.group(0).strip() if m else ""
    return _CONTEXT_RE.sub("", raw).strip(), ctx


def _label_of(ctx: str) -> str:
    """The context sent with a message ("[Cassetto: project "P"; looking at Puzzle Charts; act 1; states game:
    midnight; chart act1 (Act 1)]"), in the words the panel shows: "Puzzle Charts · Act 1 · Midnight · Act 1"."""
    out = []
    for b in ctx.strip()[len("[Cassetto: "):].rstrip("]").split(";"):
        b = b.strip()
        if not b or b.startswith("project "):
            continue
        if b.startswith("looking at "):
            out.append(b[len("looking at "):])
        elif b.startswith("act "):
            out.append("Act " + b[4:])
        elif b.startswith("states "):
            out += [x.split(":", 1)[-1].strip().replace("_", " ").capitalize() for x in b[7:].split(",") if x.strip()]
        else:
            m = re.match(r"^\w+ \S+ \((.+)\)$", b)
            out.append(m.group(1).strip() if m else b.split(" ", 1)[-1])
    return " · ".join(out)


def _which_tool(title: str) -> tuple[str, str]:
    """(server, tool) of an MCP tool call, from its title as agents write it: "mcp__cassetto__chart_get" (Claude),
    "cassetto: chart_get" (Claude's ACP adapter), "chart_get (cassetto MCP Server)" (Gemini)…; ("", "") if not one."""
    t = (title or "").strip()
    for pat in (r"^mcp__(.+?)__(\w+)$", r"^([\w.-]+): ?(\w+)$", r"^(\w+) \(([\w.-]+) MCP Server\)$"):
        m = re.match(pat, t, re.I)
        if m:
            a, b = m.group(1), m.group(2)
            return (b, a) if "MCP Server" in pat else (a, b)
    return "", ""


def _result_text(raw) -> str:
    """A tool's result for people: MCP's [{type: text, text}] joined, JSON laid out."""
    if isinstance(raw, list) and all(isinstance(b, dict) for b in raw):
        texts = [str(b.get("text") or "") for b in raw if b.get("type") == "text"]
        raw = "\n".join(texts) if texts else raw
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return _trim(raw, 6000)
    return _trim(raw, 6000)


def _parsed(raw):
    if isinstance(raw, list):
        raw = "\n".join(str(b.get("text") or "") for b in raw if isinstance(b, dict) and b.get("type") == "text")
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return raw if isinstance(raw, dict) else None


def _now() -> int:
    return int(time.time() * 1000)


def _text_of(block) -> str:
    """The text of an ACP content block, or a short stand-in for what isn't text."""
    if not isinstance(block, dict):
        return ""
    t = block.get("type")
    if t == "text":
        return str(block.get("text") or "")
    if t == "resource_link":
        return f"[{block.get('name') or block.get('uri') or 'link'}]"
    if t == "resource":
        r = block.get("resource") or {}
        return str(r.get("text") or f"[{r.get('uri') or 'resource'}]")
    if t in ("image", "audio"):
        return f"[{t}]"
    return ""


def _trim(v, n=8000):
    """A value cut to a size the panel can carry."""
    if v is None:
        return None
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=1)
    return s if len(s) <= n else s[:n] + f"\n… ({len(s) - n} more characters)"


def _tool_content(lst) -> list[dict]:
    out = []
    for c in lst or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "content":
            t = _text_of(c.get("content"))
            if t:
                out.append({"type": "text", "text": _trim(t)})
        elif c.get("type") == "diff":
            out.append({"type": "diff", "path": str(c.get("path") or ""), "old": _trim(c.get("oldText"), 20000),
                        "new": _trim(c.get("newText"), 20000)})
        elif c.get("type") == "terminal":
            out.append({"type": "terminal", "id": str(c.get("terminalId") or "")})
    return out


class AgentHost:
    def __init__(self, core, port_fn):
        self.core = core
        self.port_fn = port_fn
        self._cond = threading.Condition(threading.RLock())
        self.seq = 0
        self.epoch = secrets.token_hex(4)
        self.screen = None                  # core.screenshot.Screen, set by the server: may the agent see the window
        self.items: list[dict] = []
        self._by_id: dict[str, dict] = {}
        self._tool_items: dict[str, dict] = {}
        self._perm_rpc: dict[str, tuple] = {}     # permission item id -> (connection, request id)
        self.conn: Connection | None = None
        self.status = "off"          # off | starting | ready | busy | auth | error
        self.error = ""
        self.agent: dict | None = None
        self.agent_info: dict = {}
        self.caps: dict = {}
        self.session_id = ""
        self.cwd = ""
        self.modes: dict | None = None
        self.config_options: list = []
        self.commands: list = []
        self.auth_methods: list = []
        self.title = ""
        self.usage: dict | None = None
        self.mcp: list[str] = []
        self.project_id = ""
        self._queued: list[tuple[str, bool, str, list]] = []   # messages written before the agent was ready
        self._attached: set[str] = set()   # files attached in this conversation: the panel may show them (pictures)
        self._fresh = True            # the next prompt is the session's first: it gets the preamble
        self._last_msg: dict[str, str] = {}   # update kind -> the id of the item its chunks go to
        self._chosen_cache: tuple = (None, None)
        self._auto_for = None          # the project the agent was started for by itself (once)
        self._raw_user: dict[str, str] = {}   # replayed messages as the agent tells them (see _split_user)
        self._tools_by_name: dict = {}
        self._loading = False
        self.ws = Workspace()             # contributions to Cassetto (cassetto.contrib)
        self.contrib: dict | None = None  # the contribution on: {id, branch, worktree, pr, scope}
        self._notes: list[str] = []       # what Cassetto tells the agent with the next message (a click it can't see)
        self._held_told = ""                 # the game's editor holds it: the panel said so once (its words)

    # --- what the panel reads ---
    def _bump(self, item: dict | None = None) -> None:
        self.seq += 1
        if item is not None:
            item["seq"] = self.seq
        self._cond.notify_all()

    def _chosen(self) -> dict | None:
        """The agent picked in the settings (what the panel names before it is started)."""
        try:
            f = registry.path()
            stamp = f.stat().st_mtime if f.exists() else 0
        except OSError:
            stamp = 0
        if self._chosen_cache[0] != stamp:
            st = registry.load()
            a = registry.find(st["agent"], st) if st["agent"] else None
            self._chosen_cache = (stamp, {"id": a["id"], "name": a["name"], "how": ""} if a else None)
        return self._chosen_cache[1]

    def meta(self) -> dict:
        return {"status": self.status, "error": self.error, "agent": self.agent or self._chosen(), "agent_info": self.agent_info,
                "session": self.session_id, "cwd": self.cwd, "modes": self.modes, "config": self.config_options,
                "commands": self.commands, "auth": self.auth_methods, "title": self.title, "usage": self.usage,
                "mcp": self.mcp, "queued": len(self._queued), "project": self.project_id,
                "can_load": bool((self.caps or {}).get("loadSession")),
                "contrib": {k: self.contrib.get(k, "") for k in ("id", "branch", "pr", "scope")} if self.contrib else None,
                "trying": relaunch.trying(),
                "own_commands": OWN_COMMANDS}

    def wait(self, after: int, epoch: str, timeout: float) -> dict:
        self._follow_project()
        deadline = time.monotonic() + timeout
        with self._cond:
            while self.seq <= after and epoch == self.epoch:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._cond.wait(left)
            reset = epoch != self.epoch
            items = self.items if reset else [i for i in self.items if i.get("seq", 0) > after]
            return {"seq": self.seq, "epoch": self.epoch, "reset": reset, "meta": self.meta(),
                    "items": json.loads(json.dumps(items))}

    # --- items ---
    def _add(self, item_type: str, **fields) -> dict:
        it = {"id": "i" + secrets.token_hex(5), "type": item_type, "time": _now(), **fields}
        self.items.append(it)
        self._by_id[it["id"]] = it
        if len(self.items) > KEEP_ITEMS:
            for old in self.items[: len(self.items) - KEEP_ITEMS]:
                self._by_id.pop(old["id"], None)
            self.items = self.items[-KEEP_ITEMS:]
        self._bump(it)
        return it

    def _notice(self, text: str, level: str = "info") -> None:
        self._add("notice", level=level, text=text)

    def _clear(self) -> None:
        self.items, self._by_id, self._tool_items, self._last_msg, self._raw_user = [], {}, {}, {}, {}
        self.epoch = secrets.token_hex(4)
        self._bump()

    # --- the project ---
    def _store(self, key: str) -> Path:
        return config_dir() / "agent" / f"{key}.json"

    def _key(self) -> str:
        """Whose conversation is on: the project's, or the contribution's."""
        return f"contrib-{self.contrib['id']}" if self.contrib else self.project_id

    def _load_conversation(self, key: str) -> None:
        self._clear()
        saved = self._read_store(key) if key else {}
        for it in saved.get("items") or []:
            if isinstance(it, dict) and it.get("type") in ("user", "agent", "thought", "tool", "plan", "notice", "contrib",
                                                            "publish", "try"):
                it = {**it}
                if it["type"] == "publish" and it.get("state") in ("pending", "publishing"):
                    it["state"] = "expired"
                if it["type"] == "try" and it.get("state") in ("offer", "preparing", "restarting"):
                    it["state"] = "done" if it["state"] == "restarting" else "expired"
                if it["type"] == "contrib" and it.get("stage") != "ready":
                    continue
                self.items.append(it)
                self._by_id[it["id"]] = it
                for fl in it.get("files") or [] if it["type"] == "user" else []:
                    if isinstance(fl, dict) and fl.get("path"):
                        self._attached.add(str(fl["path"]))
        self.title = saved.get("title", "")
        self._bump()

    def _follow_project(self) -> None:
        """When the project changes: stop the agent and show that project's own conversation."""
        p = self.core.project
        pid = p.id if p else ""
        if pid == self.project_id:
            return
        with self._cond:
            if pid == self.project_id:
                return
            if self.contrib:
                self.save()
            self.disconnect(quiet=True)
            self.project_id, self.contrib, self._notes = pid, None, []
            if relaunch.TRYING.get("contrib") and self._same_project(relaunch.TRYING.get("project", "")):
                self._mark_on(relaunch.TRYING["contrib"])      # this is the contribution's version being tried
            if not self._resume_contrib():
                self._load_conversation(pid)
            self._arrive()

    # --- which contribution is on, per project: a restart (or coming back to the project) goes back to it ---
    def _on_path(self) -> Path:
        return config_dir() / "agent" / "contrib-on.json"

    def _contribs_on(self) -> dict[str, str]:
        try:
            d = json.loads(self._on_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        on = d.get("projects") if isinstance(d, dict) else None
        return {k: v for k, v in on.items() if isinstance(k, str) and isinstance(v, str) and v} if isinstance(on, dict) else {}

    def _mark_on(self, cid: str) -> None:
        """Remembers (or, with "", forgets) the contribution on in this project's panel."""
        if not self.project_id:
            return
        on = self._contribs_on()
        if on.get(self.project_id, "") == cid:
            return
        if cid:
            on[self.project_id] = cid
        else:
            on.pop(self.project_id, None)
        try:
            _write_json(self._on_path(), {"format": "cassetto.contrib-on", "version": 1, "projects": on})
        except OSError:
            pass

    def _resume_contrib(self) -> bool:
        """The project's panel had a contribution on: show its conversation again (the agent, when it starts, works
        in its worktree and loads its session). False if there was none; one that is gone is said, then forgotten."""
        cid = self._contribs_on().get(self.project_id, "") if self.project_id else ""
        if not cid:
            return False
        try:
            c = self.ws.get(cid)
        except (ContribError, OSError, ValueError):
            c = None
        if c is None or c.get("status") == "closed" or not c.get("worktree") or not Path(c["worktree"]).is_dir():
            self._mark_on("")
            self._load_conversation(self.project_id)
            what = f"on {c['branch']}" if c and c.get("branch") else cid
            self._notice(f"The contribution {what} isn't there any more (closed, or its copy of the code was removed), "
                         "so this is the project's conversation. /contribute starts a new one.", "warn")
            return True
        self.contrib = {k: c.get(k, "") for k in ("id", "branch", "worktree", "pr", "scope")}
        self._load_conversation(self._key())
        self._add("contrib", stage="ready", resumed=True, branch=c["branch"], worktree=c["worktree"],
                  text=f"Back to your contribution on {c['branch']}, where you left it. Leave goes back to the "
                       "project's conversation. Nothing reaches GitHub until you press Open the pull request and confirm.")
        return True

    def _read_store(self, pid: str) -> dict:
        try:
            d = read_json(self._store(pid))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self) -> None:
        with self._cond:
            key = self._key()
            if not key:
                return
            keep = [i for i in self.items if i["type"] != "permission"][-KEEP_ITEMS:]
            data = {"format": "cassetto.conversation", "version": 1, "agent": (self.agent or {}).get("id", ""),
                    "session": self.session_id, "cwd": self.cwd, "title": self.title, "saved": _now(), "items": keep}
        try:
            _write_json(self._store(key), data)
        except OSError:
            pass

    def project_closing(self) -> None:
        self.save()
        self.disconnect(quiet=True)

    # --- starting ---
    def connect(self, agent_id: str = "", auto: bool = False) -> None:
        """Starts the agent. `auto`: the panel is on screen and an agent was picked before: start it so it is ready
        (once per project while Cassetto runs; never after it stopped or failed)."""
        self._follow_project()
        if self.core.project is None:
            raise ValueError("Open a project first.")
        settings = registry.load()
        if auto:
            with self._cond:
                if self.status != "off" or self._auto_for == self.project_id or not settings["agent"]:
                    return
                self._auto_for = self.project_id
        agent_id = agent_id or settings["agent"] or next((a["id"] for a in registry.agents(settings) if a["ready"]), "")
        if not agent_id:
            raise ValueError("No agent can start on this computer yet: install one (the panel's settings list them).")
        a = registry.find(agent_id, settings)
        if a is None:
            raise ValueError(f"Cassetto doesn't know the agent {agent_id}.")
        with self._cond:
            if self.status in ("starting", "ready", "busy", "auth") and self.agent and self.agent["id"] == agent_id:
                return
            self.disconnect(quiet=True, keep_queue=True)
            if settings["agent"] != agent_id:
                registry.save({**settings, "agent": agent_id})
            how = registry.launch(a)
            self.agent = {"id": a["id"], "name": a["name"], "how": how["how"]}
            if not how["argv"]:
                self.status, self.error = "error", how["how"]
                self._bump()
                return
            self.status, self.error = "starting", ""
            self._bump()
        threading.Thread(target=self._start, args=(how, settings), name="acp-start", daemon=True).start()

    def _start(self, how: dict, settings: dict) -> None:
        p = self.core.project
        if p is None:
            return
        g = (self.core.optional("world.catalog") or {}).get("godot", "")
        cwd = g if g and Path(g).is_dir() else str(p.path)
        env = {"PATH": registry.env_path(), **how["env"]}
        if self.contrib:
            cwd = self.contrib["worktree"]
            env.update(self.ws.agent_env())     # no GitHub credentials: only the person's click publishes
        holder: dict = {}
        try:
            conn = Connection(how["argv"], cwd, env,
                              on_notify=lambda m, prm: self._on_notify(holder.get("c"), m, prm),
                              on_request=lambda mid, m, prm: self._on_request(holder.get("c"), mid, m, prm),
                              on_exit=lambda code: self._on_exit(holder.get("c"), code))
        except OSError as e:
            self._fail(f"Couldn't start {self.agent['name']}: {e}")
            return
        holder["c"] = conn
        with self._cond:
            if self.status != "starting" or self.conn is not None:     # disconnected meanwhile
                threading.Thread(target=conn.close, daemon=True).start()
                return
            self.conn, self.cwd = conn, cwd
        try:
            init = conn.request("initialize", {
                "protocolVersion": PROTOCOL,
                "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
                "clientInfo": {"name": "cassetto", "title": "Cassetto", "version": __version__}}, timeout=INIT_TIMEOUT)
            if init.get("protocolVersion") != PROTOCOL:
                raise RpcError(-32600, f"{self.agent['name']} speaks ACP version {init.get('protocolVersion')}; "
                                       f"Cassetto speaks version {PROTOCOL}.")
            with self._cond:
                self.caps = init.get("agentCapabilities") or {}
                self.agent_info = init.get("agentInfo") or {}
                self.auth_methods = [m for m in init.get("authMethods") or [] if isinstance(m, dict) and m.get("id")]
            self._open_session(settings)
        except RpcError as e:
            if e.code == -32000:
                with self._cond:
                    self.status, self.error = "auth", str(e) or "The agent needs you to sign in."
                    self._bump()
                return
            self._fail(self._why(e))

    def _why(self, e: Exception) -> str:
        tail = [l for l in list(self.conn.log)[-6:] if l.strip()] if self.conn else []
        return str(e) + (("\n" + "\n".join(tail)) if tail and isinstance(e, Closed) else "")

    def _open_session(self, settings: dict | None = None) -> None:
        settings = settings or registry.load()
        conn = self.conn
        if conn is None:
            return
        servers, skipped = registry.mcp_servers(settings, self.port_fn())
        with self._cond:
            self.mcp = [s["name"] for s in servers]
        for s in skipped:
            self._notice(f"Not connected: {s}.", "warn")
        saved = self._read_store(self._key())
        res = None
        if saved.get("session") and saved.get("agent") == (self.agent or {}).get("id") and (self.caps or {}).get("loadSession"):
            with self._cond:
                self._clear()           # the agent tells the conversation again as it loads it
                self._loading = True
            try:
                res = conn.request("session/load", {"sessionId": saved["session"], "cwd": self.cwd, "mcpServers": servers})
                sid = saved["session"]
            except RpcError as e:
                if e.code == -32000:
                    raise
                res = None
            finally:
                self._loading = False
        if res is None:
            res = conn.request("session/new", {"cwd": self.cwd, "mcpServers": servers})
            sid = str(res.get("sessionId") or "")
            if not sid:
                raise RpcError(-32603, "The agent gave no session.")
            with self._cond:
                if self.items and saved.get("session"):
                    self._notice(f"A new conversation with {self.agent['name']}: it doesn't remember the one above.")
        with self._cond:
            if self.conn is not conn:
                return
            self.session_id = sid
            self.modes = res.get("modes") if isinstance(res.get("modes"), dict) else None
            self.config_options = res.get("configOptions") if isinstance(res.get("configOptions"), list) else []
            self.status, self.error, self._fresh = "ready", "", res is not None and "sessionId" in res
            self._bump()
        self.save()
        self._drain()

    def authenticate(self, method_id: str) -> None:
        conn = self.conn
        if conn is None or self.status != "auth":
            raise ValueError("The agent isn't waiting for a sign-in.")
        with self._cond:
            self.status, self.error = "starting", ""
            self._bump()

        def run():
            try:
                conn.request("authenticate", {"methodId": method_id}, timeout=600)
                self._open_session()
            except RpcError as e:
                with self._cond:
                    self.status, self.error = ("auth", str(e)) if e.code == -32000 else ("error", self._why(e))
                    self._bump()
        threading.Thread(target=run, daemon=True).start()

    def _fail(self, why: str) -> None:
        with self._cond:
            self.status, self.error = "error", why
            conn, self.conn = self.conn, None
            self._bump()
        if conn:
            threading.Thread(target=conn.close, daemon=True).start()

    def disconnect(self, quiet: bool = False, keep_queue: bool = False) -> None:
        with self._cond:
            conn, self.conn = self.conn, None
            for iid in list(self._perm_rpc):
                self._settle_permission(iid, None)
            self.status, self.error, self.session_id = "off", "", ""
            self.modes, self.config_options, self.commands, self.auth_methods, self.usage = None, [], [], [], None
            if not keep_queue:
                self._queued = []
            self._bump()
        if conn:
            threading.Thread(target=conn.close, daemon=True).start()

    def _on_exit(self, c, code) -> None:
        with self._cond:
            if c is None or c is not self.conn:
                return          # one we stopped
            log = [l for l in list(c.log)[-8:] if l.strip()]
            self.conn = None
            for iid in list(self._perm_rpc):
                self._settle_permission(iid, None)
            self.status = "error"
            self.error = f"{(self.agent or {}).get('name', 'The agent')} stopped" + (f" (exit code {code})" if code else "") + \
                (":\n" + "\n".join(log) if log else ".")
            self._bump()
        self.save()

    # --- talking ---
    def context_text(self) -> str:
        p = self.core.project
        if p is None:
            return ""
        s = self.core.on_screen or {}
        names = MODULE_NAMES
        bits = [f"project \"{p.name}\""]
        if s.get("module"):
            bits.append(f"looking at {names.get(s['module'], s['module'])}")
        if s.get("act") and s["act"] != "all":
            bits.append(f"act {s['act']}")
        if s.get("states"):
            bits.append("states " + ", ".join(f"{g}: {st}" for g, st in s["states"].items() if st))
        sel = s.get("selected") or {}
        for k in ("scene", "chart", "step", "character", "conversation"):
            if sel.get(k):
                bits.append(f"{k} {sel[k]}" + (f" ({sel.get(k + '_name')})" if sel.get(k + "_name") else ""))
        if getattr(getattr(self, "screen", None), "shared", False):
            bits.append("they let you see Cassetto's window: cassetto_screenshot takes a picture of it when you need one")
        return "[Cassetto: " + "; ".join(bits) + "]"

    def context_label(self) -> str:
        """What went with a message, for the person: "Puzzle Charts · Act 1 · Midnight · Act 1 (chart)"."""
        s = self.core.on_screen or {}
        names = MODULE_NAMES
        bits = [names.get(s.get("module") or "", s.get("module") or "")]
        if s.get("act") and s["act"] != "all":
            bits.append(f"Act {s['act']}")
        bits += [str(st).replace("_", " ").capitalize() for st in (s.get("states") or {}).values() if st]
        sel = s.get("selected") or {}
        for k in ("scene", "chart", "character", "conversation"):
            if sel.get(k):
                bits.append(str(sel.get(k + "_name") or sel[k]).strip())
        return " · ".join(b for b in bits if b)

    def describe_files(self, paths) -> list[dict]:
        """Files picked to go with the next message (the system's dialog gives their paths), checked and described;
        the panel may then show them (a picture's thumbnail)."""
        files = attach.describe(paths)
        with self._cond:
            self._attached.update(f["path"] for f in files)
        return files

    def upload_file(self, name: str, data: bytes) -> dict:
        """A file dropped on the panel or pasted (it comes without its path): kept in the cache, then described."""
        f = attach.save_upload(name, data)
        with self._cond:
            self._attached.add(f["path"])
        return f

    def screen_shown(self, name: str, data: bytes, label: str) -> dict:
        """The agent took a picture of Cassetto's window (cassetto_screenshot): kept with the attachments, and shown
        in the panel where it happened, so the person sees what the agent saw."""
        f = attach.save_upload(name, data)
        with self._cond:
            self._attached.add(f["path"])
            self._add("screen", path=f["path"], name=f["name"], label=label)
        self.save()
        return f

    def attached_path(self, path: str) -> Path | None:
        """A file attached in this conversation, for the panel to show; None for any other path."""
        with self._cond:
            ok = path in self._attached
        p = Path(path)
        return p if ok and p.is_file() else None

    def prompt(self, text: str, context: bool = True, files=None) -> None:
        text = str(text or "").strip()[:TEXT_MAX]
        files = attach.describe(files) if files else []
        if not text and not files:
            raise ValueError("Nothing to send.")
        self._follow_project()
        if CONTRIBUTE.match(text) and not files:
            return self.contribute(CONTRIBUTE.sub("", text, count=1).strip())
        with self._cond:
            self._attached.update(f["path"] for f in files)
            ctx = self.context_text() if context and not self.contrib else ""
            extra = {"files": [{k: f[k] for k in ("path", "name", "size", "kind")} for f in files]} if files else {}
            self._add("user", text=text, context=ctx, label=self.context_label() if ctx else "", **extra)
            if self.status == "busy" or self.status in ("starting", "auth"):
                self._queued.append((text, context, ctx, files))
                self._bump()
                return
            if self.status in ("off", "error") or self.conn is None:
                self._queued.append((text, context, ctx, files))
                self._bump()
                start = True
            else:
                start = False
        if start:
            try:
                self.connect()
            except ValueError as e:
                with self._cond:
                    self._queued = []
                    self.status, self.error = "error", str(e)
                    self._bump()
            return
        self._send(text, ctx, files)

    def _drain(self) -> None:
        with self._cond:
            if self.status != "ready" or not self._queued:
                return
            text, _ctx_on, ctx, files = self._queued.pop(0)
        self._send(text, ctx, files)

    def _send(self, text: str, ctx: str, files: list | None = None) -> None:
        with self._cond:
            conn = self.conn
            if conn is None or not self.session_id:
                return
            blocks = []
            if self._fresh:
                if self.contrib:
                    blocks.append({"type": "text", "text": self._contrib_preamble()})
                else:
                    g = (self.core.optional("world.catalog") or {}).get("godot", "")
                    blocks.append({"type": "text", "text": PREAMBLE.format(
                        godot=f"The project is linked to the game in {g} (your working folder). " if g else "")})
                self._fresh = False
            for note in self._notes:
                blocks.append({"type": "text", "text": note})
            self._notes = []
            why, _game = self._game_held()
            if why and not self.contrib:     # the game's editor has it: ask before changing it (every message, eye or not)
                blocks.append({"type": "text", "text": game_guard.message_note(why)})
                if self._held_told != why:
                    self._held_told = why
                    self._notice(f"{why}. The agent was told not to change the game until you close it, and to ask you first.", "warn")
            elif not why:
                self._held_told = ""
            if ctx:
                blocks.append({"type": "text", "text": ctx})
            if text:
                blocks.append({"type": "text", "text": text})
            blocks += attach.blocks(files or [], self.caps)
            self.status = "busy"
            self._last_msg = {}
            self._bump()
            sid = self.session_id

        def done(res, err):
            with self._cond:
                if self.session_id != sid:
                    return
                if err is not None:
                    if not isinstance(err, Closed):
                        self._notice(f"The agent couldn't answer: {err}", "error")
                elif (res or {}).get("stopReason") not in (None, "end_turn"):
                    why = {"cancelled": "Stopped.", "max_tokens": "The agent ran out of room for its answer.",
                           "max_turn_requests": "The agent stopped: it took too many steps for one message.",
                           "refusal": "The agent declined to go on."}.get(res["stopReason"], f"Stopped ({res['stopReason']}).")
                    self._notice(why, "info" if res["stopReason"] == "cancelled" else "warn")
                for it in self._tool_items.values():
                    if it.get("status") in ("pending", "in_progress"):
                        it["status"] = "cancelled" if (res or {}).get("stopReason") == "cancelled" else "completed"
                        self._bump(it)
                if self.conn is not None and self.status == "busy":
                    self.status = "ready"
                self._bump()
            self.save()
            self._drain()
        conn.call("session/prompt", {"sessionId": sid, "prompt": blocks}, done)

    def cancel(self) -> None:
        with self._cond:
            self._queued = []
            for iid in list(self._perm_rpc):
                self._settle_permission(iid, None)
            conn, sid = self.conn, self.session_id
            self._bump()
        if conn and sid:
            try:
                conn.notify("session/cancel", {"sessionId": sid})
            except Closed:
                pass

    def new_conversation(self) -> None:
        self.cancel()
        with self._cond:
            self._clear()
            self.title = ""
            self.usage = None
            conn = self.conn
            if conn is not None and self.status in ("ready", "busy"):
                self.status = "starting"
                self._bump()
            else:
                conn = None
        try:
            self._store(self._key()).unlink(missing_ok=True) if self._key() else None
        except OSError:
            pass
        if conn is not None:
            def run():
                try:
                    servers, _ = registry.mcp_servers(registry.load(), self.port_fn())
                    res = conn.request("session/new", {"cwd": self.cwd, "mcpServers": servers})
                    with self._cond:
                        if self.conn is not conn:      # disconnected (or another agent) meanwhile
                            return
                        self.session_id = str(res.get("sessionId") or "")
                        self.modes = res.get("modes") if isinstance(res.get("modes"), dict) else self.modes
                        self.config_options = res.get("configOptions") if isinstance(res.get("configOptions"), list) else []
                        self.status, self._fresh = "ready", True
                        self._bump()
                except RpcError as e:
                    if self.conn is conn:
                        self._fail(self._why(e))
            threading.Thread(target=run, daemon=True).start()

    def set_mode(self, mode_id: str) -> None:
        conn, sid = self.conn, self.session_id
        if conn is None or not sid or not self.modes:
            raise ValueError("The agent has no modes to pick from.")
        if not any(m.get("id") == mode_id for m in self.modes.get("availableModes") or []):
            raise ValueError(f"The agent has no mode {mode_id}.")
        conn.request("session/set_mode", {"sessionId": sid, "modeId": mode_id}, timeout=30)
        with self._cond:
            self.modes = {**self.modes, "currentModeId": mode_id}
            self._bump()

    def set_config(self, config_id: str, value) -> None:
        conn, sid = self.conn, self.session_id
        if conn is None or not sid:
            raise ValueError("The agent isn't connected.")
        res = conn.request("session/set_config_option", {"sessionId": sid, "configId": config_id, "value": value}, timeout=30)
        with self._cond:
            if isinstance(res.get("configOptions"), list):
                self.config_options = res["configOptions"]
            self._bump()

    # --- contributing to Cassetto (/contribute) ---
    def _contrib_preamble(self) -> str:
        c = self.ws.get(self.contrib["id"])
        try:
            return contrib_rules.preamble(Path(c["worktree"]), c, self.ws.upstream)
        except (OSError, ValueError) as e:
            return (f"You are helping someone contribute to Cassetto in {c['worktree']} (branch {c['branch']}), but its "
                    f"contribution rules couldn't be read ({e}): tell the person, and change nothing.")

    def _contrib_item(self, *stages: str) -> dict | None:
        """The latest contribution item still getting ready (in one of `stages`, if given)."""
        stages = stages or ("checking", "preparing", "login", "missing", "error")
        return next((i for i in reversed(self.items) if i["type"] == "contrib" and i.get("stage") in stages), None)

    def _contrib_say(self, it: dict, **fields) -> None:
        with self._cond:
            it.update(fields)
            self._bump(it)

    def contribute(self, request: str = "") -> None:
        """/contribute [what to change]: checks git and gh (and the sign-in), makes the fork and the workspace, and
        starts the agent again in the contribution's worktree. Slow steps run in the background, told in the panel."""
        if self.core.project is None:
            raise ValueError("Open a project first: the agent panel works inside one.")
        with self._cond:
            if self._contrib_item("checking", "preparing") is not None:
                raise ValueError("The contribution is getting ready: wait a moment.")
            for old in self.items:              # an earlier attempt that stopped (a sign-in, a missing program)
                if old["type"] == "contrib" and old.get("stage") in ("login", "missing", "error"):
                    old["stage"] = "gone"
                    self._bump(old)
            self._add("user", text=("/contribute " + request).strip(), context="", label="")
            it = self._add("contrib", stage="checking", text="Checking git and the GitHub CLI…", request=request[:TEXT_MAX])
        threading.Thread(target=self._contrib_setup, args=(it,), daemon=True, name="contrib-setup").start()

    def _contrib_setup(self, it: dict, new: bool = False) -> None:
        try:
            doc = self.ws.doctor()
            missing = [p for p in doc["problems"] if p["what"] in ("git", "gh")]
            if missing:
                self._contrib_say(it, stage="missing", text="To contribute, this computer needs:", problems=missing)
                return
            if not doc["signed_in"]:
                self._contrib_say(it, stage="login", text="Sign in to GitHub: your contribution goes out with your account.")
                return
            self._contrib_say(it, stage="preparing", text=f"Signed in as {doc['login']}. Getting the workspace ready…")
            self.ws.prepare(say=lambda t: self._contrib_say(it, text=t))
            c = None if new else self.ws.latest_open()
            resumed = c is not None
            c = c or self.ws.new()
        except (ContribError, OSError) as e:
            self._contrib_say(it, stage="error", text=str(e))
            return
        self._contrib_enter(c, it.get("request", ""), resumed)

    def _contrib_enter(self, c: dict, request: str, resumed: bool) -> None:
        with self._cond:
            self.save()                 # the conversation on now (the project's, or another contribution's)
            self.disconnect(quiet=True)
            self.contrib = {k: c.get(k, "") for k in ("id", "branch", "worktree", "pr", "scope")}
            self._notes = []
            self._mark_on(c["id"])
            self._load_conversation(self._key())
            self._add("contrib", stage="ready", resumed=resumed, branch=c["branch"], worktree=c["worktree"],
                      text=(f"Back to your contribution on {c['branch']}." if resumed else
                            "A new contribution to Cassetto, on its own copy of the code.")
                      + " Nothing reaches GitHub until you press Open the pull request and confirm.")
            first = request or ("" if resumed else CONTRIB_KICKOFF)
            if first:
                self._add("user", text=first, context="", label="")
                self._queued = [(first, False, "", [])]
            self._bump()
        try:
            self.connect()
        except ValueError as e:
            with self._cond:
                self._queued = []
                self.status, self.error = "error", str(e)
                self._bump()

    def contrib_login(self) -> dict:
        it = self._contrib_item("login")
        if it is None:
            raise ValueError("GitHub isn't waiting for a sign-in.")
        try:
            r = self.ws.login_start()
        except ContribError as e:
            self._contrib_say(it, stage="error", text=str(e))
            return {}
        self._contrib_say(it, code=r.get("code", ""), url=r.get("url", ""),
                          text="Type this code on the GitHub page that opened (or open the link), then come back here."
                          if r.get("code") else "GitHub didn't give a code: " + " ".join(r.get("log") or []))

        def wait():
            for _ in range(450):                    # 15 minutes, as long as gh's own code lasts
                st = self.ws.login_state()
                if st == "done":
                    self._contrib_say(it, stage="checking", code="", text="Signed in. Checking again…")
                    return self._contrib_setup(it)
                if st == "failed":
                    self._contrib_say(it, stage="login", code="", text="The sign-in didn't finish: try again.")
                    return
                time.sleep(2)
            self._contrib_say(it, stage="login", code="", text="The code expired: sign in again.")
        threading.Thread(target=wait, daemon=True, name="contrib-login").start()
        return r

    def contrib_retry(self) -> None:
        it = self._contrib_item("login", "missing", "error")
        if it is None:
            raise ValueError("Nothing to try again: write /contribute.")
        self._contrib_say(it, stage="checking", text="Checking again…")
        threading.Thread(target=self._contrib_setup, args=(it,), daemon=True).start()

    def contrib_new(self) -> None:
        """Starts another contribution beside the one on (which stays, with its branch and conversation)."""
        if not self.contrib:
            raise ValueError("No contribution is on: write /contribute.")
        with self._cond:
            it = self._add("contrib", stage="preparing", text="Starting a new contribution…", request="")
        threading.Thread(target=self._contrib_setup, args=(it, True), daemon=True).start()

    def contrib_leave(self) -> None:
        """Back to the project's own conversation (the contribution waits: /contribute takes it up again)."""
        with self._cond:
            if not self.contrib:
                return
            self.save()
            self.disconnect(quiet=True)
            self._mark_on("")
            self.contrib, self._notes = None, []
            self._load_conversation(self._key())

    def contrib_changed(self) -> None:
        """A tool renamed the branch or committed: the panel shows it."""
        with self._cond:
            if self.contrib:
                try:
                    c = self.ws.get(self.contrib["id"])
                    self.contrib = {k: c.get(k, "") for k in ("id", "branch", "worktree", "pr", "scope")}
                except ContribError:
                    pass
            self._bump()

    def contrib_pr(self) -> None:
        """The panel's Open the pull request: the agent gets it ready, Cassetto shows it, the person confirms."""
        if not self.contrib:
            raise ValueError("No contribution is on.")
        with self._cond:
            self._notes.append(CONTRIB_PR_NOTE)
        self.prompt(CONTRIB_PR_TEXT, context=False)

    def contrib_confirm(self, preview: dict) -> None:
        """contrib_prepare_pr's answer: what the person confirms (older ones can't be confirmed any more)."""
        with self._cond:
            for i in self.items:
                if i["type"] == "publish" and i.get("state") == "pending":
                    i["state"] = "expired"
                    self._bump(i)
            self._add("publish", state="pending", url="", error="", cid=preview["id"], **{k: preview[k] for k in (
                "token", "repo", "base", "branch", "fork", "title", "body", "commits", "files", "stat", "behind",
                "protected", "checks", "update")})

    def _publish_item(self, item_id: str) -> dict:
        it = self._by_id.get(item_id)
        if it is None or it.get("type") != "publish" or it.get("state") != "pending":
            raise ValueError("That pull request was answered already, or a newer one was prepared.")
        if not self.contrib or it.get("cid") != self.contrib["id"]:
            raise ValueError("That pull request belongs to another contribution.")
        return it

    def contrib_publish(self, item_id: str, draft: bool = False) -> None:
        """The person's yes: push to their fork and open (or update) the pull request, in the background."""
        with self._cond:
            it = self._publish_item(item_id)
            it["state"] = "publishing"
            self._bump(it)

        def run():
            try:
                r = self.ws.publish(it["cid"], it["token"], draft=draft)
            except (ContribError, OSError) as e:
                with self._cond:
                    it.update(state="failed", error=str(e))
                    self._bump(it)
                    self._notes.append(f"[Cassetto: publishing the pull request failed: {e}]")
                return
            with self._cond:
                if self.contrib and self.contrib["id"] == it["cid"]:     # the strip's link and the item, together
                    self.contrib["pr"] = r["url"]
                it.update(state="done", url=r["url"], opened=r["opened"], draft=draft, token="")
                self._bump(it)
                self._notes.append(f"[Cassetto: the person confirmed. The branch is pushed and the pull request is "
                                   f"{'open' if r['opened'] else 'updated'}: {r['url']}. Later commits update it when "
                                   "they press the button again.]")
            self.save()
        threading.Thread(target=run, daemon=True, name="contrib-publish").start()

    def contrib_decline(self, item_id: str) -> None:
        with self._cond:
            it = self._publish_item(item_id)
            it.update(state="declined", token="")
            self._bump(it)
            self._notes.append("[Cassetto: the person pressed Not yet on the pull request: nothing was pushed. Ask "
                               "what they would like to change.]")

    # --- trying the contribution's version in Cassetto itself (cassetto.contrib.relaunch) ---
    def contrib_offer_try(self, dirty: bool, formats: list[str]) -> dict:
        """contrib_try's answer: the panel shows Restart on this version (older offers can't be taken any more)."""
        if not self.contrib:
            raise ContribError("No contribution is on.")
        with self._cond:
            for i in self.items:
                if i["type"] == "try" and i.get("state") == "offer":
                    i["state"] = "expired"
                    self._bump(i)
            return self._add("try", state="offer", cid=self.contrib["id"], branch=self.contrib["branch"], dirty=dirty,
                             formats=formats, trying=bool(relaunch.TRYING), text="")

    def _try_item(self, item_id: str) -> dict:
        it = self._by_id.get(item_id)
        if it is None or it.get("type") != "try" or it.get("state") != "offer":
            raise ValueError("That offer to try the contribution isn't open any more: ask the agent again.")
        if not self.contrib or it.get("cid") != self.contrib["id"]:
            raise ValueError("That offer is for another contribution.")
        return it

    def contrib_try_decline(self, item_id: str) -> None:
        with self._cond:
            it = self._try_item(item_id)
            it["state"] = "declined"
            self._bump(it)
            self._notes.append("[Cassetto: the person pressed Not now on trying the contribution's version.]")

    def contrib_try(self, item_id: str) -> None:
        """The person's click on Restart on this version: the worktree's environment is made, then Cassetto closes
        and the launcher starts the contribution's version (and the normal one again if that doesn't start)."""
        if self.core.project is None:
            raise ValueError("Open a project first.")
        with self._cond:
            it = self._try_item(item_id)
            uv_exe = relaunch.uv()
            if not uv_exe:
                it.update(state="error", text="Trying a contribution's version needs uv, the program that runs "
                          "Cassetto from its code: install it (https://docs.astral.sh/uv/), then ask again.")
                self._bump(it)
                return
            it.update(state="preparing", text="Getting the contribution's version ready (uv sync)…")
            self._bump(it)
        threading.Thread(target=self._try_go, args=(it, uv_exe), daemon=True, name="contrib-try").start()

    def _try_go(self, it: dict, uv_exe: str) -> None:
        wrote = False
        try:
            c, wt = relaunch.worktree_of(self.ws, it["cid"])
            desktop = relaunch.has_desktop()
            p = subprocess.run(relaunch.sync_argv(uv_exe, wt, desktop), cwd=str(wt), env=relaunch.clean_env(),
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=relaunch.SYNC_TIMEOUT,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if p.returncode != 0:
                tail = [l for l in (p.stderr or p.stdout or "").splitlines() if l.strip()][-6:]
                raise ContribError("The contribution's version couldn't be made ready (uv sync):\n" + "\n".join(tail))
            dirty = bool(self.ws.git("status", "--porcelain", cwd=wt).strip())
            project = str(self.core.project.path) if self.core.project else ""
            if not project:
                raise ContribError("No project is open.")
            window, port = relaunch.LAUNCH.get("window") or "auto", int(self.port_fn())
            back = relaunch.TRYING.get("back") or {"argv": relaunch.this_command(), "cwd": os.getcwd()}
            log = relaunch.new_log()
            relaunch.write_handoff({
                "mode": "contrib", "contrib": c["id"], "branch": c["branch"], "dirty": dirty, "project": project,
                "window": window, "port": port, "parent_pid": os.getpid(), "at": int(time.time()), "log": str(log),
                "target": {"argv": [*relaunch.contrib_argv(uv_exe, wt, desktop), *relaunch.app_args(project, window, port)],
                           "cwd": str(wt)},
                "back": {"argv": list(back["argv"]), "cwd": str(back.get("cwd") or "")}})
            wrote = True
            self.save()
            relaunch.spawn([*back["argv"], "relaunch-watch"], str(back.get("cwd") or os.getcwd()), relaunch.clean_env(), log)
        except (ContribError, OSError, ValueError, subprocess.SubprocessError) as e:
            if wrote:
                relaunch.clear_handoff()
            self._contrib_say(it, state="error", text=str(e))
            return
        self._contrib_say(it, state="restarting", text="Cassetto is closing and starting again on the contribution's version…")
        self._quit()

    def contrib_back(self) -> None:
        """The strip's Back to the normal version (in the contribution's version): the same restart, the other way."""
        h = relaunch.read_handoff()
        if not relaunch.TRYING or h is None or h.get("mode") != "contrib":
            raise ValueError("This is Cassetto's normal version: there is nothing to go back to.")
        b = h["back"]
        project = str(self.core.project.path) if self.core.project else str(h.get("project") or "")
        window, port = str(h.get("window") or "auto"), int(self.port_fn())
        log = relaunch.new_log()
        relaunch.write_handoff({**{k: v for k, v in h.items() if k not in ("format", "version")}, "mode": "back",
                                "failed": "", "project": project, "parent_pid": os.getpid(), "at": int(time.time()),
                                "log": str(log), "target": {"argv": [*b["argv"], *relaunch.app_args(project, window, port)],
                                                            "cwd": b.get("cwd", "")}})
        self.save()
        try:
            relaunch.spawn([*b["argv"], "relaunch-watch"], str(b.get("cwd") or os.getcwd()), relaunch.clean_env(), log)
        except OSError as e:
            relaunch.write_handoff({k: v for k, v in h.items() if k not in ("format", "version")})
            raise ValueError(f"The normal version couldn't be started ({e}): Cassetto stays on this one.") from e
        self._quit()

    def _quit(self) -> None:
        """Closes Cassetto as its window's close button does (the pages save first)."""
        quit_ = getattr(self.core, "on_quit", None)
        if quit_ is not None:
            threading.Thread(target=quit_, daemon=True, name="contrib-quit").start()

    def _same_project(self, path: str) -> bool:
        p = self.core.project
        try:
            return bool(path) and p is not None and Path(path).resolve() == Path(p.path).resolve()
        except OSError:
            return False

    def _arrive(self) -> None:
        """Once after a restart: says in the panel where Cassetto is now, and tells the agent with the next message."""
        a = relaunch.ARRIVAL
        p = self.core.project
        if not a or p is None:
            return
        if a.get("project") and not self._same_project(a["project"]):
            return
        self._notice(a["text"], a.get("level", "info"))
        if a.get("note"):
            self._notes.append(a["note"])
        a.clear()

    # --- permissions ---
    def answer(self, item_id: str, option_id: str) -> None:
        with self._cond:
            it = self._by_id.get(item_id)
            if it is None or it.get("type") != "permission" or it.get("state") != "pending":
                raise ValueError("That question was answered already.")
            if option_id and not any(o["optionId"] == option_id for o in it["options"]):
                raise ValueError("Not one of the choices.")
            self._settle_permission(item_id, option_id or None)

    def _settle_permission(self, item_id: str, option_id: str | None) -> None:
        conn, mid = self._perm_rpc.pop(item_id, (None, None))
        it = self._by_id.get(item_id)
        if it is not None:
            it["state"] = "chosen" if option_id else "cancelled"
            it["chosen"] = option_id or ""
            self._bump(it)
        if conn is not None:
            outcome = {"outcome": "selected", "optionId": option_id} if option_id else {"outcome": "cancelled"}
            conn.respond(mid, {"outcome": outcome})

    # --- the game held by its editor (game_guard) ---
    def _game_held(self) -> tuple[str, Path | None]:
        """(why the game mustn't change now, its folder) or ('', None)."""
        from ...integrations import game as game_link
        if self.core.project is None:
            return "", None
        why = game_link.in_use(self.core)
        return (why, game_link.game_folder(self.core)) if why else ("", None)

    def _guard(self, tc: dict, tool: dict | None) -> tuple[str, str]:
        """(what the agent's tool call would change in the held game, why it is held), or ('', '')."""
        why, game = self._game_held()
        if not why or game is None or self.contrib:
            return "", ""
        merged = {"kind": tc.get("kind") or (tool or {}).get("kind") or "",
                  "locations": tc.get("locations") or (tool or {}).get("locations") or [],
                  "rawInput": tc.get("rawInput") if isinstance(tc.get("rawInput"), dict) else (tool or {}).get("_raw") or {}}
        server, name = _which_tool(str(tc.get("title") or (tool or {}).get("title") or ""))
        cwd = Path(self.cwd) if self.cwd else None
        what = game_guard.changes_game(merged, game, cwd, server, name)
        return (what, why) if what else ("", "")

    def _hold(self, what: str, why: str, how: str) -> None:
        """A change to the held game was refused (how: 'refused' a permission, or 'stopped' the turn): the panel asks
        the person to close the editor, and the agent hears why with the next message."""
        self._notes.append(game_guard.refused_note(what, why))
        self._add("hold", why=why, what=what, how=how, state="pending")

    def hold_resume(self, item_id: str) -> None:
        """The person says the editor is closed: checked, then the agent goes on."""
        from ...integrations import game as game_link
        game_link._IN_USE.clear()
        why, _game = self._game_held()
        if why:
            raise ValueError(f"{why} still. Close it (save your work there first), then try again.")
        with self._cond:
            for it in self.items:
                if it["type"] == "hold" and it.get("state") == "pending":
                    it["state"] = "done"
                    self._bump(it)
        self.prompt("It's closed now: go on with what you were doing.", context=False)

    def _on_request(self, conn, mid, method: str, params: dict) -> None:
        if method == "session/request_permission":
            tc = params.get("toolCall") or {}
            opts = [{"optionId": str(o.get("optionId")), "name": str(o.get("name") or o.get("optionId")),
                     "kind": str(o.get("kind") or "")} for o in params.get("options") or [] if isinstance(o, dict) and o.get("optionId")]
            with self._cond:
                tool = self._tool_items.get(str(tc.get("toolCallId") or ""))
                if tool is not None:
                    self._update_tool(tool, tc)
                title = tc.get("title") or (tool or {}).get("title") or "The agent wants to go on"
                if tool is not None and tool.get("_guarded") is True:
                    what, why = "", ""                    # stopped already
                elif tool is not None and tool.get("_guarded") == "watch":
                    what, why = tool.pop("_held")
                else:
                    what, why = self._guard(tc, tool)
                if what and conn is not None and conn is self.conn:      # the game's editor holds it: no, and why
                    no = next((o["optionId"] for o in opts if o["kind"].startswith("reject")), None)
                    conn.respond(mid, {"outcome": {"outcome": "selected", "optionId": no} if no else {"outcome": "cancelled"}})
                    if tool is not None:
                        tool["_guarded"] = True
                    self._hold(what, why, "refused")
                    return
                it = self._add("permission", title=str(title)[:500], kind=str(tc.get("kind") or (tool or {}).get("kind") or ""),
                               toolCallId=str(tc.get("toolCallId") or ""), options=opts, state="pending", chosen="",
                               content=_tool_content(tc.get("content")), input=_trim(tc.get("rawInput"), 4000))
                if conn is None or conn is not self.conn:
                    self._settle_permission(it["id"], None)
                    conn.respond(mid, {"outcome": {"outcome": "cancelled"}}) if conn else None
                else:
                    self._perm_rpc[it["id"]] = (conn, mid)
            return
        raise RpcError(-32601, f"Cassetto doesn't offer {method}.")

    # --- what the agent tells ---
    def _on_notify(self, conn, method: str, params: dict) -> None:
        if method != "session/update":
            return
        u = params.get("update") or {}
        kind = u.get("sessionUpdate")
        with self._cond:
            if conn is not None and conn is not self.conn:
                return
            if params.get("sessionId") and self.session_id and params["sessionId"] != self.session_id and not self._loading:
                return
            if kind in ("agent_message_chunk", "agent_thought_chunk", "user_message_chunk"):
                if kind == "user_message_chunk" and (u.get("content") or {}).get("type") in ("image", "resource_link", "audio"):
                    return      # an attached file, told back: the message's "[Attached: …]" line names it
                t = _text_of(u.get("content"))
                if not t:
                    return
                typ = {"agent_message_chunk": "agent", "agent_thought_chunk": "thought", "user_message_chunk": "user"}[kind]
                mid = str(u.get("messageId") or "")
                last = self.items[-1] if self.items else None
                key = self._last_msg.get(typ)
                it = self._by_id.get(key) if key else None
                same = it is not None and (it.get("mid") == mid if mid else last is it)
                if not same:
                    if typ == "user" and not self._loading:
                        return      # our own message, told back
                    it = self._add(typ, text="", mid=mid)
                    self._last_msg[typ] = it["id"]
                if typ == "user":
                    raw = (self._raw_user.get(it["id"], "") + t)[-200_000:]
                    self._raw_user[it["id"]] = raw
                    it["text"], ctx = _split_user(raw)
                    it["text"], files = attach.split_attached(it["text"])
                    if files:
                        it["files"] = [{k: f[k] for k in ("path", "name", "size", "kind")} for f in files]
                        self._attached.update(f["path"] for f in files)
                    if ctx:
                        it["context"], it["label"] = ctx, _label_of(ctx)
                else:
                    it["text"] = (it["text"] + t)[-200_000:]
                self._bump(it)
            elif kind == "tool_call":
                tid = str(u.get("toolCallId") or "")
                it = self._tool_items.get(tid)
                if it is None:
                    it = self._add("tool", toolCallId=tid, title="", kind="other", status="pending", content=[], locations=[])
                    self._tool_items[tid] = it
                self._update_tool(it, u)
                self._last_msg = {}
                self._guard_tool(it, u)
            elif kind == "tool_call_update":
                tid = str(u.get("toolCallId") or "")
                it = self._tool_items.get(tid)
                if it is None:
                    it = self._add("tool", toolCallId=tid, title=str(u.get("title") or "A tool"), kind="other", status="pending",
                                   content=[], locations=[])
                    self._tool_items[tid] = it
                self._update_tool(it, u)
                self._guard_tool(it, u)
            elif kind == "plan":
                entries = [{"content": str(e.get("content") or "")[:500], "status": str(e.get("status") or "pending"),
                            "priority": str(e.get("priority") or "")} for e in u.get("entries") or [] if isinstance(e, dict)]
                plan = next((i for i in reversed(self.items) if i["type"] == "plan"), None)
                since_user = plan is not None and not any(i["type"] == "user" for i in self.items[self.items.index(plan):])
                if since_user:
                    plan["entries"] = entries
                    self._bump(plan)
                else:
                    self._add("plan", entries=entries)
            elif kind == "current_mode_update":
                mode = u.get("currentModeId") or u.get("modeId")
                if self.modes and mode:
                    self.modes = {**self.modes, "currentModeId": mode}
                    self._bump()
            elif kind == "available_commands_update":
                self.commands = [{"name": str(c.get("name")), "description": str(c.get("description") or "")[:300]}
                                 for c in u.get("availableCommands") or [] if isinstance(c, dict) and c.get("name")][:80]
                self._bump()
            elif kind == "config_option_update":
                if isinstance(u.get("configOptions"), list):
                    self.config_options = u["configOptions"]
                    self._bump()
            elif kind == "session_info_update":
                if u.get("title"):
                    self.title = str(u["title"])[:200]
                    self._bump()
            elif kind == "usage_update":
                self.usage = {"used": u.get("used"), "size": u.get("size"), "cost": u.get("cost")}
                self._bump()
            elif kind == "notice":
                self._notice(str(u.get("title") or "") + (f": {u['description']}" if u.get("description") else ""),
                             {"error": "error", "warning": "warn"}.get(u.get("severity"), "info"))

    GUARD_WAIT = 0.8     # seconds a tool call aimed at the held game gets to ask before the turn is stopped

    def _guard_tool(self, it: dict, u: dict) -> None:
        """A tool call that would change the held game. It may still ask (the permission is refused then, and the agent
        goes on and can ask the person); one that runs without asking (a mode that doesn't ask) stops the turn.
        Called with the lock held."""
        if it.get("_guarded") is True or self._loading:
            return
        if it.get("_guarded") == "watch":
            if it.get("status") in ("in_progress", "completed"):
                self._guard_stop(it)                    # it runs without having asked
            return
        if it.get("status") in ("completed", "failed"):
            return
        what, why = self._guard(u, it)
        if not what:
            return
        it["_guarded"], it["_held"] = "watch", (what, why)
        if it.get("status") == "in_progress":
            self._guard_stop(it)
            return
        t = threading.Timer(self.GUARD_WAIT, lambda: self._guard_late(it))
        t.daemon = True
        t.start()

    def _guard_late(self, it: dict) -> None:
        with self._cond:
            if it.get("_guarded") == "watch":
                self._guard_stop(it)

    def _guard_stop(self, it: dict) -> None:
        it["_guarded"] = True
        what, why = it.pop("_held")
        self._hold(what, why, "stopped")
        threading.Thread(target=self.cancel, daemon=True).start()

    def _update_tool(self, it: dict, u: dict) -> None:
        for k in ("title", "kind", "status"):
            if u.get(k):
                it[k] = str(u[k])[:500]
        if isinstance(u.get("content"), list):
            it["content"] = _tool_content(u["content"])
        if isinstance(u.get("locations"), list):
            it["locations"] = [{"path": str(l.get("path") or ""), "line": l.get("line")} for l in u["locations"] if isinstance(l, dict)][:20]
        if "rawInput" in u and u["rawInput"] is not None:
            it["input"] = _trim(u["rawInput"], 4000)
        if "rawOutput" in u and u["rawOutput"] is not None:
            it["output"] = _trim(u["rawOutput"], 8000)
            it["result"] = _result_text(u["rawOutput"])
            out = _parsed(u["rawOutput"])
            if isinstance(out, dict):       # only what says which thing it was ({id, name}, or {scene: {id, name}…})
                if not isinstance(out.get("id"), str):
                    out = next((v for v in out.values() if isinstance(v, dict) and isinstance(v.get("id"), str)), out)
                it["_out"] = {k: out[k] for k in ("id", "name") if isinstance(out.get(k), str)}
        if "rawInput" in u and isinstance(u["rawInput"], dict):
            raw = u["rawInput"]
            it["_raw"] = game_guard.what_to_keep(raw)        # its paths and command, for the guard
            it["_in"] = {k: v for k, v in raw.items() if isinstance(v, (str, int, float, bool))}
            if isinstance(raw.get("fields"), dict) and isinstance(raw["fields"].get("name"), str):
                it["_in"]["fields"] = {"name": raw["fields"]["name"]}
        self._describe_tool(it)
        self._bump(it)

    def _describe_tool(self, it: dict) -> None:
        """What a tool call means for the person: a label, whether it read or changed the project, and what it was
        about (to show it)."""
        title = it.get("title") or ""
        it["hidden"] = title in PLUMBING
        server, name = it.get("server", ""), it.get("tool", "")     # known already: a later title may say less
        if not server:
            server, name = _which_tool(title)
            if not server or (server != "cassetto" and server not in self.mcp):
                return
        it["server"], it["tool"] = server, name
        if not self._tools_by_name or name not in self._tools_by_name:
            self._tools_by_name = {t.name: t for t in self.core.tools()}
        t = self._tools_by_name.get(name) if server == "cassetto" else None
        if t is None:
            it["label"] = name.replace("_", " ").capitalize()
            return
        it["label"] = t.title or name
        it["effect"] = "read" if t.read_only else "delete" if t.destructive else "change"
        it["kind"] = {"read": "read", "change": "edit", "delete": "delete"}[it["effect"]]
        args, out = it.get("_in") or {}, it.get("_out") if isinstance(it.get("_out"), dict) else {}
        thing = SHOWS.get(t.owner)
        tid = str(args.get(t.about) or "") if t.about else ""
        if not tid and t.about and isinstance(out.get("id"), str):
            tid = out["id"]
        fields = args.get("fields") if isinstance(args.get("fields"), dict) else {}
        named = out.get("name") if out.get("id") in (tid, None) else None
        if t.about == "id" and tid:
            it["target"] = str(named or fields.get("name") or tid).strip()
        elif t.about and tid:
            it["target"] = tid
        if name == "cassetto_show" and args.get("module"):
            it["label"] = "Showed you, in"
            it["target"] = {"plastico": "Plastico", "puzzles": "Puzzle Charts", "characters": "Characters"}.get(args["module"], args["module"])
        if thing and tid and it["effect"] != "delete":
            it["show"] = {"module": t.owner, "target": {thing: tid}}

    def log(self) -> list[str]:
        return list(self.conn.log) if self.conn else []
