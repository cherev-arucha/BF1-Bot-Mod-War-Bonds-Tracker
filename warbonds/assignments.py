"""Expansion assignments: count them offline and unlock their rewards.

Offline, the game never counts the expansion weapon assignments (They Shall Not Pass, In the Name of the Tsar,
Turning Tides, Apocalypse): during a match their counters stay where they were, even with UnlockAll=1, while the
2018 update assignments count normally (docs/findings.md). The general stats they are built on (kills with a
weapon, headshots, resupplies...) do count. So War Bonds counts them itself, from the moment tracking starts:

  - all-time goals:      general stat now - general stat when tracking started
  - in-one-round goals:  the rise since the round started, the best round kept. The mod saves your stats when
                         a map unloads and sometimes mid-round too, so rounds are told apart by the mod's own
                         round id in the save, not by save times
  - goals the save never records (spot assists, vehicle damage...): done once every other goal of that
                         assignment is done (an assignment made only of these is done straight away)

It runs inside the background delivery (warbonds/service.py), so it needs nothing but the War Bonds window:
  - after each round, newly finished assignments go into data/assignment_rewards.json and delivery switches
    their weapons on straight away, like a purchase (no bonds spent);
  - when the game closes, the assignment counters are written to BF1Offline.db so the Assignments screen shows
    your progress next time (the game keeps its own copy while it runs, so this waits for it to close).
    Counters are only ever raised; each write appends the old values to data/assignments_undo.jsonl.

Cost: one file-time check per second while playing, one small database read per round, one small write per session.

usage (from the app folder):
  python -m warbonds.assignments            progress of every assignment
  python -m warbonds.assignments write      write the counters now (game closed)
"""
from __future__ import annotations

import csv
import json
import os
import re
import sqlite3
import struct
import sys
import time
from pathlib import Path

from . import bank

DATA = bank.APP_DIR / "data"
GOALS_FILE = DATA / "assignment_goals.json"        # the game's own goals for the 55 expansion assignments
CATALOGUE = DATA / "unlock_catalogue.csv"           # unlock name -> flag index and GUID
STATE_FILE = DATA / "assignments.json"              # starting point and best rounds (this machine)
REWARDS_FILE = DATA / "assignment_rewards.json"     # earned rewards, read by delivery (this machine)
UNDO_FILE = DATA / "assignments_undo.jsonl"         # old counter values, one line per write (this machine)
SETTLE = 3.0                                         # seconds to let the game finish closing its database


def f32(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits & 0xFFFFFFFF))[0]


