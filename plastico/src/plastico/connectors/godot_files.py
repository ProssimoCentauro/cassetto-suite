"""What every Godot connector needs to read a project's files: project.godot, res:// paths and uids, the
scenes and scripts in it, which scripts and scenes each scene uses, and whether Godot has it open.

Nothing here knows a framework: SceneRouter, Popochiu or a home-made one are their connectors' business.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {".godot", ".git", ".import", "addons", "node_modules", "__pycache__", ".venv", "build", "export"}
_GODOT_EXE = re.compile(r"^godot(?![-_]?mcp)[\w.\-]*(\.exe)?$", re.I)
_HEAD_UID = re.compile(r'^\[gd_(?:scene|resource)[^\]]*\buid="(uid://[^"]+)"', re.M)
_EXT = re.compile(r'^\[ext_resource\b([^\]]*)\]', re.M)
_ATTR = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


def res_to_path(project: Path, res: str) -> Path:
    return Path(project) / str(res).removeprefix("res://")


def path_to_res(project: Path, f: Path) -> str:
    return "res://" + Path(f).resolve().relative_to(Path(project).resolve()).as_posix()


def snake(name: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", str(name))
    return re.sub(r"[^a-z0-9_]+", "_", s.lower()).strip("_")


def pascal(sid: str) -> str:
    return "".join(p.capitalize() for p in re.split(r"[_\W]+", sid) if p)


def is_godot_project(path) -> bool:
    try:
        return (Path(path).expanduser() / "project.godot").is_file()
    except OSError:
        return False


def read_project_godot(project: Path) -> dict:
    """The parts of project.godot Cassetto uses: name, main scene (a res:// path or a uid://), the config version
    (5 is Godot 4, 4 is Godot 3), the autoloads ({name: res path}) and the Godot features it was saved with."""
    out = {"name": Path(project).name, "main_scene": "", "config_version": 0, "autoloads": {}, "features": [],
           "user_dir": ""}
    f = Path(project) / "project.godot"
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    section = ""
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("["):
            section = line.strip("[]")
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if section == "" and k == "config_version":
            try:
                out["config_version"] = int(v)
            except ValueError:
                pass
        elif section == "application":
            sv = v.strip('"')
            if k == "config/name":
                out["name"] = sv.replace('\\"', '"')
            elif k == "run/main_scene":
                out["main_scene"] = sv
            elif k == "config/features":
                out["features"] = re.findall(r'"([^"]+)"', v)
            elif k == "config/custom_user_dir_name":
                out["user_dir"] = sv
        elif section == "autoload":
            out["autoloads"][k] = v.strip('"').lstrip("*")
    return out


def godot_major(meta: dict) -> int:
    """4 for a Godot 4 project, 3 for Godot 3 (config_version 4), 0 when it can't be told."""
    cv = meta.get("config_version") or 0
    if cv >= 5:
        return 4
    if cv == 4:
        return 3
    feats = " ".join(meta.get("features") or [])
    return 4 if re.search(r"\b4\.\d", feats) else 0


def project_files(project: Path, suffixes=(".tscn", ".gd", ".tres", ".scn"), skip=SKIP_DIRS, limit: int = 60000) -> list[Path]:
    """The project's files with those suffixes, leaving out add-ons, Godot's own folders and hidden folders."""
    out: list[Path] = []
    project = Path(project)
    for d, dirs, files in os.walk(project):
        dirs[:] = sorted(x for x in dirs if x not in skip and not x.startswith("."))
        for name in sorted(files):
            if name.endswith(suffixes):
                out.append(Path(d) / name)
                if len(out) >= limit:
                    return out
    return out


def fingerprint(files: list[Path]) -> tuple:
    """Changes whenever one of these files changes, appears or goes."""
    newest = 0
    for f in files:
        try:
            newest = max(newest, f.stat().st_mtime_ns)
        except OSError:
            pass
    return (len(files), newest)


class Index:
    """The project's scenes and scripts, read once per scan: each scene's header, its resources (scripts and
    scenes it uses), the scenes that instance it, and the uids, so a uid:// can be turned back into a path."""

    def __init__(self, project: Path, files: list[Path] | None = None):
        self.project = Path(project).resolve()
        self.files = files if files is not None else project_files(self.project)
        self.uids: dict[str, str] = {}
        self.ext: dict[str, list[dict]] = {}       # scene res -> [{type, path, id, uid}]
        self.text: dict[str, str] = {}
        for f in self.files:
            if f.suffix not in (".tscn", ".tres"):
                continue
            res = path_to_res(self.project, f)
            try:
                t = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            self.text[res] = t
            m = _HEAD_UID.search(t)
            if m:
                self.uids[m.group(1)] = res
            self.ext[res] = [dict(_ATTR.findall(m.group(1))) for m in _EXT.finditer(t)]
        for f in self.files:   # scripts' uids live next to them (Godot 4.4+: x.gd.uid)
            if f.suffix == ".gd":
                u = f.with_name(f.name + ".uid")
                try:
                    if u.is_file():
                        self.uids[u.read_text(encoding="utf-8").strip()] = path_to_res(self.project, f)
                except OSError:
                    pass
        for refs in self.ext.values():
            for r in refs:
                if r.get("uid") and r.get("path"):
                    self.uids.setdefault(r["uid"], r["path"])

    def resolve(self, ref: str) -> str:
        """A res:// path for a res:// path or a uid:// one ("" when the uid isn't known)."""
        ref = str(ref or "")
        if ref.startswith("uid://"):
            return self.uids.get(ref, "")
        return ref

    def scenes(self) -> list[str]:
        return sorted(r for r in self.text if r.endswith(".tscn"))

    def scripts(self) -> list[str]:
        return sorted(path_to_res(self.project, f) for f in self.files if f.suffix == ".gd")

    def uses(self, scene_res: str, kind: str) -> list[str]:
        """The res paths of the Script / PackedScene resources a scene loads."""
        out = []
        for r in self.ext.get(scene_res, []):
            p = r.get("path") or self.resolve(r.get("uid", ""))
            if r.get("type") == kind and p:
                out.append(p)
        return out

    def instanced_by(self) -> dict[str, list[str]]:
        """{scene res: [the scenes that instance it]}."""
        out: dict[str, list[str]] = {}
        for s in self.scenes():
            for child in self.uses(s, "PackedScene"):
                if child.endswith(".tscn") and child != s:
                    out.setdefault(child, []).append(s)
        return out


def editor_open(project: Path) -> bool:
    """True if a Godot process has this project open (editor or game). Connectors never write then.
    Linux reads /proc; elsewhere there is no cheap way, so it says False and Godot's own reload prompt warns."""
    if not sys.platform.startswith("linux"):
        return False
    project = Path(project).resolve()
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return False
    for pid in pids:
        try:
            raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            continue
        if not raw:
            continue
        parts = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]
        try:
            cwd = Path(os.readlink(f"/proc/{pid}/cwd"))
        except OSError:
            cwd = None
        if godot_holds(parts, cwd, project):
            return True
    return False


