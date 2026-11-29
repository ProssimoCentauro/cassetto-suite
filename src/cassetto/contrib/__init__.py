"""Contributing to Cassetto from Cassetto: `/contribute` in the agent panel.

guard.py      the rules code can check (branch names, Conventional Commits, secrets in a diff), also run by the CI
checks.py     the checks every contribution passes, as pyproject.toml lists them (the CI runs the same)
rules.py      what the agent is told (the contribute skill and CONTRIBUTING.md's rules) and the PR description
workspace.py  the fork, Cassetto's clone, one worktree per contribution, commits, the push and the pull request
tools.py      the agent's contrib_* tools (MCP), which only work inside a contribution

Nothing is imported here, so `python -m cassetto.contrib.checks` and `.guard` run on their own (the CI needs only them).
"""
