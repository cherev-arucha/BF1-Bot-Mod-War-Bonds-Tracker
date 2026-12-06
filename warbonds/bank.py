"""Bank: compute the War Bond balance.

earned  = War Bonds for every overall rank-up from START_RANK to the current rank (BONDS_BY_RANK)
spent   = sum of 'price' in data/purchases.json (the price paid is stored with each purchase,
          so later price changes never alter history)
balance = earned - spent

The overall rank is the mod's `rank` stat in BF1Offline.db (native_stats, stored as float32).
The database is opened read-only; this module never writes to the game's files.

usage (from the app folder):  python -m warbonds.bank [path\\to\\BF1Offline.db]
"""
from __future__ import annotations

import json
import sqlite3
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

from . import paths

# War Bonds awarded on reaching each overall rank: (first rank, last rank, War Bonds per rank-up).
# Source: the game's own rank table (JSON in memory: number, nameSid, scoreNeeded, warBonds for ranks 0-150),
# read 2026-12-06; it matches the Battlefield Wiki table at every rank. Ranks not listed (0, 1, 71+) award nothing.
BONDS_BY_RANK = (
    (2, 6, 90), (7, 7, 100), (8, 8, 110), (9, 9, 130), (10, 19, 160), (20, 29, 210),
    (30, 39, 270), (40, 49, 330), (50, 59, 390), (60, 69, 570), (70, 70, 930),
)
START_RANK = 0  # rank-ups are counted from here

APP_DIR = Path(__file__).resolve().parent.parent
PURCHASES_FILE = APP_DIR / "data" / "purchases.json"


def default_db_path() -> Path:
    return paths.game_dir() / "BF1Offline.db"


def _stat_value(bits: int, storage: int) -> float:
    """Decode a native_stats value. storage 2 holds a float32 bit pattern."""
    if storage == 2:
        return struct.unpack("<f", struct.pack("<I", bits & 0xFFFFFFFF))[0]
    return float(bits)


CLASSES = ("assault", "medic", "support", "scout", "tanker", "pilot")


@dataclass
class Profile:
    identity: str
    name: str
    rank: int
    class_scores: dict  # class -> lifetime class score (sc_<class>)


def read_profile(db_path: Path, identity: str | None = None) -> Profile:
    """Read the player's name and overall rank, read-only."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")
    db = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)
    try:
        if identity is None:
            row = db.execute("select value from settings where key='last_account'").fetchone()
            identity = row[0] if row else None
        if identity is None:
            rows = db.execute("select identity from accounts").fetchall()
            if len(rows) != 1:
                raise LookupError(f"Expected one account, found {len(rows)}; pass an identity.")
            identity = rows[0][0]
        acc = db.execute("select name from accounts where identity=?", (identity,)).fetchone()
        if acc is None:
            raise LookupError(f"Account {identity} not found.")
        stat = db.execute(
            "select bits, storage from native_stats where identity=? and name='rank'", (identity,)
        ).fetchone()
        rank = int(round(_stat_value(*stat))) if stat else 0
        scores = {}
        for cls in CLASSES:
            s = db.execute(
                "select bits, storage from native_stats where identity=? and name=?", (identity, f"sc_{cls}")
            ).fetchone()
            scores[cls] = int(_stat_value(*s)) if s else 0
        return Profile(identity=identity, name=acc[0], rank=rank, class_scores=scores)
    finally:
        db.close()


def load_purchases(path: Path = PURCHASES_FILE) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a JSON list")
    return data


@dataclass
class Balance:
    profile: Profile
    earned: int
    spent: int

    @property
    def available(self) -> int:
        return self.earned - self.spent


def bonds_for_rank(rank: int) -> int:
    """War Bonds awarded on reaching this rank."""
    for first, last, bonds in BONDS_BY_RANK:
        if first <= rank <= last:
            return bonds
    return 0


def earned_for_rank(rank: int) -> int:
    return sum(bonds_for_rank(r) for r in range(START_RANK + 1, rank + 1))


def balance(db_path: Path | None = None, purchases_path: Path = PURCHASES_FILE) -> Balance:
    profile = read_profile(db_path or default_db_path())
    purchases = [p for p in load_purchases(purchases_path) if p.get("identity", profile.identity) == profile.identity]
    spent = sum(int(p["price"]) for p in purchases)
    return Balance(profile=profile, earned=earned_for_rank(profile.rank), spent=spent)


def main(argv: list[str]) -> int:
    db = Path(argv[1]) if len(argv) > 1 else None
    try:
        b = balance(db)
    except (FileNotFoundError, LookupError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    p = b.profile
    print(f"Player:     {p.name}")
    print(f"Rank:       {p.rank}")
    print(f"Earned:     {b.earned} War Bonds ({max(0, p.rank - START_RANK)} rank-ups)")
    print(f"Next rank:  +{bonds_for_rank(p.rank + 1)} War Bonds at rank {p.rank + 1}")
    print(f"Spent:      {b.spent}")
    print(f"Available:  {b.available}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
