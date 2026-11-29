"""The contribution rules that code can check: branch names, commit messages, PR titles, what a diff may carry.

The same functions run in three places: Cassetto's contribution tools (before a commit, before a push), the git hooks
of the contribution workspace, and the CI on every pull request (`python -m cassetto.contrib.guard`). CONTRIBUTING.md
says the same rules in words; tests/test_contrib.py keeps the two in step.
"""
from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys

TYPES = ("feat", "fix", "docs", "refactor")                 # a contribution's kind: its branch and its PR title
COMMIT_TYPES = TYPES + ("test", "chore", "perf", "style", "build", "ci")   # a commit inside it may also be one of these
BRANCH = re.compile(r"^contrib/(feat|fix|docs|refactor)/([a-z0-9]+(?:-[a-z0-9]+)*)$")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SLUG_MAX = 48
CONVENTIONAL = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[a-z0-9][a-z0-9_./-]*)\))?(?P<bang>!)?: (?P<subject>\S.*)$")
SUBJECT_MAX = 72
BIG_FILE = 2_000_000          # bytes: a file this big doesn't go into a contribution

# paths that need a discussion (an issue) before a contribution changes them; CONTRIBUTING.md explains each
PROTECTED = (
    ("plastico/src/plastico/store.py", "the world's format on disk and its migrations"),
    ("src/cassetto/core/project.py", "the project's format on disk"),
    ("plastico/src/plastico/checks.py", "the structure checks (change them together with plastico/web/js/model.js)"),
    ("plastico/web/js/model.js", "the page's model (change it together with plastico/src/plastico/checks.py)"),
    ("plastico/src/plastico/connectors/base.py", "the connector API every game connector builds on"),
    ("src/cassetto/contrib/*", "the contribution workflow and its guards"),
    (".github/*", "the CI and the templates"),
    ("*/vendor/*", "vendored libraries"),
    ("packaging/*", "the desktop build"),
    ("pyproject.toml", "dependencies and the project's settings"),
    ("uv.lock", "the locked dependencies"),
    ("LICENSE", "the licence"),
)

# files that are never part of a contribution, whatever they hold
SECRET_FILES = (".env", ".env.*", "*.env", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "id_ecdsa*",
                "*.kdbx", ".npmrc", ".pypirc", ".netrc", "_netrc", "credentials*.json", "*credentials*", "secrets.*",
                "*.secret", ".claude/settings.local.json", "*.cassetto")
