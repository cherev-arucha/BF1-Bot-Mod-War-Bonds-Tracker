# Findings: how BF1 (with the BF1 BOT pre-alpha v0.3 mod) decides item ownership

Everything here was observed on the user's own install, offline, with the game running.
Addresses marked **rva** are offsets from the game's image base (`BF1OFFLINE.exe`, base `0x140000000`).
Heap addresses change every session and every match; never hard-code them.

Verified against:

| File | SHA256 |
|---|---|
| BF1OFFLINE.exe | `60D78C35B790751205597F717C1A42D6358EE564A859E28EE920F253E63B4383` |
| dinput8.dll (mod) | `4516018D57128B9F563F332DD0148BAFB064581558170DB6907C097C8C10285E` |

If either hash changes, re-verify every rva below before writing anything.

## 1. The game's code is encrypted on disk

`BF1OFFLINE.exe` sections `.link` and `.xcode` have entropy 8.00 on disk (EA's `.ooa` activation wrapper).
The real code only exists in memory after activation, so all code reading is done from the running process,
read-only (`research/memdisasm.py`).

## 2. The unlock check

- **rva `0xb7f750`**: entry of the client unlock query (`unlock_query` in the mod's log).
  It is a thunk: `jmp rva 0x5df2c40`.
- **rva `0x5df2c40`**: the real body. Its first instruction is the **mod's hook** (a `jmp` to a trampoline
  just below the image). The original logic that follows:
  1. `rcx` = player object, `rdx` = pointer to the item's 16-byte GUID.
  2. Get the lookup object (rva `0xc545e0` -> rva `0x6075580` -> global at **rva `0x392a3f8`**).
     If none, return **1 (available)**.
  3. Call lookup `vtable[0](guid)` -> flag index. If negative, return **1** (untracked items are free).
  4. If `index >= [player + 0x1d0c]` (flag count), return **1**.
  5. Otherwise return bit `index` of the word array at `[player + 0x1d00]`.

## 3. The catalogue: GUID -> flag index

- Lookup object = `[base + 0x392a3f8]`; its vtable[0] adjusts `rcx -= 0x248` then searches a
  red-black tree (body at rva `0x802b3f0`, uses memcmp of 16 bytes at rva `0x1b26070`).
- Tree: `map = obj - 0x248`; header `map + 0x10`; root `[map + 0x20]`.
  Node: left `+0x0`, right `+0x8`, GUID key `+0x20` (16 bytes, little-endian GUID), index `+0x30` (int32).
- 2767 entries, indexes `0..2766`, each used exactly once. Identical across sessions so far.
- Names: a sorted table of unlock records in memory, stride `0x50`, GUID at `+0x0`, name pointer at `+0x40`
  (e.g. `U_HotchkissM1909_Wep_Stability`). There are several such tables (2026-12-07: 2936, 1763 and 146 records),
  and none holds every flag: the small one alone has the Ammo Crate, Medical Crate, Sniper Shield, Sniper Decoy and
  Trench Periscope. `research/storedata.py` merges them: 2471 of 2767 indexes have a record. The other 296 have no
  record in any table and no price.
- Completeness check (2026-12-07): every one of the 2767 flag GUIDs was searched for in all game memory (4.7 GB).
  Of the 296 flags with no merged record, 66 have record-shaped copies elsewhere, all price -1 (class icons, scope
  and reticle options, bayonet variants, Ammo Pouch, Bandages, Spawn Beacon); the other 230 appear only outside
  record layouts. All 4813 record copies of the other flags agree with `data/store_data.csv`. Of the menu's 273
  items, the 153 not in the shop are all price -1 (60 owned by default, 92 not, e.g. DLC and pre-order weapons,
  most melee) or Bayonet Charge at 0. So the game sells nothing for War Bonds beyond the 152 shop items.
- The same records hold the **War Bond store data** (confirmed against the in-game menu, 2026-12-03):
  `+0x18` required class rank (int32), `+0x20` pointer to the class-rank stat key (`kr_assault`, `kr_medic`,
  `kr_support`, `kr_scout`, `kr_tanker`, `kr_pilot`; empty = any class), `+0x30` War Bond price (int32; `-1` = not sold),
  `+0x10` a 32-bit hash, `+0x28`/`+0x38` unidentified pointers. Extracted by `research/storedata.py` into
  `data/store_data.csv`: 152 items for sale (89 x 200, 32 x 150, 14 x 250 vehicle packages, 17 x 60 gadgets/grenades),
  plus Bayonet Charge at price 0 (free; not in the shop). Until 2026-12-07 only the largest table was read, which
  missed the five 60-War-Bond gadgets above.
  Result: `data/unlock_catalogue.csv` (`index, guid, owned, name`; `owned` = menu snapshot on 2026-12-03).

## 4. Where ownership flags live: three lists per player

All three are the same flag-list type (vtable **rva `0x29d2a28`**) with this holder layout:
`[vtable][words ptr][int 0][int count=2767]...[int words=87]`.

| List | How to find it | Used by |
|---|---|---|
| Client player | Player object from the mod log line `human_native_client_binding player=<addr> vtable=2b02a40`; words at `[player + 0x1d00]`, count at `+0x1d0c`. Player vtable rva `0x2b02a40`. | Menus, customization and deploy screens |
| Server copy A | Holder found by memory search; owner object has image pointers rva `0x2b4c610` / `0x2b4c668` nearby | Spawn validation (one or both) |
| Server copy B | Holder found by memory search; owner object has image pointer rva `0x2d29d00` nearby | Spawn validation (one or both) |

- A **new client player object is created for the menu, each match load and each new round**. Each is rebuilt
  from the saved profile plus "auto available" items (menu: 906 flags on; match: 1197 on), so delivered
  flags are lost and must be re-applied. The server copies are rebuilt at the same time.
- The client player's own holder is at **`player + 0x1cf8`** (holder vtable rva `0x29d2a28`, words ptr at
  holder+0x8, count at holder+0x14), so it needs no search.
