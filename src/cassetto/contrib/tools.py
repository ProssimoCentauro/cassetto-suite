"""The agent's tools for a contribution (served with Cassetto's others over MCP). They only work inside a contribution
started with /contribute in the agent panel, and none of them pushes or opens anything: contrib_prepare_pr shows the
person what would be proposed, and only their click in the panel publishes it."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from ..core.modules import Tool, schema, titled
from . import guard
from .workspace import ContribError, Workspace

ON_DISK = ("src/cassetto/core/project.py", "plastico/src/plastico/store.py")    # what the two versions share on disk
CHECK_WAIT = 100          # seconds a contrib_check call waits before saying "still running" (MCP calls time out)


class Checks:
    """The checks of each contribution, run in the background: a long test run outlives one tool call."""

    def __init__(self, host):
        self.host = host
        self._runs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def run(self, cid: str, wait: float) -> dict:
        with self._lock:
            r = self._runs.get(cid)
            if r is None or r["done"].is_set():
                r = {"done": threading.Event(), "result": None, "error": "", "started": time.monotonic()}
                self._runs[cid] = r

                def go(r=r):
                    try:
                        r["result"] = self.host.ws.run_checks(cid)
                    except (ContribError, ValueError, OSError) as e:
                        r["error"] = str(e)
                    finally:
                        r["done"].set()
                threading.Thread(target=go, daemon=True, name=f"contrib-checks-{cid}").start()
        r["done"].wait(max(0.0, min(wait, CHECK_WAIT)))
        if not r["done"].is_set():
            return {"running": True, "seconds": round(time.monotonic() - r["started"]),
                    "note": "The checks are still running: call contrib_check again to wait for them."}
        if r["error"]:
            raise ContribError(r["error"])
        return r["result"]


def contrib_tools(host) -> list[Tool]:
    """`host` is the agent panel's side (AgentHost): its workspace (host.ws), which contribution is on (host.contrib),
    and the confirmation it shows (host.contrib_confirm)."""
    checks = Checks(host)

    def current() -> dict:
        ws: Workspace = host.ws
        c = getattr(host, "contrib", None)
        if not c:
            raise ContribError("No contribution is on: the person starts one with /contribute in Cassetto's agent panel.")
        return ws.get(c["id"])

    def status(a: dict) -> dict:
        ws: Workspace = host.ws
        c = current()
        ch = ws.changes(c["id"])
        ck = c.get("checks") or {}
        return {"contribution": c["id"], "worktree": c["worktree"], "branch": c["branch"],
                "scope": c["scope"] or "(not agreed yet: contrib_start)", "upstream": ws.upstream, "base": c["base"],
                "uncommitted": ch["uncommitted"][:200], "commits": ch["commits"][:100], "files": ch["files"][:300],
                "behind_upstream": ch["behind"],
                "checks": ("passed" if ck.get("ok") else "failed") + (" on the latest commit" if ck.get("head") == ch["head"]
                          and not ck.get("dirty") else " on an older state: run them again") if ck else "not run yet",
                "pull_request": c["pr"] or "", "protected": guard.protected_hits(ch["files"] + [l[3:] for l in ch["uncommitted"]]),
                "kinds": list(guard.TYPES)}

    def start(a: dict) -> dict:
        ws: Workspace = host.ws
        c = ws.start(current()["id"], a["kind"], a["name"], a["scope"])
        host.contrib_changed()
        return {"branch": c["branch"], "scope": c["scope"]}

    def check(a: dict) -> dict:
        res = checks.run(current()["id"], float(a.get("wait") or CHECK_WAIT))
        if res.get("running"):
            return res
        return {"ok": res["ok"], "checks": [{"name": r["name"], "ok": r["ok"], "seconds": r["seconds"],
                                             **({"output": r["output"]} if not r["ok"] else {})} for r in res["checks"]],
                "next": "Commit (contrib_commit) and ask the person to review." if res["ok"] else
                        "Fix what failed, then run the checks again. Don't propose the change while they fail."}

    def commit(a: dict) -> dict:
        ws: Workspace = host.ws
        out = ws.commit(current()["id"], a["message"])
        host.contrib_changed()
        return out

    def prepare(a: dict) -> dict:
        ws: Workspace = host.ws
        c = current()
        fields = {"what": a.get("what"), "why": a.get("why"), "how_to_try": a.get("how_to_try")}
        preview = ws.prepare_pr(c["id"], a["title"], fields)
        host.contrib_confirm(preview)
        return {"shown": True, "title": preview["title"], "files": len(preview["files"]),
                "note": "The person now sees the pull request in the panel, with Push and open / Not yet. Nothing is "
                        "pushed until they press it: end your turn with one short line, and don't push yourself."}

    def try_(a: dict) -> dict:
        ws: Workspace = host.ws
        c = current()
        ch = ws.changes(c["id"])
        ck = c.get("checks") or {}
        try:
            parent = ws.git("rev-parse", "HEAD~1", cwd=Path(c["worktree"])).strip()
        except ContribError:
            parent = ""
        same = ck.get("head") == ch["head"] and (ck.get("dirty") or not ch["uncommitted"])
        committed_since = ck.get("dirty") and not ch["uncommitted"] and parent and parent == ck.get("head")
        if not ck.get("ok") or not (same or committed_since):
            raise ContribError("The checks haven't passed on the code as it is now: run contrib_check first. The person "
                               "only tries code that passed them.")
        touched = ch["files"] + [l[3:] for l in ch["uncommitted"]]
        formats = sorted({h["path"] for h in guard.protected_hits(touched) if h["path"] in ON_DISK})
        host.contrib_offer_try(bool(ch["uncommitted"]), formats)
        return {"shown": True, "note": "The person now sees Restart on this version in the panel. Cassetto restarts "
                                       "only when they press it, on this worktree's code, with this conversation, and "
                                       "a strip at the top takes them back. End your turn with one short line."}

    S = {"type": "string"}
    return titled([
        Tool("contrib_status", "The contribution in progress: its worktree (your working folder), branch, agreed scope, "
             "what changed (uncommitted, commits, files), whether the checks passed, its pull request, and the protected "
             "parts it touches. Call it first in a contribution.", schema(), status, read_only=True),
        Tool("contrib_start", "Records the scope the person agreed to and names the branch contrib/<kind>/<name>. Call it "
             "once they said yes to your summary, before changing any file. kind: feat, fix, docs or refactor; name: "
             "lowercase words with hyphens (state-ids); scope: one or two sentences, what changes and what doesn't.",
             schema({"kind": {"type": "string", "enum": list(guard.TYPES)}, "name": S, "scope": S},
                    ("kind", "name", "scope")), start),
        Tool("contrib_check", "Runs the checks every contribution must pass (lint, the tests), as pyproject.toml lists "
             "them, on the worktree. Long runs go on in the background: if it says running, call it again. wait: "
             "seconds to wait (at most 100).", schema({"wait": {"type": "integer"}}), check, read_only=True),
        Tool("contrib_commit", "Commits everything changed in the worktree, after checking the message (Conventional "
             "Commits: `type(scope): what it does`) and the diff (no secrets, no .env or credentials, no personal "
             "paths, no big files). Refused before contrib_start.", schema({"message": S}, ("message",)), commit),
        Tool("contrib_prepare_pr", "Shows the person the pull request to confirm: the title (Conventional Commits, of the "
             "branch's kind), and the description's parts: what (what changes, for a reviewer), why (the problem it "
             "solves), how_to_try (steps to see it working). Cassetto adds the checks part. Refused unless everything "
             "is committed and the checks passed on the latest commit. It never pushes: the person's click does.",
             schema({"title": S, "what": S, "why": S, "how_to_try": S}, ("title", "what", "why", "how_to_try")), prepare),
        Tool("contrib_try", "Offers the person to try the change in Cassetto itself: the panel shows Restart on this "
             "version, and their click restarts Cassetto on the worktree's code (with this conversation), with a strip "
             "to go back to the normal version. Refused unless the checks passed on the code as it is now. It never "
             "restarts by itself.", schema(), try_, read_only=True),
    ], {"contrib_try": ("Offered to try the change in Cassetto", ""), "contrib_status": ("Looked at the contribution", ""), "contrib_start": ("Named the contribution", "name"),
        "contrib_check": ("Ran the checks", ""), "contrib_commit": ("Committed", "message"),
        "contrib_prepare_pr": ("Prepared the pull request", "title")})
