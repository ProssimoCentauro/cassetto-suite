# Cassetto

A desktop suite for designing the structure of games: their world, their puzzles, their characters, their assets, the work to do and
their story. One project holds a game's **world**, its **puzzles**, its **characters**, a view of its **assets**, a **board** of the
work to do and its **story** (conversations and the game state). Each is a module of the suite:

- **Plastico** (`plastico/`): the world as a 3D model. Scenes are blocks, ways between them are paths,
  and the floors stack. It reads a Godot game and can build the plan into it.
- **Puzzle Charts** (`puzzle-charts/`): puzzle dependency charts. Steps need other steps, through
  sub goals, down to the end goal.
- **Characters** (`characters/`): the cast, one sheet each (who they are, what drives them, how they talk
  and look, what they are for, their arc act by act, their relations), beside what the rest of the project
  says about them: where the world puts them in each state, the puzzle steps they are in and what those
  lead to, and the game's figures and conversation. Views: Sheet and Relations.
  - **Relations** shows who is what to whom as a **map** (drag a character to move them; drag from their + onto
    someone to add a relation) or a **grid** (each row says what that character is to each column; an empty
    square adds one), beside a panel. With nothing picked, the panel shows how the cast leans (family, friendly,
    hostile, work, other) and lists the relations whose other side is known but unwritten ("parent of" with no
    "child of"), each with a button that writes it, and the characters with no relation. A character shows what
    they are to the others and what the others are to them. A relation is edited in place: who, what (the usual
    kinds by tone, or your own words), the acts it holds in (a rival in act 1 can be an ally by act 3), a note,
    and its other side. The act on screen and the tone chips filter both views. Esc lets go; Delete removes the
    relation picked (with Undo). Each relation is still written on one character's sheet.
