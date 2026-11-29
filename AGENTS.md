# Agents working on Cassetto

- **What Cassetto is, its layout, commands and rules for changing it:** `CLAUDE.md` (and `plastico/CLAUDE.md`).
- **The contribution rules** (branches, Conventional Commits, one change per pull request, checks, what never goes in
  a change, the parts that need a discussion first): `CONTRIBUTING.md`, the part between `agent-rules` markers.
- **Helping someone contribute** who doesn't know git: the `contribute` skill, `.claude/skills/contribute/SKILL.md`.
  It works inside a contribution started with `/contribute` in Cassetto's agent panel, which gives you the
  `contrib_*` tools. Cassetto sends the same skill and rules to any agent there, not only to Claude Code.
- **The checks:** `uv run --group dev python -m cassetto.contrib.checks` (the CI runs the same).

Never push to `main` or to the official repository, never force-push, and never open a pull request without the
person's explicit yes.
