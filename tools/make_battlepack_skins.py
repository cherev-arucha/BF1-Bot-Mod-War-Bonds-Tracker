"""Build data/battlepack_skins.csv: every skin War Bonds' Battlepacks can give, for warbonds/battlepacks.py.

Reads data/unlock_catalogue.csv (flag index, GUID and internal name of every unlock) and a dump of the game's
English text (CSV with columns id,text; made with research/ tools from the running game) for the skins' names.

Rarity comes from the skin's internal name. Every skin theme gives each weapon four T1 skins (generic
"Battle of ..." names), two T2 skins and one T3 skin, which is Battlefield 1's Special / Distinguished / Legendary
pattern. The Unique pistol skins are one-off named skins and are counted as Legendary.

Also included (kind "vehicle" or "horse": Enhanced and Superior packs only):
- Vehicle skins (U_..._Paint_...): the nine numbered liveries of each vehicle are Distinguished, the named ones
  (Gold, Black Bess, Red Baron...) Legendary. EA's packs gave vehicle skins at Distinguished and Legendary.
- Skins the game gives no rarity, counted as Legendary (the player's choice): event and promotional weapon skins
  (Battlefest, MQT_PP, Xmas), DICE vehicle camos, pre-order vehicle paints and horse coats.

usage (from the app folder):  python -I tools/make_battlepack_skins.py <game_text.csv>
"""
from __future__ import annotations

import csv
import difflib
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
CATALOGUE = APP / "data" / "unlock_catalogue.csv"
OUT = APP / "data" / "battlepack_skins.csv"

RARITY = {"1": "special", "2": "distinguished", "3": "legendary"}
PROMO = ("_MQT_PP", "_Xmas_")

# Vehicle skin groups: unlock name prefix -> (vehicle as the menus name it, text-id prefix of its skin names).
# Longest prefix first. The plain plane groups cover the whole plane type.
VEHICLES = {
    "U_2Seat_Paint_Bristol": ("Bristol F2.B", "2SEAT"), "U_2Seat_Paint_Rumpler": ("Rumpler C.I", "2SEAT"),
    "U_2Seat_Paint_Salmson": ("Salmson 2.A2", "2SEAT"), "U_2Seat_Paint": ("Attack planes", "2SEAT"),
    "U_Bomber_Paint_Airco": ("Airco DH.10", "GOTHA"), "U_Bomber_Paint_Caproni": ("Caproni Ca.5", "GOTHA"),
    "U_Bomber_Paint_HansaB": ("Hansa-Brandenburg G.I", "GOTHA"), "U_Bomber_Paint": ("Bombers", "GOTHA"),
    "U_Scout_Paint_Albatros": ("Albatros D.III", "SCOUT"), "U_Scout_Paint_Camel": ("Sopwith Camel", "SCOUT"),
    "U_Scout_Paint_SPAD": ("SPAD S.XIII", "SCOUT"), "U_Scout_Paint": ("Fighter planes", "SCOUT"),
    "U_FRA_FT-17_Paint": ("FT-17 Light Tank", "FT"), "U_FRA_StChamond_Paint": ("Saint-Chamond", "STCHAMOND"),
    "U_GBR_MarkV_Paint": ("Mark V Landship", "MARKV"), "U_GBR_PierceArrow_Paint": ("Pierce-Arrow", "PARROW"),
    "U_GER_A7V_Paint": ("A7V Heavy Tank", "A7V"), "U_RU_IlyaMuromets_Paint": ("Ilya Muromets", "ILYA"),
    "U_RU_PutilovGarford_Paint": ("Putilov Garford", "PUTILOV"),
}
# Named vehicle skins whose text id differs from the unlock name.
VEHICLE_IDS = {"BronzeDazzle": "BRONZE", "GoldenM1917": "GOLD", "SilverVictory": "SILVER", "RedBarron": "REDBARRON"}
DICE = {"A7V": "A7V Heavy Tank", "Airco": "Airco DH.10", "Albatros": "Albatros D.III", "Bristol": "Bristol F2.B",
        "Camel": "Sopwith Camel", "Caproni": "Caproni Ca.5", "FT": "FT-17 Light Tank", "Fokker": "Fokker Dr.1",
        "Gotha": "Gotha G.IV", "Halberstadt": "Halberstadt CL.II", "HansaB": "Hansa-Brandenburg G.I",
        "MarkV": "Mark V Landship", "PArrow": "Pierce-Arrow", "Rumpler": "Rumpler C.I", "SPAD": "SPAD S.XIII",
        "Salmson": "Salmson 2.A2", "StChamond": "Saint-Chamond"}
PREORDER = {"U_Paint_Preorder": "Pre-order livery", "U_Paint_Preorder_Sea": "Pre-order livery (sea)",
            "U_Paint_Preorder_Train": "Pre-order livery (train)"}