- **Assets** (`assets/`): every file the game is made of (read through the linked game's connector) and the
  project's own **library** (concept art, references, sounds to try: kept with the project, not in the game).
  - **Browse**: the files by folder, as a grid of pictures or a list, filtered by kind (pictures, 3D models, sound,
    video, fonts, scenes, code, shaders, resources, data), place, status and tag. The inspector previews the file
    picked (pictures on a checkerboard and drawn sharp when small, sound with its waveform, video, fonts, glTF/GLB/OBJ
    models turning in 3D, scripts and data as text) and shows what uses it, what it uses and which of the world's
    scenes it is in. There you write about it: a status (placeholder, draft, final), tags, links to the scenes,
    characters, items, acts and charts it is for, where it came from (own work, someone else's, made with a tool;
    author, licence, link), who works on it and notes. Many files picked are tagged, linked or moved together.
  - **Production**: how far along the assets are, overall and act by act; the **planned** assets (not made yet: what
    they are for, who makes them, their status; "It's made…" ties one to its file); **Still missing**: the scenes,
    characters and items with no picture yet (an item with a picture of its name is offered, never assumed); credits by
    licence, to copy or save as `CREDITS.md`.
  - **Checks**: files the game names that aren't there, files nothing uses, pictures over 4096 px, WAV files over 8 MB,
    the same content twice, someone else's work with no licence, planned assets whose file is gone.
  - **Changing the files**: add (button, or drop files anywhere), replace with a new version (drop on the preview),
    rename or move, delete, put a library file in the game. In the game this goes through its connector, which moves
    the file's own sidecar files with it and changes every file that names it; it refuses while the game's editor has
    the project open, refuses to move or delete a scene of the world (Plastico does that) and asks before deleting a
    file something uses. Every change is backed up and **Undo** (Ctrl+Z) puts it back, while nothing changed since.
  - *Open* opens a file in the program this computer opens it with; *Show folder* in the file manager.
- **Board** (`board/`): the work to do on the game, as cards in columns (*Ideas*, *To do*, *In progress*, *To try*, *Done*
  to start with: rename, add, move or take them out, and say which hold finished cards).
  - **Cards** are dragged between columns, or moved with the keys (Alt and the arrows). A card has a title, a description,
    a checklist, labels, the person working on it (any name; the ones used before are suggested) and a due date, red once
    it is past.
  - **About**: a card links to scenes, characters, puzzle charts and assets, and each opens where it lives. The links
    follow when an id changes or a file moves; one whose target is gone shows crossed out.
  - **Filters**: words, label, person, act (of the linked scenes and charts), and what it is linked to.
  - Cards are **archived**, never deleted, and go back with a click. **Undo** and **Redo** take back any change to the
    board while the project is open.
- **Story** (`story/`): the game's conversations and its state, tied into the world, the puzzles and the cast.
  - **Conversations**: one conversation as a graph of cards (lines, choices with their options, branches that go
    the first way whose condition holds, hubs, jumps to another node or conversation, ends), set in a scene, at a state, with the characters the world has there then.
    The inspector picks the speaker (with their voice from their sheet), writes the words, and what a line needs
    (`if`) and does (`do`) in Cassetto's small condition language, checked as you type: `has(lamp) and
    visits(pub) > 1`, `give(cellar_key); trust += 1`. A puzzle step can **be** a line (Puzzle Charts' *Line of
    dialogue*, or *Link a step* here): playing the line does the step. Keys: Enter the next line, N a new
    conversation, L/C/B/H/J/E a line, choice, branch, hub, jump or end after the card picked, O an option, ↑/↓ along
    the flow, A auto-arrange. A conversation reads left to right: each card's next dot and each option's dot on its
    right, arrows coming in at the left. **Auto-arrange** (the button, or A) lays it out as it is read and keeps it
    so after every change, yours or the agent's: the start first, each card after the one that first leads to it, a
    choice's options leading to cards in the options' order, links routed around the cards (ELK, as Puzzle Charts
    does, with each card's real size), and a link back to a card read before (a return to a menu or a hub) shown as
    a tag at its dot ("↩ menu", click it to go there) instead of a line across the graph. The card picked stays
    where it is on screen. It is kept per conversation: on for new and imported ones; moving a card by hand turns it
    off for that conversation (its message can turn it back on), and Undo in "Arranged." puts the cards back.
  - **From the game…**: the conversations a linked game already has, read from its dialogue files by its connector:
    Dialogue Manager (`.dialogue`), Dialogic (`.dtl`), Yarn Spinner (`.yarn`), Ink (`.ink`, its common part),
    dialogue graphs in JSON (nodes with text, a speaker, what comes next and choices, under the usual names), and a
    framework's own format when its connector knows it. Pick the files; each becomes a conversation: its speakers
    become the cast's characters, jumps between files follow, the flags, items and variables it uses join the game
    state, the scene whose files name it is its scene. What Cassetto's language can't say (a function of the game's
    code, a tunnel, a line said at random) is kept as written in the node's notes and listed before and after the
    import. An imported conversation says which file it came from, and is laid out the first time it opens; when
    the file changes in the game, *Read it again* takes its new nodes and keeps the conversation's name, scene and
    card places (laid out again only when new nodes came in). Nothing is written into the game.
  - **Screenplay**: the same conversation as a script (`[n1] ELDA: Late for a stroll?`, `* an option -> n3`,
    `[if …]`, `<<do …>>`, `-> n4`, `BRANCH` with `? condition -> n5` ways), edited both ways. A script that doesn't read is not applied, and says which line.
  - **Game state**: every flag (true or false), item (how many) and variable (number, text, one of a list), with
    what sets and reads it: lines, options, locks in Plastico, puzzle steps, the game. A row is the id (what lines,
    locks, steps and the game write; *Rename* changes it everywhere), under it an optional name for people (shown
    in the pickers), its kind, its value when a new game begins, and who sets and reads it. A line that gives a
    lock's key counts as where the player gets it in Plastico's checks. Checks: never set, never
    read, needed before it's set, not in the game, ids that differ only in capitals. Ids locks or steps use but the
    game state lacks are listed to add; renaming one reaches every line, lock and step.
  - **Play**: the whole game played through before it exists. Walk the world's ways (locks open with the keys
    held), set the states, talk (choices, conditions, effects), do the puzzle steps that can be done; the game
    state beside it, changeable to try what follows; Back and Restart. Plastico shows where the player is and
    Puzzle Charts the steps done and possible. A run kept as a **journey** is replayed after every change: the
    checks say when an edit breaks it, and where.

Inside Cassetto none of them has a column of its own: the **project tree** on the left is the way around
(acts, areas, scenes, charts, characters, conversations, assets), and each row's + adds what goes there.

The five share one project and work on each other's data. Cassetto works without Godot. A Godot game
can be linked when you want one.

## Who Cassetto is for

Anyone designing a game, whatever its genre, language, engine or home-made framework. A project works with
no game at all (a plan to sketch first). When a game is linked, a **connector** reads it: Plastico shows
what the connector found and says plainly what it couldn't read, and writes into the game only through a
connector that knows how that game is made (see Game connectors). Names can be in any script (accents,
Cyrillic, CJK, emoji), and projects can be big (hundreds of scenes, thousands of puzzle steps). Every
change, made in a page or by an AI agent, is checked first: what can't be done is refused with the reason,
never quietly changed into something else.

## Start it

**Packaged app (Linux x86_64).** Unpack `cassetto-<version>-linux-x86_64.tar.gz`, then run
`./cassetto/install.sh`. Cassetto then shows up in the applications menu, and `cassetto` works as a
command. `./install.sh --remove` takes it away again. Your projects are never touched.

**From the source** (needs [uv](https://docs.astral.sh/uv/)):

```sh
uv run cassetto                     # the suite, reopening the last project
uv run cassetto ~/Cassetto/MyGame   # a given project
uv run --extra desktop cassetto     # with the native window (Qt WebEngine) instead of Chrome
```

**Which window opens.** Cassetto picks a window by itself (`--window auto`) and tries these in
order:

1. Its own native window (pywebview on Qt WebEngine, always present in the packaged app).
2. Chrome or Chromium as an app window with its own profile.
3. The default browser.

Use `--window chrome|browser|native` to choose one, or set `CASSETTO_WINDOW=chrome` to make that
choice stick. In every case the app ends when its window closes. In the browser, it ends a little
after the tab stops checking in. Nobody has to start a server by hand.

`--window none` starts only the server, with no window (for development and tests). `--port` sets
the port (8767 by default), and `--fresh` starts without reopening the last project.

Other commands:

```sh
cassetto new ~/Cassetto/Town --name Town [--godot ~/Projects/town] [--from-world plastico/worlds/town.json]
cassetto info ~/Cassetto/Town                        # manifest, modules, interfaces, broken links
cassetto import-charts ~/Cassetto/Town charts.json   # the JSON the Puzzle Charts page copies
```

## Build the desktop app

```sh
packaging/build.sh          # → dist/cassetto/ and dist/cassetto-<version>-linux-x86_64.tar.gz
```

The script uses PyInstaller in a build environment of its own (`.build-env/`). It leaves out the parts
of Qt the window never loads (`packaging/trim_qt.py`). The result is about 450 MB unpacked and
190 MB packed, and most of that is Qt WebEngine.

## A project on disk

```
My game/
  cassetto.json        manifest: {"format": "cassetto.project", "version": 1, name, id, modules: {plastico: {version}, puzzles: {version}, characters: {version}, assets: {version}, production: {version}, story: {version}}}
  plastico/world.json  the world plan (Plastico's own format, "v": 3: block sizes in grid cells, parent scene, charts per scene,
                       groups of states: groups [{id, name, acts, states [{id, name}]}]), world.files/ sketches,
                       .history/ the last 60 saves
  puzzles/charts/      one <id>.json per chart (the Puzzle Charts page's own document, "v": 2: `states`, the states of
                       its act it is active in, none = every state); .trash/ deleted charts
  characters/sheets/   one <id>.json per character sheet ("v": 1; the id is the world's person id, "player" for
                       the player); characters/files/ their pictures; .trash/ removed sheets
  assets/assets.json   what is written about the files ("v": 1): files {key: {status, tags, links, origin, author,
                       licence, url, owner, notes}} (a key is game/<path> or library/<path>), planned [{id, name,
                       kind, links, status, owner, notes, file}]
  assets/library/      the project's own files (not the game's)
  production/board.json  the board ("v": 1): columns [{id, name, done, cards: [ids in order]}], labels [{id, name, color}],
                       cards {id: {title, description, checklist, labels, person, due, links, archived, from, created,
                       updated}} (a link is scene:id, character:id, chart:id or asset:key)
  story/state.json     the game state ("v": 1): vars [{id, kind: flag|item|var, type, values, default, name, act, notes}]
  story/conversations/ one <id>.json per conversation ("v": 1: name, act, scene, when, who, start, if, status, notes,
                       nodes [{id, kind: line|choice|hub|jump|end, who, text, if, do, next, to, options, notes, x, y}]);
                       story/journeys/ one <id>.json per kept run; .trash/ deleted conversations and journeys
  backups/             what each Godot build replaced; backups/assets and backups/assets-library what Assets changed