def bits_of(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", float(value)))[0]


def general_of(counter: str) -> str:
    """c_xp2as19_wHSFN1903__kw_rp -> c_wHSFN1903__kw_g (the stat the game keeps for everyone)."""
    return re.sub(r"_rp$", "_g", re.sub(r"^c_(?:xp\d)?as\d+_", "c_", counter))


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


class Assignments:
    def __init__(self, db: Path | None = None, say=print):
        self.db = db or bank.default_db_path()
        self.say = say
        self.goals = _read_json(GOALS_FILE, {}).get("assignments", {})
        self.counters = sorted({c for a in self.goals.values() for c, _, _ in a["goals"]})
        self.generals = sorted({general_of(c) for c in self.counters})
        self.round_generals = sorted({general_of(c) for a in self.goals.values() for c, k, _ in a["goals"] if k == "R"})
        self.state: dict | None = None

    # --- save file (only the ~170 stats these goals use) ---------------------------------------------------
    def read(self) -> tuple[str, dict[str, float]]:
        c = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        try:
            identity = bank.read_profile(self.db).identity
            names = self.counters + self.generals
            q = f"select name, bits from native_stats where identity=? and name in ({','.join('?' * len(names))})"
            return identity, {n: f32(b) for n, b in c.execute(q, [identity] + names)}
        finally:
            c.close()

    def round_key(self) -> str | None:
        """The round the save's latest round snapshot belongs to ("<session>-<round>" from the mod's round id)."""
        c = sqlite3.connect(f"{self.db.as_uri()}?mode=ro", uri=True)
        try:
            row = c.execute("select id from rounds order by rowid desc limit 1").fetchone()
        finally:
            c.close()
        return row[0].split(":")[0].rsplit("-", 2)[0] if row and row[0] else None

    def load_state(self, identity: str, stats: dict) -> dict:
        """The starting point; made the first time (only what you do from then on counts)."""
        if self.state is None or self.state.get("identity") != identity:
            s = _read_json(STATE_FILE, None)
            if not s or s.get("identity") != identity:
                s = {"identity": identity, "started": time.strftime("%Y-%m-%d %H:%M"), "applied": None,
                     "baseline": {g: stats[g] for g in self.generals if g in stats}, "rounds": {}}
                _write_json(STATE_FILE, s)
                self.say("Assignment tracking started: expansion assignments count from now on.")
            self.state = s
        return self.state

    # --- where every goal stands ---------------------------------------------------------------------------
    def plan(self, stats: dict) -> list[dict]:
        st = self.state
        rows = []
        for code, a in self.goals.items():
            mine = []
            for counter, kind, needed in a["goals"]:
                g = general_of(counter)
                r = {"code": code, "reward": a["reward"], "counter": counter, "kind": kind, "needed": needed,
                     "now": stats.get(counter, 0.0)}
                if g not in stats:
                    r["progress"] = None                       # the save never records it
                elif kind == "T":
                    r["progress"] = max(0.0, stats[g] - st["baseline"].get(g, stats[g]))
                else:
                    r["progress"] = float(st["rounds"].get(g, 0))
                mine.append(r)
            earned = all(r["progress"] >= r["needed"] for r in mine if r["progress"] is not None)
            for r in mine:
                want = (r["needed"] if earned else 0.0) if r["progress"] is None else min(r["needed"], r["progress"])
                r["target"] = max(r["now"], want)               # never lower a counter
                r["done"] = r["target"] >= r["needed"]
            rows += mine
        return rows

    def update_rewards(self, rows: list[dict], identity: str) -> list[str]:
        """Add newly finished assignments to the rewards list delivery reads. Returns their names."""
        by: dict[str, list] = {}
        for r in rows:
            by.setdefault(r["code"], []).append(r)
        have = _read_json(REWARDS_FILE, [])
        known = {(r["identity"], r["code"]) for r in have}
        todo = [c for c, rs in by.items() if all(r["done"] for r in rs) and (identity, c) not in known]
        if not todo:
            return []
        cat = {r["name"]: r for r in csv.DictReader(open(CATALOGUE, encoding="utf-8")) if r["name"]}
        new = []
        for code in todo:
            a = self.goals[code]
            row = cat.get(a["unlock"])
            if row is None:
                self.say(f"{a['reward']}: not in the unlock catalogue, so it can't be delivered")
                continue
            new.append({"identity": identity, "code": code, "reward": a["reward"], "unlock": a["unlock"],
                        "index": int(row["index"]), "guid": row["guid"], "earned": time.strftime("%Y-%m-%d %H:%M")})
        if new:
            _write_json(REWARDS_FILE, have + new)
        return [n["reward"] for n in new]

    # --- after each round, while the game runs ----------------------------------------------------------------
    def round_saved(self, start: dict, stats: dict, identity: str) -> None:
        """The mod saved your stats: count in-one-round goals (rise since the round started), unlock finished ones."""
        best, moved = self.state["rounds"], False
        for g in self.round_generals:
            d = stats.get(g, 0.0) - start.get(g, stats.get(g, 0.0))
            if d > best.get(g, 0):
                best[g], moved = d, True
        if moved:
            _write_json(STATE_FILE, self.state)
        for name in self.update_rewards(self.plan(stats), identity):
            self.say(f"Assignment complete: {name}. Switching it on now.")

    # --- with the game closed -------------------------------------------------------------------------------
    def write(self) -> int:
        """Write the counters to the save (game must be closed). Returns how many changed."""
        identity, stats = self.read()
        self.load_state(identity, stats)
        rows = self.plan(stats)
        changes = [r for r in rows if r["target"] > r["now"]]
        if changes:
            with open(UNDO_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "identity": identity,
                                    "old": {r["counter"]: r["now"] for r in changes}}) + "\n")
            c = sqlite3.connect(self.db)
            try:
                with c:
                    for r in changes:
                        n = c.execute("update native_stats set bits=? where identity=? and name=?",
                                      (bits_of(r["target"]), identity, r["counter"])).rowcount
                        if n != 1:
                            raise RuntimeError(f"{r['counter']} is not in the save; nothing was written")
            finally:
                c.close()
            self.state["applied"] = time.strftime("%Y-%m-%d %H:%M")
            _write_json(STATE_FILE, self.state)
            self.say(f"Assignment progress saved ({len(changes)} counters); the Assignments screen shows it "
                     "next time you start the game.")
        for name in self.update_rewards(rows, identity):
            self.say(f"Assignment complete: {name}. It will be on in your next game.")
        return len(changes)


