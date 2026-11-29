# Prompt: make Cassetto a tool for every game, and fix what testing found

Paste everything below the line into a new Claude Code session started in
`/home/sborrat/Desktop/Projects/cassetto-suite`.

---

You are working on Cassetto (`/home/sborrat/Desktop/Projects/cassetto-suite`), a game design suite:
Plastico (the world as a 3D model of scenes and ways), Puzzle Charts, Characters, a shell, an MCP
server (`cassetto mcp`) and an agent panel. Python 3.13 + uv; pages are plain ES modules.

## The direction (applies to everything you do, and to every later session)

Cassetto is for a future community making all sorts of games: any genre, any language, any
engine, any home-made framework. The Going Boat (`~/Desktop/Projects/the-going-boat`) is one user's
game and a test case, never the design target. Concretely:

- No code path, default, message, test fixture or doc may assume The Going Boat's framework
  (SceneRouter, GameState.PHASES, `core/hotspot.gd`, InteriorLocation/ExteriorLocation,
  `tests/smoke_test.tscn`, times of day as the states, `~/Desktop/Projects`) unless it sits inside
  the connector for that framework.
- A game Cassetto doesn't fully understand must still work: read what it can, say plainly what it
  can't, and never write into the game without a connector that knows how.
- Names in any script must work (Italian accents, Cyrillic, CJK, emoji). Projects can be big (500+
  scenes, thousands of steps).
- Every tool validates its input and says what it changed or refused. Nothing is silently coerced,
  dropped or merged.
- Write these rules into the docs (step 0) so later sessions keep them.

## Rules for this session

- Read first: `README.md`, `VERSIONS.md`, `plastico/CLAUDE.md`, `src/cassetto/core/modules.py`,
  `src/cassetto/modules/{plastico,puzzles,characters}.py`, `src/cassetto/core/tools.py`,
  `src/cassetto/integrations/godot.py`, `plastico/src/plastico/{godot,apply,store,tscn}.py`.
- The working tree has uncommitted 0.5.0.dev1 work. **Before any change, back up** the app folder
  (with `.git`) and `~/Cassetto/the-going-boat` into
  `~/Desktop/Projects/archive/cassetto-backups/<date>_v0.5-dev1_before-connectors/`, and list it
  in `VERSIONS.md` and `../archive/README.md` the way earlier backups are listed.
- Make this `0.6.0.dev1` (pyproject `version`, a `VERSIONS.md` row). **Do not commit** until the
  user approves.
- Never build into the real game or open the user's real project while testing. Use temp
  projects (`CASSETTO_CONFIG`, `CASSETTO_PROJECTS` env vars, as in `tests/conftest.py`) and game
  copies under `$HOME/.cache/…` (the flatpak Godot can't see `/tmp`), deleted afterwards.
  Never run `godot --headless --editor`.
- Checks after each step: `uv run --group dev pytest tests plastico/tests` and, in `plastico/`,
  `node --test tests/model.test.mjs`. After page changes, load the page headless (see
  `plastico/CLAUDE.md`) and check the console and a screenshot. A black-box QA harness from the last
  session is in `/tmp/cassetto-qa/qa.py` (may be gone; recreate it from the findings below if so).
  Turn each finding into a regression test.
- Work in the order below, one step at a time, keeping tests green. Report at the end: what
  changed, what you tested, and what is left.

## Step 0: docs

Add a short "Who Cassetto is for" section to `README.md` and a `CLAUDE.md` at the repo root (none
exists) with the direction above, the module layout, the commands, and how connectors work
(written after step 1). Tidy `plastico/CLAUDE.md`: the Puzzle Charts artifact sync and
The Going Boat specifics move under a clearly marked "The Going Boat (one user's game)" heading, or
go if they're stale.

## Step 1: game connectors (the main change)

Today `plastico/src/plastico/godot.py` (reading) and `apply.py` (building) hard-code one framework.
Put an interface between Plastico and the game:

- `Connector` with `id`, `name`, `detect(path) -> score/None`, `scan(path) -> game dict` (scenes,
  kinds, exits with targets, passages in code, states/phases, people), `capabilities(path, scan)`
  (computed from what was actually found), and optional build operations: `create_scene`,
  `add_exit`, `remove_exit`, `delete_scene`, `references`. A connector without build operations is
  read-only. Keep `Backup`/undo in the shared layer, not in a connector.
- **`scenerouter`**: today's code moved behind the interface, behaviour unchanged (existing tests
  prove it). It is one connector among others, named for the framework, not for the game.