```

- **Versions.** Each format carries a version: the manifest, each module's data, and each world and
  chart.
  - A project, module or file from a newer Cassetto is refused with a message, never misread.
  - An older one is brought up to date when it opens: the manifest by the migrations in
    `core/project.py`, the world by Plastico's own (`plastico/src/plastico/store.py`, version 1 → 2 → 3;
    3 turns the world's one list of times of day into a group of states of every act, so who is where stays put).
    A chart of version 1 reads as active in every state.
- **Damaged files.** A damaged chart is reported and left on disk. A damaged world stops the project
  from opening and points at its history.
- **One window per project.** A project is open in one Cassetto at a time (`.cassetto.lock`). A lock
  left behind by a crash doesn't count.
- **A project as one file.** The project menu's *Export the project…* writes the whole project
  (world, charts, sketches, history) into one `.cassetto` file, a zip without the lock. *Import a
  project…* (in the menu, or on the welcome screen) unpacks one into a new folder named after the
  project, adding " 2", " 3"… when that name is taken, and opens it. A file from a newer Cassetto is
  refused.

## States

What changes over time is said by **groups of states**. They are generic: the weather (sun, rain), the story
(before and after the fallout, after mission X), the hours of a day...

- **A group** has a name, its states and the acts it holds for. One state of each group is on at a time, and
  a group can hold for several acts: "Weather" on two acts next to each other, so when it rains, it rains on
  both. An act can have several groups at once (Weather and Story: rain, after the fallout).
- **A state** has an id, unique in the world (what everything refers to), and a name (shown everywhere, free
  to change).
- **What follows the states.** Who is in each scene (*People here*: always, or in some states), which ways and
  scenes are open (*Open in*), the steps of a chart (*Only in* a state, and the *State* kind of step), and which
  **puzzle charts are active** (*Active in*, on the chart's panel in Puzzle Charts or under the scene's charts
  in Plastico; the same in every scene the chart is in). The rule is the same everywhere: in each group it
  names, one of the states it names must be on; a group it doesn't name doesn't matter. The wife listed under
  "Before the fallout" is home before the fallout, whatever the weather; the umbrella seller listed under
  "Rain" and "Before the fallout" only when both are on.
- **The states on screen** are one per group for the whole suite, remembered per project, like the act on
  screen (`cassetto.state(group)`, `cassetto.setState(group, state)` and the `state` event in the page bridge).
  Plastico's view bar shows the groups of the act on screen (keys 1–9); the tree lists them under each act.
  Picking a state anywhere puts its group in it everywhere, in every act it holds for: Plastico's people and
  ways follow, and the charts not active then are struck through in Plastico and in the tree.
- **Editing them**: Plastico's World settings, *States*: the groups, the acts each holds for, their states.
  Taking a state away (or an act from a group) takes away who is where in it. A step that names a state its
  act no longer has counts as any state, and its panel still shows it.
- **The game's own states.** When the game's connector reads states from it (a framework's phases, chapters,
  an enum), they are a group of states of every act ("Phase of the game"). What the game puts in a scene per
  state (its art, its people) follows it.

## How it is built

```
src/cassetto/
  core/project.py    the project folder and its manifest, versions, migrations, recent projects
  core/modules.py    Module (one tool) and Core: lifecycle, interfaces between modules, change watching
  core/events.py     what happened in the project, for the pages (long polling)
  core/settings.py   the user's own settings kept in the config folder (the keyboard shortcuts)
  core/server.py     local HTTP server: the shell, the module pages, /api/core/*, each module's API
  modules/plastico.py, modules/puzzles.py, modules/characters.py   the modules: their data, interfaces, API
  integrations/godot.py                     the single place the suite asks about Godot
  app.py, cli.py     the window and the command
web/shell/           the suite's page: project menu, module tabs, save status, dialogs
web/shared/          what every page gets: the bridge (cassetto-bridge.js), the theme, the keyboard shortcuts (keys.js), fonts
plastico/            Plastico, still runnable on its own (`uv run plastico app` in plastico/)
puzzle-charts/       Puzzle Charts: index.html is still the claude.ai artifact page; in Cassetto,
                     cassetto-db.js stands in for the artifact's database and saves into the project
characters/          Characters' page (index.html, app.css, app.js): plain JS, no build step
assets/              Assets' page (index.html, app.css, app.js, preview3d.js with Plastico's three.js)
board/               Board's page (index.html, app.css, app.js)
```

- **Modules.** A module owns one folder of the project. It answers its own API, serves its own page,
  and offers named **interfaces** to the others. It never imports another module: it calls the
  others through `ctx.require(name)` / `ctx.optional(name)`.
- **Adding a module.** A new module is a `Module` subclass, a page, and one line in
  `modules/__init__.py`. Its `tools()` are what AI agents may do with its data (see Working with an AI agent);
  Cassetto serves its page through `with_suite_look()`, which adds `web/shared/module.css`: inside the suite the
  three modules share one header (what is on screen, then the tools, one primary action), one kind of toggle
  (tinted when on, never solid like the primary action) and one inspector style. Its rules only apply under
  `.in-cassetto`, so a page on its own keeps its look.
- **The shell.** It shows each page in its own frame, kept alive between switches. It hands each page
  a link (`window.cassetto`) that carries:
  - the project;
  - the events;
  - `navigate(module, target)` and `call(interface, ...)`;
  - the save status and errors.
- **The theme.** The shell's theme menu switches the whole suite between System, Light, Dark and
  Black (OLED, dark on true black). The choice is kept per browser profile (`web/shared/theme.js`)
  and reaches every module page at once.
- **Retro themes.** Nine more looks in a section of their own, Settings › Retro themes: Cartridge (an 8-bit
  console), Pocket LCD, Quest menu (a 16-bit RPG), Neon arcade, Tape deck, Beige desktop (90s), One-bit,
  Homepage ’98 and Phosphor (a terminal: amber, green or white). Options there turn the retro fonts and the
  screen effects (scanlines, glow, dither) off. They are one stylesheet, `web/shared/retro.css`: each theme
  sets every token the modules read (so Plastico's 3D view follows too) and restyles the shell's parts; its
  fonts are in `web/shared/fonts` (OFL, `RETRO-FONTS-OFL.txt`).
- **Settings** (the gear at the top right, Ctrl+,) holds the theme, the retro themes and the **keyboard shortcuts**.
  - Every shortcut is an action in `web/shared/keys.js`. Each action has an id (`plastico.fit`), the
    place it works (*Everywhere*, or one module) and its default keys. The pages ask
    `CassettoKeys.find(event, scope)` which action a key press means, instead of checking keys
    themselves.
  - Click a shortcut, then press the new keys. An action can have up to four shortcuts, or none.
    Changes work at once in every module, and buttons whose `title` names a key
    (`data-keys="<id>"`) follow them.
  - A key another action already uses in the same place is not taken silently. The row asks first:
    *Use it here* moves the key, *Keep it there* leaves it.
  - Keys that work everywhere need Ctrl or Alt (or an F key), so typing in a field never sets them
    off. Esc, Tab, Enter and Space on their own stay free for moving around.
  - You can search the list by name, or press keys to see what uses them. One action can be reset,
    or all of them.
  - Only the changes are kept, in `~/.config/cassetto/keybindings.json`, so they follow you from
    project to project and between window types. Plastico or Puzzle Charts opened on their own keep
    their usual keys.

## What the modules share

| Data | Owner | Offered as | Used by | Up to date |
| --- | --- | --- | --- | --- |
| Scenes, people, acts of the world and the groups of states (with each scene's act, parent and whether it is in the game) | Plastico | `world.catalog` (`groups`: [{id, name, acts, states}], `states`: {act: [[id, name]]}) | Puzzle Charts: Where (the chart's act's scenes first) and Who, the act of a chart, the "not in the world" and "In another act" checks | read on every request; Puzzle Charts reloads on each `world.changed` |
| Who is in each scene in each state of its act (the game's people, less the ones the plan takes away, plus the plan's) | Plastico | `world.catalog` → `people_at` (the Godot scan is read again only when a scene or character file changes) | Puzzle Charts: Who lists the people in the step's scene then first, and the "Not there then" check: it says where the world has them then, and offers to move the step there or put them in its scene | as above |
| Puzzle charts (steps, scenes, game ids, links, the states they are active in) | Puzzle Charts | `puzzles.charts`; `puzzles.set_states` changes a chart's states | Plastico: each scene's steps, where a lock's key is found, the "chart place missing" check | live from the chart files; Plastico refreshes on each `puzzles.changed` |
| A scene's id changing | Plastico (asks) | `puzzles.rename_scene` | Puzzle Charts moves the steps placed there | when the scene's name sets its new id |
| Which charts go with which scene (one chart can go with many) | worked out from the steps: a chart goes with every scene one of its steps is placed in. A chart can also be pinned to a scene by hand before it has steps there (`charts: [chart ids]` in world.json) | `world.catalog` → `hierarchy` (`charts`, `charts_from_steps`, `charts_pinned`, `steps`) | the project tree, Plastico's "Puzzle charts here", Puzzle Charts ("Scenes" of a chart), `puzzles.references` | on every change of either side |
| The locked ways (what each lock needs) | Plastico | `world.catalog` → `locks` | Puzzle Charts: a step that gives the item or sets the flag says which lock it opens | on every save of the world |
| Adding a person or scene a step names | Plastico (`world.add_person`, `world.add_scene`, `world.place_person`) | `puzzles.add_to_world` | the broken links list and a step's panel: one click adds it, points the steps at it, and puts a person in the scenes those steps have them in (in the step's state, or every state of the scene's act) | at once; an open Plastico page reloads |
| Scenes inside scenes (`parent`), acts | Plastico | `world.catalog` → `hierarchy` | the project tree | on every save of the world |
| The act on screen | the shell (one for the whole suite, remembered per project) | `cassetto.act()`, `cassetto.setAct()` and the `act` event in the page bridge | Plastico shows that act; Puzzle Charts opens that act's chart (the one last opened in it, or a fresh one, saved with its first change, when the act has none) and makes new charts in it; opening a chart moves Plastico to the chart's act unless Plastico shows every act; the tree marks the act | at once |
| Steps pointing at scenes or people the world lacks | Puzzle Charts | `puzzles.references` | the shell's "broken links" counter and list | on every change of either side |
| The state on screen of each group of states | the shell (see States) | `cassetto.state()`, `cassetto.setState()` and the `state` event | Plastico (people, ways, charts then), the tree | at once |
| Who the characters are (ids and names) | Plastico's world (`people`): Characters edits them through it | `world.add_person`, `world.rename_person`, `world.change_person_id`, `world.remove_person` | Characters (new, rename, change id, remove), Plastico's World settings | on every change |
| A character's id changing | Characters or Plastico's World settings | `world.change_person_id`, then `puzzles.rename_person` and `characters.rename_person` | the world and who is where, the puzzle steps' Who, the sheets and their relations | at once |
| The character sheets | Characters | `characters.cast` (the cast with their step counts) | the project tree's Characters branch | on every `characters.changed` |
| A scene's or character's id changing (Assets' links) | Plastico or Characters | `assets.rename_ref` | the links of the files and planned assets | at once |
| A scene's or character's id changing, or an asset moving (the cards' links) | Plastico, Characters or Assets | `production.rename_ref` | the links of the board's cards | at once |
| The assets of a scene, character, item, act or chart | worked out by Assets: what the scene's file in the game uses (down through its pieces, not into other scenes), the files linked by hand, the pictures the game keeps for a character | `assets.for_refs` | Plastico's scene inspector (*Assets*), a character's sheet (*Assets*), an item step in Puzzle Charts (its picture) | on every look |
| How many assets of each kind, planned, missing | Assets | `assets.summary` | the project tree's Assets branch (its red dot: files named but not there) | on every `assets.changed` |
| The linked game's files, its scenes' files, its items | Plastico (through the connector) | `world.game_files` | Assets | on every look |
| The game state (flags, items, variables) and who sets and reads each id | Story (the lines and options), worked out with the locks (Plastico), the steps' game ids (Puzzle Charts) and the game | `state.registry`, `state.sources` | Plastico: a lock's key is picked from them; Story's checks | on every look |
| Conversations, and each character's lines | Story | `dialogue.conversations`, `dialogue.lines`, `dialogue.node` | the project tree's Conversations branch, Plastico's *Conversations here*, Characters' *Conversations · Story*, Puzzle Charts' *Line of dialogue* (and its check) | on every `story.changed` |
| A puzzle step that is a line of dialogue (`talk`: "conversation" or "conversation.node") | Puzzle Charts (the step) | `puzzles.set_step_talk` | Story: the line shows its step, Play does the step when the line is said | at once |
| An id of the game state, a scene's or a character's id changing | Story, Plastico or Characters | `world.rename_key`, `puzzles.rename_gid`; `story.rename_scene`, `story.rename_person` | the locks, the steps' game ids, the conversations' conditions, effects and speakers | at once |
| Where the world lets the player go with the keys held | Plastico | `world.reach` | Story's Play | on every step of a run |
| Where Story's Play has the player, the steps done and possible | Story's page | `cassetto.signal('sim', …)` → the `story.sim` event (the shell keeps the last one for pages opened later) | Plastico (the token), Puzzle Charts (rings and ticks) | at once |
| A step's person not in its scene in its state | worked out by Plastico (the people plan and the game) | Plastico's checks ("Not there then": where the world has them then, a button that puts them there and one that opens the step) | Plastico | on every change of either side |

The two modules link both ways. From a scene in Plastico, you can open any of its steps in Puzzle
Charts, or open a chart with that scene's steps highlighted. From a step in Puzzle Charts, you can show
its scene in Plastico. A chart's panel lists its scenes and people with their step counts (one click
highlights those steps) and the scenes of its act it doesn't use yet. With an act on screen, Plastico
lists the act's charts and its scenes with no puzzle step.

Characters links to both, and both link back. A sheet's rail shows where the world puts the character in each
state (a scene opens in Plastico, in that state; *Put* places them in a scene) and their puzzle steps by chart
(a step opens in Puzzle Charts; *Highlight* opens the chart with all their steps lit). Its checks gather what
the other modules would flag: not in the world, a step where the world doesn't put them then, in an act's
puzzles but in none of its scenes. In Plastico a name under *Characters here* opens the sheet; in Puzzle Charts
a step's Who has a sheet button, and so has the focus bar of a character's steps. The tree lists the cast,
grouped as you choose.

Assets links to all three. A file's inspector lists the world's scenes it is in (each opens in Plastico) and what it
is linked to (each opens where it lives). Plastico's scene inspector shows the scene's assets with their pictures, a
character's sheet theirs, an item step in Puzzle Charts its picture; each opens the file or all of them in Assets, and
offers to plan one. A scene's or character's id changing carries the links with it.
The modules used to say "people": they now say "characters" everywhere (the files keep `people` and `who`).

- **The project tree** (left, Ctrl+B) shows acts › their groups of states (each with its states, the one on
  screen marked: click one to put the group in it; a group shared with other acts says so), *Act charts* (the
  act's charts), then its scenes › scenes inside them › the charts with steps in each scene (with how many) or
  pinned to it. A chart not active with the states on screen is struck through. Guide lines show what is
  inside what. A chart for an act the world doesn't have goes in a group of its own. The act on screen has a
  mark. Steps are counted the same everywhere: every node but the end goals and the scene setups. A scene opens
  in Plastico, a chart in Puzzle Charts, an act filters Plastico to it. It reloads on every `world.changed` /
  `puzzles.changed` / `characters.changed`, and follows what the modules select.
  - It replaces the modules' own side columns (Plastico's acts and areas, Puzzle Charts' list of charts,
    Characters' cast list), which are hidden inside Cassetto. Plastico and Puzzle Charts opened on their own
    keep theirs.
  - *Every act* (first, when the world has more than one) shows the whole world in Plastico.
  - *Areas* lists the areas with their colours and scene counts: picking one picks out its scenes in Plastico,
    picking it again lets go.
  - *Characters* lists the cast (the player first); its grouping button groups it by role, importance, act,
    puzzle chart, tag or sheet status. A character opens their sheet; the branch itself opens Characters.
  - *Assets* lists how many files of each kind there are (one opens Assets on them) and the planned ones; a red dot
    says some file the game names isn't there. Its + adds files or plans an asset.
  - A chart with steps that need each other (a deadlock) has a red dot.
  - **+** on a row (shown when you point at it, or press + on it): an act's makes a new scene in it (Plastico),
    a new puzzle chart for it (Puzzle Charts) or edits the acts (World settings); *Areas*' edits the areas;
    *Characters*' makes a new character.
  - **Find** (Ctrl+K) keeps the rows whose name matches, with the rows above them; Enter opens the first,
    Esc clears it. Characters match on their full name, id, role and tags.
- **Game files** (under the tree, in the same column) show the linked game's folder, whatever its engine, as an
  editor's file browser does: folders first, each file with an icon for its kind and its size. A folder is read
  when it opens, so a big game stays quick; names starting with a dot (caches, version control) are left out.
  *Find a file by name* looks through the whole game, in any case and any script. A file opens with the
  computer's own program (double-click, Enter or its first button); the second button shows it in the file
  manager. A file that would run as a program is only shown, never run. The list is read only: Cassetto doesn't
  rename, move or delete the game's files, since that breaks what refers to them. The bar between the tree and
  the files shares the column; either part folds to its head. Cassetto keeps the folders open per project.
- **The keys** that were in the side columns open from the corner of the stage (*Key*): Plastico's outlines and
  lines, Puzzle Charts' kinds of step.
- **Dragging in the tree** (as in Godot's scene tree) moves things. The row that would take the drop lights
  up. A row that can't take it hands it to the nearest row above that can. Resting on a closed branch opens it.
  - A scene dropped on a scene goes inside it, with the scenes inside it. Plastico places it next to its new
    parent on the map, as its *Inside* field does, and the move can be undone there.
  - A scene dropped on an act goes straight into that act.
  - A chart dropped on an act or its *Act charts* moves to that act (`puzzles.set_act`). Taken from under a
    scene, it is unpinned from there too. It stays under a scene while it has steps placed there.
  - A chart dropped on a scene is pinned to it. Taken from another scene, it moves its pin.
  - Siblings stay sorted by name: dragging changes where a thing is, not its place in the list.
- **Changes from outside.** The core notices edits made outside the app, by an editor, git or Claude,
  within two seconds, and both pages follow.
- **A missing reference** is a warning, never an error. It shows in four places: the step's panel,
  the chart's checks, Plastico's checks and the shell's counter. Nothing is deleted or rewritten to
  hide it.
- **A missing module or interface.** If one is missing (`MissingInterface`), the page that needed it
  carries on without it.

## Working with an AI agent

The **agent** has a column of its own on the right of the window, beside every module, as the project tree is
on the left. *Agent* at the right end of the top bar shows or hides it (Ctrl+Shift+L); Ctrl+L opens it and puts
you in the message box. It is hidden until you ask for it, so the work has the room, and it opens by itself
when the agent asks for permission. In it, an AI agent works on the project with you, as in an editor's chat.
It follows the module on screen (what goes with a message, and the examples it offers), and drag its left edge
to make it wider.

- **Any agent.** Cassetto speaks the [Agent Client Protocol](https://agentclientprotocol.com) (ACP), so it works
  with any agent that does: Claude Code, Codex, Gemini CLI, GitHub Copilot, goose, OpenCode, Qwen Code, Cursor…
  *Load every agent from the ACP registry* (in the panel's settings) lists the rest. Each runs on this computer
  with your own account: a program already installed, or an npm package through `npx` (downloaded the first time).
  You can also add any command by hand.
- **What it can reach.** The agent gets Cassetto's **MCP server**: tools that read and change the world (scenes,
  ways, acts, areas, states, who is where, building into Godot with backups and undo), the puzzle charts (steps,
  links, checks) and the characters (sheets, relations). A change it makes goes through the module, keeps its
  history, and shows at once on screen. It can also point you at something (`cassetto_show`: a scene, a chart, a
  character, an asset, a conversation or an id of the game state) and search the whole project (`cassetto_search`). The panel's settings
  add other MCP servers: the ones found on this computer (Claude Code, Claude Desktop, Cursor, VS Code), or
  suggested ones (Godot, Blender), or any by hand. The agent works in the linked Godot game's folder (else the
  project's), so its own tools reach the game's files too.
- **How it looks.** The header names the agent, its model and what it is doing; the agent picked before starts
  by itself when the panel shows. Under the message box are the agent's own menus: its modes (Claude Code:
  Manual, Accept edits, Plan, Auto, Bypass), its model and how hard it thinks. Each tool it uses is a line in
  words ("Read a chart **Act 1**", "Changed a scene **Back room**"), open it for the result; what it changed is
  marked and has a button that shows it in its module. Its own plumbing (Claude Code's ToolSearch, its to-do
  list) stays out of sight. While it works, a line at the end says what it is doing and for how long. The
  arrows in the header give the panel more room.
- **What it may do.** The mode decides. When the agent asks before doing something, the panel shows the
  question with its choices (Allow, Always allow, Reject…).
- **While the game's editor has the game open.** Changing the game's files then would be lost or break the game
  (the editor writes its own copy over them), so the agent doesn't: each message tells it the game is open and
  to ask you to close it before it changes anything there, and never to work around it (its own file tools, a
  command, another MCP server). Reading the game, and Cassetto's own project, stay free. If it tries anyway, the
  panel says no for you (or, in a mode that never asks, stops its turn) and shows a card: close the editor, then
  *It's closed: go on* lets the agent carry on. Which program holds the game comes from the game's connector
  (Godot: its editor or the game running). Commands are judged by what they look like (a `sed -i`, `mv`, `rm`, a
  redirect into the game's folder…), so that part is a safety net, not a wall; and in a mode that never asks,
  the first write may land before the stop does (the card names the file to check).
- **Seeing your screen.** The eye under the box: on, each message carries where you are (the module, the act and
  states, the scene, chart, character or conversation picked), shown under it, and the agent can take a picture of
  Cassetto's window when it needs to see what you mean (`cassetto_screenshot`); the panel shows you each picture
  it took. Only Cassetto's window, never the rest of your desktop: the app's window takes its own picture (Qt); in
  a browser the shell draws itself and the module on screen (a little less exact). Off, the agent gets neither, and
  the tool says the eye is off. Esc stops the agent; Ctrl+L
  goes to the box from anywhere.
- **Files with a message.** The paperclip under the box attaches photos, videos or any file (several at once):
  in the app it opens the system's own picker and the files are linked where they are; files dropped on the box,
  pasted, or picked in a browser are kept in `~/.cache/cassetto/agent-uploads/` (for two weeks). A photo goes to
  an agent that takes images as an image it can look at; anything else as a link to the file. They show as chips
  under the message, a photo with its thumbnail.
- **Where things are kept.** The choices in `~/.config/cassetto/agent.json`; each project's conversation in
  `~/.config/cassetto/agent/<project id>.json`, so it is there next time (an agent that can load sessions picks
  it up where it was). The project's own files don't change.
- **Cassetto's MCP server elsewhere.** `cassetto mcp` serves the same tools on stdin/stdout to any MCP client,
  using the Cassetto that is running (`--port`, 8767 by default). *Use elsewhere* in the panel's settings copies
  the setting, e.g. for Claude Code's `.mcp.json`:

  ```json
  {"mcpServers": {"cassetto": {"command": "cassetto", "args": ["mcp"]}}}
  ```

```
src/cassetto/core/agent/acp.py       the JSON-RPC connection to the agent's process (ACP)
src/cassetto/core/agent/session.py   the session and its conversation, which every panel draws (/api/agent/*)
src/cassetto/core/agent/registry.py  the agents to pick from, the MCP servers to give them, agent.json
src/cassetto/core/agent/attach.py    files attached to a message: checked, kept if dropped, sent as ACP blocks
src/cassetto/core/tools.py           the core's tools (the project, what is on screen, show, search)
src/cassetto/core/screenshot.py      cassetto_screenshot: the window's picture, only while the eye allows it
src/cassetto/mcp.py                  `cassetto mcp`: the tools over MCP (each module adds its own: Module.tools)
web/shared/agent-panel.js, .css      the panel, put by itself where each module page has room
```

## Game connectors

Linking a game is optional. When one is linked (**New project › A game**, which lists the games found in
the folders set in **Settings › Games**, default the home folder three levels down, or later in Plastico's
World settings), a **connector** reads it. The connectors live in `plastico/src/plastico/connectors/`, and
nothing outside them knows a framework's files. Plastico's README has the table of what each reads and
builds, and the custom mapping's keys.

- **Godot · any project** reads every Godot 4 game (and Godot 3 partly): its scenes and the scene changes in
  its code. It never writes.
- **Godot · SceneRouter** reads and builds games made on the SceneRouter framework.
- **Godot · Popochiu** reads Popochiu games (rooms, `R.goto_room`, characters, items). It never writes:
  rooms are made in Popochiu's own dock.
- **Godot · custom mapping** reads a game on a framework of its own through a mapping you fill in (Plastico
  guesses one), and builds from a template when the mapping says how.

The best fit is chosen by itself; World settings › Game › *Read by* picks another. `integrations/game.py`
says what works for the linked game, computed from what was actually read: reading (all of it, most of it
with what was skipped, or nothing), building (or why not), the game's test (or why not), items and flags.
Project › About shows it. Agents get the same from `cassetto_project` and `world_pending_build`.

Not there yet: other engines (a connector for Unity, Unreal, Ren'Py, a web framework… is a class and a
fixture game, see Plastico's README), the Escoria framework for Godot, building puzzle steps into the game,
and opening a scene in the game's editor.

## On Windows and macOS

Cassetto is developed on Linux; the code avoids Linux-only paths but hasn't been run on the others. What
differs:

- **Settings** go in `%APPDATA%\Cassetto` (Windows) or `~/Library/Application Support/Cassetto` (macOS);
  `CASSETTO_CONFIG` overrides it anywhere. Projects default to `~/Cassetto`.
- **The app window** uses Chrome, Chromium or Edge (looked for on the PATH and in their usual install folders),
  or the default browser.
- **Is the game's editor open?** Only Linux can tell (it reads `/proc`). Elsewhere Plastico can't check before a
  build: close the editor yourself; its reload prompt is the warning.
- **Godot** is found as `$CASSETTO_GODOT`, `godot`/`godot4` on the PATH, the flatpak, `/Applications/Godot.app`,
  or `Program Files\Godot\Godot.exe`. The game's user data is looked for in Godot's folder on each system.
- **The desktop build** (`packaging/build.sh`, `install.sh`, `cassetto.desktop`) makes a Linux tarball and menu
  entry. PyInstaller runs on the others too, but Windows would need its own build script and a shortcut, and
  macOS an app bundle (and signing). Running from source (`uv run cassetto`) needs none of that.
- **Agents** found in other tools' settings: Claude Desktop's and VS Code's in each system's folder.

## Contributing

You don't need to know git. In the agent panel, write **`/contribute`** (or `/contribute` and what you'd like to
change). Cassetto checks that git and the [GitHub CLI](https://cli.github.com) are there, helps you sign in to GitHub
with a one-time code, and forks the repository to your account. The agent then works in a copy of the code of its own.
It agrees the scope with you, makes the change, runs the checks and asks you to look at it. Under each of its answers
you choose **Keep changing** or **Open the pull request**, and nothing is pushed until you confirm what will be
proposed. The rules (branches, Conventional Commits, one change per pull request, the checks, what never goes in) are
in [CONTRIBUTING.md](CONTRIBUTING.md), with the way to do it by hand. Agents read `AGENTS.md`.

## Tests

```sh
uv run --group dev python -m cassetto.contrib.checks      # every check, as the CI and /contribute run them
uv run --group dev pytest tests plastico/tests            # the suite, the end-to-end browser test, Plastico
cd plastico && node --test tests/model.test.mjs           # Plastico's analysis
uvx playwright install chromium                           # once, if there is no Chrome for the browser test
```

`tests/test_suite_e2e.py` drives the whole suite in a browser:

- make a project;
- add scenes in Plastico;
- add a step from a scene, which opens Puzzle Charts;
- rename the scene and see the step move;
- see a broken link counted and fix it;
- close and reopen;
- restart the app and reopen.

`tests/test_assets.py` runs Assets on small Godot games made in a temporary folder: what uses what (paths, uids, code),
the scenes' assets, missing and unused files, moves that change every reference and undo every byte, what is refused
(paths outside, the engine's files, a used file, a scene of the world, the editor open), names in any script, the
library without a game, links following ids, the agent tools and the HTTP API.

`tests/test_board.py` runs Board without a browser: order, what is refused, undo and redo of every kind of change, the
archive, links following ids through every module, a damaged file and one edited by hand, the agent tools and the HTTP API.

`tests/test_agent.py` runs the agent panel's server side against `tests/fake_acp_agent.py`, a small ACP agent that
uses Cassetto's real MCP server: a conversation, permissions, modes, stopping, signing in, a conversation loaded
again, the project closing, `cassetto mcp` over stdio.

`tests/test_contrib.py` goes from `/contribute` to an open pull request without the network: local bare repositories
stand in for GitHub and `tests/fake_gh.py` for the GitHub CLI. It covers the rules, the fork and the workspace, the git
hooks refusing pushes and commits they shouldn't allow, the sign-in, the confirmation and its "Not yet".
