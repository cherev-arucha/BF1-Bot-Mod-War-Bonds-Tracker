"""Build data/store_items.csv from the game's own War Bond store data.

Source: data/store_data.csv, extracted from game memory by research/storedata.py. Each row gives an item's
War Bond price (-1 = not sold), gating class-rank stat (kr_assault, ...; empty = any class) and required
class rank. Every item the game sells (price > 0) goes into the shop with the game's price and gate.
Ownership comes from data/unlock_catalogue.csv.

Store names come from data/store_names.csv (the game's own text, via research/storenames.py); items without one show
a readable form of the internal name.

usage (from the app folder):  python -m warbonds.catalogue_map
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
CATALOGUE = APP_DIR / "data" / "unlock_catalogue.csv"
STORE_DATA = APP_DIR / "data" / "store_data.csv"
STORE_ITEMS = APP_DIR / "data" / "store_items.csv"

# Melee weapons share the 150 price with sidearms; this list tells them apart.
MELEE = {
    "Hatchet", "KnifeTrench", "Pickaxe", "SpikedClub", "TrenchMace", "BeduinDagger", "AmericanTrenchKnife",
    "USTrenchKnife1917", "NavalCutlass", "KilijSabre", "TankerClub", "TrenchFleur", "Frenchnail",
    "BrokenBottle", "Sickle", "Ararebo", "ArditiDaggerNew",
}

# In-game store names, read from the game's own text table by research/storenames.py.
# source: "menu catalogue" = the game's menu item list names the text id; "game text, id by pattern" = the text is the
# game's, but the item -> text id link follows the game's naming pattern. Items with no name there get a readable form
# of the internal name (these are not listed in the game's menu catalogue at all).
STORE_NAMES = APP_DIR / "data" / "store_names.csv"


def load_names() -> tuple[dict, dict]:
    by_guid, by_ident = {}, {}
    if STORE_NAMES.exists():
        with open(STORE_NAMES, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                by_guid[r["guid"]] = r
                by_ident[r["identifier"]] = r
    return by_guid, by_ident


def readable(name: str) -> str:
    """'U_MP18_Wep_Trench' -> 'MP18 Trench'; 'U_GBR_MarkV_Package_AntiTank' -> 'GBR MarkV Package AntiTank'."""
    base = name[2:] if name.startswith("U_") else name
    base = base.replace("_Wep_", " ")
    return base.replace("_", " ")


def slot_for(name: str, price: int, cls: str) -> str:
    base = name[2:] if name.startswith("U_") else name
    if price == 250 or "_Package_" in base:
        return "vehicle"
    if price == 60:
        return "gadget" if cls != "any" else "grenade"
    if price == 150:
        return "melee" if base in MELEE else "sidearm"
    return "primary"


def build() -> list[dict]:
    owned = {}
    with open(CATALOGUE, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            owned[r["guid"]] = r["owned"]
    by_guid, by_ident = load_names()
    rows = []
    with open(STORE_DATA, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            price, rank = int(r["price"]), int(r["class_rank"])
            if price <= 0 or rank < 0:
                continue  # not sold for War Bonds
            idx = int(r["index"])
            cls = r["class_key"][3:] if r["class_key"].startswith("kr_") else "any"
            nm = by_guid.get(r["guid"]) or by_ident.get(r.get("identifier", ""))
            rows.append({
                "index": idx,
                "guid": r["guid"],
                "internal_name": r["name"],
                "display_name": nm["store_name"] if nm else readable(r["name"]),
                "name_source": nm["source"] if nm else "internal name",
                "class": cls,
                "slot": slot_for(r["name"], price, cls),
                "price": price,
                "class_rank": rank,
                "owned_by_game": owned.get(r["guid"], "0"),
            })
    return rows


def main() -> int:
    rows = build()
    with open(STORE_ITEMS, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    by_slot: dict[str, int] = {}
    for r in rows:
        by_slot[r["slot"]] = by_slot.get(r["slot"], 0) + 1
    by_src: dict[str, int] = {}
    for r in rows:
        by_src[r["name_source"]] = by_src.get(r["name_source"], 0) + 1
    print(f"wrote {len(rows)} items to {STORE_ITEMS.name}: {by_slot}; names: {by_src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
