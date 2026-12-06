# Class-rank gates: research (2026-12-03)

> **Superseded for item data:** the game's own unlock records hold each item's price, gating class and
> required class rank (see `docs/findings.md` section 3 and `data/store_data.csv`). They agree with the guide
> tables below wherever checked (M97 variants, Benét–Mercié variants, Automatico Factory, 12g Backbored,
> rank-10 items) and settle the gadget question (60 War Bonds). The thresholds table below is still the only
> source for score per class rank: the game client only says class rank is the highest step reached in a score
> "bucket" and does not hold the step sizes (searched 2026-12-03, `docs/findings.md` section 9).

## Class rank thresholds (fixed score per class rank)

| Class | Score per rank | Sources |
|---|---|---|
| Assault | 50,000 | GameFAQs thread; Trophies Hunter (Assault Enlistment) |
| Medic | 45,000 | GameFAQs thread; EA forum post; wiki search snippet |
| Support | 50,000 | GameFAQs thread; wiki search snippet |
| Scout | 30,000 | GameFAQs thread; Trophies Hunter (Scout Enlistment); wiki search snippet |

Community sources from 2016-2017, not official. Class ranks capped at 10 at launch (later raised to 50; War Bond gates only go to 10).
Pilot 25,000 / Tanker 60,000 per the wiki snippet (not needed).
Sources: https://gamefaqs.gamespot.com/boards/190144-battlefield-1/74531654 ,
https://battlefield.fandom.com/wiki/Battlefield_1_online_ranks (blocked to automated reads; snippet only).

## War Bond items by class rank (launch game)

From thetech52.com and IBTimes India (Gamepur list); both agree on every item.
Prices: primary 200, sidearm 150 (IBTimes); melee not stated (Windows Central: 150);
gadgets: IBTimes says unlocked automatically, Windows Central says 60. **Conflict.**

Default (rank 0, free) for every class: M1911, Combat Knife, Club, Shovel, Bayonet Charge, plus:
Assault MP 18 Trench; Medic Cei-Rigotti Factory; Support Lewis Gun Low Weight; Scout SMLE MKIII Marksman, Gewehr 98 Infantry.

| Rank | Assault | Medic | Support | Scout |
|---|---|---|---|---|
| 0 | M97 Trench Gun Backbored, MP 18 Optical, Automatico M1918 Factory | Cei-Rigotti Optical, Selbstlader M1916 Factory, M1907 SL Sweeper | Lewis Gun Suppressive, M1909 Benét–Mercié Storm, Madsen MG Low Weight | Russian 1895 Sniper, SMLE MKIII Infantry |
| 1 | Model 10-A Factory, M97 Trench Gun Hunter, Automatico M1918 (Trench?) | Cei-Rigotti Trench, M1907 SL Factory, Mondragon Storm, Autoloading 8 .35 Factory | M1909 Benét–Mercié Telescopic, Madsen MG Storm, MG15 n.A. Low Weight | Russian 1895 Trench, Gewehr M.95 Carbine, M1903 Experimental |
| 2 | M97 Trench Gun Sweeper, MP 18 Experimental, 12g Automatic Backbored | Selbstlader M1916 Marksman, M1907 SL Trench, Autoloading 8 .35 Extended | Madsen MG Trench, MG15 n.A. Storm, BAR M1918 Trench | Gewehr M.95 Marksman, M1903 Marksman |
| 3 | Model 10-A Slug, Model 10-A Hunter, Automatico M1918 Storm, 12g Automatic Hunter, 12g Automatic Extended | Selbstlader M1916 Optical, Mondragon Optical, Mondragon Sniper, Autoloading 8 .35 Marksman | Lewis Gun Optical, M1909 Benét–Mercié Optical, MG15 n.A. Suppressive, BAR M1918 Storm, BAR M1918 Telescopic | Russian 1895 Infantry, Gewehr 98 Marksman, Gewehr 98 Sniper, SMLE MKIII Carbine, M1903 Sniper |
| 10 | Hellriegel 1915 Factory | Selbstlader 1906 Factory | Huot Automatic Low Weight | Martini-Henry Infantry |

Sidearms, rank 0 (per class): Assault P08, Mle 1903, Gasser M1870, 1903 Hammerless; Medic P08, Mle 1903, Auto Revolver, C96,
Taschenpistole M1914; Support P08, Mle 1903, Repetierpistole M1912, Bull Dog, Modello 1915; Scout P08, Mle 1903,
Mars Automatic, Bodeo 1889, Frommer Stop. All classes at rank 10: C93, No. 3 Revolver, Kolibri.
Melee (all classes): rank 1 Compact Trench Knife, Bedouin Dagger, Trench Knife, US Trench Knife; rank 2 Spiked Club,
Trench Mace, Hatchet, Pickaxe.

## Gaps

1. Store name -> flag index for weapon variants. Only `U_HotchkissM1909_Wep_Stability` = Storm is confirmed.
   Internal tags (Bipod, Range, Suppression, Scope, LongRange, Med, Choke, LowRecoil, Emag...) need mapping to
   store variants (Telescopic, Optical, Suppressive, Sniper, Marksman, Carbine, Hunter, Backbored, Extended...).
2. Items in the catalogue but not in this list (DLC weapons, later patches) were not War Bond purchases in the
   launch game; how to treat them is a design decision.
3. Gadget price conflict (free vs 60).
