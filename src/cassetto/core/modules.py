"""The suite's core: the open project, the modules and the interfaces they talk through.

A module is one tool of the suite (Plastico, Puzzle Charts). It:
  - owns one folder of the project (``ctx.data_dir``) and a data version of its own;
  - is opened when a project opens and closed when it closes (``open`` / ``close``);
  - answers HTTP requests under the paths it claims (``api_prefixes`` and ``handle``);
  - serves a page from ``web_dir``, which the shell shows in its own frame;
  - offers named interfaces to the other modules (``provides``) and uses theirs through
    ``ctx.require`` / ``ctx.optional``, never by importing them;
  - offers tools to AI agents (``tools``): what an agent may read and change in the module's data, served
    over MCP by ``cassetto mcp`` (see cassetto/mcp.py and the agent panel in core/agent/).

The core never reads a module's files. It knows only the manifest, the interfaces and the events.
"""
from __future__ import annotations

import re
import shutil
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import project as projects
from .events import EventLog


def _empty(folder: Path) -> None:
    for c in folder.iterdir():
        shutil.rmtree(c, ignore_errors=True) if c.is_dir() else c.unlink(missing_ok=True)


@dataclass
class Tool:
    """One thing an AI agent may do with a module's data, served over MCP. `fn` takes the arguments as a dict
    (checked against `schema`, a JSON Schema object) and returns something JSON can carry. `read_only`: it
    changes nothing (agents may run it without asking). `destructive`: it can't simply be taken back."""
    name: str
    description: str
    schema: dict
    fn: Callable
    read_only: bool = False
    destructive: bool = False
    owner: str = ""
    title: str = ""     # what it does, for people: "Read a scene" (the agent panel and MCP clients show it)
    about: str = ""     # the argument naming the thing it works on (a scene, a chart, a character): "id", "scene"…

    def info(self) -> dict:
        return {"name": self.name, "title": self.title or self.name.replace("_", " ").capitalize(),
                "description": self.description, "inputSchema": self.schema,
                "annotations": {"readOnlyHint": self.read_only, "destructiveHint": self.destructive,
                                "openWorldHint": False}, "owner": self.owner}


def titled(tools: list[Tool], titles: dict[str, tuple[str, str]]) -> list[Tool]:
    """Gives each tool its title for people and the argument naming what it works on: {name: (title, about)}."""
    for t in tools:
        if t.name in titles:
            t.title, t.about = titles[t.name]
    return tools


def schema(props: dict | None = None, required: tuple[str, ...] = ()) -> dict:
    """A JSON Schema object for a tool's arguments."""
    out = {"type": "object", "properties": props or {}, "additionalProperties": False}
    if required:
        out["required"] = list(required)
    return out


def with_suite_look(html: str) -> str:
    """A module page as Cassetto serves it.

    /shared/tokens.css, the suite's colours and fonts, goes first in the <head>, so the page's own styles come after
    it: Plastico and Puzzle Charts keep their own copy of the tokens for when they run on their own, and the other
    modules take theirs from it. The Editor theme in it wins wherever it comes (:root:root). /shared/menu.js, the
    suite's context menu, comes with it, so it is there before the page's own scripts.

    /shared/module.css goes after the page's own styles, so the modules share one header, one kind of button and
    toggle and one inspector inside the suite (its rules only apply under .in-cassetto), then /shared/retro.css, the
    retro themes' tokens and looks, so a retro theme reaches every module too. The agent panel is the shell's,
    beside every module, never in a module page."""
    tokens = '<link rel="stylesheet" href="/shared/tokens.css">\n<script src="/shared/menu.js"></script>\n'
    m = re.search(r"<head[^>]*>\n?", html, re.I)
    html = html[:m.end()] + tokens + html[m.end():] if m else tokens + html
    css = '<link rel="stylesheet" href="/shared/module.css">\n<link rel="stylesheet" href="/shared/retro.css">\n'
    i = html.rfind("</body>")
    return html[:i] + css + html[i:] if i >= 0 else html + css


