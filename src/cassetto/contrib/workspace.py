"""The contribution workspace: a fork, a clone Cassetto keeps for itself, and one git worktree per contribution.

    <config>/contrib/
        repo/                 a clone of the person's fork; its own checkout stays on the default branch, untouched
            .git/cassetto-hooks/   pre-commit and pre-push hooks (core.hooksPath), shared by every worktree
        work/<id>/            one contribution: a worktree on its own branch, the agent's working folder
        state.json            the contributions and what was checked, prepared and opened

Remotes: `origin` is the fork (where pushes go), `upstream` the official repository (read only: its push URL is
disabled). Only this module pushes, only to origin, only a contrib/ branch, never with --force; the hooks refuse
anything else even when someone runs git by hand. Commands are argument lists (no shell): Windows, macOS, Linux.

The agent works without the person's GitHub credentials (agent_env): its `gh` isn't signed in, and its git has no
credential helper and no SSH. The remotes are https URLs, so fetching (a public repository) needs nothing, and a push
gets the credentials from `gh` only here, when the person has pressed the button. An agent that meant to get round
this could (it runs as the same user, on the same computer); none can do it by mistake.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

from ..paths import config_dir
from . import checks as checks_mod
from . import guard, rules

UPSTREAM = "cristianorocchi/cassetto-suite"
HOST = "github.com"
STATE_FORMAT = "cassetto.contrib"
NO_PUSH = "no-push://upstream-is-read-only"
PUSH_TOKEN = "CASSETTO_CONTRIB_PUSH"
WIP = "contrib/wip/"           # a contribution's branch until its scope is agreed (the hooks refuse commits on it)
GIT_TIMEOUT = 600

PRE_COMMIT = """#!/bin/sh
# Cassetto's contribution workspace: commits go on a contrib/<kind>/<short-name> branch only.
b=$(git symbolic-ref --short HEAD 2>/dev/null)
case "$b" in
  contrib/feat/*|contrib/fix/*|contrib/docs/*|contrib/refactor/*) exit 0 ;;
esac
echo "Cassetto: commits go on a contrib/<kind>/<short-name> branch, not on '$b' (agree the scope first: contrib_start)." >&2
exit 1
"""

PRE_PUSH = """#!/bin/sh
# Cassetto's contribution workspace: only Cassetto pushes (after the person confirms in the panel), only to the fork,
# only contrib/ branches, never rewriting history.
if [ "$%(token)s" != "1" ]; then
  echo "Cassetto: pushes go through the agent panel's 'Open the pull request' button, after you confirm." >&2
  exit 1
fi
if [ "$1" != "origin" ]; then
  echo "Cassetto: pushes go to your fork (origin) only, never to '$1'." >&2
  exit 1
fi
while read lref lsha rref rsha; do
  case "$rref" in
    refs/heads/contrib/feat/*|refs/heads/contrib/fix/*|refs/heads/contrib/docs/*|refs/heads/contrib/refactor/*) ;;
    *) echo "Cassetto: only contrib/ branches are pushed (not $rref)." >&2; exit 1 ;;
  esac
  case "$lsha" in *[!0]*) ;; *) echo "Cassetto: pushes don't delete branches." >&2; exit 1 ;; esac
  case "$rsha" in
    *[!0]*)
      if ! git merge-base --is-ancestor "$rsha" "$lsha" 2>/dev/null; then
        echo "Cassetto: that push would rewrite the branch's history (a force push): refused." >&2
        exit 1
      fi ;;
  esac
done
exit 0
""" % {"token": PUSH_TOKEN}


class ContribError(ValueError):
    """Something the person (or the agent) can act on: the message says what and how."""


def _now() -> int:
    return int(time.time() * 1000)


def _what_went_wrong(text: str) -> list[str]:
    """A failed command's own words: its error, not the usage text a CLI prints after it, nor git's hints."""
    lines = [l.rstrip() for l in text.splitlines()]
    for i, l in enumerate(lines):
        if l.strip().upper() in ("USAGE", "USAGE:", "FLAGS", "FLAGS:") or l.startswith("Usage:"):
            lines = lines[:i]
            break
    lines = [l for l in lines if l.strip() and not l.startswith("hint:")]
    return (lines[:3] + ["…"] + lines[-3:]) if len(lines) > 6 else lines or [text.strip()[:300]]


class Workspace:
    """Every contribution of this person. `gh` is the GitHub CLI's argv (tests give a fake one); `url_for(owner,
    repo)` the git URL of a GitHub repository (tests point it at local bare repositories)."""

    def __init__(self, root: Path | None = None, upstream: str = "", gh: list[str] | None = None,
                 url_for=None, which=shutil.which):
        self.root = Path(root) if root else config_dir() / "contrib"
        self.upstream = upstream or os.environ.get("CASSETTO_CONTRIB_UPSTREAM") or UPSTREAM
        if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", self.upstream):
            raise ValueError(f"The upstream repository is owner/name (not {self.upstream!r}).")
        self.which = which
        self._gh = gh
        self._url_for = url_for
        self._lock = threading.RLock()
        self._login: dict = {}

    # --- running programs ---
    @property
    def repo(self) -> Path:
        return self.root / "repo"

    def gh_argv(self) -> list[str]:
        if self._gh:
            return list(self._gh)
        exe = self.which("gh")
        if not exe:
            raise ContribError("The GitHub CLI (gh) isn't installed: get it from https://cli.github.com, then try again.")
        return [exe]

    def _env(self, extra: dict | None = None) -> dict:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1",
               "GIT_EDITOR": "true", "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8")}
        env.pop(PUSH_TOKEN, None)
        return {**env, **(extra or {})}

    def _run(self, argv: list[str], cwd: Path | None = None, extra_env: dict | None = None, check: bool = True,
             timeout: float = GIT_TIMEOUT, input_text: str | None = None) -> subprocess.CompletedProcess:
        try:
            p = subprocess.run(argv, cwd=str(cwd) if cwd else None, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout, env=self._env(extra_env), input=input_text)
        except FileNotFoundError as e:
            raise ContribError(f"{argv[0]} isn't installed.") from e
        except subprocess.TimeoutExpired as e:
            raise ContribError(f"{Path(argv[0]).name} {' '.join(argv[1:3])} took too long and was stopped.") from e
        if check and p.returncode != 0:
            said = _what_went_wrong(p.stderr.strip() or p.stdout.strip() or f"exit code {p.returncode}")
            raise ContribError(f"{Path(argv[0]).name} {' '.join(a for a in argv[1:3] if not a.startswith('-'))} failed: "
                               + "\n".join(said))
        return p

    def git(self, *args: str, cwd: Path | None = None, **kw) -> str:
        exe = self.which("git")
        if not exe:
            raise ContribError("git isn't installed: get it from https://git-scm.com, then try again.")
        return self._run([exe, *args], cwd=cwd or self.repo, **kw).stdout

    def gh(self, *args: str, **kw) -> str:
        return self._run([*self.gh_argv(), *args], **kw).stdout

    def url(self, owner: str, name: str) -> str:
        """Always https, whatever the person's git protocol: fetching needs no credentials, pushing gets gh's."""
        if self._url_for:
            return self._url_for(owner, name)
        return f"https://{HOST}/{owner}/{name}.git"

    def _with_gh_credentials(self) -> list[str]:
        """git -c options: GitHub credentials from gh for this one command (and no other helper, no prompt)."""
        helper = " ".join('"' + a.replace("\\", "/").replace('"', '') + '"' for a in self.gh_argv())
        return ["-c", "credential.helper=", "-c", f"credential.helper=!{helper} auth git-credential"]

    def agent_env(self) -> dict:
        """What the agent's process gets instead of the person's GitHub credentials (None takes a variable out)."""
        empty = self.root / "agent-gh"
        empty.mkdir(parents=True, exist_ok=True)
        refuse = "echo Cassetto: pushes go through the agent panel >&2; false"
        return {"GH_CONFIG_DIR": str(empty), "GH_TOKEN": None, "GITHUB_TOKEN": None, "GH_ENTERPRISE_TOKEN": None,
                "GITHUB_ENTERPRISE_TOKEN": None, "GH_HOST": None,
                "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "credential.helper", "GIT_CONFIG_VALUE_0": "",
                "GIT_CONFIG_KEY_1": "core.sshCommand", "GIT_CONFIG_VALUE_1": refuse, "GIT_SSH_COMMAND": refuse,
                "GIT_SSH": None, "SSH_AUTH_SOCK": None, "GIT_ASKPASS": None, "SSH_ASKPASS": None,
                "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", PUSH_TOKEN: None}

    # --- the state on disk ---
    def _state_path(self) -> Path:
        return self.root / "state.json"

    def state(self) -> dict:
        try:
            d = json.loads(self._state_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict) or d.get("format") != STATE_FORMAT:
            d = {}
        return {"format": STATE_FORMAT, "version": 1, "login": str(d.get("login") or ""),
                "fork": str(d.get("fork") or ""), "default": str(d.get("default") or ""),
                "contributions": [c for c in d.get("contributions") or [] if isinstance(c, dict) and c.get("id")]}

    def _save(self, st: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self._state_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self._state_path())

    def get(self, cid: str) -> dict:
        c = next((c for c in self.state()["contributions"] if c["id"] == cid), None)
        if c is None:
            raise ContribError(f"There is no contribution {cid}.")
        return c

    def _update(self, cid: str, **fields) -> dict:
        with self._lock:
            st = self.state()
            for c in st["contributions"]:
                if c["id"] == cid:
                    c.update(fields, updated=_now())
                    self._save(st)
                    return c
        raise ContribError(f"There is no contribution {cid}.")

    def latest_open(self) -> dict | None:
        open_ = [c for c in self.state()["contributions"] if c.get("status") != "closed" and Path(c["worktree"]).is_dir()]
        return max(open_, key=lambda c: c.get("updated", 0)) if open_ else None

    # --- 1. git, gh, the sign-in ---
    def doctor(self) -> dict:
        """What this computer has: git, gh, a GitHub sign-in. Each missing thing says how to get it."""
        out = {"git": bool(self.which("git")), "gh": False, "signed_in": False, "login": "", "problems": []}
        if not out["git"]:
            out["problems"].append({"what": "git", "fix": "Install git from https://git-scm.com, then try again."})
        try:
            argv = self.gh_argv()
            out["gh"] = True
        except ContribError:
            out["problems"].append({"what": "gh", "fix": "Install the GitHub CLI from https://cli.github.com, then try again."})
            return out
        p = self._run([*argv, "auth", "status", "--hostname", HOST], check=False, timeout=60)
        out["signed_in"] = p.returncode == 0
        if out["signed_in"]:
            try:
                out["login"] = json.loads(self.gh("api", "user", timeout=60)).get("login", "")
            except (ContribError, ValueError):
                pass
        else:
            out["problems"].append({"what": "signin", "fix": "Sign in to GitHub (the button below opens github.com)."})
        return out

    def login_start(self) -> dict:
        """`gh auth login --web`: gh prints a one-time code, the person types it on github.com/login/device. Never a
        token in the chat. Returns {code, url}; login_state() says when it is done."""
        with self._lock:
            if self._login.get("proc") and self._login["proc"].poll() is None:
                return {"code": self._login.get("code", ""), "url": self._login.get("url", ""), "state": "waiting"}
            argv = [*self.gh_argv(), "auth", "login", "--web", "--hostname", HOST, "--git-protocol", "https"]
            env = self._env()
            env.pop("GH_PROMPT_DISABLED", None)
            proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", env=env)
            self._login = {"proc": proc, "code": "", "url": "https://github.com/login/device", "log": []}
        got = threading.Event()

        def read():
            for line in proc.stdout:            # type: ignore[union-attr]
                self._login["log"].append(line.rstrip())
                m = re.search(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b", line)
                if m and not self._login["code"]:
                    self._login["code"] = m.group(1)
                    got.set()
                u = re.search(r"https://\S+/login/device\S*", line)
                if u:
                    self._login["url"] = u.group(0)
                if "Press Enter" in line or "press Enter" in line:
                    try:
                        proc.stdin.write("\n")  # type: ignore[union-attr]
                        proc.stdin.flush()      # type: ignore[union-attr]
                    except OSError:
                        pass
            got.set()
        threading.Thread(target=read, daemon=True, name="gh-login").start()
        got.wait(30)
        if self._login["code"]:
            try:
                webbrowser.open(self._login["url"])
            except Exception:  # noqa: BLE001 - no browser: the panel shows the link
                pass
        return {"code": self._login["code"], "url": self._login["url"],
                "state": "waiting" if proc.poll() is None else ("done" if proc.returncode == 0 else "failed"),
                "log": self._login["log"][-6:]}

    def login_state(self) -> str:
        proc = self._login.get("proc")
        if proc is None:
            return "none"
        if proc.poll() is None:
            return "waiting"
        if proc.returncode == 0:
            self._run([*self.gh_argv(), "auth", "setup-git", "--hostname", HOST], check=False, timeout=60)
            return "done"
        return "failed"

    # --- 2. the fork, the clone, the remotes, the hooks ---
    def prepare(self, say=lambda text: None) -> dict:
        """Makes (or brings up to date) the person's fork and Cassetto's clone of it. Safe to run again."""
        with self._lock:
            doc = self.doctor()
            if doc["problems"]:
                raise ContribError(" ".join(p["fix"] for p in doc["problems"]))
            login = doc["login"]
            if not login:
                raise ContribError("GitHub didn't say who is signed in: try `gh auth status`.")
            owner, name = self.upstream.split("/")
            info = json.loads(self.gh("api", f"repos/{self.upstream}", timeout=60))
            default = info.get("default_branch") or "main"
            if login.lower() == owner.lower():
                raise ContribError(f"You own {self.upstream}: contributions come from forks, and your own repository "
                                   "can't be forked into itself. Work on a branch in a checkout instead.")
            say(f"Making sure you have a fork of {self.upstream}…")
            self.gh("repo", "fork", self.upstream, "--clone=false", timeout=120)   # (--remote isn't allowed with a repo)
            fork = f"{login}/{name}"
            for _ in range(10):                         # a new fork takes a moment to appear
                p = self._run([*self.gh_argv(), "api", f"repos/{fork}"], check=False, timeout=60)
                if p.returncode == 0:
                    parent = (json.loads(p.stdout).get("parent") or {}).get("full_name", "")
                    if parent.lower() != self.upstream.lower():
                        raise ContribError(f"{fork} exists but isn't a fork of {self.upstream}: rename it on GitHub, "
                                           "then try again.")
                    break
                time.sleep(2)
            else:
                raise ContribError(f"The fork {fork} didn't appear on GitHub: try again in a minute.")
            self.root.mkdir(parents=True, exist_ok=True)
            up_url, fork_url = self.url(owner, name), self.url(login, name)
            if not (self.repo / ".git").exists():
                say("Downloading Cassetto's code (the first time only)…")
                self.git(*self._with_gh_credentials(), "clone", "--origin", "upstream", up_url, str(self.repo),
                         cwd=self.root, timeout=1800)
            remotes = self.git("remote").split()
            for rname, rurl in (("origin", fork_url), ("upstream", up_url)):
                self.git("remote", "set-url" if rname in remotes else "add", rname, rurl)
            self.git("config", "remote.upstream.pushurl", NO_PUSH)
            self.git("config", "push.default", "nothing")
            self._hooks()
            self._identity(login)
            say("Bringing it up to date…")
            self.git(*self._with_gh_credentials(), "fetch", "--prune", "upstream", timeout=1800)
            self.git(*self._with_gh_credentials(), "fetch", "--prune", "origin", check=False, timeout=1800)
            st = self.state()
            st.update(login=login, fork=fork, default=default)
            self._save(st)
            return {"login": login, "fork": fork, "upstream": self.upstream, "default": default, "repo": str(self.repo)}

    def _hooks(self) -> None:
        d = self.repo / ".git" / "cassetto-hooks"
        d.mkdir(parents=True, exist_ok=True)
        for name, body in (("pre-commit", PRE_COMMIT), ("pre-push", PRE_PUSH)):
            f = d / name
            f.write_text(body, encoding="utf-8", newline="\n")
            f.chmod(f.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.git("config", "core.hooksPath", d.as_posix())

    def _identity(self, login: str) -> None:
        """Commits carry the person's GitHub name and their private no-reply address, never their own email."""
        try:
            u = json.loads(self.gh("api", "user", timeout=60))
        except (ContribError, ValueError):
            u = {}
        uid = u.get("id")
        self.git("config", "user.name", str(u.get("name") or login))
        self.git("config", "user.email", f"{uid}+{login}@users.noreply.github.com" if uid else f"{login}@users.noreply.github.com")

    # --- 3. a contribution ---
    def new(self) -> dict:
        """A new worktree on a branch of its own, from the official default branch as it is now."""
        with self._lock:
            st = self.state()
            if not st["default"] or not (self.repo / ".git").exists():
                raise ContribError("The workspace isn't ready: prepare it first.")
            cid = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
            wt = self.root / "work" / cid
            branch = WIP + cid
            self.git("worktree", "add", "-b", branch, str(wt), f"upstream/{st['default']}", timeout=600)
            c = {"id": cid, "worktree": str(wt), "branch": branch, "kind": "", "slug": "", "scope": "",
                 "base": st["default"], "status": "open", "created": _now(), "updated": _now(),
                 "checks": None, "prepared": None, "pr": ""}
            st["contributions"].append(c)
            self._save(st)
            return c

    def start(self, cid: str, kind: str, slug: str, scope: str) -> dict:
        """The scope agreed with the person: the branch gets its real name."""
        c = self.get(cid)
        branch = guard.branch_name(kind, slug)
        scope = " ".join(str(scope or "").split())
        if len(scope) < 10:
            raise ContribError("Say the agreed scope in a sentence or two (what changes, and what doesn't).")
        if c["pr"]:
            raise ContribError(f"This contribution's pull request is open already ({c['pr']}): its branch keeps its name.")
        wt = Path(c["worktree"])
        if branch != c["branch"]:
            taken = self.git("branch", "--list", branch, cwd=wt).strip()
            if taken:
                raise ContribError(f"There is a branch {branch} already: pick another short name.")
            self.git("branch", "-m", c["branch"], branch, cwd=wt)
        return self._update(cid, branch=branch, kind=kind.strip().lower(), slug=slug.strip().lower(), scope=scope[:1000])

    def changes(self, cid: str) -> dict:
        c = self.get(cid)
        wt = Path(c["worktree"])
        status = [l for l in self.git("status", "--porcelain=v1", "-uall", cwd=wt).splitlines() if l.strip()]
        base = f"upstream/{c['base']}"
        commits = [l for l in self.git("log", "--format=%h %s", f"{base}..HEAD", cwd=wt).splitlines() if l]
        files = [l for l in self.git("diff", "--name-only", f"{base}...HEAD", cwd=wt).splitlines() if l]
        behind = int(self.git("rev-list", "--count", f"HEAD..{base}", cwd=wt).strip() or 0)
        return {"branch": c["branch"], "uncommitted": status, "commits": commits, "files": files, "behind": behind,
                "head": self.git("rev-parse", "HEAD", cwd=wt).strip()}

    def run_checks(self, cid: str) -> dict:
        c = self.get(cid)
        wt = Path(c["worktree"])
        head = self.git("rev-parse", "HEAD", cwd=wt).strip()
        dirty = bool(self.git("status", "--porcelain", cwd=wt).strip())
        res = checks_mod.run(wt, which=self.which)
        self._update(cid, checks={"ok": res["ok"], "head": head, "dirty": dirty, "at": _now(),
                                  "summary": [{"name": r["name"], "ok": r["ok"]} for r in res["checks"]]})
        return res

    def _scan(self, wt: Path, *diff_args: str) -> list[dict]:
        diff = self.git("diff", "--no-color", "-U0", *diff_args, cwd=wt)
        sizes = {}
        for name in self.git("diff", "--name-only", "--diff-filter=AM", *diff_args, cwd=wt).splitlines():
            f = wt / name
            if f.is_file():
                sizes[name] = f.stat().st_size
        return guard.scan_diff(diff, sizes)

    def commit(self, cid: str, message: str) -> dict:
        """Everything changed in the worktree, as one commit, after the checks on the message and the diff."""
        c = self.get(cid)
        wt = Path(c["worktree"])
        if c["branch"].startswith(WIP) or guard.check_branch(c["branch"]):
            raise ContribError("Agree the scope with the person first (contrib_start names the branch).")
        problems = guard.check_message(message)
        if problems:
            raise ContribError(" ".join(problems))
        self.git("add", "-A", cwd=wt)
        if not self.git("diff", "--cached", "--name-only", cwd=wt).strip():
            raise ContribError("Nothing has changed since the last commit.")
        hits = self._scan(wt, "--cached")
        if hits:
            self.git("reset", "-q", cwd=wt)
            raise ContribError("Not committed: the change carries " + "; ".join(
                f"{h['why']} in {h['path']}{':' + str(h['line']) if h['line'] else ''}" for h in hits[:10])
                + ". Take it out (or add the file to .gitignore), then commit again.")
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as f:
            f.write(message.strip() + "\n")
            msg_file = f.name
        try:
            self.git("commit", "-q", "-F", msg_file, cwd=wt)
        finally:
            os.unlink(msg_file)
        sha = self.git("rev-parse", "--short", "HEAD", cwd=wt).strip()
        self._update(cid, prepared=None)
        return {"commit": sha, "message": message.strip().splitlines()[0],
                "files": self.git("show", "--name-only", "--format=", "HEAD", cwd=wt).split()}

    # --- 4. the pull request ---
    def prepare_pr(self, cid: str, title: str, fields: dict) -> dict:
        """Everything the person sees before saying yes: refused unless the work is committed, checked and clean.
        `fields` fill the template's sections (what, why, how_to_try); Cassetto writes the checks part itself."""
        c = self.get(cid)
        wt = Path(c["worktree"])
        problems = guard.check_branch(c["branch"]) + guard.check_title(title, c["kind"])
        if problems:
            raise ContribError(" ".join(problems))
        self.git(*self._with_gh_credentials(), "fetch", "-q", "upstream", c["base"], check=False, timeout=600)
        ch = self.changes(cid)
        if ch["uncommitted"]:
            raise ContribError("Some changes aren't committed yet: commit them (contrib_commit), or undo them.")
        if not ch["commits"]:
            raise ContribError("There is nothing to propose yet: no commits on the branch.")
        ck = c.get("checks") or {}
        if not ck.get("ok") or ck.get("head") != ch["head"] or ck.get("dirty"):
            raise ContribError("Run the checks on what is committed now (contrib_check) and make them pass first.")
        base = f"upstream/{c['base']}"
        hits = self._scan(wt, f"{base}...HEAD")
        if hits:
            raise ContribError("The branch carries " + "; ".join(f"{h['why']} in {h['path']}" for h in hits[:10])
                               + ": take it out (a new commit), then try again.")
        stat_text = self.git("diff", "--stat=100", f"{base}...HEAD", cwd=wt).strip()
        protected = guard.protected_hits(ch["files"])
        try:
            body = rules.pr_body(fields, ck.get("summary") or [], protected, wt)
        except ValueError as e:
            raise ContribError(str(e)) from e
        prepared = {"title": title.strip(), "body": body, "head": ch["head"], "at": _now(),
                    "token": secrets.token_hex(8)}
        self._update(cid, prepared=prepared)
        st = self.state()
        return {"id": cid, "token": prepared["token"], "repo": self.upstream, "base": c["base"], "branch": c["branch"],
                "fork": st["fork"], "title": prepared["title"], "body": prepared["body"], "commits": ch["commits"],
                "files": ch["files"], "stat": stat_text, "behind": ch["behind"],
                "protected": protected, "checks": ck.get("summary") or [],
                "update": bool(c.get("pr"))}

    def publish(self, cid: str, token: str, draft: bool = False) -> dict:
        """Pushes the branch to the fork and opens the pull request: only with the token of what the person saw."""
        with self._lock:
            c = self.get(cid)
            prep = c.get("prepared") or {}
            if not token or token != prep.get("token"):
                raise ContribError("That isn't what was shown to you: prepare the pull request again.")
            wt = Path(c["worktree"])
            head = self.git("rev-parse", "HEAD", cwd=wt).strip()
            if head != prep.get("head") or self.git("status", "--porcelain", cwd=wt).strip():
                raise ContribError("The branch changed after you saw it: prepare the pull request again.")
            if guard.check_branch(c["branch"]) or c["branch"] == c["base"]:
                raise ContribError(f"{c['branch']} isn't a contribution branch: nothing was pushed.")
            st = self.state()
            creds = self._with_gh_credentials()
            self.git(*creds, "fetch", "-q", "origin", check=False, timeout=600)
            self.git(*creds, "push", "origin", f"HEAD:refs/heads/{c['branch']}", cwd=wt, extra_env={PUSH_TOKEN: "1"},
                     timeout=1800)
            url = c.get("pr") or self._existing_pr(st, c)
            if not url:
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as f:
                    f.write(prep["body"] + "\n")
                    body_file = f.name
                try:
                    out = self.gh("pr", "create", "--repo", self.upstream, "--base", c["base"],
                                  "--head", f"{st['login']}:{c['branch']}", "--title", prep["title"],
                                  "--body-file", body_file, *(["--draft"] if draft else []), timeout=180)
                finally:
                    os.unlink(body_file)
                url = next((w for w in out.split() if w.startswith("http")), out.strip())
                opened = True
            else:
                opened = False
            self._update(cid, pr=url, prepared=None, published=_now())
            return {"url": url, "opened": opened, "branch": c["branch"], "draft": draft}

    def _existing_pr(self, st: dict, c: dict) -> str:
        p = self._run([*self.gh_argv(), "pr", "list", "--repo", self.upstream, "--head", c["branch"],
                       "--state", "open", "--json", "url,headRepositoryOwner"], check=False, timeout=60)
        try:
            for pr in json.loads(p.stdout or "[]"):
                if (pr.get("headRepositoryOwner") or {}).get("login", "").lower() == st["login"].lower():
                    return pr.get("url", "")
        except ValueError:
            pass
        return ""

    def close(self, cid: str) -> dict:
        """Done with it: the worktree goes (the branch and the fork keep the work)."""
        c = self.get(cid)
        wt = Path(c["worktree"])
        if wt.is_dir():
            self.git("worktree", "remove", "--force", str(wt), check=False)
        return self._update(cid, status="closed")
