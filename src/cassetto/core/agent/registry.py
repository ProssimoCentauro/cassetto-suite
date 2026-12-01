"""The agents Cassetto can start, and the user's choices about them (kept in the config folder, not in a project).

    agent.json   {"format": "cassetto.agent", "version": 1,
                  "agent": "<agent id>" | "",              the one the panel starts
                  "custom": [{id, name, command, args, env}], agents the user added by hand
                  "mcp": [{name, command, args, env, on}],  MCP servers given to the agent besides Cassetto's own
                  "context": true}                          send what is on screen with each message

Any agent that speaks the Agent Client Protocol works. The presets below are the common ones, launched as the ACP
registry (https://agentclientprotocol.com/registry) says; "Load the registry" adds the rest of its list.
A program installed on this computer is used directly; else, an npm package through npx (downloaded the first time).
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path

from plastico.files import FileBusy, read_json

from ...paths import config_dir
from ..project import _write_json

FILE = "agent.json"
FORMAT = "cassetto.agent"
VERSION = 1
REGISTRY_URL = "https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json"
REGISTRY_CACHE = "acp-registry.json"
_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")

# id, name, maker, a program that may be installed (and its args), else an npm package for npx (and its args), notes
PRESETS: list[dict] = [
    {"id": "claude-acp", "name": "Claude Code", "by": "Anthropic", "bin": ["claude-agent-acp"],
     "npx": "@agentclientprotocol/claude-agent-acp", "args": [],
     "note": "Uses your Claude Code sign-in (run claude once in a terminal to sign in) or ANTHROPIC_API_KEY.",
     "url": "https://github.com/agentclientprotocol/claude-agent-acp"},
    {"id": "codex-acp", "name": "Codex", "by": "OpenAI", "bin": ["codex-acp"], "npx": "@agentclientprotocol/codex-acp", "args": [],
     "note": "Uses your ChatGPT sign-in or OPENAI_API_KEY.", "url": "https://github.com/zed-industries/codex-acp"},
    {"id": "gemini", "name": "Gemini CLI", "by": "Google", "bin": ["gemini"], "npx": "@google/gemini-cli", "args": ["--acp"],
     "note": "Uses your Google sign-in or GEMINI_API_KEY.", "url": "https://github.com/google-gemini/gemini-cli"},
    {"id": "github-copilot-cli", "name": "GitHub Copilot", "by": "GitHub", "bin": ["copilot"], "npx": "@github/copilot",
     "args": ["--acp"], "note": "Needs a Copilot subscription.", "url": "https://github.com/github/copilot-cli"},
    {"id": "goose", "name": "goose", "by": "Block", "bin": ["goose"], "npx": "", "args": ["acp"],
     "note": "Works with many model providers, local ones too.", "url": "https://block.github.io/goose/"},
    {"id": "opencode", "name": "OpenCode", "by": "SST", "bin": ["opencode"], "npx": "", "args": ["acp"],
     "note": "Works with many model providers, local ones too.", "url": "https://opencode.ai"},
    {"id": "qwen-code", "name": "Qwen Code", "by": "Alibaba", "bin": ["qwen"], "npx": "@qwen-code/qwen-code",
     "args": ["--acp"], "note": "", "url": "https://github.com/QwenLM/qwen-code"},
    {"id": "cursor", "name": "Cursor", "by": "Anysphere", "bin": ["cursor-agent"], "npx": "", "args": ["acp"],
     "note": "Needs the Cursor CLI.", "url": "https://cursor.com/cli"},
]


# --- finding programs: a window opened from the desktop often has a shorter PATH than a terminal ---
def search_path() -> list[str]:
    home = Path.home()
    extra = [str(home / ".local" / "bin"), str(home / ".npm-global" / "bin"), str(home / ".bun" / "bin"),
             str(home / ".cargo" / "bin"), str(home / ".deno" / "bin"), str(home / "go" / "bin"),
             str(home / ".opencode" / "bin"), str(home / ".volta" / "bin"), "/usr/local/bin", "/opt/homebrew/bin"]
    nvm = sorted(glob.glob(str(home / ".nvm" / "versions" / "node" / "*" / "bin")), key=_version_key, reverse=True)
    fnm = glob.glob(str(home / ".local" / "share" / "fnm" / "aliases" / "default" / "bin"))
    parts = os.environ.get("PATH", "").split(os.pathsep)
    return list(dict.fromkeys(p for p in parts + nvm[:1] + fnm + extra if p))


def _version_key(p: str):
    m = re.search(r"v(\d+)\.(\d+)\.(\d+)", p)
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def env_path() -> str:
    return os.pathsep.join(search_path())


def which(cmd: str) -> str:
    if not cmd:
        return ""
    if os.sep in cmd:
        p = Path(cmd).expanduser()
        return str(p) if p.is_file() and os.access(p, os.X_OK) else ""
    return shutil.which(cmd, path=env_path()) or ""


# --- the user's choices ---
def path() -> Path:
    return config_dir() / FILE


def load(to_change: bool = False) -> dict:
    """The choices. `to_change` (they go to the page that saves them): a file that can't be read now isn't an empty one."""
    try:
        d = read_json(path())
    except (OSError, ValueError) as e:
        if to_change and isinstance(e, FileBusy):
            raise
        d = {}
    if not isinstance(d, dict) or d.get("format") != FORMAT or int(d.get("version", 1)) > VERSION:
        d = {} if not isinstance(d, dict) or d.get("format") != FORMAT else d
    return {"format": FORMAT, "version": VERSION, "agent": str(d.get("agent") or ""),
            "custom": [c for c in (clean_custom(x) for x in d.get("custom") or []) if c],
            "mcp": [m for m in (clean_mcp(x) for x in d.get("mcp") or []) if m],
            "context": d.get("context", True) is not False}


def save(d: dict) -> dict:
    out = {"format": FORMAT, "version": VERSION, "agent": str(d.get("agent") or "")[:64],
           "custom": [c for c in (clean_custom(x) for x in d.get("custom") or []) if c][:40],
           "mcp": [m for m in (clean_mcp(x) for x in d.get("mcp") or []) if m][:40],
           "context": d.get("context", True) is not False}
    _write_json(path(), out)
    return out


def _strs(v, n=60) -> list[str]:
    return [str(x)[:2000] for x in v if isinstance(x, (str, int, float)) and not isinstance(x, bool)][:n] if isinstance(v, list) else []


def _env(v) -> dict[str, str]:
    """Environment variables, from {name: value} or ACP's [{name, value}]."""
    if isinstance(v, list):
        v = {x.get("name"): x.get("value") for x in v if isinstance(x, dict)}
    if not isinstance(v, dict):
        return {}
    return {str(k)[:200]: str(x)[:8000] for k, x in v.items() if isinstance(k, str) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k)
            and isinstance(x, (str, int, float))}