class MissingInterface(Exception):
    def __init__(self, name: str, why: str = ""):
        super().__init__(why or f"Nothing in this project offers {name!r}.")
        self.name = name


class NoProject(Exception):
    def __init__(self):
        super().__init__("No project is open.")


@dataclass
class Interface:
    """One function a module offers to the others. `doc` says what it takes and returns."""
    name: str
    fn: Callable
    doc: str = ""
    owner: str = ""


@dataclass
class ModuleContext:
    """What a module gets when a project opens: its folder, and the way to reach the rest of the suite."""
    core: "Core"
    module_id: str
    project: projects.Project
    data_dir: Path
    stored_version: int | None      # the module's data version in this project, None if it never wrote

    def emit(self, type_: str, **data) -> None:
        self.core.events.publish(type_, self.module_id, **data)

    def require(self, name: str, *args, **kw):
        return self.core.call(name, *args, caller=self.module_id, **kw)

    def optional(self, name: str, *args, default=None, **kw):
        try:
            return self.core.call(name, *args, caller=self.module_id, **kw)
        except MissingInterface:
            return default


class Module:
    id = ""
    title = ""
    data_version = 1
    web_dir: Path | None = None
    api_prefixes: tuple[str, ...] = ()     # first path parts after /api/ that this module answers

    def __init__(self) -> None:
        self.ctx: ModuleContext | None = None

    # lifecycle
    def open(self, ctx: ModuleContext) -> None:
        self.ctx = ctx

    def close(self) -> None:
        self.ctx = None

    # what the module offers
    def provides(self) -> list[Interface]:
        return []

    def tools(self) -> list[Tool]:
        """What an AI agent may do with this module's data (see Tool). Called while a project is open."""
        return []

    def handle(self, h, method: str, parts: list[str], q: dict):
        return h._err(404, "no such API")

    def page(self, html: str) -> str:
        """The module's page as the shell serves it (a module may point CDN assets at local copies)."""
        return html

    def fingerprint(self) -> str:
        """Changes whenever the module's data on disk changes, by Cassetto or by anyone else."""
        return ""

    def changed_event(self) -> str:
        return f"{self.id}.changed"

    def summary(self) -> dict:
        return {}

    def project_renamed(self, name: str) -> None:
        """The project got a new name (the shell's project menu)."""

    def seed(self, source: dict) -> None:
        """Fills a new project from what the person chose to start from (see Core.create_project)."""