SECRET_TEXT = (
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}"), "a GitHub token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}"), "a GitHub token"),
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"), "an Anthropic API key"),
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}"), "an API key"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS key"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "a Google API key"),
    (re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"), "a Slack token"),
    (re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"), "a private key"),
    (re.compile(r"(?i)\b(?:password|passwd|secret|api_?key|access_?token)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"), "a password or key"),
)
# a person's own folders: a contribution names paths in the repo, not on someone's computer
PERSONAL_TEXT = (
    (re.compile(r"(?i)\b[A-Z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)(?!(?:Public|Default|you|me|name|user|username)\b|<|\{|%|\$)[^\\/\s\"'<>]+"),
     "a path in someone's Windows home"),
    (re.compile(r"/home/(?!(?:runner|user|you|me|name|username)/|<|\{|\$)[a-z_][a-z0-9_-]*/"), "a path in someone's home"),
    (re.compile(r"/Users/(?!(?:Shared|you|me|name|user|username)/|<|\{|\$)[A-Za-z][A-Za-z0-9._-]*/"), "a path in someone's macOS home"),
)


# --- names and messages ---
def branch_name(kind: str, slug: str) -> str:
    """contrib/<kind>/<slug>, after checking both: a refusal says what to give instead."""
    kind = str(kind or "").strip().lower()
    slug = str(slug or "").strip().lower()
    if kind not in TYPES:
        raise ValueError(f"The kind of change is one of {', '.join(TYPES)} (not {kind!r}).")
    if not SLUG.match(slug):
        raise ValueError(f"The short name is lowercase words with hyphens, such as state-ids (not {slug!r}).")
    if len(slug) > SLUG_MAX:
        raise ValueError(f"The short name is at most {SLUG_MAX} characters ({slug!r} has {len(slug)}).")
    return f"contrib/{kind}/{slug}"


def check_branch(name: str) -> list[str]:
    if BRANCH.match(name or ""):
        return []
    return [f"The branch {name!r} isn't contrib/<kind>/<short-name>, with the kind one of {', '.join(TYPES)} "
            "and the short name lowercase words with hyphens."]


def check_message(message: str, types: tuple[str, ...] = COMMIT_TYPES, what: str = "commit message") -> list[str]:
    """The problems with a Conventional Commits message (its first line), none if it is right."""
    lines = str(message or "").replace("\r\n", "\n").split("\n")
    head = lines[0].strip() if lines else ""
    m = CONVENTIONAL.match(head)
    if not m:
        return [f"The {what} {head!r} isn't `type(scope): what it does`, such as `feat(plastico): rename a state's id`."]
    out = []
    if m["type"] not in types:
        out.append(f"The {what} starts with {m['type']!r}: the kinds are {', '.join(types)}.")
    if len(head) > SUBJECT_MAX:
        out.append(f"The {what}'s first line has {len(head)} characters: keep it to {SUBJECT_MAX}.")
    if m["subject"].endswith("."):
        out.append(f"The {what}'s first line ends without a full stop.")
    if len(lines) > 1 and lines[1].strip():
        out.append(f"The {what}'s first line is followed by an empty line before the rest.")
    return out


def check_title(title: str, kind: str = "") -> list[str]:
    """A pull request's title: a Conventional Commits line of the contribution's own kind (it becomes the squash commit)."""
    out = check_message(title, TYPES, "pull request title")
    m = CONVENTIONAL.match(str(title or "").strip())
    if not out and kind and m and m["type"] != kind:
        out.append(f"The pull request title starts with {m['type']!r} but the branch is a {kind} one.")
    return out


# --- what a change carries ---
def protected_hits(paths: list[str]) -> list[dict]:
    out = []
    for p in paths:
        p = p.replace("\\", "/")
        for pat, why in PROTECTED:
            if fnmatch.fnmatchcase(p, pat) or (pat.startswith("*/") and fnmatch.fnmatchcase(p, pat[2:])):
                out.append({"path": p, "why": why})
                break
    return out


def secret_file(path: str) -> bool:
    p = path.replace("\\", "/")
    name = p.rsplit("/", 1)[-1].lower()
    return any(fnmatch.fnmatchcase(name, pat) or fnmatch.fnmatchcase(p.lower(), pat) for pat in SECRET_FILES) \
        and not name.endswith((".example", ".sample", ".template"))


def scan_diff(diff: str, sizes: dict[str, int] | None = None) -> list[dict]:
    """What a unified diff (git diff --no-color -U0) must not carry: secret files, secrets and personal paths in its
    added lines, big files. Each problem is {path, line, why}; the secret itself is never repeated."""
    out: list[dict] = []
    path, line_no = "", 0
    for raw in diff.replace("\r\n", "\n").split("\n"):
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            path = "" if path == "/dev/null" else path[2:] if path.startswith(("b/", "a/")) else path
            if path and secret_file(path):
                out.append({"path": path, "line": 0, "why": "a file that holds secrets or personal settings"})
            continue
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            line_no = int(m.group(1)) if m else 0
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            text = raw[1:]
            for rx, why in SECRET_TEXT + PERSONAL_TEXT:
                if rx.search(text):
                    out.append({"path": path, "line": line_no, "why": why})
                    break
            line_no += 1
    for p, n in (sizes or {}).items():
        if n > BIG_FILE:
            out.append({"path": p, "line": 0, "why": f"a big file ({n // 1000} kB): it doesn't go into the repository"})
    return out


# --- the CI's side: python -m cassetto.contrib.guard ---
def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cassetto.contrib.guard",
                                 description="Checks a pull request against Cassetto's contribution rules.")
    ap.add_argument("--title", help="the pull request's title")
    ap.add_argument("--branch", help="the pull request's branch (checked when --fork)")
    ap.add_argument("--fork", action="store_true", help="the pull request comes from a fork: its branch must be contrib/…")
    ap.add_argument("--commits", help="a git range (base..head): every commit's message is checked")
    ap.add_argument("--diff", help="a git range (base...head): the diff is scanned for secrets and personal paths")
    a = ap.parse_args(argv)
    problems: list[str] = []
    kind = ""
    if a.fork and a.branch is not None:
        problems += check_branch(a.branch)
        m = BRANCH.match(a.branch)
        kind = m.group(1) if m else ""
    if a.title is not None:
        problems += check_title(a.title, kind)
    if a.commits:
        for line in _git("log", "--no-merges", "--format=%h%x00%B%x01", a.commits).split("\x01"):
            if "\x00" in line:
                sha, msg = line.strip("\n").split("\x00", 1)
                problems += [f"{sha.strip()}: {p}" for p in check_message(msg.strip())]
    if a.diff:
        names = [n for n in _git("diff", "--name-only", "--diff-filter=AM", a.diff).splitlines() if n]
        for h in scan_diff(_git("diff", "--no-color", "-U0", a.diff)):
            problems.append(f"{h['path']}{':' + str(h['line']) if h['line'] else ''}: {h['why']}")
        for h in protected_hits(names):
            print(f"note: {h['path']} is {h['why']}: it needs a discussion in an issue first.")
    for p in problems:
        print(f"error: {p}")
    if not problems:
        print("The pull request follows the contribution rules.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