- Server copies start identical to the in-match client list. They have always been found in **2 MB heap
  blocks** (`VirtualQuery` region size `0x200000`); one block holds the server lists of every player in the
  match (yours plus ~60 bots, whose lists differ in ~1,200 flags). A new match puts them in new blocks;
  within a match they stay put. Searching only 2 MB blocks (~0.3 GB of ~4-6 GB) takes ~1 s vs ~20 s for the
  whole heap. Occasionally a 3rd/4th matching list appears briefly (likely a leftover from the previous match).
- Changing only the client list makes the item appear in menus but the server rejects the spawn
  ("violates the server rules"). Changing all three lets you spawn with it.
- `warbonds/delivery.py --watch` automates this: polls the mod's log each second for new player bindings,
  fixes the own list immediately, then finds and fixes the server copies (confirmed in live play
  2026-12-03, including after leaving and joining new games).

## 5. Confirmed test (2026-12-03)

Flag **500** = `U_HotchkissM1909_Wep_Stability` = **M1909 Benét–Mercié Storm** (store name).
Switched on in the in-match client list and both server copies -> appeared in the deploy screen,
spawn accepted, weapon usable. Nothing written to disk; a restart restores real ownership.

Naming note: store variant names do not match internal names. For LMGs, `_Wep_Stability` = Storm.
Bots' log lines (`bots_equipment ... asset=Gameplay/Weapons/...`) show full asset paths and help map them.

## 6. The mod (dinput8.dll), from its unpacked image in memory

- `UnlockAll` installs hooks at six check points (client predicate, indexed, registry, local content,
  persistence report, assignment UI). With `UnlockAll=0` it only observes (`native_client_lookup_observed_only=1`).
- Bots get weapons by setting flags in the server-side lists (`bot_native_unlocks ... native_verified=...`).
- No War Bond, currency or store logic. It does answer an XP boost inventory request.
- No reference to `EA_email` / `EA_password` (`credentials_logged=0`); the only web address in its own code is
  the author's homepage text.
- Runtime log: `<game>\reports\runtime_<pid>.log`; it is flushed lazily.

## 7. War Bonds rules

- War Bonds per **overall** rank-up rise with rank: 0 at rank 1, 90 at ranks 2-6, then 100, 110, 130, 160 (10-19),
  210 (20s), 270 (30s), 330 (40s), 390 (50s), 570 (60s), 930 at rank 70, none after (21,020 in total).
  Source: **the game's own rank table**, a JSON list in memory with `number`, `nameSid`, `scoreNeeded` (cumulative
  XP, e.g. rank 2 = 5,000, rank 70 = 3,750,000, rank 150 = 50,000,000) and `warBonds` for ranks 0-150 (read
  2026-12-06 with `research/rxscan.py`); it matches the Battlefield Wiki table exactly. The menu's end-of-round
  screen shows these per rank-up. Class rank does not earn bonds; it gates purchases.
