"""Shop: list what can be bought, buy with War Bonds, refund.

Items come from data/store_items.csv (made by `python -m warbonds.catalogue_map`; edit prices,
names or class-rank gates there). Purchases are saved to data/purchases.json, which the bank
subtracts from your balance and the delivery part will read. Nothing here touches the game.

usage (from the app folder):
    python -m warbonds.shop list [--class assault|medic|support|scout|tanker|pilot|any] [--slot primary|sidearm|melee|gadget|grenade|vehicle] [--all]
    python -m warbonds.shop buy <index>
    python -m warbonds.shop refund <index>
    python -m warbonds.shop bought
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import bank, paths

STORE_ITEMS = bank.APP_DIR / "data" / "store_items.csv"

# Class-rank gates. Each item's gating class and required rank come from the game's own data
# (data/store_items.csv). The game's class-rank stats (kr_<class>) are not kept by the mod, so
# class rank = class score (sc_<class> in BF1Offline.db) // score per rank.
# Score per rank is from community sources (see docs/class_rank_research.md): the game client does not hold
# these figures (EA's servers applied them; see docs/findings.md section 9).
ENFORCE_CLASS_RANK = True
SCORE_PER_CLASS_RANK = {"assault": 50000, "medic": 45000, "support": 50000, "scout": 30000,
                        "tanker": 60000, "pilot": 25000}
MAX_CLASS_RANK = 10

# Items with no in-game name (name_source "internal name" in store_items.csv) are weapon variants the game's menu
# does not list; probably cut content. Hidden until tested in game: not listed (unless --hidden) and not buyable.
HIDE_UNNAMED = True


def is_hidden(item: dict) -> bool:
    return HIDE_UNNAMED and item.get("name_source") == "internal name"


class ShopError(Exception):
    pass


def class_rank(profile: bank.Profile, cls: str) -> int:
    if cls not in SCORE_PER_CLASS_RANK:
        return MAX_CLASS_RANK
    return min(MAX_CLASS_RANK, profile.class_scores.get(cls, 0) // SCORE_PER_CLASS_RANK[cls])


def load_items(path: Path = STORE_ITEMS) -> dict[int, dict]:
    if not path.is_file():
        raise ShopError(f"{path.name} not found; run: python -m warbonds.catalogue_map")
    with open(path, encoding="utf-8", newline="") as f:
        items = {}
        for r in csv.DictReader(f):
            r["index"] = int(r["index"])
            r["price"] = int(r["price"])
            r["class_rank"] = int(r["class_rank"])
            items[r["index"]] = r
    return items


def save_purchases(purchases: list[dict], path: Path = bank.PURCHASES_FILE) -> None:
    """Write atomically so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".purchases-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(purchases, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def status(item: dict, profile: bank.Profile, bought: set[int], available: int, allow_hidden: bool = False) -> str:
    """Why an item can or cannot be bought right now."""
    if item["index"] in bought:
        return "bought"
    if item["owned_by_game"] == "1":
        return "owned (game)"
    if is_hidden(item) and not allow_hidden:
        return "hidden (not in the game's menu)"
    need = item["class_rank"]
    if ENFORCE_CLASS_RANK and class_rank(profile, item["class"]) < need:
        return f"needs {str(item['class']).capitalize()} rank {need}"
    if item["price"] > available:
        return "not enough bonds"
    return "available"


