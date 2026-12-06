# Cassetto

A game design suite: one desktop app (Python 3.13 + uv, plain ES module pages, no build step) whose
modules share one project: **Plastico** (the world as a 3D model of scenes and ways), **Puzzle
Charts**, **Characters**, **Assets** (the game's files and the project's library), **Board** (the work to do, module id `production`), **Story** (conversations, the
game state, the game played through), the **shell** around them, an **MCP server** (`cassetto mcp`) and an
**agent panel**. `README.md` says what each does; `VERSIONS.md` says which version is which and where
the safe copies are.

## Who it is for (read this before changing anything)

Cassetto is for a community making every kind of game: any genre, any language, any engine, any
home-made framework. The Going Boat (one user's Godot game) is a test case, never the design target.

- No code path, default, message, test fixture or doc may assume one game's framework (SceneRouter,
  `GameState.PHASES`, `core/hotspot.gd`, InteriorLocation/ExteriorLocation, `tests/smoke_test.tscn`,
  times of day as the states, `~/Desktop/Projects`) unless it sits inside the **connector** for that
  framework (`plastico/src/plastico/connectors/`).
- A game Cassetto doesn't fully understand must still work: read what it can, say plainly what it
  can't, and never write into the game without a connector that knows how.
- Names in any script must work (accents, Cyrillic, CJK, emoji). Projects can be big (500+ scenes,
  thousands of steps): no quadratic work per edit, compact answers for agents.
- Every tool validates its input and says what it changed or refused. Nothing is silently coerced,
  dropped or merged.

## Layout

```
src/cassetto/core/        project folder + manifest, Module/Core/interfaces, events, server, settings, tools, agent/
  screenshot.py           the agent's picture of the window (cassetto_screenshot): only while the panel's eye allows it
  agent/game_guard.py     the agent and a game its editor has open: what counts as changing the game, the notes it gets
  expr.py                 the condition and effect language (the same as web/shared/expr.js; tests/expr_parity.mjs keeps them so)
src/cassetto/modules/     plastico.py, puzzles.py, characters.py, assets.py, board.py, story.py: each module's data, interfaces, HTTP API, agent tools
  story_sim.py            Story's simulation: the whole game played through (Play, journeys, the simulate tool)
  story_import.py         the linked game's dialogue files as conversations (world.game_dialogues → Story)
src/cassetto/integrations/game.py   the suite's one place to ask about the linked game (status, capabilities, game search)
src/cassetto/integrations/game_files.py   the linked game's files for the shell's Files panel (read only: list, find, open)
src/cassetto/contrib/     /contribute: the contribution workspace (fork, worktrees, hooks), its guards, the contrib_* tools
plastico/                 Plastico (still runs on its own: `uv run plastico app`), see plastico/CLAUDE.md
  src/plastico/store.py   the world on disk (versions, migrations, history), ids, free_spot, reconcile with a game
  src/plastico/connectors/ the game connectors (see below); apply.py the shared build layer (Backup, undo)
  src/plastico/checks.py  the structure checks (reachability, locks, states), the same rules as web/js/model.js
  web/                    the page (three.js r187 vendored)
puzzle-charts/index.html  Puzzle Charts (also the claude.ai artifact page; cassetto-db.js stands in for its database)
characters/               Characters' page
assets/                   Assets' page (preview3d.js uses Plastico's vendored three.js)
board/                    Board's page
story/                    Story's page (script.js: the screenplay, tested by story/tests/script.test.mjs)
web/shell/, web/shared/   the shell and what every page gets (bridge, theme, keys, module.css, agent panel; tokens.css the colours of
                          every theme, Editor the default, and the density (--h-ctl, --h-row…, compact or comfortable);
                          font sizes stay on the scale 11/12/13/15/20 (tests/test_density.py); controls.css the controls of the suite-only modules; graph.js the node graph, expr.js;
                          vendor/modern-screenshot the shell drawn for that picture in a browser)
tests/                    the suite's tests; plastico/tests/ Plastico's (Python and node)
```

## Commands

```sh
uv run cassetto                                   # the app (reopens the last project)
uv run --group dev pytest tests plastico/tests    # every Python test (incl. the browser e2e test)
cd plastico && node --test tests/model.test.mjs   # Plastico's page model
cd story && node --test tests/script.test.mjs     # Story's screenplay
```

## Rules for working here

- Contributions follow `CONTRIBUTING.md` (branches, Conventional Commits, one change per pull request); `AGENTS.md`
  points agents at it. The checks are `uv run --group dev python -m cassetto.contrib.checks`, as the CI runs them.

- Back up before changing things (`VERSIONS.md`, "Safe copies"), and don't commit until the user approves.
- Never open the user's real project (`~/Cassetto/...`) or build into a real game while testing. Use
  temp projects (`CASSETTO_CONFIG`, `CASSETTO_PROJECTS`, as `tests/conftest.py` does) and game copies
  under `$HOME/.cache/…` (the flatpak Godot can't see `/tmp`), deleted afterwards. Never run
  `godot --headless --editor`.
- After a page change, load it headless and check the console and a screenshot (see `plastico/CLAUDE.md`).
- Each bug found gets a regression test.

## Game connectors

`plastico/src/plastico/connectors/`: `base.py` (the Connector class and the game dict every connector
returns), `godot_files.py` (Godot file helpers: project.godot, scenes, the editor check, the godot command,
user data), `scenerouter.py`, `popochiu.py`, `godot_custom.py` (the mapping: keys, `clean_mapping`,
`suggest`), `godot_generic.py`, `godot_assets.py` (what every Godot connector does with the game's files for
Assets: kinds, res:// and uid:// references, moves with the sidecars), `dialogue_formats.py` (the readers of dialogue
files every connector shares: Dialogue Manager, Dialogic, Yarn, Ink, JSON graphs; a connector says how its own
framework's JSON is written in `dialogue_json_fields`), and `__init__.py` (REGISTRY, `detect`, `choose`, `find_games`).

- Everything outside reaches the game through `plastico/link.py` (`read` with a cache, `capabilities`,
  `refresh`, `relink`) and, in the suite, `integrations/game.py`. A framework's names never leave its connector.
- Capabilities come from what was read, not from the connector's claims: a connector that can't build this
  game says why (`build_check`), and the pages and tools show that reason.
- A new connector: a class, a fixture game in `plastico/tests/game_fixtures.py`, tests in
  `plastico/tests/test_connectors.py`, a row in Plastico's README. Builds go through `apply.Backup`.
- The checks run in Python (`checks.py`) with the same rules and words as `web/js/model.js`;
  `plastico/tests/checks_parity.mjs` keeps the two the same. Change both together.