- Prices and gates come from the game itself (section 3): primary 200, sidearm/melee 150, vehicle packages 250,
  gadgets/grenades 60; required class ranks 0-3 or 10.

## 8. Store names (localization)

- English text lives in a localization chunk in a 2 MB heap block: header (`0x39000` magic, size, entry count
  27,998, index offset 0x8c, text offset 0x36b7c, name "Global"). Index = sorted (u32 key, u32 text offset) pairs;
  texts start at chunk + text offset + 8, null-terminated.
- **Key = hash of the text id**: `h = 0xFFFFFFFF; for each byte: h = h * 33 + byte` (32-bit, case as-is).
  E.g. `ID_P_WNAME_W1897_LOWRECOIL` -> `0x041b83d0` -> "M97 Trench Gun Backbored". Verified: 9,197 of the
  11,832 `ID_` strings found in memory hit a key (random chance: ~1).
- Text encoding: Latin-1, except bytes 0x82/0x86 = dash and 0x83/0x84 = quotes ("M1909 Benét–Mercié").
- The menu's item JSON (code, identifier, guid, nameSid, image, stats) is in memory and lists 274 items.
  Its `identifier` equals the unlock record's `+0x10`.
- `research/storenames.py` -> `data/store_names.csv`. Of the 152 War Bond items:
  - 120 named via the menu JSON;
  - 17 (vehicle packages, Mortar HE, M1915 Glisenti, C96 Extended Magazine) via game text ids that follow the
    game's naming (`ID_P_VNAME_P_*` for vehicle packages), each checked to exist in the text table;
  - 5 gadgets (Ammo Crate, Medical Crate, Sniper Shield, Sniper Decoy, Trench Periscope) via the text id derived
    from the internal name (`U_AmmoCrate` -> `ID_P_INAME_AMMOCRATE`; `U_TrPeriscope` -> `ID_P_INAME_PERISCOPE`,
    the only id in memory ending the name), applied automatically to any priced item the menu JSON does not list;
  - 10 weapon variants (index 653+, e.g. `U_BARM1918_Wep_Range`, `U_RemingtonModel8_Wep_Trench`) are not in the
    menu JSON and no text id was found; probably cut variants the menu never shows. They keep readable internal
    names.
- The 8 names confirmed in game earlier all match.

## 9. Class rank (score per rank)

- The game's awards JSON (in memory) defines `kr_assault` etc.: group "KitRanks", maximum 50, criteria
  `c_kr_assault_kas__ghb_ghva` = "highest unlock gained in bucket `kas`". So class rank is driven by a score
  bucket, but the bucket's score thresholds are **not** in the client: no `kas` definition, no non-zero
  `UnlockScore` in the unlock JSON, and no cumulative score tables (50k/45k/30k/25k/60k steps as int32/float/
  double) anywhere in memory. The menu's script (`parseKitRankProgression`) reads kit-rank progress from the
  backend's end-of-round data, and the `DLC1/Persistence/GateList/KitRankGateList*` assets hold required ranks
  (small numbers up to 50), not scores. The thresholds were applied by EA's servers, and the mod keeps `kr_*` at 0.
- So the shop uses the community-documented thresholds (docs/class_rank_research.md); this is the one rule
  still not from game data.

## 10. Expansion assignments are never counted offline (2026-12-09)

- The awards JSON in memory defines all weapon assignments alike (criteria fields, `needed`, `CriteriaType_GLOBAL_
  AllTimeTotal` / `CriteriaType_IAR_InARoundPersistent`, reward `UnlockGuid`); no license or ownership field.
- During a match the game keeps a live stat table loaded from `native_stats` (entries of three float32: live value,
  value at the start, value at the start). With 6 Automatico kills the general stat `c_wSMGB__kw_g` and the 2018
  update assignment counter `c_xp5as01_wPri_as_kwa_g` both rose by 6; the Ribeyrolles counter `c_as01_wSMGB__kw_g`
  stayed 37. Same with `UnlockAll=1`. So it is not ownership: expansion (`asNN`, `xp2`-`xp4`) counters are never
  updated in a match.
- The game awards an assignment only when it updates one of its counters in a match: counters written to the save
  are shown on the Assignments screen and survive the session, but are never awarded (`<code>_00` stays 0).
