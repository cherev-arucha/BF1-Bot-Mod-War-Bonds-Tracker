"""Battlepacks and Scrap: skins and melee weapons, earned the way Battlefield 1 handed them out online.

Offline there are no Battlepacks: EA's servers ran them. War Bonds keeps them instead, close to the original:
- A Standard Battlepack for every rank-up (counted from your rank, so ranks reached before this existed count too),
  and a progress bar like the original's (2017 on): the score of each round you play to the end fills it, and every
  SCORE_PER_PACK points give a Standard Battlepack, the rest carrying over (from when the bar started; no backdating).
  Score, not XP: the same for wins and losses and for Operations multipliers, as the player chose.
- Opening a pack gives one random skin. The rarity is drawn first (ODDS), then a skin of that rarity: weapon skins
  for any weapon, as in the original (a skin for a weapon you don't have yet works once you get the weapon), and in
  Enhanced and Superior packs also vehicle and horse skins.
- 1 pack in PIECE_CHANCE also holds a melee weapon puzzle piece; PIECES_NEEDED pieces of one weapon give the weapon.
- A skin you already have becomes Scrap straight away. You can also scrap a skin you have (SCRAP_VALUE), and spend
  Scrap on Standard, Enhanced or Superior Battlepacks (PACK_PRICE).
- Skins and melee weapons you have are delivered like purchases (warbonds/delivery.py switches their unlock flags on in game).

The skin list is data/battlepack_skins.csv (tools/make_battlepack_skins.py). Your packs, Scrap and skins are kept in
data/battlepacks.json. The window (opening, buying, scrapping) and the background delivery (end-of-round packs)
both change that file, so every change is made under a lock file. Nothing here writes to the game's files.

usage (from the app folder):  python -m warbonds.battlepacks     (shows your packs, Scrap and skins)
"""
from __future__ import annotations

import csv
import json
import msvcrt
import os
import secrets
import sqlite3
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import bank

DATA = bank.APP_DIR / "data"
SKINS_FILE = DATA / "battlepack_skins.csv"
STATE_FILE = DATA / "battlepacks.json"
LOCK_FILE = DATA / ".battlepacks.lock"

RARITIES = ("special", "distinguished", "legendary")
PACKS = ("standard", "enhanced", "superior")
# Chance of each rarity (special, distinguished, legendary) per pack. Standard is the player's choice; EA never
# published its rates. Enhanced and Superior packs could only be bought with Scrap and gave better odds.
ODDS = {"standard": (60, 30, 10), "enhanced": (30, 50, 20), "superior": (0, 60, 40)}
# Scrap from scrapping a skin, and the Scrap price of each pack (Battlefield 1's values, from 2016-2018 guides).
SCRAP_VALUE = {"special": 30, "distinguished": 90, "legendary": 270}
PACK_PRICE = {"standard": 200, "enhanced": 450, "superior": 900}
# Melee weapons built from Battlepack puzzle pieces in the original (community sources; see docs/findings.md).
MELEE = {"U_Kukri": "Kukri", "U_SpikedClubBarbedWire": "Barbed Wire Bat", "U_RussianAxe": "Russian Axe",
         "U_Prybar": "Prybar"}
PIECE_CHANCE = 5          # 1 pack in this many also holds a puzzle piece
PIECES_NEEDED = 5
SCORE_PER_PACK = 20_000   # round score for one Standard Battlepack (rounds played to the end)
HISTORY_KEEP = 60

_rng = secrets.SystemRandom()


class BattlepackError(Exception):
    pass


# --- files ----------------------------------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_skins_cache: tuple | None = None


def load_skins() -> dict[int, dict]:
    """Flag index -> skin row; read once per change of the file."""
    global _skins_cache
    m = SKINS_FILE.stat().st_mtime
    if _skins_cache is None or _skins_cache[0] != m:
        with open(SKINS_FILE, encoding="utf-8", newline="") as f:
            rows = {int(r["index"]): r for r in csv.DictReader(f)}
        for r in rows.values():
            r["index"] = int(r["index"])
        _skins_cache = (m, rows)
    return _skins_cache[1]


_melee_cache: dict | None = None


