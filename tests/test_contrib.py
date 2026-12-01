"""Contributing to Cassetto from Cassetto (/contribute): the rules, the workspace and the whole way from "I'd like to
change X" to a pull request, dry: local bare repositories stand in for GitHub and tests/fake_gh.py for the GitHub
CLI, so nothing here reaches the network (tests/fake_acp_agent.py plays the agent, through Cassetto's real MCP server).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from cassetto.contrib import checks, guard, rules
from cassetto.contrib.workspace import NO_PUSH, PUSH_TOKEN, ContribError, Workspace

ROOT = Path(__file__).resolve().parents[1]
FAKE_GH = str(Path(__file__).with_name("fake_gh.py"))
FAKE_AGENT = str(Path(__file__).with_name("fake_acp_agent.py"))
UPSTREAM = "cristianorocchi/cassetto-suite"


def until(fn, timeout=30.0, what="it"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError(f"waited for {what}")


def git(cwd, *args, env=None, check=True):
    import os
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})})
    if check and p.returncode:
        raise AssertionError(f"git {' '.join(args)}: {p.stderr}")
    return p


# --- the rules code checks ---
def test_branch_names():
    assert guard.branch_name("fix", "state-ids") == "contrib/fix/state-ids"
    assert guard.branch_name(" Docs ", "Readme-Typo") == "contrib/docs/readme-typo"
    for kind, slug in (("feature", "x"), ("fix", "two words"), ("fix", "-x"), ("fix", "a--b"), ("fix", "x" * 49), ("fix", "")):
        with pytest.raises(ValueError):
            guard.branch_name(kind, slug)
    assert guard.check_branch("contrib/refactor/store-ids") == []
    for b in ("main", "contrib/wip/123", "contrib/feat/Up", "feat/x", "contrib/feat/x/y"):
        assert guard.check_branch(b), b


def test_conventional_commits():
    assert guard.check_message("fix(plastico): keep a state's links when its id changes") == []
    assert guard.check_message("docs: say how to contribute\n\nWith the panel.") == []
    assert guard.check_message("feat!: a breaking change") == []
    assert guard.check_message("test(agent): cover /contribute") == []
    assert guard.check_message("Fix the thing")                                # no type
    assert guard.check_message("fixed: the thing")                             # not a type
    assert guard.check_message("fix: the thing.")                              # full stop
    assert guard.check_message("fix: " + "x" * 80)                             # too long
    assert guard.check_message("fix: the thing\nno empty line")
    assert guard.check_title("fix(shell): a title") == []
    assert guard.check_title("test: a title")                                  # a PR is one of the four kinds
    assert guard.check_title("feat: a title", kind="fix")                      # of its branch's kind


def test_what_a_diff_must_not_carry():
    who = "mar" + "io"      # built here, so this file's own diff carries no one's home folder (the CI scans it)
    diff = "\n".join([
        "diff --git a/.env b/.env", "+++ b/.env", "@@ -0,0 +1 @@", "+X=1",
        "+++ b/src/a.py", "@@ -1,0 +10,4 @@",
        "+token = 'ghp_" + "a" * 36 + "'",
        "+path = r'C:\\Users\\" + who + "\\Cassetto\\game'",
        "+home = '/home/" + who + "/Desktop/x'",
        "+fine = '~/Cassetto and C:\\Users\\you\\Cassetto and /home/<you>/x'",
        "+++ b/.env.example", "@@ -0,0 +1 @@", "+X=",
    ])
    hits = guard.scan_diff(diff, {"big.bin": 3_000_000})
    whys = [(h["path"], h["line"], h["why"]) for h in hits]
    assert (".env", 0, "a file that holds secrets or personal settings") in whys
    assert ("src/a.py", 10, "a GitHub token") in whys
    assert ("src/a.py", 11, "a path in someone's Windows home") in whys
    assert ("src/a.py", 12, "a path in someone's home") in whys
    assert not any(h["line"] == 13 for h in hits) and not any(h["path"] == ".env.example" for h in hits)
    assert any(h["path"] == "big.bin" for h in hits)
    assert all("ghp_" not in h["why"] for h in hits)                           # the secret itself isn't repeated
    assert guard.secret_file(".claude/settings.local.json") and not guard.secret_file("docs/env.md")


def test_protected_parts():
    hits = guard.protected_hits(["plastico/src/plastico/store.py", "plastico/web/vendor/three.module.js",
                                 "src/cassetto/contrib/guard.py", "README.md"])
    assert [h["path"] for h in hits] == ["plastico/src/plastico/store.py", "plastico/web/vendor/three.module.js",
                                         "src/cassetto/contrib/guard.py"]


def test_the_ci_check_of_a_pull_request(capsys):
    assert guard.main(["--title", "fix(plastico): a fix", "--fork", "--branch", "contrib/fix/a-fix"]) == 0
    assert guard.main(["--title", "fix: a fix", "--fork", "--branch", "my-branch"]) == 1
    assert guard.main(["--title", "feat: a feature", "--fork", "--branch", "contrib/fix/a-fix"]) == 1
    assert guard.main(["--title", "fix: a fix", "--branch", "act-states"]) == 0     # a maintainer's branch, not a fork's
    assert "error:" in capsys.readouterr().out


# --- one text for people and agents ---
def test_contributing_skill_and_template_say_the_same():
    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    part = rules.agent_rules(contributing)
    for t in guard.TYPES + guard.COMMIT_TYPES:
        assert f"`{t}`" in part, t
    assert "contrib/<kind>/<short-name>" in part and str(guard.SUBJECT_MAX) in part
    for pat, _why in guard.PROTECTED:                   # every protected part is named for people too
        name = pat.replace("/*", "/").replace("*/", "")
        assert name.rstrip("/") in part, pat
    skill = (ROOT / rules.SKILL).read_text(encoding="utf-8")
    assert skill.startswith("---\nname: contribute\n")
    body = rules.skill_body(skill)
    for tool in ("contrib_status", "contrib_start", "contrib_check", "contrib_commit", "contrib_prepare_pr", "contrib_try"):
        assert tool in body, tool
    assert "Keep changing" in body and "Open the pull request" in body
    template = (ROOT / rules.TEMPLATE).read_text(encoding="utf-8")
    assert rules.template_sections(template) == [s for s, _ in rules.SECTIONS]
    names = [c["name"] for c in checks.load(ROOT)]
    assert names == ["lint", "tests", "page model", "story page"]
    for n in names:
        assert f"- [ ] {n}" in template
    assert "python -m cassetto.contrib.checks" in (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "python -m cassetto.contrib.guard" in (ROOT / ".github/workflows/pr-rules.yml").read_text(encoding="utf-8")
    for f in ("AGENTS.md", "README.md"):
        assert "/contribute" in (ROOT / f).read_text(encoding="utf-8"), f


def test_the_pull_request_description_follows_the_template():
    body = rules.pr_body({"what": "Renames a state's id.", "why": "Ids couldn't be changed.", "how_to_try": "Open Plastico."},
                         [{"name": "lint", "ok": True}, {"name": "tests", "ok": True}],
                         [{"path": "plastico/src/plastico/store.py", "why": "the format"}], ROOT)
    assert [l[3:] for l in body.splitlines() if l.startswith("## ")] == [s for s, _ in rules.SECTIONS]
    assert "- [x] lint" in body and "plastico/src/plastico/store.py" in body
    with pytest.raises(ValueError):
        rules.pr_body({"what": "x", "why": "y", "how_to_try": "z"}, [], [], ROOT)


# --- the workspace, against local repositories ---
@pytest.fixture
def github(tmp_path, monkeypatch):
    """A fake GitHub: the official repository (a bare repo with Cassetto's real rules and a quick check), and gh."""
    d = tmp_path / "gh"
    (d / "remotes" / "cristianorocchi").mkdir(parents=True)
    src = tmp_path / "src"
    src.mkdir()
    for rel in ("CONTRIBUTING.md", str(rules.SKILL), str(rules.TEMPLATE), "AGENTS.md"):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, src / rel)
    py = Path(sys.executable).as_posix()
    (src / "pyproject.toml").write_text(
        f'[project]\nname = "x"\n\n[[tool.cassetto.checks]]\nname = "quick"\nrun = ["{py}", "-c", "print(1)"]\n'
        f'needs = "{py}"\n', encoding="utf-8")
    (src / "README.md").write_text("# Cassetto\n", encoding="utf-8")
    git(src, "init", "-q", "-b", "main")
    git(src, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    git(src, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "chore: start")
    git(tmp_path, "clone", "-q", "--bare", str(src), str(d / "remotes" / "cristianorocchi" / "cassetto-suite.git"))
    (d / "signed_in").write_text("yes", encoding="utf-8")
    monkeypatch.setenv("FAKE_GH_DIR", str(d))
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: True)
    return d


