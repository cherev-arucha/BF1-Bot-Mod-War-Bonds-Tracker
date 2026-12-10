# War Bonds App (prototype)

A companion to the BF1 BOT mod's config console that makes War Bond earning and progression functional offline.
Since War Bonds are governed by EA's own servers, this mimics the system offline with an app that calculates War Bonds and has an interface for purcahses. The app then pushes your data to the game, unlocking them for standard use. Built to be proposed to the mod author for general use.

The app current works as a .bat file that needs to be active at all time during play.

## How it will work

| Part | Job | Data source |
|---|---|---|
| **Bank** | Adds War Bonds for each overall rank-up, 90 rising to 930 by rank 70, none after (the game's own rank table, in `warbonds/bank.py`) | `BF1Offline.db` in the game folder (read-only) |
| **Shop** | Shows balance, prices and class-rank gates; records purchases | `data/unlock_catalogue.csv` + a price/name mapping |
| **Delivery** | Switches purchased items' ownership flags on in the running game, for the menu player and for each match (client list + two server copies) | Live game memory; triggered by the mod's `human_native_client_binding` log line |

Purchases are stored in the app's own file. Nothing is written to the game's save, so restarting
the game without the app temporarily relocks bought items. Requires `UnlockAll=0` in the original config console.

## Folders

- `data/` – `unlock_catalogue.csv`: all 2767 unlock flags with item IDs and internal names.
- `docs/` – `findings.md`: every confirmed address, memory layout and test result.
- `research/` – the read-only investigation scripts, plus `setflag.py` / `setflag_list.py`,
  which switch a single flag on or off with safety checks.
- `warbonds/` – the app: `bank`, `shop`, `delivery`, `service` (background delivery), `web` + `ui/index.html`
  (the window), `paths` (game folder and file fingerprints), `catalogue_map` (builds the store list). `app` is the
  older tkinter window, kept for now.
- `tools/make_release.py` – builds `dist/WarBonds-<date>.zip` for players (app, store data, launcher,
  `PLAYER GUIDE.md`; no research tools, purchases or settings).
- `tools/perf_report.py` – match performance from the mod's own runtime log (read-only): game speed, server
  frame rate, bot AI time and hitches per map. The mod's server runs a fixed 60 Hz clock and does not catch up,
  so under 60 frames the match runs in slow motion. `--sessions N` compares the newest N sessions to judge a
  settings change.

## Running the app

Python 3.9 or newer, standard library only. In future this will be replaced as an .exe file that does not require Python to be installed.

**The window:** double-click `War Bonds.bat` (runs `pythonw -m warbonds.web`). A small web server on 127.0.0.1
serves `warbonds/ui/index.html` to an Edge app window (Edge's engine ships with Windows 11; without Edge it opens in
the default browser). The server accepts only `Host: 127.0.0.1:<port>` and API calls carrying a random token that
only the window's address holds. It has three tabs. **War Bonds Shop**: your War Bonds, rank and class ranks (refreshed every 2 s), the
delivery status with a Stop/Start button, and the shop for one class at a time (six classes plus "All classes" for
items any class can use) in sections per slot, with search and sortable columns.
**Assignments**: expansion assignment progress (below). **Settings**: the Battlefield 1 folder (found automatically, or chosen with a folder picker or a pasted path; saved in
`data/settings.json` and used ahead of automatic detection), the hidden-variants switch, **Allow refunds** (off by default; `refunds` in
`data/settings.json`, also enforced by `shop.refund` for the terminal), and the delivery activity log. The server stops about 20 s after the window closes.

**Delivery runs for one game session**, in the background rather than in the window: `pythonw -m warbonds.service`
runs the watcher described below with no window. The window starts it when it opens (and again within 15 s if it
ends while the window is open). It keeps running after the window closes and ends by itself after the game closes,
or 30 s after the window closes if the game never started. Nothing runs at Windows startup. Stop in the window
ends it (a named event) and keeps it off until Start. It reports to `data/delivery_status.json` and
`data/delivery.log`. Only one watcher can run at a time, whether the service, the
old window or a terminal. Things still to check in game are in `docs/next_session_checks.md`.

The service also tracks the **expansion assignments** the game never counts offline (`warbonds/assignments.py`;
why: `docs/findings.md` section 10). It rebuilds each assignment's counters from the general stats the mod saves
(kills per weapon, headshots, ...), counting from when tracking started: each time the save changes while the game
runs (once per round, when the map unloads) it counts in-one-round goals and adds finished assignments to
`data/assignment_rewards.json`, which delivery switches on with the purchases. When the game has closed it writes
the counters to `BF1Offline.db` (only ever raising them; old values appended to `data/assignments_undo.jsonl`) so
the in-game Assignments screen shows the progress. Goals come from `data/assignment_goals.json` (the game's own
award definitions for the 55 expansion weapon assignments); goals whose stat the save never records count as done
once the rest of their assignment is. The window's Assignments tab shows
the progress ( from `assignments.summary`, re-read only when the save or the
assignment files change) and a toast when an assignment completes. `python -m warbonds.assignments` shows it in a
terminal.

The same things from a terminal, from this folder:

```
python -m warbonds.bank
```

Shows your rank and War Bond balance (read-only). The game folder is found automatically (running game,
last-used folder, Steam libraries, EA app / Origin folders) and remembered in `data/settings.json`;
set `BF1_GAME_DIR` to override.

```
python -m warbonds.shop list --class support --slot primary
python -m warbonds.shop buy 500
python -m warbonds.shop bought
python -m warbonds.shop refund 500
```

The store list is `data/store_items.csv`, made by `python -m warbonds.catalogue_map` from
`data/store_data.csv`: the game's own price, gating class and required class rank for each of the
152 items it sells (extracted with `research/storedata.py` while the game runs), named from
`data/store_names.csv` (the game's own English text, extracted with `research/storenames.py`; 142 of 152
named). The other 10 are weapon variants the game's menu does not list; the shop hides them and won't sell
them until they are tested in game (`list --hidden` shows them; `HIDE_UNNAMED` in `warbonds/shop.py`). Re-running it overwrites hand edits. Class rank is worked out from class score; the score-per-rank figures at the top
of `warbonds/shop.py` come from community sources, because the game client does not contain them
(see `docs/findings.md` section 9). Purchases go to `data/purchases.json`.

To get purchased items in game, start this before or while playing and leave it running:

```
python -m warbonds.delivery --watch
```

It checks the mod's log every second, switches purchased items on in your own list as soon as a new
player object appears (menu, match load, new round), then in the two server copies the match uses to
validate spawns. The first search for the server copies in a session takes ~25 s; later ones usually
take under a second. `python -m warbonds.delivery` alone is a dry run; `--apply` delivers once. The app will automatically stop sending data to the game after the game is exited.

## Running the research scripts

They need Python 3.11+ with `capstone` and `pefile` for the disassembly scripts:

```
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install capstone pefile
```

Run scripts with `-I` and paths as arguments. Most scripts only read game memory; the two
`setflag` scripts write a single flag and refuse to run if any safety check fails.

## Safety notes

- Only run against `BF1OFFLINE.exe` with the file hashes listed in `docs/findings.md`. Delivery enforces
  this: it checks `BF1OFFLINE.exe` and `dinput8.dll` against `KNOWN_BUILDS` in `warbonds/paths.py` before
  opening the game for writing, and stays paused (red light) on any other version.
- If the game closes mid-match, delivery stops writing at once (each write is one checked 32-bit value) and
  waits for the next game start.
- Offline play only. Do not redistribute the mod author's files.