def load_melee() -> dict[str, dict]:
    """Melee unlock name -> {index, guid, name, owned_by_game} from the game's unlock list."""
    global _melee_cache
    if _melee_cache is None:
        out = {}
        with open(DATA / "unlock_catalogue.csv", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["name"] in MELEE:
                    out[r["name"]] = {"index": int(r["index"]), "guid": r["guid"], "name": MELEE[r["name"]],
                                      "owned_by_game": r["owned"] == "1"}
        _melee_cache = out
    return _melee_cache


def _read() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


@contextmanager
def _locked():
    """One change at a time across the window and the background delivery."""
    DATA.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "a+b") as f:
        f.seek(0)
        for _ in range(200):
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.025)
        else:
            raise BattlepackError("Battlepacks are busy; try again.")
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def _last_round_row(db: Path) -> int:
    c = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
    try:
        return c.execute("select coalesce(max(rowid), 0) from rounds").fetchone()[0]
    finally:
        c.close()


def _player(data: dict, identity: str, db: Path) -> dict:
    """This player's record; made on first use, with end-of-round packs counted from now on."""
    players = data.setdefault("players", {})
    if identity not in players:
        players[identity] = {"started": _now(), "round_mark": _last_round_row(db), "recent_rounds": [],
                             "round_packs": 0, "round_points": 0, "bought": {}, "opened": {}, "scrap": 0, "skins": {}, "history": []}
    return players[identity]


def _note(p: dict, event: dict) -> None:
    p["history"] = ([dict(event, time=_now())] + p.get("history", []))[:HISTORY_KEEP]


def rank_packs(rank: int) -> int:
    return max(0, rank - bank.START_RANK)


def available(p: dict, rank: int) -> dict[str, int]:
    out = {k: p.get("bought", {}).get(k, 0) - p.get("opened", {}).get(k, 0) for k in PACKS}
    out["standard"] += rank_packs(rank) + p.get("round_packs", 0)
    return out


def owned_unlocks(identity: str) -> dict[int, str]:
    """Flag index -> GUID of the skins and melee weapons this player has from Battlepacks, for delivery."""
    p = _read().get("players", {}).get(identity)
    if not p:
        return {}
    skins = load_skins()
    out = {int(i): skins[int(i)]["guid"] for i in p.get("skins", {}) if int(i) in skins}
    melee = load_melee()
    for name in p.get("melee", {}):
        if name in melee:
            out[melee[name]["index"]] = melee[name]["guid"]
    return out


# --- end-of-round packs ---------------------------------------------------------------------------------------

def _map_name(level: str) -> str:
    name = (level or "").rsplit("/", 1)[-1]
    return name[3:] if name.startswith("MP_") else name or "a map"


def sync(db: Path | None = None, say=None) -> int:
    """Add the score of each round finished since the last check to the progress bar. Returns packs earned."""
    db = db or bank.default_db_path()
    identity = bank.read_profile(db).identity
    with _locked():
        data = _read()
        new = identity not in data.get("players", {})
        p = _player(data, identity, db)
        c = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
        try:
            rows = c.execute("select rowid, id, level, score from rounds where rowid > ? and identity = ? and completed = 1 "
                             "and participated = 1 order by rowid", (p["round_mark"], identity)).fetchall()
        finally:
            c.close()
        earned = 0
        recent = p.setdefault("recent_rounds", [])
        for _, rid, level, score in rows:
            key = rid.split(":")[0].rsplit("-", 2)[0]   # <session>-<round>: the same round can be saved more than once
            if key in recent:
                continue
            recent.append(key)
            score = max(0, int(score or 0))
            p["round_points"] = p.get("round_points", 0) + score
            got = p["round_points"] // SCORE_PER_PACK
            p["round_points"] -= got * SCORE_PER_PACK
            if got:
                earned += got
                p["round_packs"] = p.get("round_packs", 0) + got
                _note(p, {"kind": "drop", "pack": "standard", "count": got, "score": score, "map": _map_name(level)})
                if say:
                    say(f"Round score {score:,}: " + ("a Battlepack earned." if got == 1 else f"{got} Battlepacks earned."))
        p["recent_rounds"] = recent[-40:]
        # Move the mark only past rounds counted: the mod writes a round's last record first and marks it finished
        # later, so a newer but unfinished record must be read again next time.
        if new or rows:
            if rows:
                p["round_mark"] = max(p["round_mark"], rows[-1][0])
            _write(data)
        return earned