- The mod saves stats when a map unloads (`local_save_checkpoint source=native_level_unload`), i.e. after each round.
- It also saves mid-round (seen twice in a 24-minute Volga round, with `native_statistics_disabled` in the log and a
  `completed=0` row in `rounds`), so a round's rise can be split over several saves. Rounds are told apart by the
  mod's round id instead: `rounds.id` is `<session>-<round>-<snapshot>-<generation>:<identity>`, and every snapshot of
  one round shares `<session>-<round>` (2026-12-13; the first version compared consecutive saves and missed the Obrez).
- A round's first save already holds part of that round, so a new round is measured from the previous save (the end of
  the last round), not from its own first save (2026-12-15; before, that first part was added to the previous round).
- The mod writes a round's last `rounds` row before setting `completed=1` on it, so code reading finished rounds must
  read newer unfinished rows again later (2026-12-15; Battlepacks' score bar skipped two rounds this way).
- The mod's source is not public (closed; community projects build on it without it).
- So War Bonds counts them itself and delivers the rewards (README, `warbonds/assignments.py`).

## 11. Battlepacks and Scrap (2026-12-14)

- Offline there is no Battlepack or Scrap system: the save has no Scrap, pack or inventory stats, and the mod's log
  has no pack activity (its only inventory item is an XP boost, `local_xp_boost_inventory key=sxpb100`).
- The skins are ordinary unlock flags: 751 `U_<weapon>_Battlepacks_<theme>_...` entries in `unlock_catalogue.csv`,
  none owned. Their names are in the game's text as `ID_P_SKIN_NAME_<unlock name>` (some ids spell the weapon
  differently, such as `U_GENERALLIU`; the French theme and the M1911 Unique skins have no name in the dump).
- Rarity is not in the text. Per weapon and theme there are four `T1` skins (generic "Battle of ..." names), two `T2`
  and one `T3`: Battlefield 1's Special / Distinguished / Legendary pattern. `Unique_V<n>` pistol skins are counted
  as Legendary. To confirm in game: the customization screen should show the same rarity.
- Also in the packs (2026-12-14, the player's choice):
  - Vehicle skins: 191 `U_<vehicle>_Paint_<n or name>` flags. EA's packs gave vehicle skins at Distinguished and
    Legendary, so the nine numbered liveries per vehicle are Distinguished and the named ones (`GOLD`, `BlackBess`,
    `RedBarron`...) Legendary. Names are `ID_P_SKIN_NAME_<MARKV|FT|PARROW|A7V|STCHAMOND|ILYA|PUTILOV|SCOUT|2SEAT|GOTHA>_<n or name>`.
    Enhanced and Superior packs only.
  - Skins with no rarity, counted as Legendary: `MQT_PP`, `Xmas_V1` and 4 `Battlefest_Skin` weapon skins, 17
    `U_DICECamo_<vehicle>`, 3 `U_Paint_Preorder*` and 4 `U_Horse_Skin_*`. `U_Paint_Default` is the default look
    and is left out.
  - Melee puzzle pieces (5 per weapon): Kukri, Barbed Wire Bat (`U_SpikedClubBarbedWire`), Russian Axe, Prybar.
    Which melee weapons were Battlepack pieces comes from community sources (Battlefield wiki pages for the Kukri and
    blunt weapons; GamesRadar); the game's text doesn't say. The Marine Hook and Ottoman Flanged Mace may have been
    expansion rewards instead and are not included.
- War Bonds runs packs and Scrap itself (README, `warbonds/battlepacks.py`).
- End-of-round packs (2026-12-15): at launch the original gave them by luck (odds never published); from June 2017 a
  progress bar filled by match performance gave a guaranteed Standard pack. War Bonds uses round score, 20,000 per
  pack. The save's round `score` is the in-match score only; the XP gained in a round is 1.6-4.2 times the score
  (ribbons, medals, win bonus, Operations multiplier), which the player chose not to count.

## Open questions

- Skin delivery is untested in game (flags switched on like weapons; customization screen and rarity to confirm),
  including vehicle and horse skins and Battlepack melee weapons.
- Melee delivery is untested (gadgets and vehicle packages confirmed working in live play, 2026-12-06).
- The 10 unnamed weapon variants are **not** shown in the in-game menu (Cei-Rigotti "Scope" delivered but absent,
  2026-12-06); the shop keeps them hidden.
