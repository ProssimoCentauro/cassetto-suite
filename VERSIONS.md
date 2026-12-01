# Versions

Which Cassetto is which, and where the safe copies are. The app shows its version in Settings
(the foot of the left column) and in Project › About. A test build also says **Test** next to the
name in the top bar and "(test)" in the window title.

| Version | State | What it is |
|---|---|---|
| **0.1** | committed (`d89c8de`, `main`, on GitHub) | The suite with Plastico and Puzzle Charts, themes, `.cassetto` export. |
| **0.1 + keyboard shortcuts** | not committed | Settings window (Ctrl+,) with changeable shortcuts and the appearance pane. Backed up, see below. |
| **0.2 test, first try** (`0.2.0.dev1`) | not committed, backed up | Add scene follows the act on screen; scene names can be hidden and sit under the pictures without overlapping; pictures of scenes inside scenes lie on their own blocks; module tabs centred; Plastico and Puzzle Charts share one view of which charts, steps, people and items belong to each scene; people added from a step are put where the step has them. |
| **0.2 test, second try** (`0.2.0.dev2`) | not committed, backed up | Puzzle Charts' Where and Who are pick lists drawn by the page (the app window didn't show the browser's own): the chart's act's scenes first, the people in the step's scene at its time first, new ones added to the world. A chart's act is one of Plastico's acts, named. Both modules check that a step's person is in its scene then, and offer to put them there. A chart shows its scenes and people and highlights their steps; Plastico's act lists its charts and its scenes with no puzzle step. |
| **0.2 test, third try** (`0.2.0.dev3`) | not committed, backed up | "Not there then" says where the world has the person at that time instead, and fixes it either way in one click: move the step there, or put the person in the step's scene. Plastico's check opens the step in Puzzle Charts. A step with no time whose person is in its scene only at some times says so. |
| **0.2 test, fourth try** (`0.2.0.dev4`) | not committed, backed up | One act on screen for the whole suite. An act picked in Plastico opens that act's chart in Puzzle Charts, or a fresh one (saved with its first change) when it has none; New chart makes it in that act; opening a chart moves Plastico to its act (unless it shows every act). Puzzle Charts lists every act of the world, each with its charts or a "New chart for act N"; the project tree puts every chart under its act. |
| **0.2 test, fifth try** (`0.2.0.dev5`) | not committed, backed up | Plastico's Pictures mode seen from above (Map view, or the camera turned to look down): the indoor rooms' pictures lie flat on their blocks like the outdoor ones; tilted again, they stand back up. |
| **0.2 test** (`0.2.0.dev6`) | committed (`502b299`, on `main` through PRs #1–#3) | New project › A Godot game lists the games found in `~/Desktop/Projects` (and one folder down) to pick from, and names the project after the game; "Another folder…" still takes any path. Then: drag and drop in the tree, groups of states shared by acts. |
| **0.3 test, Characters** (`0.3.0.dev1`) | not committed on its own (part of 0.3.0.dev3's commit), backed up | A third module, Characters: the cast with a sheet each (summary, drive, voice, look with pictures and palette, function, arc per act, relations, talk, notes), and beside it where the world puts them, their puzzle steps and the game's figures and conversation; Board, Schedule and Relations views. Links both ways with Plastico and Puzzle Charts; the tree lists the cast; "people" is now "characters" in every module. An id changed in Plastico's World settings now reaches the puzzle steps too. |
| **0.3 test, the tree only** (`0.3.0.dev2`) | not committed on its own (part of 0.3.0.dev3's commit), backed up | No side columns inside Cassetto: the project tree is the way around. It gained Every act, Areas (picks out their scenes in Plastico), a + on rows (new scene or chart in an act, new character, edit acts and areas), Find (Ctrl+K), grouping of the cast, and a red dot on charts with a deadlock. The keys open from the stage's corner; Puzzle Charts' New chart is in its header. Characters keeps only Sheet and Relations (no Board, no Schedule). |
| **0.3 test, new Relations** (`0.3.0.dev3`) | committed on branch `characters-module` (with dev1 and dev2), pull request to `main` on GitHub, not merged yet | Characters' Relations redrawn: a map (the cast laid out by who is linked, moved by dragging, a new relation by dragging from a character's +) or a grid, beside a panel that edits what is picked. Relations can hold in some acts only; relations whose other side is known but unwritten are listed with a button that writes it. |
| **0.4 test, the agent panel** (`0.4.0.dev2`) | committed on branch `agent-panel` (`14c4e78`, from `characters-module`, so it holds 0.3 too), PR #5 to `main`, not merged yet | An AI agent beside the work in every module (the lower half of the right column in Plastico and Puzzle Charts, a column of its own in Characters): any agent that speaks ACP (Claude Code, Codex, Gemini CLI, goose, OpenCode…), with a mode switch, permission questions, plans and tool calls shown as they happen, one conversation for the whole suite, kept per project. Cassetto's own MCP server (`cassetto mcp`) gives agents the world, the charts and the characters; other MCP servers (Godot, Blender, the ones set up for Claude Code…) are added in the panel. dev2: the panel made to read like an editor's agent chat (the agent named with its model and what it is doing, started by itself; its modes and model under the message box; tool calls as plain lines, with what changed marked and a button to show it; a working line; more room on demand; a reloaded conversation without Cassetto's words to the agent), and two Puzzle Charts races fixed (a new chart from the tree could give way to the act's chart). |
| **0.5 test, the interface refined** (`0.5.0.dev1`) | committed on `game-connectors` (pull request to main), backed up | The agent moves out of the modules into a column of the shell's own, on the right of every module (hidden until asked for: *Agent* in the top bar, Ctrl+Shift+L; Ctrl+L opens it to write), so the inspectors get their whole column back. One header in every module: it names what is on screen (Plastico: the act; Puzzle Charts: the chart and its act; Characters: Sheet or Relations), then the tools, with one primary action in solid ink (Add scene, Add step, New character); a toggle that is on (Route, Play test, Auto-arrange, Names…, a state) is tinted, no longer black like an action. Labels and section titles in sentence case, the world's numbers as a list, the canvas hint one line with the rest in Key. Top bar: Saved next to the project's name, the theme and settings as icons, no keys on the tabs (Settings › Appearance puts them back), fits down to a narrow window. The tree marks a chart picked once under its act, not under every scene. |
| **0.6 test, game connectors** (`0.6.0.dev1`) | committed on `game-connectors` (pull request to main), backed up | Cassetto for any game, not one framework. A linked game is read by a **connector** (Godot: any project, read only; SceneRouter, reads and builds; Popochiu, read only; a custom mapping you fill in or let Plastico guess, which builds from a template), chosen by itself or in World settings › Game, which says what was read, what wasn't, and whether it can build. New project › A game looks in the folders of Settings › Games. A scene's view and its setting (indoors, outdoors) are apart. Every agent tool checks its input and says what it changed or refused (the 29 findings of the first black-box QA, each with a test): ids from any script, ids changeable, nothing matched by name, all-or-nothing edits, removing an act or state refused or carried, chart and character checks, undo and redo, the trash, the checks and the game's test for agents, compact reads for big projects, one act, area, state or relation at a time, the game's items and flags, a project search. Messages name no engine or framework outside its connector; notes for Windows and macOS. |
| **0.7 test, Assets** (`0.7.0.dev1`) | committed on `contrib/feat/assets-module`, pull request to `main`, not merged yet; backed up | A fourth module, **Assets**: every file of the linked game (read through its connector) and the project's own library, by kind and folder, as a grid or a list, with previews (pictures, sound with its waveform, video, fonts, glTF/GLB/OBJ in 3D, text) and what uses what. Status, tags, links to scenes, characters, items, acts and charts, credits and licences, notes; Production (how far along, act by act, planned assets, what still has no picture, credits) and Checks (missing, unused, too big, big WAV, duplicates, no licence). Files added, replaced, moved (every reference follows) and deleted through the connector, with backups and undo. The tree has an Assets branch; Plastico's scene inspector, a character's sheet and an item step in Puzzle Charts show their assets; agents get the assets tools. |

| **0.7 test, files for the agent** (`0.7.0.dev2`) | committed on `contrib/feat/agent-attachments` (`e2d7293`), pull request #14 to `main`, not merged yet; backed up | The agent panel's paperclip: photos, videos or any file go with a message (the system's own picker, several at once, linked where they are; or dropped on the box, pasted, or picked in a browser, then kept in Cassetto's cache). A photo goes as an image to an agent that takes images, anything else as a link; they show as chips under the message, a photo with its thumbnail, and again when the conversation loads. Visual fixes in the panel: the message box no longer opens cut to a sliver; underscores in paths and ids aren't italics any more; thin scrollbars without arrow buttons; the working line says what kind of thing runs instead of repeating the tool line above it, with round dots; the eye chip says everything that goes with a message (module, act, states, what is picked), as the message shows it; Assets is named (it was "assets") and has its examples; a settings icon that doesn't look like the theme's sun; home folders written ~ in tool lines. |
| **0.7 test, retro themes** (`0.7.0.dev3`) | committed on `contrib/feat/retro-themes` (from `main` after PR #14), pull request to `main`, not merged yet; backed up | Nine retro themes for the whole suite (shell, every module, Plastico's 3D view), from the designs picked on the canvas: Cartridge (8-bit console), Pocket LCD, Quest menu (16-bit RPG), Neon arcade, Tape deck, Beige desktop (90s), One-bit, Homepage ’98, Phosphor (terminal). A section of their own in Settings, **Retro themes** (also from the theme menu in the top bar: Retro themes…), with cards that show each theme's colours and font, and three options: retro fonts (off keeps the colours and shapes with the usual fonts), screen effects (scanlines, glow, the LCD's dots, dither) and Phosphor's colour (amber, green, white). Appearance says when a retro theme is on and links there; the "next theme" key cycles the four usual themes. The fonts are kept in the app (OFL, `web/shared/fonts/RETRO-FONTS-OFL.txt`), so it works offline. |
| **Board** (no version number of its own yet) | committed on `contrib/feat/production-board` (`386b390`, `40bc974`), pull request #16 to `main`, not merged yet | A fifth module, **Board** (module id `production`): the work to do on the game as cards in columns, linked to scenes, characters, charts and assets, with filters, undo, an archive and agent tools. `40bc974` fixes a board file damaged between the page's two reads, which failed the browser test now and then. Known, not part of it: on Windows some older tests still fail now and then (saves while a file is being read, refused requests, the relations map), also on `main` for the first two. |
| **0.8 test, Story** (`0.8.0.dev1`) | committed `1a015d4` on `contrib/feat/story-module-v08`, pull request #18 to `main` | A sixth module, **Story**: conversations as a graph of lines, choices, hubs, jumps and ends (keyboard first), with conditions and effects in Cassetto's own small language (`core/expr.py` and `web/shared/expr.js`, the same rules and words, kept so by a parity test); the same conversation as a screenplay, edited both ways; the game state (flags, items, variables) with who sets and reads each id across lines, locks, steps and the game, its checks, renames that reach every module; Play, the whole game played through (walk, talk, choose, do steps, change the state, back, restart) with Plastico and Puzzle Charts showing it; journeys, kept runs replayed after every change. A puzzle step can be a line of dialogue; Plastico lists a scene's conversations and offers the game state's ids for a lock; Characters shows a character's lines and makes a conversation from their topics; the tree has a Conversations branch; agents get the state, conversation, check, simulate and journey tools. A linked game's own dialogue files come in as conversations (Dialogue Manager, Dialogic, Yarn, Ink, JSON dialogue graphs, a framework's own through its connector), with a branch node for if/else. Arrange lays conversations out in layers (ELK, Puzzle Charts' copy), imported ones on first open; Plastico's "Where is the key?" counts a line that gives the key (Python and page alike); the agent's core tools know Story; the eye above the agent panel lets the agent take a picture of Cassetto's window (`cassetto_screenshot`: Qt's own grab, or the shell drawn with the vendored modern-screenshot 4.7.0, MIT). While the game's editor has the game open, the agent is told to ask before changing the game, and a change it tries anyway is refused or its turn stopped, with a card in the panel (`core/agent/game_guard.py`, the connector's `in_use`). Story's **Auto-arrange** toggle: conversations read left to right, laid out as they are read after every change (routed links, options in order, loops back as "↩" tags), kept per conversation. |
| **Saves and reads on Windows** (no version number of its own yet) | on `contrib/fix/windows-saves`, pull request #19 to `main`, not merged yet | A save of the project, the settings, the world, a chart, a character, the board or the assets’ notes no longer fails because another program has the file open for a moment (Windows refuses to replace it then): it tries again for up to 2 seconds, and if the file stays busy it says so and leaves what was saved before whole (`plastico/src/plastico/files.py`). Reading those files waits the same way while one is being replaced (it made pages fail with an error 500 now and then, and `test_plastico_and_puzzle_charts_as_one` with them), and a read that stays refused is never taken for an empty file that the next save writes over. Two saves of the world at once can’t both start from the same version. Not part of it: files written into a game, the export, the code of /contribute, requests refused with a big body, the relations map’s test. |

Nothing in 0.2 test changes the project files' format: a project used with it still opens in 0.1.
0.3 test adds a `characters/` folder to a project (and `characters` to its manifest). An older Cassetto
opening that project ignores both; the world and the charts keep their format. 0.4 test changes no project file:
the agent's settings and conversations are kept in `~/.config/cassetto/` (`agent.json`, `agent/`). 0.5 test changes no project file either.
0.6 test moves Plastico's world to data version 4 (the link's connector, mapping and test scene; a scene's setting).
An older Cassetto refuses a project saved by 0.6 ("saved by a newer Cassetto") instead of misreading it; to go back,
restore the project from its safe copy.
0.7 test adds an `assets/` folder to a project (`assets.json`, `library/`) and `assets` to its manifest; an older
Cassetto ignores both. It changes no other file's format.
Board adds a `production/` folder to a project (`board.json`) and `production` to its manifest. It changes no other
file's format.
0.8 test adds a `story/` folder to a project (`state.json`, `conversations/`, `journeys/`) and `story` to its manifest;
an older Cassetto ignores both. Puzzle Charts' steps can carry a `talk` field, which an older Cassetto drops when
it saves that chart. A conversation imported from the game has a `source` ({file, format, hash, titles, waiting, at, laid: false until the page lays it out}).
It changes no other file's format.

## Safe copies

In `~/Desktop/Projects/archive/cassetto-backups/` (listed in `../archive/README.md`):

- `2026-11-27_v0.1_before-0.2-test/`
  - `app/`: this folder as it was before 0.2 test (0.1 + keyboard shortcuts, uncommitted work included, with its `.git`).
  - `projects/the-going-boat/`: the project `~/Cassetto/the-going-boat` at that moment.
- `2026-11-27_v0.2-test-dev1_before-dev2/`
  - `app/`: 0.2 test as it was before dev2 (0.2.0.dev1, uncommitted).
  - `projects/the-going-boat/`: the project after you added the stationmaster and the stranger.
- `2026-11-27_v0.2-test-dev2_before-dev3/`
  - `app/`: 0.2 test as it was before dev3 (0.2.0.dev2, uncommitted).
  - `projects/the-going-boat/`: the project with "Ask Cucio about the man" moved to Condominiums' courtyard.
- `2026-11-27_v0.2-test-dev3_before-dev4/`
  - `app/`: 0.2 test as it was before dev4 (0.2.0.dev3, uncommitted).
  - `projects/the-going-boat/`: the project with the "Untitled chart" you made at 13:27 (in act 1).
- `2026-11-27_v0.2-test-dev4_before-dev5/`
  - `app/`: 0.2 test as it was before dev5 (0.2.0.dev4, uncommitted).
  - `projects/the-going-boat/`: the project as it was then (one chart left: Act 1 (reworked)).
- `2026-11-27_v0.2-test-dev5_before-dev6/`
  - `app/`: 0.2 test as it was before dev6 (0.2.0.dev5, uncommitted).
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-28_v0.2_before-characters/`
  - `app/`: 0.2 as committed (`94e5ec6`), with the uncommitted work of that moment, before Characters.
  - `projects/the-going-boat/`: the project as it was then (before any character sheet).
- `2026-11-28_v0.3-dev1_before-dev2/`
  - `app/`: 0.3 test as it was before dev2 (0.3.0.dev1, Characters with its cast column, Board and Schedule; uncommitted).
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-28_v0.3-dev2_before-dev3/`
  - `app/`: 0.3 test as it was before dev3 (0.3.0.dev2, the tree only, the old circle of relations; uncommitted).
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-28_v0.3-dev3_before-agent/`
  - `app/`: 0.3 test as committed on `characters-module` (`b2a83d3`, PR #4), with the untracked `plastico/CLAUDE.md`, before the agent panel.
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-29_v0.4-dev2_before-commit/`
  - `app/`: 0.4 test as it was just before its commit (0.4.0.dev2, uncommitted, on `agent-panel`).
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-29_v0.4-dev2_before-ui-refine/`
  - `app/`: 0.4 test as committed (`14c4e78`), with the uncommitted VERSIONS.md and `plastico/CLAUDE.md`, before the refined interface.
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-29_v0.5-dev1_before-connectors/`
  - `app/`: 0.5 test as it was before the game connectors (0.5.0.dev1, uncommitted on `agent-panel`, with its `.git`).
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-29_v0.6-dev1_before-assets/`
  - `app/`: 0.6 test as committed (`534fb45`), before the Assets module.
  - `projects/the-going-boat/`: the project as it was then.
- `2026-11-30_v0.7-dev1_before-agent-attach/`
  - `app/`: 0.7 test as it was before the agent's attachments (0.7.0.dev1, clean on `contrib/feat/assets-module`).
  - `projects/the-going-boat/`: the project as it was then (with the cinema street).
- `2026-11-30_v0.7-dev2_before-retro-themes/`
  - `app/`: 0.7 test as committed (`4eae586`, 0.7.0.dev2, clean on `contrib/feat/agent-attachments`, with its `.git`),
    before the retro themes. No project copy: the themes change no project file (they are kept in the app's own storage).
- `2026-12-01_v0.7-dev3_before-story/`
  - `app/`: 0.7 test as committed (`e11c899`, 0.7.0.dev3, merged to `main` as PR #15, with its `.git`), before Story.
    No project copy: Story was built and tried only in temporary projects.
- `2026-12-01_v0.8-dev1_story-before-import/`
  - `app/`: 0.8 test with Story finished (0.8.0.dev1, uncommitted on `contrib/feat/story-module`, with its `.git`), taken
    early in the import from the game's dialogue files (the readers and the branch kind had begun). No project copy.
- `2026-12-01_v0.8-dev1_story-import-done/`
  - `app/`: 0.8 test with Story and the dialogue import done (0.8.0.dev1, uncommitted, with its `.git`), before the
    follow-ups (the key check counting dialogue, Story in the agent tools, the layered Arrange, the agent's screenshot).
- `2026-12-01_v0.8-dev1_before-godot-guard-autoarrange/`
  - `app/`: the same with those follow-ups and the agent's screenshot done, before the agent's guard while the game's
    editor has it open and Story's auto-arrange.

**To go back:** quit Cassetto, then either run the old copy in place
(`cd …/app && uv run cassetto`) or copy `app/` over this folder (keep `.venv` out of it; `uv`
rebuilds it). To restore the project, copy `projects/the-going-boat/` back to `~/Cassetto/`.

## When a test version is good

It gets committed and pushed to GitHub only when the user says so; then its line above moves to
"committed" with the commit id.
