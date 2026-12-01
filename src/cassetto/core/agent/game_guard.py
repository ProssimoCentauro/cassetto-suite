"""The agent and a game its editor has open: while the linked game's editor (or the game itself) holds it, the agent
doesn't change the game in any way. It is told so with each message, and asks the person to close the editor before
it starts. A change it tries anyway (its own file tools, a command in the game's folder, another MCP server) is
refused here: the panel's guard says no to it, or stops the turn, and says why.

The connector says whether the game is held and in what words (integrations.game.in_use): no engine names here.
What counts as a change is read from the ACP tool call: its kind (edit, delete, move), the files it names, a shell
command that writes, an MCP tool whose name writes and that names the game's folder. Reading is always fine."""
from __future__ import annotations

import os
import re
from pathlib import Path

# a shell command that writes files: sed -i, mv, rm, cp, tee, a redirect into a file, git that rewrites the tree…
_WRITE_CMD = re.compile(
    r"(?:^|[\s;&|(])(?:sed\s+(?:-\w*\s+)*-i|perl\s+(?:-\w*\s+)*-i|mv|rm|rmdir|cp|tee|touch|truncate|install|ln|rsync|"
    r"git\s+(?:checkout|restore|reset|apply|stash|clean|mv|rm|merge|rebase|pull|cherry-pick|revert))(?=\s|$)"
    r"|(?<![0-9&>])>>?\s*(?!&|/dev/null)[^\s|;&]")
# an MCP tool that changes things, by its name
_WRITE_NAME = re.compile(r"(save|add|create|update|delete|remove|move|rename|write|set|import|edit|put|replace|build|"
                         r"load|export|attach|apply|generate|make|new)", re.I)
_PATH_KEYS = ("file_path", "path", "notebook_path", "filePath", "target", "destination", "dest", "source", "old_path",
              "new_path", "to", "from")
NOTE_HEAD = "[Cassetto note: "


def what_to_keep(raw: dict) -> dict:
    """The part of a tool call's input the guard reads (paths, a command, short values naming a project), small."""
    out = {}
    for k, v in raw.items():
        if k in _PATH_KEYS or k == "command" or (isinstance(v, str) and len(v) < 400 and "/" in v):
            out[k] = v[:2000] if isinstance(v, str) else [str(x)[:400] for x in v[:40]] if isinstance(v, list) else v
    return out


def _in_game(q: Path, game: Path) -> Path | None:
    """q's path inside the game's folder, or None. Also on a disk that ignores case (macOS, Windows), where
    /Game/A.txt and /game/a.txt are one file: the folder is recognised by being the same one, not by its spelling."""
    if q == game or game in q.parents:
        return q.relative_to(game)
    try:
        here = game.stat()
    except OSError:
        return None
    for i, d in enumerate([q, *q.parents]):
        try:
            if os.path.samestat(d.stat(), here):
                return Path(*q.parts[len(d.parts):]) if i else Path()
        except OSError:
            continue
    return None


def _resolved(p: str, game: Path, cwd: Path | None) -> Path:
    q = Path(p).expanduser()
    return (q if q.is_absolute() else (cwd or game) / q).resolve()


def _inside(p: str, game: Path, cwd: Path | None) -> bool:
    if not p:
        return False
    try:
        return _in_game(_resolved(p, game, cwd), game) is not None
    except (OSError, ValueError, RuntimeError):
        return False


def _short(p: str, game: Path, cwd: Path | None) -> str:
    """A file of the game as the person knows it: its path in the game's folder."""
    try:
        rel = _in_game(_resolved(p, game, cwd), game)
    except (OSError, ValueError, RuntimeError):
        rel = None
    return p if rel is None else (rel.as_posix() if rel.parts else "the game's folder")


def _abs_paths(cmd: str) -> list[str]:
    return re.findall(r"(?:^|[\s'\"=])(/[^\s'\";|&]+)", cmd)


def changes_game(tool: dict, game: Path, cwd: Path | None, server: str = "", name: str = "") -> str:
    """What a tool call would change in the game ('res://… / a file', 'a command', 'Godot MCP: save_scene'), or ''
    when it doesn't change it (it reads, or works elsewhere). `tool`: kind, locations [{path}], rawInput (dict)."""
    game = Path(game).resolve()
    kind = str(tool.get("kind") or "")
    raw = tool.get("rawInput") if isinstance(tool.get("rawInput"), dict) else {}
    if server == "cassetto":
        return ""                       # Cassetto's own tools check the game themselves
    if kind in ("edit", "delete", "move"):
        paths = [str(l.get("path") or "") for l in tool.get("locations") or [] if isinstance(l, dict)]
        paths += [str(raw[k]) for k in _PATH_KEYS if isinstance(raw.get(k), str)]
        hit = next((p for p in paths if _inside(p, game, cwd)), "")
        if hit:
            return _short(hit, game, cwd)
        if not paths and cwd is not None and _inside(str(cwd), game, None):
            return "a file in the game's folder"
        return ""
    cmd = raw.get("command") if isinstance(raw.get("command"), str) else ""
    if isinstance(raw.get("command"), list):
        cmd = " ".join(str(x) for x in raw["command"])
    if cmd and (kind == "execute" or not kind or kind == "other") and _WRITE_CMD.search(cmd):
        absolute = _abs_paths(cmd)
        in_game = any(_inside(p, game, cwd) for p in absolute)
        works_in_game = cwd is not None and _inside(str(cwd), game, None)
        if in_game or (works_in_game and not absolute) or str(game) in cmd:
            return f"the command `{cmd[:120]}`"
        return ""
    if server and name and _WRITE_NAME.search(name):
        text = " ".join(str(v) for v in raw.values() if isinstance(v, (str, int, float)))
        if str(game) in text or any(_inside(str(v), game, cwd) for v in raw.values() if isinstance(v, str) and "/" in v):
            return f"{server}: {name}"
    return ""


def message_note(why: str) -> str:
    """What goes with each message while the game is held: ask before changing the game, don't work around it."""
    return (f"{NOTE_HEAD}{why}. Don't change the game while it is: not with Cassetto's tools, not with your own file "
            "tools or commands in its folder, not with another MCP server, not through copies. If what they ask needs a "
            "change to the game, first ask the person whether they can close it (saving their work there), and wait for "
            "them to say it is closed before you start. Reading the game is fine. Changes to Cassetto's own project "
            "(the world plan, charts, characters, conversations) are fine too.]")


def refused_note(what: str, why: str) -> str:
    """Told to the agent with the next message after a change was refused."""
    return (f"{NOTE_HEAD}Cassetto refused your change to {what}: {why}. Nothing else was changed for you. Ask the person "
            "whether they can close it, and go on once they say it is closed; don't try another way.]")


def tool_hint(why: str) -> str:
    """Added to a Cassetto tool's refusal while the game is held."""
    return (f" ({why}. Don't change the game's files another way, with your own tools, a command or another MCP "
            "server: ask the person whether they can close it, wait for their answer, then try again.)")