def make_ws(tmp_path, github) -> Workspace:
    return Workspace(root=tmp_path / "contrib", upstream=UPSTREAM, gh=[sys.executable, FAKE_GH],
                     url_for=lambda owner, name: str(github / "remotes" / owner / f"{name}.git"))


def prs(github):
    f = github / "prs.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def test_a_contribution_end_to_end_dry(tmp_path, github):
    ws = make_ws(tmp_path, github)
    doc = ws.doctor()
    assert doc["signed_in"] and doc["login"] == "alice" and not doc["problems"]
    info = ws.prepare()
    assert info["fork"] == "alice/cassetto-suite" and info["default"] == "main"
    repo = ws.repo
    assert git(repo, "remote", "get-url", "--push", "upstream").stdout.strip() == NO_PUSH
    assert git(repo, "config", "user.email").stdout.strip() == "4242+alice@users.noreply.github.com"
    assert ws.prepare()["fork"] == "alice/cassetto-suite"             # again: nothing breaks, nothing doubles

    c = ws.new()
    wt = Path(c["worktree"])
    assert c["branch"].startswith("contrib/wip/") and (wt / "CONTRIBUTING.md").is_file()
    (wt / "notes.md").write_text("A note.\n", encoding="utf-8")
    with pytest.raises(ContribError, match="scope"):                  # nothing is committed before the scope is agreed
        ws.commit(c["id"], "docs: add a note")
    assert git(wt, "commit", "-qam", "x", check=False).returncode != 0   # nor by hand: the hook refuses it

    with pytest.raises(ValueError):
        ws.start(c["id"], "feature", "a-note", "Add a note.")
    c = ws.start(c["id"], "docs", "a-note", "Add a short note, nothing else.")
    assert c["branch"] == "contrib/docs/a-note"
    assert git(wt, "branch", "--show-current").stdout.strip() == "contrib/docs/a-note"
    with pytest.raises(ContribError, match="isn't"):
        ws.commit(c["id"], "Add a note")
    (wt / ".env").write_text("TOKEN=1\n", encoding="utf-8")
    with pytest.raises(ContribError, match="secrets"):
        ws.commit(c["id"], "docs: add a note")
    assert git(wt, "diff", "--cached", "--name-only").stdout == ""   # refused: nothing left staged
    (wt / ".env").unlink()
    done = ws.commit(c["id"], "docs: add a note")
    assert done["files"] == ["notes.md"]
    with pytest.raises(ContribError, match="checks"):                 # not before the checks pass
        ws.prepare_pr(c["id"], "docs: add a note", {"what": "A note for people.", "why": "Because it helps.",
                                                    "how_to_try": "Read notes.md in the repo."})
    res = ws.run_checks(c["id"])
    assert res["ok"] and res["checks"][0]["name"] == "quick"
    fields = {"what": "A note for people.", "why": "Because it helps.", "how_to_try": "Read notes.md in the repo."}
    with pytest.raises(ContribError, match="branch is a docs one"):
        ws.prepare_pr(c["id"], "fix: add a note", fields)
    preview = ws.prepare_pr(c["id"], "docs: add a note", fields)
    assert preview["files"] == ["notes.md"] and preview["branch"] == "contrib/docs/a-note" and not preview["update"]
    assert "## What this changes" in preview["body"] and "- [x] quick" in preview["body"]

    # the git hooks: nothing reaches GitHub by hand, whatever is tried
    assert git(wt, "push", "origin", "HEAD:refs/heads/contrib/docs/a-note", check=False).returncode != 0
    assert git(wt, "push", "upstream", "HEAD:refs/heads/contrib/docs/a-note", env={PUSH_TOKEN: "1"}, check=False).returncode != 0
    assert git(wt, "push", "origin", "HEAD:refs/heads/main", env={PUSH_TOKEN: "1"}, check=False).returncode != 0
    with pytest.raises(ContribError, match="shown"):
        ws.publish(c["id"], "not-the-token")

    out = ws.publish(c["id"], preview["token"], draft=True)
    assert out["opened"] and out["url"].endswith("/pull/1")
    fork, upstream = github / "remotes/alice/cassetto-suite.git", github / "remotes/cristianorocchi/cassetto-suite.git"
    assert git(fork, "branch", "--list", "contrib/docs/a-note").stdout.strip()
    assert not git(upstream, "branch", "--list", "contrib/docs/a-note").stdout.strip()
    pr = prs(github)[0]
    assert pr["repo"] == UPSTREAM and pr["head"] == "alice:contrib/docs/a-note" and pr["base"] == "main" and pr["draft"]
    assert pr["title"] == "docs: add a note" and "## How to try it" in pr["body"]
    with pytest.raises(ContribError):                                 # a token works once
        ws.publish(c["id"], preview["token"])

    # a review asks for more: a new commit updates the same pull request, never a force push
    (wt / "notes.md").write_text("A better note.\n", encoding="utf-8")
    ws.commit(c["id"], "docs: improve the note")
    ws.run_checks(c["id"])
    again = ws.prepare_pr(c["id"], "docs: add a note", fields)
    assert again["update"]
    assert ws.publish(c["id"], again["token"])["opened"] is False and len(prs(github)) == 1
    git(wt, "commit", "-q", "--amend", "-m", "docs: rewritten", "--no-verify")
    assert git(wt, "push", "origin", "HEAD:refs/heads/contrib/docs/a-note", "--force", env={PUSH_TOKEN: "1"},
               check=False).returncode != 0                          # rewriting history is refused
    assert ws.latest_open()["id"] == c["id"]