- **`godot-generic`** (read-only): any Godot 4 project. Scenes = `.tscn` files (skip `addons/`,
  `.godot/`), reachable from `run/main_scene` first. Exits = `change_scene_to_file("res://…")`,
  `change_scene_to_packed(...)`, `preload/load("…tscn")` used for a scene change, and exported
  `PackedScene` properties set in `.tscn` files. 2D/3D/UI root type shown as the kind hint. Warn on
  Godot 3 projects (`config_version=4`): read what's possible, say it's partial.
- **`godot-custom`** (configurable): a per-project mapping the user fills in, with Plastico's
  guess prefilled from a scan: scene folders/globs, the exit node (type or script) and the
  property holding its target (scene id, path or PackedScene), the call that changes scene (a
  pattern like `GameManager.goto(`), how scene ids are made from paths, a template scene for new
  scenes, where states come from (a const array, an enum, an autoload, or none), where characters
  are. Building turns on only when a template and an exit node are set. Store the mapping in the
  project (`plastico/` data, versioned), not in user settings.
- **Popochiu** (and Escoria if time allows): check the add-on's current layout from its docs and
  source before writing anything, then read rooms, exits, characters; build rooms/exits if its
  conventions make that safe.
- Detection picks the best connector; the user can override it in the link settings. Show the
  chosen connector and its capabilities in Plastico, in `cassetto_project`, and in
  `world_pending_build`.
- **Reading moves into Python.** Today a linked game's scenes only reach the world when the
  Plastico page opens. The core must scan and merge on project open, on link, and on demand (a
  tool `world_refresh_from_game`), so agents and headless use see the game. The page calls the same
  code.
- Capabilities are computed per game (read: full/partial/none with counts; build: on/off with the
  reason; smoke test: only if the connector names a test scene and a `godot` command is found).
  `world_pending_build` lists only what the connector can build, each with `ready` and a reason
  if not.
- The smoke test path (`tests/smoke_test.tscn`) is a connector/mapping setting, not a constant.
- Shell and Plastico "start from a Godot game": search the folders the user sets (default: home,
  a few levels down, skipping hidden and huge folders), not `~/Desktop/Projects`
  (`src/cassetto/integrations/godot.py:38`, `plastico/src/plastico/server.py:171`,
  `web/shell/shell.js:1074-1082`).
- Engine-neutral where it costs nothing: name things `game`/`connector`, not `godot`, in the new
  interface, so a Unity or other engine connector could be added later. Don't write one now.

Tests: fixtures for each connector (a SceneRouter game: the existing `make_godot_game`; an
ordinary 2D game using `change_scene_to_file`; a 3D game using exported `PackedScene`s; a Godot 3
project; a custom-framework game configured through the mapping; Popochiu if done). Builds only in
temp copies, checking the files before/after and undo.

## Step 2: bugs and missing checks found by testing (fix all, test each)

Building and history:
1. A failed build (e.g. "no core/interior_location.tscn") is recorded as the last build, so
   `world_undo_build` loses the real last build. Record a build only if it changed files.
2. `world_pending_build` offers changes that can't be built (scene changes "listed in the
   SceneRouter" on games without one). Covered by step 1, but test it.
3. Locks and `open` states on ways are never built nor reported as not built. Report them in
   pending changes as "plan only" (or build them where a connector can).

Ids and names:
4. `world_set_scene` with a new `id` ignores it and derives the id from the name
   (`plastico.py:421-437`, `add_scene`). Use the given id (validated).
5. `add_scene` returns an existing scene whose name matches case-insensitively
   (`plastico.py:346`), so a "new" scene edits and overwrites an existing one. Same for
   `character_new` with an existing name. Two scenes or characters may share a name; ids stay
   unique.