def clean_custom(c) -> dict | None:
    if not isinstance(c, dict) or not str(c.get("command") or "").strip():
        return None
    cid = str(c.get("id") or "").strip().lower() or "custom-" + re.sub(r"[^a-z0-9]+", "-", str(c.get("name") or c["command"]).lower()).strip("-")
    if not _ID.match(cid):
        return None
    return {"id": cid[:64], "name": str(c.get("name") or c["command"])[:80], "command": str(c["command"]).strip()[:500],
            "args": _strs(c.get("args")), "env": _env(c.get("env"))}


def clean_mcp(m) -> dict | None:
    if not isinstance(m, dict) or not str(m.get("command") or "").strip() or not str(m.get("name") or "").strip():
        return None
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", str(m["name"]).strip())[:64]
    if name.lower() == "cassetto":
        return None       # Cassetto's own server is always given
    return {"name": name, "command": str(m["command"]).strip()[:500], "args": _strs(m.get("args")),
            "env": _env(m.get("env")), "on": m.get("on", True) is not False}


# --- the agents to pick from ---
def _registry_agents() -> list[dict]:
    """The ACP registry's agents that run through npx or uvx, or whose program is installed (from the cached list)."""
    try:
        data = json.loads((config_dir() / REGISTRY_CACHE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for a in data.get("agents") or []:
        if not isinstance(a, dict) or not isinstance(a.get("id"), str) or not _ID.match(a["id"]):
            continue
        dist = a.get("distribution") or {}
        npx, uvx, binary = dist.get("npx"), dist.get("uvx"), dist.get("binary")
        entry = {"id": a["id"], "name": str(a.get("name") or a["id"])[:80], "by": ", ".join(map(str, (a.get("authors") or [])[:2]))[:80],
                 "note": str(a.get("description") or "")[:300], "url": str(a.get("website") or a.get("repository") or "")[:300],
                 "bin": [], "npx": "", "uvx": "", "args": [], "env": {}, "registry": True}
        if isinstance(npx, dict) and npx.get("package"):
            entry.update(npx=str(npx["package"]), args=_strs(npx.get("args")), env=_env(npx.get("env")))
        elif isinstance(uvx, dict) and uvx.get("package"):
            entry.update(uvx=str(uvx["package"]), args=_strs(uvx.get("args")), env=_env(uvx.get("env")))
        elif isinstance(binary, dict):
            plat = next((v for k, v in binary.items() if isinstance(v, dict) and k == _platform()), None)
            if not plat or not plat.get("cmd"):
                continue
            entry.update(bin=[Path(str(plat["cmd"])).name], args=_strs(plat.get("args")), env=_env(plat.get("env")))
        else:
            continue
        out.append(entry)
    return out


def _platform() -> str:
    import platform
    m = platform.machine().lower()
    arch = "aarch64" if m in ("arm64", "aarch64") else "x86_64"
    osn = {"linux": "linux", "darwin": "darwin", "win32": "windows"}.get(sys.platform, sys.platform)
    return f"{osn}-{arch}"


def fetch_registry(timeout: float = 15.0) -> int:
    """Downloads the ACP registry's list of agents (nothing about the user is sent). Returns how many it has."""
    req = urllib.request.Request(REGISTRY_URL, headers={"User-Agent": "Cassetto"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(4 * 1024 * 1024)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("agents"), list):
        raise ValueError("That isn't the ACP registry's list.")
    (config_dir() / REGISTRY_CACHE).write_bytes(raw)
    return len(data["agents"])


def launch(a: dict) -> dict:
    """How to start an agent here: {argv, how} (argv empty when it can't be started, with the reason in `how`)."""
    if a.get("command"):                       # a custom agent
        exe = which(a["command"])
        return {"argv": [exe, *a.get("args", [])] if exe else [], "env": a.get("env") or {},
                "how": exe or f"{a['command']} isn't installed (or not on the PATH)."}
    for b in a.get("bin") or []:
        exe = which(b)
        if exe:
            return {"argv": [exe, *a.get("args", [])], "env": a.get("env") or {}, "how": exe}
    if a.get("npx"):
        npx = which("npx")
        if npx:
            return {"argv": [npx, "-y", a["npx"], *a.get("args", [])], "env": a.get("env") or {},
                    "how": f"npx {a['npx']} (downloaded the first time)"}
        return {"argv": [], "how": "Needs Node.js (npx) to run: install Node.js from nodejs.org."}
    if a.get("uvx"):
        uvx = which("uvx")
        if uvx:
            return {"argv": [uvx, a["uvx"], *a.get("args", [])], "env": a.get("env") or {}, "how": f"uvx {a['uvx']}"}
        return {"argv": [], "how": "Needs uv (uvx) to run: see docs.astral.sh/uv."}
    names = ", ".join(a.get("bin") or []) or a.get("name", "it")
    return {"argv": [], "how": f"Not installed: install {names} first" + (f" ({a['url']})." if a.get("url") else ".")}


def agents(settings: dict | None = None) -> list[dict]:
    """Every agent to pick from: the presets, the registry's (when loaded), the custom ones; each with how it starts."""
    settings = settings or load()
    seen, out = set(), []
    for a in [*PRESETS, *_registry_agents(), *({**c, "custom": True} for c in settings["custom"])]:
        if a["id"] in seen:
            continue
        seen.add(a["id"])
        how = launch(a)
        out.append({"id": a["id"], "name": a["name"], "by": a.get("by", ""), "note": a.get("note", ""), "url": a.get("url", ""),
                    "ready": bool(how["argv"]), "how": how["how"], "custom": bool(a.get("custom")),
                    "registry": bool(a.get("registry")), "installed": bool(how["argv"]) and "npx " not in how["how"] and "uvx " not in how["how"]})
    return out


def find(agent_id: str, settings: dict | None = None) -> dict | None:
    settings = settings or load()
    for a in [*({**c, "custom": True} for c in settings["custom"]), *PRESETS, *_registry_agents()]:
        if a["id"] == agent_id:
            return a
    return None


# --- MCP servers ---
def cassetto_server(port: int) -> dict:
    """Cassetto's own MCP server, as ACP's session/new takes it."""
    if getattr(sys, "frozen", False):
        argv = [sys.executable, "mcp", "--port", str(port)]
    else:
        argv = [sys.executable, "-m", "cassetto.mcp", "--port", str(port)]
    src = str(Path(__file__).resolve().parents[3])       # the checkout's src/, so `-m cassetto` finds this Cassetto
    env = [] if getattr(sys, "frozen", False) else [{"name": "PYTHONPATH", "value": src}]
    return {"name": "cassetto", "command": argv[0], "args": argv[1:], "env": env}


def mcp_servers(settings: dict, port: int) -> tuple[list[dict], list[str]]:
    """The MCP servers for a new session (ACP's shape: absolute command, env as a list) and the ones left out, why."""
    out, skipped = [cassetto_server(port)], []
    path_env = env_path()
    for m in settings["mcp"]:
        if not m["on"]:
            continue
        exe = which(m["command"])
        if not exe:
            skipped.append(f"{m['name']}: {m['command']} isn't installed")
            continue
        env = {"PATH": path_env, **m["env"]}
        out.append({"name": m["name"], "command": exe, "args": m["args"], "env": [{"name": k, "value": v} for k, v in env.items()]})
    return out, skipped


def import_mcp(project_dirs: list[str] = ()) -> list[dict]:
    """The stdio MCP servers set up for other tools on this computer (Claude Code's ~/.claude.json and .mcp.json in
    the given folders, Claude Desktop, Cursor, VS Code's user mcp.json), to add with one click."""
    home = Path.home()
    files: list[tuple[str, Path]] = [("Claude Code", home / ".claude.json"),
                                     ("Claude Desktop", home / ".config" / "Claude" / "claude_desktop_config.json"),
                                     ("Claude Desktop", home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"),
                                     ("Cursor", home / ".cursor" / "mcp.json"),
                                     ("VS Code", home / ".config" / "Code" / "User" / "mcp.json"),
                                     ("VS Code", home / "Library" / "Application Support" / "Code" / "User" / "mcp.json")]
    if os.environ.get("APPDATA"):
        ad = Path(os.environ["APPDATA"])
        files += [("Claude Desktop", ad / "Claude" / "claude_desktop_config.json"), ("VS Code", ad / "Code" / "User" / "mcp.json")]
    files += [(".mcp.json", Path(d) / ".mcp.json") for d in project_dirs if d]
    out, seen = [], set()
    for src, f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        servers = (d.get("mcpServers") or d.get("servers") or {}) if isinstance(d, dict) else {}
        if src == "Claude Code" and isinstance(d, dict):
            for p in project_dirs:
                servers = {**servers, **((d.get("projects") or {}).get(str(p), {}).get("mcpServers") or {})}
        for name, s in (servers.items() if isinstance(servers, dict) else []):
            if not isinstance(s, dict) or s.get("type") not in (None, "stdio") or not s.get("command") or name in seen:
                continue
            m = clean_mcp({"name": name, "command": s["command"], "args": s.get("args"), "env": s.get("env")})
            if m:
                seen.add(name)
                out.append({**m, "from": src, "found": bool(which(m["command"]))})
    return out


def presets_mcp(godot: str = "") -> list[dict]:
    """MCP servers worth suggesting: Godot's (on when the linked game is a Godot game), Blender's."""
    is_godot = bool(godot) and (Path(godot).expanduser() / "project.godot").is_file()
    out = [{"name": "godot", "command": "npx", "args": ["-y", "@coding-solo/godot-mcp"], "env": {}, "on": is_godot,
            "from": "suggested", "note": "Runs, inspects and edits a Godot game.", "found": bool(which("npx"))},
           {"name": "blender", "command": "uvx", "args": ["blender-mcp"], "env": {}, "on": True, "from": "suggested",
            "note": "Drives Blender (needs its add-on running in Blender).", "found": bool(which("uvx"))}]
    if not godot:
        out[0]["note"] += " (No game is linked to this project.)"
    elif not is_godot:
        out[0]["note"] += " (The linked game isn't a Godot game.)"
    return out


def stamp() -> int:
    return int(time.time() * 1000)
