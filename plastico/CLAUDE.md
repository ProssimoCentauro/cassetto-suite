# Plastico

This is the live Plastico, a module of Cassetto (`..`, read `../CLAUDE.md` first: who Cassetto is for and
the rules), where it normally runs. It still runs on its own as below. The old standalone copy in
`~/Desktop/Projects/archive/` is out of date: never edit it.

3D world-structure tool for any game (README.md says what it does). Python 3.13 + uv, stdlib HTTP server
on 127.0.0.1:8766, page in `web/` (plain ES modules, three.js r187 vendored, no build).

- Run on its own: `uv run plastico app` (or `./open-app.sh`). Checks: `uv run --with pytest pytest` and
  `node --test tests/model.test.mjs`. After changing the page, open it headless (Playwright for
  Python is in uv's cache: `uv run --no-project --with playwright python …`, browser
  `~/.cache/ms-playwright/chromium_headless_shell-*/…/chrome-headless-shell` with
  `--use-angle=swiftshader`), and check the console and a screenshot.
- Every request that changes something must send `X-Plastico: 1`. The server also checks the Host.
- The game is reached only through a connector (`src/plastico/connectors/`, see `../CLAUDE.md`). Reading
  and the checks are engine-neutral; anything that knows a framework's files lives in its connector.
- Never point a build at a real game while testing: copy the project. Put the copy under `$HOME`
  (e.g. `~/.cache/…`): the flatpak Godot cannot see `/tmp`. Delete the copy and its
  `backups/<world>/` afterwards. A connector's smoke test may write the game's user data (saves): back
  it up first.
- `store` functions take `root=`; pass `root=tmp_path` in tests. With no root they use `plastico.WORLDS`,
  read at call time (so monkeypatching `plastico.WORLDS` works; `store.WORLDS` is not used).
- `.tscn` edits go through `tscn.Scene`, which keeps every byte it doesn't change. Godot 4.7
  conventions: `unique_id=` on nodes, no `load_steps`, no blank line at the end of the file, and
  `node_paths=PackedStringArray(...)` in the header of a node with NodePath properties.

## The Going Boat (one user's game)

The Going Boat (`~/Desktop/Projects/the-going-boat`) is built on the SceneRouter framework, which the
`scenerouter` connector reads and builds into. Its own rules (smoke test procedure, the save to back up)
are in `~/Desktop/Projects/CLAUDE.md`.

- `tests/test_core.py`'s tests marked `needs_game` read a real SceneRouter game when
  `PLASTICO_SAMPLE_GAME` points at it (they only ever write to copies in a temp folder):
  `PLASTICO_SAMPLE_GAME=~/Desktop/Projects/the-going-boat uv run --group dev pytest plastico/tests`.
- Standalone Plastico (not Cassetto) can still take that game's puzzle charts from the old claude.ai
  artifact (https://claude.ai/artifact/T62KN3FMTfufKVH5MLvWfU, database collection `charts`) when the
  user asks to sync: `ArtifactData` list collection `charts` with an `out_dir`, then
  `uv run plastico charts-import the-going-boat <out_dir>`, then `uv run plastico charts-export
  the-going-boat` and `ArtifactData` set collection `meta`, doc `world` with its JSON. Inside Cassetto the
  charts are the Puzzle Charts module's and none of this is needed.