def test_a_missing_sign_in_and_missing_programs_are_said(tmp_path, github):
    (github / "signed_in").unlink()
    ws = make_ws(tmp_path, github)
    doc = ws.doctor()
    assert not doc["signed_in"] and [p["what"] for p in doc["problems"]] == ["signin"]
    with pytest.raises(ContribError, match="Sign in"):
        ws.prepare()
    r = ws.login_start()
    assert r["code"] == "ABCD-1234" and "github.com/login/device" in r["url"]
    until(lambda: ws.login_state() == "done", what="the sign-in")
    assert ws.doctor()["signed_in"]
    nothing = Workspace(root=tmp_path / "c2", gh=None, which=lambda name: None)
    probs = nothing.doctor()["problems"]
    assert [p["what"] for p in probs] == ["git", "gh"] and "cli.github.com" in probs[1]["fix"]


def test_checks_run_from_pyproject(tmp_path):
    py = Path(sys.executable).as_posix()
    (tmp_path / "pyproject.toml").write_text(
        f'[[tool.cassetto.checks]]\nname = "good"\nrun = ["{py}", "-c", "print(1)"]\nneeds = "{py}"\n'
        f'[[tool.cassetto.checks]]\nname = "bad"\nrun = ["{py}", "-c", "import sys; print(\'boom\'); sys.exit(3)"]\nneeds = "{py}"\n'
        '[[tool.cassetto.checks]]\nname = "absent"\nrun = ["surely-not-installed-tool"]\n', encoding="utf-8")
    res = checks.run(tmp_path)
    assert not res["ok"] and [r["ok"] for r in res["checks"]] == [True, False, False]   # all run, even after one fails
    assert "boom" in res["checks"][1]["output"] and "isn't installed" in res["checks"][2]["output"]
    (tmp_path / "pyproject.toml").write_text('[[tool.cassetto.checks]]\nrun = ["x"]\ncwd = "../out"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        checks.load(tmp_path)


# --- the agent panel: /contribute, the two buttons' server side, the confirmation ---
@pytest.fixture
def app(core, home, monkeypatch, tmp_path, github):
    from cassetto.core.agent import registry
    from cassetto.core.server import Server
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    srv = Server(("127.0.0.1", 0), core)
    srv.agent.ws = make_ws(tmp_path, github)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    core.create_project(home / "projects" / "Town", "Town")
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake", "command": sys.executable, "args": [FAKE_AGENT]}]})
    yield srv
    srv.agent.disconnect()
    srv.shutdown()


def items(host, typ):
    return [i for i in host.items if i["type"] == typ]


def said(host):
    return [i["text"] for i in items(host, "agent")]


def idle(host):
    return host.status == "ready" and not host._queued


def test_contribute_from_the_panel_to_a_pull_request(app, github, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "a-token-the-agent-must-not-get")
    host = app.agent
    host.prompt("hello")
    until(lambda: idle(host) and said(host), what="the project's conversation")
    project_said = said(host)

    host.prompt("/contribute")
    until(lambda: host.contrib and idle(host) and said(host), what="the contribution's first answer")
    wt = host.contrib["worktree"]
    assert host.meta()["contrib"]["branch"].startswith("contrib/wip/")
    assert said(host) == ["You said: i'd like to contribute to cassetto."]     # its own conversation, the project's kept
    assert host.cwd == wt and any(i["stage"] == "ready" for i in items(host, "contrib"))
    host.prompt("where")
    until(lambda: idle(host) and len(said(host)) == 2, what="where")
    assert said(host)[-1] == f"cwd={wt} skill=True rules=True credentials=none"

    host.prompt("make state-note")
    until(lambda: idle(host) and len(said(host)) == 3, timeout=60, what="the change")
    assert said(host)[-1].startswith("Done: ") and '"ok": true' in said(host)[-1], said(host)[-1]
    assert host.meta()["contrib"]["branch"] == "contrib/docs/state-note"
    assert (Path(wt) / "docs" / "state-note.md").is_file()

    host.contrib_pr()                                        # the panel's Open the pull request
    until(lambda: items(host, "publish") and idle(host), timeout=60, what="the pull request to confirm")
    assert items(host, "user")[-1]["text"] == "Open the pull request"
    pub = items(host, "publish")[-1]
    assert pub["state"] == "pending" and pub["title"] == "docs: add the state-note note" and pub["files"] == ["docs/state-note.md"]
    assert prs(github) == []                                 # nothing published before the click

    host.contrib_decline(pub["id"])
    assert pub["state"] == "declined" and prs(github) == []
    with pytest.raises(ValueError):
        host.contrib_publish(pub["id"])                      # answered: it can't be confirmed any more

    host.contrib_pr()
    until(lambda: len(items(host, "publish")) == 2 and idle(host), timeout=60, what="the pull request again")
    pub = items(host, "publish")[-1]
    host.contrib_publish(pub["id"], draft=True)
    until(lambda: pub["state"] in ("done", "failed"), timeout=60, what="publishing")
    assert pub["state"] == "done", pub.get("error")
    assert pub["url"].endswith("/pull/1") and host.meta()["contrib"]["pr"] == pub["url"]
    assert prs(github)[0]["head"] == "alice:contrib/docs/state-note" and prs(github)[0]["draft"]

    host.contrib_leave()                                     # back to the project's conversation
    assert host.contrib is None and said(host) == project_said
    host.prompt("/contribute")                               # and back to the contribution, where it was
    until(lambda: host.contrib and idle(host), what="the contribution again")
    assert host.contrib["branch"] == "contrib/docs/state-note" and any(i.get("state") == "done" for i in items(host, "publish"))


def test_the_contribution_comes_back_after_a_restart(app, github, tmp_path):
    """Cassetto closed with a contribution on: the next start shows its conversation, and its agent picks up the same
    session in the worktree. After Leave, or once the worktree is gone, the next start shows the project's."""
    from cassetto.core.agent import AgentHost, registry
    registry.save({"agent": "fake", "custom": [{"id": "fake", "name": "Fake", "command": sys.executable,
                                                "args": [FAKE_AGENT], "env": {"FAKE_AGENT_LOAD": "1"}}]})

    def restart(old):
        old.project_closing()                  # what closing Cassetto does: save, stop the agent
        new = AgentHost(app.core, old.port_fn)
        new.ws = make_ws(tmp_path, github)     # the same workspace on disk, read afresh
        new.wait(0, "", 0)                     # the panel's first look
        return new

    host = app.agent
    host.prompt("hello")
    until(lambda: idle(host) and said(host), what="the project's conversation")
    project_said = said(host)
    host.prompt("/contribute")
    until(lambda: host.contrib and idle(host) and said(host), what="the contribution's first answer")
    cid, wt, sid, contrib_said = host.contrib["id"], host.contrib["worktree"], host.session_id, said(host)

    host = restart(host)
    assert host.contrib and host.contrib["id"] == cid and host.meta()["contrib"]["id"] == cid
    assert said(host) == contrib_said and host.status == "off"      # its conversation, the agent not started by itself
    back = items(host, "contrib")[-1]
    assert back["stage"] == "ready" and back["resumed"] and back["branch"] == host.contrib["branch"]
    host.connect()
    until(lambda: idle(host), what="the contribution's agent after the restart")
    assert host.cwd == wt and host.session_id == sid                # its worktree, its own session loaded

    host.contrib_leave()
    host = restart(host)
    assert host.contrib is None and said(host) == project_said      # left: the project's conversation

    host.prompt("/contribute")
    until(lambda: host.contrib and idle(host), what="the contribution again")
    host.project_closing()
    git(Path(host.ws.repo), "worktree", "remove", "--force", wt)
    host = restart(host)
    assert host.contrib is None and said(host) == project_said      # its worktree is gone: said, and forgotten
    gone = [i for i in items(host, "notice") if "isn't there any more" in i["text"]]
    assert len(gone) == 1
    host = restart(host)                                            # said once: the next start doesn't say it again
    assert host.contrib is None and len([i for i in items(host, "notice") if "isn't there any more" in i["text"]]) == 1
    host.disconnect()


def test_try_the_contribution_s_version_and_come_back(app, github, tmp_path, monkeypatch):
    """contrib_try offers it, the click restarts (the worktree made ready, the handoff written, the launcher started
    from the normal version's code, Cassetto closed), the contribution's version says so and goes back the same way.
    Nothing really restarts: spawn and quit are caught."""
    import urllib.request

    from cassetto.contrib import relaunch
    from cassetto.core.agent import AgentHost
    for d in (relaunch.TRYING, relaunch.ARRIVAL, relaunch.LAUNCH):
        d.clear()
    spawned, quits = [], []
    monkeypatch.setattr(relaunch, "uv", lambda: "uv")
    monkeypatch.setattr(relaunch, "sync_argv", lambda uv, wt, desktop: [sys.executable, "-c", "print('synced')"])
    monkeypatch.setattr(relaunch, "spawn", lambda argv, cwd, env, log: spawned.append((argv, cwd, env)))
    app.core.on_quit = lambda: quits.append(1)
    host = app.agent

    host.prompt("/contribute")
    until(lambda: host.contrib and idle(host) and said(host), what="the contribution's first answer")
    host.prompt("try")                                       # nothing checked yet: refused
    until(lambda: idle(host) and len(said(host)) == 2, what="the refusal")
    assert said(host)[-1].startswith("It failed: ") and "checks haven't passed" in said(host)[-1]
    assert not items(host, "try")

    host.prompt("make try-note")
    until(lambda: idle(host) and len(said(host)) == 3, timeout=60, what="the change")
    host.prompt("try")
    until(lambda: idle(host) and len(said(host)) == 4, what="the offer")
    assert said(host)[-1].startswith("Offered.")
    offer = items(host, "try")[-1]
    assert offer["state"] == "offer" and offer["branch"] == "contrib/docs/try-note" and not offer["dirty"]
    assert offer["formats"] == [] and spawned == [] and quits == []      # nothing happens before the click

    with pytest.raises(ValueError):
        host.contrib_try("i-nothing")
    host.contrib_try(offer["id"])
    until(lambda: offer["state"] in ("restarting", "error"), timeout=60, what="the restart")
    assert offer["state"] == "restarting", offer.get("text")
    until(lambda: quits, what="Cassetto closing")
    wt = host.contrib["worktree"]
    h = relaunch.read_handoff()
    project = str(app.core.project.path)
    port = app.server_address[1]
    assert h["mode"] == "contrib" and h["contrib"] == host.contrib["id"] and h["parent_pid"] == os.getpid()
    assert h["target"]["argv"] == ["uv", "run", "--directory", str(Path(wt).resolve()),
                                   *(["--extra", "desktop"] if relaunch.has_desktop() else []), "cassetto",
                                   "app", project, "--window", "auto", "--port", str(port)]
    assert h["back"]["argv"] == relaunch.this_command()
    assert [s[0] for s in spawned] == [[*relaunch.this_command(), "relaunch-watch"]]     # the normal version's launcher
    assert "VIRTUAL_ENV" not in spawned[0][2]

    # the contribution's version starts: its panel is on the contribution, and it says where it is
    host.project_closing()
    relaunch.arrived(True)
    trial = AgentHost(app.core, host.port_fn)
    trial.ws = make_ws(tmp_path, github)
    app.agent = trial
    trial.wait(0, "", 0)
    assert trial.contrib and trial.contrib["id"] == h["contrib"]
    assert "Restarted on the version of the contribution on contrib/docs/try-note" in items(trial, "notice")[-1]["text"]
    assert any("restarted on this contribution's version" in n for n in trial._notes)       # the agent hears it
    assert trial.meta()["trying"] == {"contrib": h["contrib"], "branch": "contrib/docs/try-note", "dirty": False}
    assert [i["state"] for i in items(trial, "try")] == ["done"]                            # the click, kept
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/core/state") as r:
        assert json.loads(r.read())["app"]["trying"]["branch"] == "contrib/docs/try-note"   # the shell's strip

    # Back to the normal version: the same, the other way
    spawned.clear()
    quits.clear()
    trial.contrib_back()
    until(lambda: quits, what="the contribution's version closing")
    b = relaunch.read_handoff()
    assert b["mode"] == "back" and b["target"]["argv"] == [*relaunch.this_command(), "app", project, "--window", "auto",
                                                           "--port", str(port)]
    assert [s[0] for s in spawned] == [[*relaunch.this_command(), "relaunch-watch"]]
    trial.project_closing()
    relaunch.arrived(True)
    normal = AgentHost(app.core, host.port_fn)
    normal.ws = make_ws(tmp_path, github)
    app.agent = normal
    normal.wait(0, "", 0)
    assert normal.meta()["trying"] is None and relaunch.read_handoff() is None
    assert items(normal, "notice")[-1]["text"] == "Back on the normal version of Cassetto."
    assert normal.contrib and normal.contrib["id"] == h["contrib"]          # still on the contribution's conversation
    with pytest.raises(ValueError):
        normal.contrib_back()                                               # nothing to go back to
    app.agent = host


def test_contribute_asks_for_a_github_sign_in(app, github):
    (github / "signed_in").unlink()
    host = app.agent
    host.prompt("/contribute fix the typo in the README")
    it = until(lambda: next((i for i in items(host, "contrib") if i["stage"] == "login"), None), what="the sign-in")
    assert host.contrib is None
    r = host.contrib_login()
    assert r["code"] == "ABCD-1234" and it["code"] == "ABCD-1234"
    until(lambda: host.contrib and idle(host) and said(host), timeout=40, what="the contribution after the sign-in")
    assert said(host) == ["You said: fix the typo in the readme"]     # what they asked for is the first message


def test_contrib_tools_only_work_inside_a_contribution(app):
    from cassetto.contrib.workspace import ContribError as E
    with pytest.raises(E, match="/contribute"):
        app.core.call_tool("contrib_status", {})
    names = [t.name for t in app.core.tools()]
    assert {"contrib_status", "contrib_start", "contrib_check", "contrib_commit", "contrib_prepare_pr", "contrib_try"} <= set(names)
    assert not any("push" in n or "publish" in n for n in names)        # the agent has no tool that publishes


def test_the_agent_works_without_github_credentials(tmp_path, github):
    """The agent's git has no credential helper and no SSH, its gh isn't signed in; Cassetto's push gets gh's."""
    import os
    ws = make_ws(tmp_path, github)
    ws.prepare()
    env = {k: v for k, v in {**os.environ, "GH_TOKEN": "t", **ws.agent_env()}.items() if v is not None}
    assert "GH_TOKEN" not in env and env["GH_CONFIG_DIR"].endswith("agent-gh") and not os.listdir(env["GH_CONFIG_DIR"])
    helpers = subprocess.run(["git", "config", "--get-all", "credential.helper"], cwd=ws.repo, capture_output=True,
                             text=True, env=env, encoding="utf-8", errors="replace").stdout.splitlines()
    assert helpers and helpers[-1] == ""                       # the empty value takes every helper away
    ssh = subprocess.run(["git", "ls-remote", "git@example.invalid:x/y.git"], cwd=ws.repo, capture_output=True,
                         text=True, env=env, timeout=60, encoding="utf-8", errors="replace")
    assert ssh.returncode != 0 and "pushes go through the agent panel" in ssh.stderr
    creds = ws._with_gh_credentials()
    assert creds[:2] == ["-c", "credential.helper="] and creds[3].endswith(" auth git-credential")
    assert ws.url("alice", "cassetto-suite") == str(github / "remotes" / "alice" / "cassetto-suite.git")
    assert Workspace(root=tmp_path / "x").url("alice", "cassetto-suite") == "https://github.com/alice/cassetto-suite.git"


def test_a_failed_command_says_its_error_not_its_usage():
    from cassetto.contrib.workspace import _what_went_wrong
    out = "\n".join(["the `--remote` flag is unsupported when a repository argument is provided", "", "Create a fork.",
                     "", "USAGE", "  gh repo fork [flags]", "", "FLAGS", "  --clone  Clone the fork", ""])
    assert _what_went_wrong(out) == ["the `--remote` flag is unsupported when a repository argument is provided",
                                     "Create a fork."]
    assert _what_went_wrong("\n".join(["fatal: x", "hint: do y"])) == ["fatal: x"]