class Watcher:
    """For the background delivery: checks for finished rounds when the save changes (a file time check a second)."""

    def __init__(self, say=print):
        self.say, self.mtime = say, None

    def tick(self) -> None:
        try:
            db = bank.default_db_path()
            m = db.stat().st_mtime
            if m != self.mtime:
                self.mtime = m
                sync(db, self.say)
        except (OSError, sqlite3.Error, LookupError, ValueError, BattlepackError):
            pass


# --- opening, buying, scrapping -------------------------------------------------------------------------------

def _draw(pack: str, skins: dict[int, dict]) -> dict:
    """Rarity first, then a skin of that rarity; Standard packs hold weapon skins only."""
    rarity = _rng.choices(RARITIES, weights=ODDS[pack])[0]
    return _rng.choice([s for s in skins.values() if s["rarity"] == rarity
                        and (pack != "standard" or s.get("kind", "weapon") == "weapon")])


def _piece(p: dict) -> dict | None:
    """Maybe a melee puzzle piece, for a weapon you don't have yet; the last piece gives you the weapon."""
    if _rng.randrange(PIECE_CHANCE):
        return None
    melee = load_melee()
    open_sets = [k for k in MELEE if k in melee and not melee[k]["owned_by_game"] and k not in p.get("melee", {})]
    if not open_sets:
        return None
    k = _rng.choice(open_sets)
    pieces = p.setdefault("pieces", {})
    pieces[k] = pieces.get(k, 0) + 1
    done = pieces[k] >= PIECES_NEEDED
    if done:
        p.setdefault("melee", {})[k] = _now()
    return {"melee": MELEE[k], "pieces": min(pieces[k], PIECES_NEEDED), "needed": PIECES_NEEDED, "complete": done}


def open_packs(pack: str, count: int = 1, db: Path | None = None) -> list[dict]:
    """Open up to `count` packs of this kind; returns what each gave."""
    if pack not in PACKS:
        raise BattlepackError(f"Unknown Battlepack {pack!r}.")
    db = db or bank.default_db_path()
    prof = bank.read_profile(db)
    skins = load_skins()
    with _locked():
        data = _read()
        p = _player(data, prof.identity, db)
        n = min(max(1, int(count)), available(p, prof.rank)[pack])
        if n <= 0:
            raise BattlepackError(f"You have no {pack.title()} Battlepacks to open.")
        out = []
        for _ in range(n):
            s = _draw(pack, skins)
            dup = str(s["index"]) in p["skins"]
            gain = SCRAP_VALUE[s["rarity"]] if dup else 0
            if dup:
                p["scrap"] = p.get("scrap", 0) + gain
            else:
                p["skins"][str(s["index"])] = {"time": _now(), "pack": pack}
            p.setdefault("opened", {})[pack] = p.get("opened", {}).get(pack, 0) + 1
            r = {"index": s["index"], "skin": s["skin_name"], "weapon": s["weapon_name"], "rarity": s["rarity"],
                 "kind": s.get("kind", "weapon"), "pack": pack, "duplicate": dup, "scrap": gain}
            piece = _piece(p)
            if piece:
                r["piece"] = piece
            _note(p, dict(r, kind="open"))
            out.append(r)
        _write(data)
        return out


def buy_pack(pack: str, db: Path | None = None) -> dict:
    if pack not in PACKS:
        raise BattlepackError(f"Unknown Battlepack {pack!r}.")
    db = db or bank.default_db_path()
    identity = bank.read_profile(db).identity
    with _locked():
        data = _read()
        p = _player(data, identity, db)
        price = PACK_PRICE[pack]
        if p.get("scrap", 0) < price:
            raise BattlepackError(f"A {pack.title()} Battlepack costs {price} Scrap; you have {p.get('scrap', 0)}.")
        p["scrap"] -= price
        p.setdefault("bought", {})[pack] = p.get("bought", {}).get(pack, 0) + 1
        _note(p, {"kind": "buy", "pack": pack, "scrap": -price})
        _write(data)
        return {"pack": pack, "price": price, "scrap": p["scrap"]}


