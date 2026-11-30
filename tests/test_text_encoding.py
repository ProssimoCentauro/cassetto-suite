"""Every text file Cassetto reads or writes names its encoding.

Without one, Python uses the system's: UTF-8 on Linux and macOS, an old code page (cp1252…) on Windows. So code that
reads a file with a "’" in it works on the first two and breaks on Windows: a contributor on Linux never sees it, the
Windows check of their pull request fails (or, in Cassetto itself, a person on Windows gets the error). This test
reads the code (it runs nothing) and fails on every system, so it shows up before the pull request does.

Flagged, unless they say `encoding=`:
  - `x.read_text()` and `x.write_text(data)`
  - `open(path)` and `open(path, "w")` (text mode; "rb", "wb"… are bytes and need none)
  - `subprocess.run(…, text=True)` and the like (the output of git, gh… is decoded the same way)
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ["src", "plastico/src", "plastico/tests", "tests", "packaging"]
SKIP_PARTS = {"vendor", ".venv", "__pycache__", "node_modules"}


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _const(node):
    return node.value if isinstance(node, ast.Constant) else None


def problems_in(source: str, name: str = "<code>") -> list[str]:
    out = []
    for node in ast.walk(ast.parse(source, name)):
        if not isinstance(node, ast.Call) or _kw(node, "encoding") is not None:
            continue
        if any(k.arg is None for k in node.keywords):       # **options: can't tell, trust it
            continue
        f, what = node.func, None
        if isinstance(f, ast.Attribute) and f.attr == "read_text" and not node.args:
            what = "read_text() without encoding"
        elif isinstance(f, ast.Attribute) and f.attr == "write_text" and len(node.args) < 2:
            what = "write_text() without encoding"
        elif isinstance(f, ast.Name) and f.id == "open" and len(node.args) < 4:
            mode = node.args[1] if len(node.args) > 1 else _kw(node, "mode")
            m = "r" if mode is None else _const(mode)
            if not (isinstance(m, str) and "b" in m):          # a mode we can't read counts as text
                what = "open() in text mode without encoding"
        elif (_const(_kw(node, "text")) is True or _const(_kw(node, "universal_newlines")) is True):
            what = "text=True without encoding (the output is decoded with the system's code page)"
        if what:
            out.append(f"{name}:{node.lineno}: {what}")
    return out


def _files():
    for folder in FOLDERS:
        for p in sorted((ROOT / folder).rglob("*.py")):
            if not SKIP_PARTS & set(p.relative_to(ROOT).parts):
                yield p


def test_every_text_file_names_its_encoding():
    found = []
    for p in _files():
        found += problems_in(p.read_text(encoding="utf-8"), str(p.relative_to(ROOT)))
    assert not found, ("Name the encoding (encoding=\"utf-8\"), or Windows reads these with its own code page:\n  "
                       + "\n  ".join(found))


def test_the_check_tells_text_from_bytes():
    bad = """
from pathlib import Path
import subprocess
Path("a").read_text()
Path("a").write_text("x")
open("a")
open("a", "w")
open("a", mode="a")
subprocess.run(["git"], text=True)
"""
    good = """
from pathlib import Path
import subprocess, webbrowser
Path("a").read_text(encoding="utf-8")
Path("a").write_text("x", encoding="utf-8")
Path("a").read_bytes()
open("a", "rb")
open("a", mode="wb")
open("a", "w", encoding="utf-8")
webbrowser.open("http://x")
subprocess.run(["git"], text=True, encoding="utf-8")
subprocess.run(["git"], capture_output=True)
"""
    assert len(problems_in(bad)) == 6
    assert problems_in(good) == []