HORSES = {"U_Horse_Skin_White": "White", "U_Horse_Skin_Black": "Black", "U_Horse_Skin_Brown": "Brown",
          "U_Horse_Skin_Chestnut": "Chestnut"}

# The weapon each skin is for, as the game's menus name the weapon (all its variants share the skin).
WEAPONS = {
    "U_BARM1918": "BAR M1918", "U_BSAHowellM1916": "Howell Automatic", "U_BerettaM1915": "Modello 1915",
    "U_BerettaM1918": "Automatico M1918", "U_Bergmann1915MG": "MG15 n.A.", "U_Bodeo1889": "Bodeo 1889",
    "U_BorchardtC93": "C93", "U_BrowningA5": "12g Automatic", "U_BrowningM1917": "M1917 MG",
    "U_Bulldog": "Bull Dog Revolver", "U_CarcanoCarbine": "M91 Carcano", "U_CeiRigottiM1895": "Cei-Rigotti",
    "U_Chauchat": "Chauchat", "U_ChauchatSMG": "RSC SMG", "U_ColtPocket1903": "M1903 Hammerless",
    "U_Enfield1917": "M1917 Enfield", "U_FN1903": "Mle 1903", "U_FarquharHill": "Farquhar-Hill",
    "U_FedorovAvtomat": "Fedorov Avtomat", "U_FrommerStop": "Frommer Stop", "U_GasserM1870": "Gasser M1870",
    "U_GeneralLiuRifle": "General Liu Rifle", "U_Gewehr98": "Gewehr 98", "U_Hellriegel1915": "Hellriegel 1915",
    "U_HotchkissM1909": "M1909 Benét–Mercié", "U_HuotAutoRifle": "Huot Automatic", "U_Kolibri": "Kolibri",
    "U_LancasterHowdah": "Howdah Pistol", "U_Lebel1886": "Lebel Model 1886", "U_LeeEnfieldSMLE": "SMLE MKIII",
    "U_LewisMG": "Lewis Gun", "U_Luger1906": "Selbstlader 1906", "U_LugerP08": "P08 Pistol", "U_M1911": "M1911",
    "U_M1919ThompsonAnnihilator": "Annihilator", "U_MG0818": "lMG 08/18", "U_MP18": "MP 18",
    "U_MadsenMG": "Madsen MG", "U_MarsAutoPistol": "Mars Automatic", "U_MartiniHenry": "Martini-Henry",
    "U_Mauser1914": "Taschenpistole M1914", "U_Mauser1917": "Mauser 1917", "U_MauserC96": "C96",
    "U_MauserSL": "Selbstlader M1916", "U_MaximSMG": "SMG 08/18", "U_Mondragon": "Mondragón",
    "U_MosinNagant1891": "Mosin-Nagant M91", "U_Nagant1895": "Nagant Revolver", "U_Obrez": "Obrez Pistol",
    "U_ParabellumLMG": "Parabellum MG14/17", "U_PerinoM1908": "Perino Model 1908", "U_RSC1917": "RSC 1917",
    "U_RemingtonM10": "Model 10-A", "U_RemingtonModel1900": "Model 1900", "U_RemingtonModel8": "Autoloading 8",
    "U_Ribeyrolles": "Ribeyrolles 1918", "U_RossMkIII": "Ross MkIII", "U_SjogrenShotgun": "Sjögren Inertial",
    "U_SmithWesson": "No. 3 Revolver", "U_SpringfieldM1903": "M1903", "U_SteyrM1912": "Repetierpistole M1912",
    "U_SteyrM1912_P16": "M1912/P.16", "U_SteyrManM1895": "Gewehr M.95", "U_Type38Arisaka": "Type 38 Arisaka",
    "U_VetterliVitaliM1870": "Vetterli-Vitali M1870/87", "U_WebFosAutoRev": "Auto Revolver",
    "U_WebleyMk6": "Mk VI Revolver", "U_Winchester1897": "M97 Trench Gun", "U_WinchesterM1895": "Russian 1895",
    "U_WinchesterM1907": "M1907 SL",
}


def other_spelling(text: dict, weapon: str, theme: str) -> str:
    """Some skins' text ids spell the weapon differently (U_GENERALLIU for U_GeneralLiuRifle): take the closest."""
    tail = f"_BATTLEPACKS_{theme.upper()}"
    cands = {k[len("ID_P_SKIN_NAME_U_"):-len(tail)]: v for k, v in text.items()
             if k.startswith("ID_P_SKIN_NAME_U_") and k.endswith(tail)}
    best = difflib.get_close_matches(weapon[2:].upper(), list(cands), n=1, cutoff=0.6)
    return " ".join(cands[best[0]].split()) if best else ""


