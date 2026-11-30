# Contributing to Cassetto

Thank you for helping. Cassetto is for a community making every kind of game, so every kind of help is welcome: a
fix, a feature, clearer docs, a connector for your engine.

## The easy way: `/contribute`, in Cassetto

You need [git](https://git-scm.com), the [GitHub CLI](https://cli.github.com) (`gh`) and a GitHub account. You don't
need to know git.

1. Open Cassetto's agent panel (Ctrl+L) and write `/contribute`, or `/contribute` followed by what you'd like to change.
2. If you aren't signed in to GitHub yet, the panel shows a one-time code: type it on the GitHub page that opens.
   Cassetto never asks for a token or a password.
3. The agent sums up what it understood, and you agree the scope. It makes the change in a copy of the code of its
   own, so your projects and any other checkout are left alone, runs the checks, and asks you to look at it.
4. Under each of its answers there are two buttons: **Keep changing** (say what else to do) and **Open the pull
   request**. The second shows you the changes and the pull request's text. Nothing is pushed until you press
   **Push and open the pull request** there.

Behind the scenes, Cassetto forks the repository to your account and works in `<Cassetto's settings folder>/contrib/`,
one git worktree per contribution. Your fork is `origin` and the official repository is `upstream`, which is read-only
there. Commits use your GitHub no-reply address. The agent works without your GitHub credentials: only Cassetto
pushes, with them, when you press the button. Write `/contribute` again later to pick up the contribution you left.

## By hand

The same rules apply to everyone. Fork, then:

```sh
git clone https://github.com/<you>/cassetto-suite && cd cassetto-suite
git remote add upstream https://github.com/cristianorocchi/cassetto-suite
git switch -c contrib/fix/short-name upstream/main
uv run cassetto                                   # the app
uv run --group dev python -m cassetto.contrib.checks   # the checks, as the CI runs them
gh pr create --repo cristianorocchi/cassetto-suite
```

`CLAUDE.md` describes the layout, the commands and how to test a page. Read it before a code change.

<!-- agent-rules:start -->
## The rules

**One pull request, one change.** A fix, a feature, a docs change or a refactor, never two together. Anything else you
notice along the way becomes a note for a later contribution, not part of this one.

**Branches** are named `contrib/<kind>/<short-name>`: the kind is one of `feat`, `fix`, `docs`, `refactor`, and the
short name is lowercase words with hyphens (`contrib/fix/state-id-rename`). Nothing is ever committed or pushed to
`main` or to the official repository directly. Every contribution comes from a fork, through a pull request, and
nothing is ever force-pushed.

**Commits** follow [Conventional Commits](https://www.conventionalcommits.org): `type(scope): what it does`, in the
imperative, at most 72 characters, no full stop. Types are `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `perf`,
`style`, `build`, `ci`. The scope is optional and names the part, such as `plastico`, `puzzles`, `characters`,
`shell`, `agent`, `mcp`, `connectors` or `docs`. The pull request's title is the same kind of line, of the branch's
kind, because it becomes the squashed commit on `main`.

**Checks before every pull request**: lint (`ruff`) and every test, as `pyproject.toml` lists them under
`[[tool.cassetto.checks]]`. They must pass on the latest commit. If they fail, fix them, never skip or weaken a test.
A bug you fix gets a regression test. The CI runs the same checks on Windows, macOS and Linux.

**Never in a contribution**: secrets, tokens, passwords, `.env` files, credentials, keys, personal settings (such as
`.claude/settings.local.json`), anyone's projects or games, paths from your own computer (`C:\Users\you`,
`/home/you`), or big binary files. The diff is scanned for them before every commit and again before the push.

**How the code is written** (see `CLAUDE.md`):
- Cassetto is for every game, engine and framework. Nothing outside a connector (`plastico/src/plastico/connectors/`)
  may assume one game or framework.
- Names in any script must work (accents, Cyrillic, CJK, emoji). Projects can be big (500+ scenes): no quadratic work
  per edit.
- Every agent tool checks its input and says what it changed or refused. Nothing is silently coerced, dropped or merged.
- Match the code around you: plain Python 3.12+ with type hints, plain ES modules with no build step, short comments
  that say why, words for people that a game designer understands.
- Tests never touch real projects or games: use temporary folders (`CASSETTO_CONFIG`, `CASSETTO_PROJECTS`, as
  `tests/conftest.py` does). After a page change, load the page headless and check the console.
- Commands and paths must work on Windows, macOS and Linux: pass argument lists instead of shell lines, and use
  `pathlib` for paths.
- Every text file read or written, in the code and in the tests, names its encoding: `read_text(encoding="utf-8")`,
  `write_text(..., encoding="utf-8")`, `open(path, "w", encoding="utf-8")`, and `encoding="utf-8"` beside
  `text=True` in `subprocess`. Without it Windows uses its own code page and fails on the first "’". Linux and macOS
  don't show it, so `tests/test_text_encoding.py` checks it on every system.

**Parts that need a discussion first.** Open an issue, or ask the maintainers in the pull request, before changing:
- the project's and the world's formats on disk and their migrations (`src/cassetto/core/project.py`,
  `plastico/src/plastico/store.py`)
- the structure checks, which live in two places that must stay the same (`plastico/src/plastico/checks.py` and
  `plastico/web/js/model.js`)
- the connector API (`plastico/src/plastico/connectors/base.py`)
- the contribution workflow and its guards (`src/cassetto/contrib/`), the CI and templates (`.github/`)
- dependencies (`pyproject.toml`, `uv.lock`), vendored libraries (`*/vendor/`), the desktop build (`packaging/`),
  and the `LICENSE`

**Reviews.** A maintainer reviews every pull request. Answer their comments with new commits on the same branch: the
pull request follows it. Pull requests are squash-merged.
<!-- agent-rules:end -->

## Reporting a bug or asking for a feature

Use the [issue forms](https://github.com/cristianorocchi/cassetto-suite/issues/new/choose). For a bug, say which
version (Settings, at the foot of the left column), which system, and the steps to see it.

## Licence

Cassetto is MIT-licensed (`LICENSE`). By contributing you agree that your contribution is released under the same
licence.