def godot_holds(parts: list[str], cwd: Path | None, project: Path) -> bool:
    """True if this command line (run in `cwd`) is a Godot editor or game with `project` open. Whole paths are
    compared, never names inside the line: a game folder called "g" or "game" isn't open because some Godot is."""
    exe = os.path.basename(parts[0]).lower() if parts else ""
    flatpak = exe == "flatpak" and any("org.godotengine.godot" in a.lower() for a in parts)
    if not (flatpak or _GODOT_EXE.match(exe)):
        return False   # node, npm, shells (a Godot MCP server runs from the project folder too)
    if "--headless" in parts:
        return False   # a test or a script run: not an editor holding the files
    project = Path(project).resolve()
    for a in parts[1:]:
        a = a.split("=", 1)[1] if a.startswith("--") and "=" in a else a
        if not a or a.startswith("-") or a.startswith("res://"):
            continue
        try:
            p = Path(a).expanduser()
            if not p.is_absolute():
                if cwd is None:
                    continue
                p = cwd / p
            p = p.resolve()
        except (OSError, ValueError):
            continue
        if p == project or p == project / "project.godot":
            return True
    try:   # opened from the Project Manager: the editor's working directory is the project
        return cwd is not None and cwd.resolve() == project
    except OSError:
        return False


def godot_command() -> list[str]:
    """How to run Godot here, as a command line ([] when none is found). In order: $CASSETTO_GODOT, godot /
    godot4 on the PATH, the flatpak, the usual macOS and Windows places."""
    import shutil
    env = os.environ.get("CASSETTO_GODOT", "").strip()
    if env:
        return env.split()
    for name in ("godot", "godot4", "Godot", "godot.exe", "Godot.exe"):
        p = shutil.which(name)
        if p:
            return [p]
    if shutil.which("flatpak"):
        for base in (Path.home() / ".local/share/flatpak", Path("/var/lib/flatpak")):
            if (base / "app" / "org.godotengine.Godot").is_dir():
                return ["flatpak", "run", "org.godotengine.Godot"]
    for p in (Path("/Applications/Godot.app/Contents/MacOS/Godot"),
              Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Godot" / "Godot.exe"):
        if p.is_file():
            return [str(p)]
    return []


def user_data_dirs(project: Path) -> list[Path]:
    """Where Godot keeps this game's user data (saves, settings) on this computer, the ones that exist first."""
    meta = read_project_godot(project)
    name = meta["user_dir"] or meta["name"]
    home = Path.home()
    cands = [home / ".var/app/org.godotengine.Godot/data/godot/app_userdata" / name,
             Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")) / "godot/app_userdata" / name,
             home / "Library/Application Support/Godot/app_userdata" / name]
    if os.environ.get("APPDATA"):
        cands.append(Path(os.environ["APPDATA"]) / "Godot" / "app_userdata" / name)
    if meta["user_dir"]:
        cands += [home / ".var/app/org.godotengine.Godot/data" / name,
                  Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")) / name]
    return cands