class Tracker:
    """Called by the background delivery once per check with whether the game is running. Cheap: it only looks
    at the save's modified time until the save changes."""

    def __init__(self, say=print, db: Path | None = None):
        self.a = Assignments(db, say)
        self.say = say
        self.mtime = None
        self.start: dict | None = None      # stats when the current round started (or tracking began)
        self.key: str | None = None         # the round those belong to
        self.prev: dict | None = None       # stats at the save before this one
        self.was_running: bool | None = None

    def _mtime(self) -> float:
        try:
            return self.a.db.stat().st_mtime
        except OSError:
            return 0.0

    def tick(self, running: bool) -> None:
        if not self.a.goals:
            return
        try:
            if running:
                m = self._mtime()
                if self.start is None or m != self.mtime:
                    identity, stats = self.a.read()
                    key = self.a.round_key()
                    self.a.load_state(identity, stats)
                    if self.start is None:
                        self.start, self.key = stats, key     # tracking starts here (mid-round: from now)
                    elif key != self.key:
                        # A new round: it started at the previous save (the end of the last round), so its first
                        # save already holds some of its kills; they belong to this round, not the last one.
                        self.start, self.key = self.prev, key
                        self.a.round_saved(self.start, stats, identity)
                    else:
                        self.a.round_saved(self.start, stats, identity)
                    self.prev = stats
                    self.mtime = m
            elif self.was_running is not False:
                # first check with no game (War Bonds opened before playing, or the game just closed)
                if self.was_running:
                    time.sleep(SETTLE)
                self.a.write()
                self.start = self.prev = None
        except (OSError, sqlite3.Error, RuntimeError, LookupError) as e:
            if "locked" in str(e):
                return                              # the game is writing; try again on the next check
            self.say(f"Assignments: {e}")
        self.was_running = running

    def finish(self) -> None:
        """The game closed: write the counters before the background delivery ends."""
        if self.was_running:
            self.tick(False)


# --- for the War Bonds window ------------------------------------------------------------------------------
def summary(db: Path) -> dict:
    """Where every assignment stands, for the window. Read-only; empty until tracking has started."""
    if not STATE_FILE.exists():
        return {"tracking": False, "list": [], "earned": []}
    a = Assignments(db, say=lambda m: None)
    identity, stats = a.read()
    if (_read_json(STATE_FILE, {}) or {}).get("identity") != identity:
        return {"tracking": False, "list": [], "earned": []}
    a.load_state(identity, stats)
    rewards = [r for r in _read_json(REWARDS_FILE, []) if r.get("identity") == identity]
    earned = {r["code"] for r in rewards}
    owned = {r["name"] for r in csv.DictReader(open(CATALOGUE, encoding="utf-8")) if r["owned"] == "1"}
    by: dict[str, list] = {}
    for r in a.plan(stats):
        by.setdefault(r["code"], []).append(r)
    out = []
    for code, rs in by.items():
        g = a.goals[code]
        goals = [{"text": (g.get("text") or [""] * len(rs))[i] or r["counter"], "needed": r["needed"],
                  "got": min(r["needed"], r["target"]), "auto": r["progress"] is None, "round": r["kind"] == "R"}
                 for i, r in enumerate(rs)]
        out.append({"code": code, "name": g["reward"], "goals": goals, "done": code in earned or all(r["done"] for r in rs),
                    "owned_before": g["unlock"] in owned and code not in earned})
    return {"tracking": True, "started": a.state["started"], "list": out,
            "earned": [{"code": r["code"], "name": a.goals.get(r["code"], r)["reward"], "time": r["earned"]}
                       for r in rewards]}


# --- command line ---------------------------------------------------------------------------------------------
def status() -> None:
    a = Assignments()
    identity, stats = a.read()
    a.load_state(identity, stats)
    rows = a.plan(stats)
    print(f"Counting since {a.state['started']}.  Counters last saved: {a.state['applied'] or 'never'}\n")
    by: dict = {}
    for r in rows:
        by.setdefault(r["reward"], []).append(r)
    for reward, rs in sorted(by.items(), key=lambda kv: -min(1.0, max((r["progress"] or 0) / r["needed"] for r in kv[1]))):
        parts = []
        for r in rs:
            what = r["counter"].split("_", 2)[2]
            got = ("done when the rest is" if r["progress"] is None else
                   f"{min(r['progress'], r['needed']):.0f}/{r['needed']}" + (" in one round" if r["kind"] == "R" else ""))
            parts.append(f"{what}: {got}")
        print(f"{'DONE ' if all(r['done'] for r in rs) else '     '}{reward:36} {' | '.join(parts)}")


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # the app folder name may not be ASCII
    if argv[:1] == ["write"]:
        from . import delivery
        if delivery.find_pid() is not None:
            print("Battlefield 1 is running; close it first.")
            return 1
        Assignments().write()
    else:
        status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