def buy(index: int, db_path: Path | None = None, purchases_path: Path = bank.PURCHASES_FILE,
        items_path: Path = STORE_ITEMS, allow_hidden: bool = False) -> dict:
    items = load_items(items_path)
    if index not in items:
        raise ShopError(f"Flag {index} is not a store item.")
    item = items[index]
    bal = bank.balance(db_path, purchases_path)
    purchases = bank.load_purchases(purchases_path)
    bought = {int(p["index"]) for p in purchases if p.get("identity") == bal.profile.identity}
    st = status(item, bal.profile, bought, bal.available, allow_hidden)
    if st != "available":
        raise ShopError(f"Cannot buy {item['display_name']}: {st}.")
    record = {
        "identity": bal.profile.identity,
        "index": index,
        "guid": item["guid"],
        "name": item["internal_name"],
        "display_name": item["display_name"],
        "price": item["price"],
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    purchases.append(record)
    save_purchases(purchases, purchases_path)
    return record


def refunds_allowed() -> bool:
    """Refunds are a player setting (Settings tab), off unless turned on."""
    return bool(paths.setting("refunds", False))


def refund(index: int, db_path: Path | None = None, purchases_path: Path = bank.PURCHASES_FILE,
           allow: bool | None = None) -> dict:
    if not (refunds_allowed() if allow is None else allow):
        raise ShopError("Refunds are turned off. Turn them on in Settings to refund a purchase.")
    profile = bank.read_profile(db_path or bank.default_db_path())
    purchases = bank.load_purchases(purchases_path)
    for i, p in enumerate(purchases):
        if int(p["index"]) == index and p.get("identity") == profile.identity:
            removed = purchases.pop(i)
            save_purchases(purchases, purchases_path)
            return removed
    raise ShopError(f"Flag {index} was not bought.")


def _print_header(bal: bank.Balance) -> None:
    p = bal.profile
    ranks = ", ".join(f"{c} {class_rank(p, c)}" for c in bank.CLASSES)
    print(f"{p.name}: rank {p.rank}, {bal.available} War Bonds available (earned {bal.earned}, spent {bal.spent})")
    print(f"Class ranks: {ranks}" + ("" if ENFORCE_CLASS_RANK else " (gates off)"))


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(prog="python -m warbonds.shop")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="show store items")
    ls.add_argument("--class", dest="cls", choices=list(bank.CLASSES) + ["any"])
    ls.add_argument("--slot", choices=["primary", "sidearm", "melee", "gadget", "grenade", "vehicle"])
    ls.add_argument("--all", action="store_true", help="include items you already own or bought")
    ls.add_argument("--hidden", action="store_true", help="also show items hidden because the game's menu lacks them")
    sub.add_parser("bought", help="show your purchases")
    for name in ("buy", "refund"):
        sp = sub.add_parser(name)
        sp.add_argument("index", type=int, help="flag index from the list")
        if name == "buy":
            sp.add_argument("--allow-hidden", action="store_true",
                            help="for testing: allow buying an item hidden because the game's menu lacks it")
    ap.add_argument("--db", type=Path, help="path to BF1Offline.db")
    a = ap.parse_args(argv[1:])

    try:
        if a.cmd == "buy":
            r = buy(a.index, a.db, allow_hidden=a.allow_hidden)
            print(f"Bought {r['display_name']} for {r['price']} War Bonds.")
            _print_header(bank.balance(a.db))
            return 0
        if a.cmd == "refund":
            r = refund(a.index, a.db)
            print(f"Refunded {r['display_name']}: {r['price']} War Bonds returned.")
            _print_header(bank.balance(a.db))
            return 0

        bal = bank.balance(a.db)
        _print_header(bal)
        purchases = [p for p in bank.load_purchases() if p.get("identity") == bal.profile.identity]
        if a.cmd == "bought":
            for p in purchases:
                print(f"  {p['index']:>5}  {p['display_name']:<40} {p['price']:>4}  {p['time']}")
            if not purchases:
                print("  nothing bought yet")
            return 0

        bought = {int(p["index"]) for p in purchases}
        items = sorted(load_items().values(), key=lambda r: (r["class"], r["slot"], r["display_name"]))
        shown = 0
        for it in items:
            if a.cls and it["class"] != a.cls or a.slot and it["slot"] != a.slot:
                continue
            st = status(it, bal.profile, bought, bal.available)
            if not a.all and st in ("bought", "owned (game)"):
                continue
            if not a.hidden and st.startswith("hidden"):
                continue
            print(f"  {it['index']:>5}  {it['display_name']:<40} {it['class']:<8} {it['slot']:<8} {it['price']:>4}  {st}")
            shown += 1
        print(f"{shown} item(s)")
        return 0
    except (ShopError, FileNotFoundError, LookupError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