def _words(x: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", x).replace("_", " ").title()


def extra(name: str, text: dict) -> dict | None:
    """Vehicle, horse, event and promotional skins: a partial row, or None if `name` isn't one."""
    def t(key):
        return " ".join(text.get("ID_P_SKIN_NAME_" + key, "").split())
    if name in HORSES:
        return {"kind": "horse", "weapon": "U_Horse", "weapon_name": "Horse", "skin_name": HORSES[name] + " coat",
                "theme": "horse", "rarity": "legendary"}
    if name in PREORDER:
        return {"kind": "vehicle", "weapon": "U_Paint", "weapon_name": "Vehicles", "skin_name": PREORDER[name],
                "theme": "promo", "rarity": "legendary"}
    if name.startswith("U_DICECamo_"):
        v = name[len("U_DICECamo_"):]
        return {"kind": "vehicle", "weapon": name, "weapon_name": DICE[v], "skin_name": t("DICE") or "DICE",
                "theme": "dice", "rarity": "legendary"}
    if "_Battlefest_" in name or any(x in name for x in PROMO):
        weapon = name.split("_Battlefest_")[0] if "_Battlefest_" in name else name.split("_Battlepacks_")[0]
        skin = t(name.upper())
        if not skin:   # U_CEIRIGOTTI_BATTLEFEST_SKIN for U_CeiRigottiM1895_Battlefest_Skin
            ids = {k[len("ID_P_SKIN_NAME_"):]: v for k, v in text.items() if "BATTLEFEST" in k}
            best = difflib.get_close_matches(name.upper(), list(ids), n=1, cutoff=0.6)
            skin = ids[best[0]] if best else _words(name.split("_", 2)[-1])
        return {"kind": "weapon", "weapon": weapon, "weapon_name": WEAPONS[weapon], "skin_name": skin,
                "theme": "event" if "_Battlefest_" in name else "promo", "rarity": "legendary"}
    group = next((g for g in VEHICLES if name.startswith(g + "_")), None)
    if group is None:
        return None
    vehicle, prefix = VEHICLES[group]
    tail = name[len(group) + 1:]
    if tail.startswith("RedBarron_"):        # the Red Baron livery on another fighter
        vehicle, tail = VEHICLES["U_Scout_Paint_" + tail.split("_", 1)[1]][0], "RedBarron"
    numbered = tail.isdigit()
    key = tail if numbered else VEHICLE_IDS.get(tail, tail.upper())
    skin = t(f"{prefix}_{key}") or (f"Livery {int(tail)}" if numbered else _words(tail))
    return {"kind": "vehicle", "weapon": group, "weapon_name": vehicle, "skin_name": skin, "theme": "vehicle",
            "rarity": "distinguished" if numbered else "legendary"}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    text = {r["id"]: r["text"] for r in csv.DictReader(open(argv[1], encoding="utf-8"))}
    rows, unnamed = [], []
    for r in csv.DictReader(open(CATALOGUE, encoding="utf-8")):
        name = r["name"]
        more = extra(name, text)
        if more:
            rows.append(dict({"index": r["index"], "guid": r["guid"], "name": name}, **more))
            continue
        if "_Battlepacks_" not in name:
            continue
        weapon, theme = name.split("_Battlepacks_")
        m = re.search(r"_T(\d)S\d+$", name)
        rarity = RARITY[m.group(1)] if m else "legendary" if "_Unique_" in name else None
        if rarity is None or weapon not in WEAPONS:
            raise SystemExit(f"unexpected skin {name}")
        skin = " ".join(text.get(f"ID_P_SKIN_NAME_{name.upper()}", "").split()) or other_spelling(text, weapon, theme)
        if not skin:
            unnamed.append(name)
            v = re.search(r"(?:S|_V)(\d+)$", name)
            skin = f"{theme.split('_')[0].title()} {rarity.title()} {v.group(1) if v else 1}"
        rows.append({"index": r["index"], "guid": r["guid"], "name": name, "weapon": weapon,
                     "weapon_name": WEAPONS[weapon], "skin_name": skin.replace("\u2020", "\u2013"), "theme": theme.split("_")[0].lower(),
                     "rarity": rarity, "kind": "weapon"})
    rows.sort(key=lambda x: int(x["index"]))
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["index", "guid", "name", "kind", "weapon", "weapon_name", "skin_name",
                                          "theme", "rarity"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    count = {k: sum(x["rarity"] == k for x in rows) for k in RARITY.values()}
    kinds = {k: sum(x["kind"] == k for x in rows) for k in ("weapon", "vehicle", "horse")}
    print(f"{len(rows)} skins written to {OUT.name}: {count}, {kinds}; without a game name: {unnamed}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
