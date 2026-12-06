# War Bonds for the BF1 Bot Mod: player guide

War Bonds bring back Battlefield 1's weapon shop for the offline Bot Mod. You earn War Bonds by ranking up, spend
them on weapon variants, gadgets, melee weapons and vehicle packages, and the app makes what you bought usable in
game.

## What you need

- Battlefield 1 with the **BF1 BOT pre-alpha v0.3** mod (the app checks the exact game and mod files and only
  works with the version it was built for).
- **Python 3.9 or newer** from [python.org](https://www.python.org/downloads/). While installing, tick
  "Add python.exe to PATH". Nothing else needs to be installed.

## Install

1. Unzip the War Bonds folder anywhere (for example your Documents folder).
2. Double-click **War Bonds.bat**.

The app finds your Battlefield 1 folder by itself (Steam, EA app or Origin). If it can't, start the game once while
the app is open, or set an environment variable `BF1_GAME_DIR` to the folder that holds `BF1OFFLINE.exe`.

## Playing with it

1. Open the app and press **Start delivery**.
2. Start the game and play as usual.
3. Buy things in the app whenever you like, even mid-match.

The light next to the delivery button tells you what's happening:

| Light | Meaning |
|---|---|
| Grey | Delivery is off: your purchases are not in the game. |
| Amber | Waiting: the game isn't running yet, or a match is still loading. |
| Green | In a match, purchases are on in your loadout and accepted by the server. |
| Red | Paused for safety: the game or mod files are a different version from the one the app was built for. Nothing is changed in the game. |

Keep the app open while you play. Your purchases are switched on in the game's memory only, never written to your
game files, so when the app or the game closes your game goes back to normal. Next time, start delivery again and
your purchases come back.

## Earning and spending

- **Earning:** War Bonds for each overall rank-up, exactly as the original game paid them: 90 at ranks 2-6, rising
  to 930 at rank 70 (21,020 in total). No War Bonds after rank 70.
- **Prices and requirements** come from the game itself: primary weapons 200, sidearms and melee 150, vehicle
  packages 250, gadgets and grenades 60. Many items also need a **class rank** (e.g. "needs medic rank 2").
- **Class rank** grows with your score in that class. The game's servers used to work this out; the app uses the
  community-documented figures (score per class rank: Assault 50,000, Medic 45,000, Support 50,000,
  Scout 30,000, Tanker 60,000, Pilot 25,000).
- **Refunds:** select a bought item and press Refund to get its War Bonds back. A refunded item stays usable until
  the next round or match.

The top of the app shows your War Bonds, your rank, what the next rank-up pays, and each class's progress to its
next rank. It refreshes on its own after each match.

## Good to know

- Your purchases are saved in `data\purchases.json` in the app folder. Back it up if you reinstall.
- Only one delivery can run at a time.
- If a buy, refund or the delivery shows an error, the log at the bottom of the window says what happened.
- Offline Bot Mod only. Never use it with the online game.