6. Ids keep only `a-z0-9` (`store.scene_id`, `store.slug`, the characters' id function):
   "Caffè Città" becomes `caff_citt`, Cyrillic/CJK names become `scene`, `scene_2`. Transliterate
   (strip accents with `unicodedata`, and for scripts without a Latin form keep a readable
   fallback such as `scene_<n>` *and* tell the caller), and allow choosing the id.
7. No tool can change a scene id or a character id, though the pages can. Add it, updating every
   reference (ways, people, charts, sheets, relations).
8. Name length is unbounded (5000 chars accepted). Set sane limits and say so.

Validation (every tool: refuse with a clear message, never coerce silently):
9. Scenes: an unknown `kind`/`status`, an invalid size, or `parent` set to itself are silently
   replaced; an unknown `area` and unknown `open` states are kept.
10. Ways: lock `type` other than item/flag is accepted; unknown `open` states are accepted; a way
    between scenes of different acts gets no warning.
11. `world_place_character` with unknown states does nothing and returns `added_in: []`.
12. `world_set_structure`: an act without `id` raises a raw `KeyError: 'id'`; duplicate act ids
    are accepted; a duplicate state id is silently dropped; `acts: []` is silently ignored; area
    colours accept any type (`"#ff0000"` and `999`). The start scene can be set to a scene that
    doesn't exist, and stays pointing at a deleted scene.
13. Removing an act moves its scenes to the first act silently, and its charts keep the act that's
    gone. Removing a state or area leaves it on scenes, ways, steps, chart states. Either refuse
    (listing what uses it) or carry the change through, and say which.
14. Charts: `chart_new`/`chart_edit` accept an act the world lacks; a link from a step to itself is
    dropped silently; the end goal can be removed and a second goal added; links out of the goal
    are accepted; step `status` "built" exists in data but tools only allow idea|ready (pick one
    vocabulary and migrate); world acts are strings but chart acts integers (unify); `states` is
    `null` in some charts, `[]` in others.
15. Characters: `color`, `palette`, `importance`, `status` accept anything (the real project has
    `color: "a0"`); relations to unknown characters and to oneself are accepted; `arc` keys for
    acts that don't exist are accepted.
16. `cassetto_show` reports "shown" for a scene, chart, step or character that doesn't exist.

Checks:
17. `chart_check` with an `id` crashes on every chart (`puzzles.py:528`: `references()` contains
    `"world": True` and the loop iterates it).
18. `chart_check` should also report: a step's character not in the step's scene at the step's
    state (the pages already know this: "not there then"); steps/charts using states, acts or areas
    the world lacks; charts with no goal or more than one; empty charts; the start scene missing.
19. `charts_list`/the project summary count "steps" excluding setup and goal steps without saying
    so ("Pub's alley" shows 0 steps but has 2). Give both numbers, named.
20. "in_game" for characters only looks in `characters/<id>/`; people drawn inside scenes (a cat as
    a prop, a hotspot) show as "not in the game". Let the connector say where it found people.
21. A scene's `kind` mixes indoors/outdoors with the camera style (a street shown first-person is
    stored as "inside"). Separate them, or document the meaning, without breaking old files
    (migrate on load, bump the data version, keep reading v3).

Scale (measured: adding a scene goes from 1 ms to 365 ms at 400 scenes; 400 scenes took 54 s;
`world_overview` returned 239 KB):
22. Make `add_scene`/`free_spot` and world saves fast for large worlds (no full rewrite plus
    quadratic placement per call; consider batching several changes in one tool call).
23. `world_overview` needs a compact form and filters (an act, an area, a scene and its
    neighbours), with the full one on request, so an agent's context isn't spent on one call.
    Same for `cast_list`, `world_get`, `chart_get` on big charts.

Tools agents lack (add them, with validation and tests):
24. Undo/redo of world, chart and character edits (Plastico keeps history; expose it), and
    restoring a chart or character from the trash.
25. Running Plastico's reachability/lock check, and the connector's smoke test, as tools.
26. Changing the act and states on screen, and showing a way or an area (`cassetto_show`).
27. Editing one act, area, state or relation without resending whole lists (keep the whole-list
    form too).
28. Listing the game's items and flags so steps' `gid`s can be checked (the planned
    "puzzle-ids" capability), through the connector.
29. A search across the project (scenes, steps, characters, notes).

## Step 3: the public

- Packaging is Linux x86_64 only. Don't build Windows/macOS now, but remove Linux-only
  assumptions where cheap (paths, `xdg`, the flatpak Godot lookup as one of several) and list what a
  Windows/macOS build would need in `README.md`.
- Every message a user or agent sees must make sense for a game that isn't The Going Boat.
- Update `VERSIONS.md` (0.6.0.dev1: what it is), `README.md`, and the tool descriptions in the
  modules so agents learn the connectors and the new tools.

At the end, rerun the whole black-box QA (empty project, unlinked, SceneRouter game, ordinary Godot
2D and 3D games, Godot 3, custom mapping, unicode names, 500 scenes) and report each finding as
fixed, changed or left, with the reason.
