# War Bonds App (prototype)

A companion to the BF1 BOT mod's config console that brings back War Bonds offline:
earn them by ranking up, spend them on individual weapons and gadgets, and have the game
treat bought items as owned. Built to be proposed to the mod author for general use.

Status: **research complete for weapons; app not built yet.** See `docs/findings.md`.

## How it will work

| Part | Job | Data source |
|---|---|---|
| **Bank** | Adds War Bonds for each overall rank-up, 90 rising to 930 by rank 70, none after (the game's own rank table, in `warbonds/bank.py`) | `BF1Offline.db` in the game folder (read-only) |
| **Shop** | Shows balance, prices and class-rank gates; records purchases | `data/unlock_catalogue.csv` + a price/name mapping |
| **Delivery** | Switches purchased items' ownership flags on in the running game, for the menu player and for each match (client list + two server copies) | Live game memory; triggered by the mod's `human_native_client_binding` log line |

Purchases are stored in the app's own file. Nothing is written to the game's save, so restarting
the game without the app always returns to your real unlocks. Requires `UnlockAll=0`.

## Folders

- `data/` – `unlock_catalogue.csv`: all 2767 unlock flags with item IDs and internal names.
- `docs/` – `findings.md`: every confirmed address, memory layout and test result.
- `research/` – the read-only investigation scripts, plus `setflag.py` / `setflag_list.py`,
  which switch a single flag on or off with safety checks.
- `warbonds/` – the app: `bank`, `shop`, `delivery`, `app` (the window), `paths` (game folder and file
  fingerprints), `catalogue_map` (builds the store list).
- `tools/make_release.py` – builds `dist/WarBonds-<date>.zip` for players (app, store data, launcher,
  `PLAYER GUIDE.md`; no research tools, purchases or settings).
- `tools/perf_report.py` – match performance from the mod's own runtime log (read-only): game speed, server
  frame rate, bot AI time and hitches per map. The mod's server runs a fixed 60 Hz clock and does not catch up,
  so under 60 frames the match runs in slow motion. `--sessions N` compares the newest N sessions to judge a
  settings change.

## Running the app

Python 3.9 or newer, standard library only.

**The window:** double-click `War Bonds.bat` (or run `python -m warbonds.app`). Things still to check in game are in
`docs/next_session_checks.md`. It shows your War Bonds and class
ranks (refreshed every 5 s, so rank-ups appear after a match), the shop with class/slot filters and search
(double-click or Buy to purchase, Refund to undo), and a Delivery switch that runs the watcher described below
with a live status light and log. Add `--deliver` to start delivery when the window opens. Only one watcher can
run at a time, whether in the window or a terminal.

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
147 items it sells (extracted with `research/storedata.py` while the game runs), named from
`data/store_names.csv` (the game's own English text, extracted with `research/storenames.py`; 137 of 147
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
take under a second. `python -m warbonds.delivery` alone is a dry run; `--apply` delivers once.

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
