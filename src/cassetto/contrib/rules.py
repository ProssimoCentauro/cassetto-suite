"""What the agent is told when someone contributes, and the pull request's description: both from the repository.

- The workflow is the `contribute` skill, `.claude/skills/contribute/SKILL.md` (Claude Code reads it as a skill; Cassetto
  sends its text to any other agent).
- The rules are the part of CONTRIBUTING.md between `<!-- agent-rules:start -->` and `<!-- agent-rules:end -->`:
  people read the whole file, the agent that part of it, so there is one text to keep right.
- The description follows `.github/PULL_REQUEST_TEMPLATE.md`: its `## ` headings, in its order.

They are read from the contribution's own worktree (the official repository as it is today), and from this
Cassetto's files when the worktree has none yet.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..paths import BASE

SKILL = Path(".claude") / "skills" / "contribute" / "SKILL.md"
CONTRIBUTING = Path("CONTRIBUTING.md")
TEMPLATE = Path(".github") / "PULL_REQUEST_TEMPLATE.md"
START, END = "<!-- agent-rules:start -->", "<!-- agent-rules:end -->"
# the template's sections, and which field of contrib_prepare_pr fills each
SECTIONS = (("What this changes", "what"), ("Why", "why"), ("How to try it", "how_to_try"), ("Checks", None))


def _read(rel: Path, roots: list[Path]) -> str:
    for r in roots:
        f = Path(r) / rel
        if f.is_file():
            return f.read_text(encoding="utf-8")
    raise FileNotFoundError(f"{rel.as_posix()} isn't in {', '.join(str(r) for r in roots)}.")


def agent_rules(text: str) -> str:
    i, j = text.find(START), text.find(END)
    if i < 0 or j < i:
        raise ValueError(f"CONTRIBUTING.md has no {START} … {END} part.")
    return text[i + len(START):j].strip()


def skill_body(text: str) -> str:
    """The skill without its front matter."""
    return re.sub(r"\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"), count=1, flags=re.S).strip()


def template_sections(text: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"^## (.+)$", text.replace("\r\n", "\n"), re.M)]


def preamble(worktree: Path, contribution: dict, upstream: str) -> str:
    roots = [Path(worktree), BASE]
    skill = skill_body(_read(SKILL, roots))
    rules = agent_rules(_read(CONTRIBUTING, roots))
    c = contribution
    where = (f"You are inside Cassetto's agent panel, helping someone contribute to Cassetto ({upstream}). Your working "
             f"folder is this contribution's own copy of the code (a git worktree): {worktree}. Its branch is "
             f"{c['branch']}." + (f" The agreed scope: {c['scope']}" if c.get("scope") else
                                  " No scope is agreed yet.")
             + (f" Its pull request is open: {c['pr']} (new commits update it)." if c.get("pr") else "")
             + " Keep answers short: the panel is narrow. The person may not know git: never ask them to run commands.")
    return f"{where}\n\n{skill}\n\n# The contribution rules (from CONTRIBUTING.md)\n\n{rules}"


def pr_body(fields: dict, checks: list[dict], protected: list[dict], worktree: Path | None = None) -> str:
    """The description, section by section as the template has them (checked against the template when it is there)."""
    if worktree is not None:
        try:
            want = template_sections(_read(TEMPLATE, [Path(worktree), BASE]))
        except FileNotFoundError:
            want = []
        if want and want != [s for s, _ in SECTIONS]:
            raise ValueError("The pull request template's sections changed: update cassetto.contrib.rules.SECTIONS.")
    parts = []
    for heading, key in SECTIONS:
        if key:
            text = str(fields.get(key) or "").strip()
            if len(text) < 10:
                raise ValueError(f"Write the “{heading}” part of the description ({key}).")
            parts.append(f"## {heading}\n\n{text}")
        else:
            lines = [f"- [{'x' if c['ok'] else ' '}] {c['name']}" for c in checks]
            lines.append("- [x] One change, on a contrib/ branch, with Conventional Commits")
            lines.append("- [x] The diff was scanned for secrets and personal files")
            if protected:
                lines.append("")
                lines.append("Touches parts that need a discussion first: " +
                             ", ".join(f"`{h['path']}` ({h['why']})" for h in protected))
            parts.append(f"## {heading}\n\n" + "\n".join(lines))
    parts.append("<sub>Opened with Cassetto's `/contribute`.</sub>")
    return "\n\n".join(parts)