class Core:
    def __init__(self, modules: list[Module]):
        self.modules: dict[str, Module] = {}
        for m in modules:
            if m.id in self.modules:
                raise ValueError(f"two modules called {m.id}")
            self.modules[m.id] = m
        self.events = EventLog()
        self.project: projects.Project | None = None
        self._interfaces: dict[str, Interface] = {}
        self._lock = threading.RLock()
        self._prints: dict[str, str] = {}
        self._watch_stop = threading.Event()
        self._watcher: threading.Thread | None = None
        self.last_error = ""
        self.on_quit = None      # set by the app: closes its window (POST /api/core/quit)
        self.on_screen: dict = {}   # what the person has on screen (module, act, states, selection), from the shell
        self.extra_tools: list[Tool] = []   # the core's own tools (the project, what is on screen), set by the server
        self.closing_hooks: list[Callable[[], None]] = []   # run before a project closes (the agent panel stops its agent)

    # --- tools for AI agents (served over MCP by `cassetto mcp`) ---
    def tools(self) -> list[Tool]:
        out: list[Tool] = []
        for t in self.extra_tools:
            t.owner = t.owner or "core"
            out.append(t)
        for m in self.modules.values():     # listed with no project too: an agent's list of tools stays the same
            try:
                ts = m.tools()
            except Exception:  # noqa: BLE001 - one module's tools broken: the others still work
                traceback.print_exc()
                continue
            for t in ts:
                t.owner = m.id
                out.append(t)
        return out

    def call_tool(self, name: str, args: dict | None = None):
        """Runs an agent's tool. A change it made to a module's data is announced like a page's own, so every
        page reloads it."""
        t = next((t for t in self.tools() if t.name == name), None)
        if t is None:
            raise KeyError(f"No tool called {name!r}.")
        if t.owner in self.modules and (self.project is None or self.modules[t.owner].ctx is None):
            raise NoProject()
        args = args if isinstance(args, dict) else {}
        check_args(t.schema, args)
        try:
            return t.fn(args)
        finally:
            if t.owner in self.modules:
                self.settle(t.owner, by="agent", reason="agent", tool=name)

    # --- interfaces ---
    def interfaces(self) -> list[dict]:
        return [{"name": i.name, "owner": i.owner, "doc": i.doc} for i in sorted(self._interfaces.values(), key=lambda i: i.name)]

    def call(self, name: str, *args, caller: str = "", **kw):
        if self.project is None:
            raise NoProject()
        i = self._interfaces.get(name)
        if i is None:
            raise MissingInterface(name)
        if i.owner == caller:
            raise ValueError(f"{caller} called its own interface {name} through the core")
        return i.fn(*args, **kw)

    def optional(self, name: str, *args, default=None, **kw):
        try:
            return self.call(name, *args, **kw)
        except (MissingInterface, NoProject):
            return default

    # --- the open project ---
    def _open_modules(self, p: projects.Project) -> None:
        opened: list[Module] = []
        try:
            for m in self.modules.values():
                stored = p.module_version(m.id)
                if stored is not None and stored > m.data_version:
                    raise projects.ProjectError(
                        f"This project's {m.title} data was saved by a newer Cassetto (version {stored}; this one "
                        f"reads up to {m.data_version}). Update Cassetto to open it.")
                ctx = ModuleContext(self, m.id, p, p.module_dir(m.id), stored)
                m.open(ctx)
                opened.append(m)
                p.set_module_version(m.id, m.data_version)
            for m in opened:
                for i in m.provides():
                    i.owner = m.id
                    self._interfaces[i.name] = i
        except Exception:
            for m in reversed(opened):
                try:
                    m.close()
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
            self._interfaces.clear()
            raise

    def open_project(self, path: Path) -> projects.Project:
        with self._lock:
            p = projects.load(Path(path))
            if self.project and self.project.path == p.path:
                return self.project
            self.close_project()
            p.lock()
            try:
                self._open_modules(p)
            except Exception:
                p.unlock()
                raise
            self.project = p
            self.last_error = ""
            projects.remember(p)
            self._prints = {mid: m.fingerprint() for mid, m in self.modules.items()}
            self.events.publish("project.opened", "core", project=p.info())
            self._start_watch()
            return p

    def create_project(self, path: Path, name: str, start: dict | None = None) -> projects.Project:
        """A new project. `start` says what to fill it from, per module: {"plastico": {...}, "puzzles": {...}}."""
        with self._lock:
            existed = Path(path).expanduser().exists()
            p = projects.create(Path(path), name)
            self.close_project()
            try:
                self.open_project(p.path)
                for mid, src in (start or {}).items():
                    m = self.modules.get(mid)
                    if m and src:
                        m.seed(src)
            except Exception:
                # the folder was new or empty: leave nothing half made behind
                self.close_project()
                shutil.rmtree(p.path, ignore_errors=True) if not existed else _empty(p.path)
                projects.forget(str(p.path))
                raise
            self._prints = {mid: m.fingerprint() for mid, m in self.modules.items()}
            return self.project  # type: ignore[return-value]

    def close_project(self) -> None:
        with self._lock:
            if self.project is None:
                return
            for hook in self.closing_hooks:
                try:
                    hook()
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
            self._stop_watch()
            for m in reversed(list(self.modules.values())):
                try:
                    m.close()
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
            self._interfaces.clear()
            old = self.project
            self.project = None
            old.unlock()
            self.events.publish("project.closed", "core", path=str(old.path))

    def export_project(self, dest: Path) -> Path:
        """The open project as one .cassetto file (what the pages had waiting is saved by the shell first)."""
        with self._lock:
            if self.project is None:
                raise NoProject()
            out = projects.export_file(self.project, Path(dest))
        self.events.publish("project.exported", "core", file=str(out))
        return out

    def import_project(self, src: Path, into: Path) -> projects.Project:
        """Unpacks a .cassetto file into a new folder in `into` and opens it."""
        with self._lock:
            folder = projects.import_file(Path(src), Path(into))
            try:
                return self.open_project(folder)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                projects.forget(str(folder))
                raise

    def rename_project(self, name: str) -> None:
        if self.project is None:
            raise NoProject()
        self.project.rename(name)
        projects.remember(self.project)
        for m in self.modules.values():
            m.project_renamed(self.project.name)
            self._prints[m.id] = self._safe(m.fingerprint) or ""
        self.events.publish("project.renamed", "core", name=self.project.name)

    def state(self) -> dict:
        p = self.project
        return {
            "project": p.info() if p else None,
            "modules": [{"id": m.id, "title": m.title, "version": m.data_version, "page": f"/m/{m.id}/",
                         "summary": (self._safe(m.summary) or {}) if p else {}} for m in self.modules.values()],
            "interfaces": self.interfaces() if p else [],
            "seq": self.events.seq,
            "error": self.last_error,
        }

    @staticmethod
    def _safe(fn):
        try:
            return fn()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return None

    # --- changes made outside the app (a text editor, git, Claude) ---
    def check_changes(self, quiet: str = "") -> list[str]:
        """Compares each module's fingerprint with the last one seen and announces the ones that moved.
        `quiet` is a module that already announced its own change."""
        changed = []
        with self._lock:
            if self.project is None:
                return changed
            for mid, m in self.modules.items():
                fp = self._safe(m.fingerprint) or ""
                if fp != self._prints.get(mid):
                    self._prints[mid] = fp
                    if mid != quiet:
                        changed.append(mid)
        for mid in changed:
            self.events.publish(self.modules[mid].changed_event(), "disk", external=True)
        return changed

    def settle(self, module_id: str, **data) -> bool:
        """After a request a module answered: if its data changed, announce it (as the module's own
        change, so it isn't announced again as an outside one). True if it changed."""
        with self._lock:
            if self.project is None or module_id not in self.modules:
                return False
            m = self.modules[module_id]
            fp = self._safe(m.fingerprint) or ""
            if fp == self._prints.get(module_id):
                return False
            self._prints[module_id] = fp
        self.events.publish(m.changed_event(), module_id, **data)
        return True

    def _start_watch(self, every: float = 2.0) -> None:
        self._watch_stop.clear()

        def run():
            while not self._watch_stop.wait(every):
                try:
                    self.check_changes()
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
        self._watcher = threading.Thread(target=run, name="cassetto-watch", daemon=True)
        self._watcher.start()

    def _stop_watch(self) -> None:
        self._watch_stop.set()
        if self._watcher and self._watcher is not threading.current_thread():
            self._watcher.join(timeout=3)
        self._watcher = None



_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def check_args(sch: dict, args: dict) -> None:
    """The arguments against a tool's schema: the names it knows, the ones it needs and their types (one level
    deep; the tool checks the rest itself, as it would a page's request)."""
    props = sch.get("properties") or {}
    for k in sch.get("required") or []:
        if k not in args or args[k] is None:
            raise ValueError(f"{k} is needed.")
    for k, v in args.items():
        if k not in props:
            if sch.get("additionalProperties") is False:
                raise ValueError(f"Unknown argument {k!r} (this tool takes: {', '.join(props) or 'nothing'}).")
            continue
        want = props[k].get("type")
        kinds = want if isinstance(want, list) else [want] if want else []
        if v is None and "null" in kinds:
            continue
        ok = not kinds or any(isinstance(v, _TYPES[t]) and not (t in ("integer", "number") and isinstance(v, bool))
                              for t in kinds if t in _TYPES)
        if not ok:
            raise ValueError(f"{k} should be {' or '.join(kinds)}.")
        if "enum" in props[k] and v not in props[k]["enum"]:
            raise ValueError(f"{k} should be one of: {', '.join(map(str, props[k]['enum']))}.")