def scrap_skin(index: int, db: Path | None = None) -> dict:
    db = db or bank.default_db_path()
    identity = bank.read_profile(db).identity
    skins = load_skins()
    with _locked():
        data = _read()
        p = _player(data, identity, db)
        if str(index) not in p["skins"] or index not in skins:
            raise BattlepackError("You don't have that skin.")
        s = skins[index]
        gain = SCRAP_VALUE[s["rarity"]]
        del p["skins"][str(index)]
        p["scrap"] = p.get("scrap", 0) + gain
        _note(p, {"kind": "scrap", "index": index, "skin": s["skin_name"], "weapon": s["weapon_name"],
                  "rarity": s["rarity"], "scrap": gain})
        _write(data)
        return {"skin": s["skin_name"], "weapon": s["weapon_name"], "scrap": gain, "total": p["scrap"]}


# --- for the window -------------------------------------------------------------------------------------------

def _weapons_owned(identity: str) -> tuple[set[str], set[str]]:
    """Weapons (skin families) you have any variant of, from the game's unlock list, purchases and rewards; and the
    weapons whose unlock isn't in the list at all, which can't be checked."""
    from . import delivery   # here, not at the top: delivery imports this module
    fams = sorted({s["weapon"] for s in load_skins().values()}, key=len, reverse=True)
    mine = set(delivery.load_wanted(identity, skins=False))
    have, seen = set(), set()
    with open(DATA / "unlock_catalogue.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            n = r["name"]
            if "_Battlepacks_" in n:
                continue
            fam = next((x for x in fams if n == x or n.startswith(x + "_Wep_")), None)
            if fam:
                seen.add(fam)
                if r["owned"] == "1" or int(r["index"]) in mine:
                    have.add(fam)
    return have, set(fams) - seen


def summary(db: Path | None = None) -> dict:
    db = db or bank.default_db_path()
    prof = bank.read_profile(db)
    skins = load_skins()
    data = _read()
    p = data.get("players", {}).get(prof.identity)
    if p is None:
        p = {"skins": {}, "scrap": 0, "history": [], "round_packs": 0, "round_points": 0}
    have, unknown = _weapons_owned(prof.identity)
    mine = []
    for i, info in p.get("skins", {}).items():
        s = skins.get(int(i))
        if s:
            kind = s.get("kind", "weapon")
            mine.append({"index": s["index"], "skin": s["skin_name"], "weapon": s["weapon_name"],
                         "rarity": s["rarity"], "theme": s["theme"], "kind": kind, "scrap": SCRAP_VALUE[s["rarity"]],
                         "weapon_owned": kind != "weapon" or s["weapon"] in have or s["weapon"] in unknown,
                         "time": info.get("time")})
    total = {r: sum(s["rarity"] == r for s in skins.values()) for r in RARITIES}
    got = {r: sum(m["rarity"] == r for m in mine) for r in RARITIES}
    return {
        "started": p.get("started"),
        "packs": available(p, prof.rank),
        "from_ranks": rank_packs(prof.rank), "from_rounds": p.get("round_packs", 0),
        "scrap": p.get("scrap", 0),
        "prices": PACK_PRICE, "odds": ODDS, "scrap_value": SCRAP_VALUE,
        "round_points": p.get("round_points", 0), "score_per_pack": SCORE_PER_PACK,
        "skins": sorted(mine, key=lambda m: (-RARITIES.index(m["rarity"]), m["weapon"], m["skin"])),
        "collected": got, "total": total,
        "melee": [{"name": MELEE[k], "pieces": min(p.get("pieces", {}).get(k, 0), PIECES_NEEDED),
                   "needed": PIECES_NEEDED, "owned": k in p.get("melee", {}) or v["owned_by_game"],
                   "from_game": v["owned_by_game"] and k not in p.get("melee", {})}
                  for k, v in load_melee().items()],
        "piece_chance": PIECE_CHANCE,
        "history": p.get("history", [])[:20],
    }


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    try:
        sync()
        s = summary()
    except (OSError, sqlite3.Error, LookupError, ValueError, BattlepackError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print("Battlepacks: " + ", ".join(f"{n} {k}" for k, n in s["packs"].items()) +
          f"  (from rank-ups {s['from_ranks']}, from rounds {s['from_rounds']})")
    print(f"Scrap: {s['scrap']}")
    print(f"Skins: {len(s['skins'])} of {sum(s['total'].values())}")
    for m in s["melee"]:
        print(f"  melee {m['name']}: " + ("yours" if m["owned"] else f"{m['pieces']}/{m['needed']} pieces"))
    for m in s["skins"]:
        print(f"  {m['rarity']:<13} {m['weapon']:<22} {m['skin']}" + ("" if m["weapon_owned"] else "  (weapon not owned)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
