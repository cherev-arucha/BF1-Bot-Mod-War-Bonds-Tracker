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

The app finds your Battlefield 1 folder by itself (Steam, EA app or Origin). If it can't, or you have more than one
copy, open the **Settings** tab and press **Choose folder…** (or paste the path): pick the folder that holds
`BF1OFFLINE.exe`. **Find automatically** switches back.

## Playing with it

1. Open War Bonds (before the game or while it's running).
2. Play as usual. Buy things whenever you like, even mid-match.

The game doesn't remember War Bonds purchases on its own, so War Bonds adds them while you play ("delivery"). It
starts by itself when you open War Bonds, keeps working if you close the window, and stops after you quit
Battlefield 1. Nothing runs when you're not playing, and nothing starts with Windows. Next time you play, just open
War Bonds again.

The **Your items in game** box at the top shows what's happening:

| Light | Meaning |
|---|---|
| Grey | Off: you pressed Stop. Your purchases are saved but not in the game until you press Start. |
| Amber | Waiting: the game isn't running yet, or a match is still loading. |
| Green | In a match, purchases are on in your loadout and accepted by the server. |
| Red | Paused for safety: the game or mod files are a different version from the one the app was built for. Nothing is changed in the game. |

Your purchases are switched on in the game's memory only, never written to your game files, so if delivery is
stopped or the game closes, your game goes back to normal. When delivery runs again, your purchases come back.

## Earning and spending

- **Earning:** War Bonds for each overall rank-up, exactly as the original game paid them: 90 at ranks 2-6, rising
  to 930 at rank 70 (21,020 in total). No War Bonds after rank 70.
- **Prices and requirements** come from the game itself: primary weapons 200, sidearms and melee 150, vehicle
  packages 250, gadgets and grenades 60. Many items also need a **class rank** (e.g. "Needs Medic rank 2").
- **Class rank** grows with your score in that class. The game's servers used to work this out; the app uses the
  community-documented figures (score per class rank: Assault 50,000, Medic 45,000, Support 50,000,
  Scout 30,000, Tanker 60,000, Pilot 25,000).
- **Refunds** are off by default, so every purchase is for keeps, like in the original game. To allow them, turn on
  **Settings → Allow refunds**: bought items then get a Refund button that gives their War Bonds back. A refunded
  item stays usable until the next round or match.

The top of the app shows your War Bonds, your rank, what the next rank-up pays, and each class's progress to its
next rank. It refreshes on its own after each match.

## Expansion assignments

Offline, the game never counts the weapon assignments from the four expansions (They Shall Not Pass, In the Name of
the Tsar, Turning Tides, Apocalypse), so weapons like the Obrez Pistol or the Ribeyrolles 1918 Factory can't be won
normally. War Bonds counts them for you while it's open, using the game's own goals:

- **When you finish one,** its weapon is switched on at the end of that round, like a purchase (no War Bonds spent),
  and War Bonds shows a short "Assignment complete" message.
- The **Assignments** tab shows the ones you've started, updated after every round, with the
  game's own goal descriptions. **Show all** lists every one, including those not started, finished, or already yours.
- **Your progress** is written to the game when you quit, so the **Assignments** screen shows it next time you start
  Battlefield 1. It can't update while the game is running, because the game keeps its own copy until it closes.
- **Only what you do after War Bonds starts tracking counts**, like a real assignment.
- **Goals the game never records** (for example "30 spot assists") are counted as done once the rest of that
  assignment is done. Three assignments are made only of these (Type 38 Arisaka, Naval Cutlass, Mk VI Revolver),
  so they're done straight away.
- Assignments from the free 2018 update (such as the Annihilator) already work in the game and are left alone.

## Battlepacks and Scrap

Battlepacks were run by EA's servers, so offline the game has none. War Bonds hands them out the same way:

- **A Standard Battlepack for every rank-up.** Rank-ups from before Battlepacks were added count too, so you start
  with one per rank you've reached.
- **A progress bar fed by your round score.** The score of each round you play to the end fills it; every 20,000
  points give a Standard Battlepack, and the rest carries over to the next one. Score, not XP, so wins and losses and
  Operations multipliers don't change it: only how you played. It counts from when the bar was added. War Bonds
  shows a short "Battlepack earned" message.
- **Open them in the Battlepacks tab.** Each pack holds one skin, which is Special, Distinguished or Legendary:
  - Standard pack: 60% Special, 30% Distinguished, 10% Legendary.
  - Enhanced pack: 30% / 50% / 20%.
  - Superior pack: 60% Distinguished, 40% Legendary.
- **Standard packs hold weapon skins. Enhanced and Superior packs can also hold vehicle and horse skins:** tank, plane
  and armored car liveries (the numbered ones Distinguished, the named ones such as Black Bess or Red Baron
  Legendary), DICE camos and horse coats.
- **Event and promotional skins** (Battlefest and similar) are in the packs too, as Legendary.
- **Melee weapons:** 1 pack in 5 also holds a puzzle piece for the Kukri, Barbed Wire Bat, Russian Axe or Prybar.
  Five pieces of one weapon give you that weapon. The tab shows how many pieces you have.
- **Skins can be for any weapon,** as in the original. A skin for a weapon you don't have yet is marked "weapon not
  owned yet" and works once you get the weapon.
- **Scrap:** a skin you already have turns into Scrap straight away. You can also scrap skins you don't want (30
  Special, 90 Distinguished, 270 Legendary). Spend Scrap on packs: Standard 200, Enhanced 450, Superior 900.
  Enhanced and Superior packs can only be bought with Scrap.
- **Your skins and melee weapons are switched on in the game like purchases,** so equip them in the game's
  customization screens.
- They're saved in `data\battlepacks.json`. Back it up with your purchases.

## Good to know

- Your purchases are saved in `data\purchases.json` in the app folder. Back it up if you reinstall.
- Only one delivery can run at a time.
- If a buy, refund or the delivery shows an error, **Settings → Delivery activity** says what happened.
- **Settings → Show hidden variants** lists weapon versions the game's own menu never shows. They can't be bought
  yet, because it isn't known whether they work in a match.
- Offline Bot Mod only. Never use it with the online game.
