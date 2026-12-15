# Checks for the next game session

Written 2026-12-03. Tick items off (or note what happened) as you go.

## Session 2026-12-06

- Flashing console window when delivery ran from the app (it stole focus and knocked the game out of full
  screen): fixed by finding the game with a process snapshot instead of running `tasklist`.
- In a match, a dry run showed Mortar – HE, Firestorm Bomber and Cei-Rigotti Scope switched on in the own list and
  both server copies. In-game results (reported by the player):
  - Mortar – HE (gadget): usable, spawn accepted.
  - Firestorm Bomber (vehicle package): usable, spawn accepted.
  - Storm (refunded): no longer available, so refunds take effect.
  - Cei-Rigotti "Scope" (#992, hidden variant): **not shown** for the medic, only the Factory variant. Confirms the
    10 hidden variants are not in the game's menu; they stay hidden.
  - Melee: still untested (needs class rank 1).

## Before starting

- [ ] Close any old terminal watchers (`python -m warbonds.delivery --watch`). They run older code that does not
      know about the "one watcher at a time" guard.
- [ ] Close the old War Bonds window if it is open, then open `War Bonds.bat`. Delivery starts by itself: the
      light turns amber ("Waiting for Battlefield 1 to start"), then green in a match ("ready to use in this match").
- [ ] Close the War Bonds window mid-match: items stay. Quit the game: Settings → Delivery activity (after reopening)
      shows "Battlefield 1 closed; delivery finished for this session." and nothing War Bonds is left running.
- [ ] Check the header: rank, War Bonds (460 at rank 8 with the Storm bought), class-rank progress.

## Delivery of other item types (only weapons tested so far)

Budget at rank 8: 460 War Bonds. Buy, check in game, refund afterwards if you like (refunds return the bonds).

- [ ] **Gadget:** e.g. Anti-Tank Mine (#460, 60) or Limpet Charge (#475, 60). Shows in the loadout? Can spawn with it?
- [ ] **Vehicle package:** e.g. Firestorm Bomber (#491, 250). Shows in vehicle customization? Can spawn in it?
- [ ] **Melee:** none is buyable yet (all need class rank 1+). Assault is at 45,653 of 50,000 for rank 1;
      after that the US Trench Knife (#546, 150) unlocks.
- [ ] **Hidden variant:** Cei-Rigotti "Scope" (#992, medic, 200), not in the game's menu list. Needs a terminal:
      `python -m warbonds.shop buy 992 --allow-hidden`. Does it appear in the Cei-Rigotti variants at all? With what
      name? If it works, the 10 hidden variants can be unhidden (or kept hidden if they show broken).
- [ ] Buy something **while in a match** with delivery on: it should be usable after the next redeploy or
      round without restarting anything.
- [ ] After a match, check the app updated rank / class scores by itself (within 5 s).

## Game-data checks (Claude runs these, read-only, while the game is open)

- [x] **War Bonds per rank-up** (2026-12-06): found the game's own rank table (ranks 0-150 with score needed and
      War Bonds); it matches the bank's table at every rank. Source in the code is now the game.
- [x] Overall-rank XP thresholds are in the same table and match the wiki.
- [x] Store names re-extracted (2026-12-06): identical to last session.

## Already settled (no need to re-check)

- Class-rank score thresholds are not in the game client (EA's servers applied them); community values stay.
- Prices, class gates and required class ranks come from the game's own data.

## Expansion assignments (added 2026-12-09)

- After the first round with War Bonds open, `data/delivery.log` should show "Assignment complete: ..." for anything
  finished that round, and the weapon should be usable from the next deploy screen.
- After quitting, the log should say "Assignment progress saved"; next start, the Assignments screen shows it.
- If nothing is counted until the game closes, the mod only saves stats at exit; rewards then arrive next session.

## Battlepacks (added 2026-12-14)

- Open a few packs before playing. In the game's weapon customization, the skins should be there for weapons you
  own, and their rarity should match the Battlepacks tab (T1 Special, T2 Distinguished, T3 Legendary).
- A skin for a weapon you don't own should appear once you buy the weapon.
- After a round played to the end, the Battlepacks tab's bar grows by that round's score; when it passes 20,000,
  `Settings → Delivery activity` says "Round score …: a Battlepack earned." and the window shows a message.
- Scrap a skin you have equipped, then restart the game: it should go back to the default look.
- A vehicle skin from an Enhanced or Superior pack shows in that vehicle's customization (tanks, planes, armored car),
  and a horse coat on the cavalry horse.
- A melee weapon finished from puzzle pieces (5 of 5 in the tab) can be equipped in the melee slot.
