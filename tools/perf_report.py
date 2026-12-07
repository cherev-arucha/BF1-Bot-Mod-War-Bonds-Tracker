"""Match performance report from the BF1 BOT mod's own runtime log.

The mod writes two timing lines every second: "performance" (server frames, bot AI time, worst single module call)
and "server_tick_rate" (how many seconds of game time were simulated). The server runs a fixed 60 Hz clock and does
not catch up, so a second with fewer than 60 frames is a second of slow motion. This report shows how often that
happened, per map, so settings can be compared between sessions. It only reads the log.

usage (from the app folder):
  python tools/perf_report.py                  newest session, per map
  python tools/perf_report.py --sessions 5     one line per session, newest 5
  python tools/perf_report.py <runtime_N.log>  a specific log
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))

LINE = re.compile(r"ms=(\d+) thread=\w+ (performance|server_tick_rate|offline_config_loaded|local_round_report) ")
FIELD = re.compile(r"(\w+)=([-\d.]+)")
WORD = re.compile(r"(\w+)=(\S+)")
IN_MATCH_AI_MS = 0.5          # the mod's bot AI only runs in a match; menus and loading show ~0
BETWEEN = "countdowns, scoreboards"   # seconds just before a round starts or after it ends
UNFINISHED = "round not finished"     # a round with no end report (game closed mid-round)
EDGE_MS = 180_000
BUCKETS = (("58+", 58), ("50-57", 50), ("40-49", 40), ("under 40", 0))


def reports_dir() -> Path:
    from warbonds import paths
    return paths.game_dir() / "reports"


def runtime_logs(folder: Path) -> list[Path]:
    return sorted(folder.glob("runtime_*.log"), key=lambda p: p.stat().st_mtime, reverse=True)


def short_level(level: str) -> str:
    return level.rsplit("/", 1)[-1].removeprefix("MP_") if level else "?"


class Session:
    def __init__(self, log: Path):
        self.log = log
        self.config: dict[str, str] = {}
        self.seconds: list[dict] = []        # in-match seconds: ms, frames, speed, ai_ms, worst_ms, map
        self.rounds: list[tuple[float, float, str]] = []   # (start ms, end ms, "Map Mode") from round reports

    def read(self) -> "Session":
        perf: dict[str, tuple[str, dict]] = {}
        with open(self.log, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = LINE.match(line)
                if not m:
                    continue
                ms, kind = m.group(1), m.group(2)
                if kind == "offline_config_loaded":
                    self.config = dict(WORD.findall(line))
                    continue
                if kind == "local_round_report":
                    # The game names a map only as its round ends, so rounds are placed from this report's
                    # end time and duration.
                    w = dict(WORD.findall(line))
                    end = float(ms)
                    start = end - float(w.get("duration", 0)) * 1000 - 2000
                    name = f"{short_level(w.get('level', ''))} {w.get('mode', '').rstrip('0123456789')}".strip()
                    self.rounds.append((start, end + 2000, name))
                    continue
                d = dict(FIELD.findall(line))
                other = perf.pop(ms, None)            # the two lines share a timestamp, in either order
                if other is None:
                    perf = {ms: (kind, d)}            # keep only the latest unpaired line
                    continue
                if other[0] == kind:
                    perf = {ms: (kind, d)}
                    continue
                p, d = (d, other[1]) if kind == "performance" else (other[1], d)
                if float(p.get("simulation_ms", 0)) < IN_MATCH_AI_MS:
                    continue
                self.seconds.append({
                    "ms": float(ms),
                    "frames": float(p["frames"]),
                    "speed": float(d.get("simulated_seconds", 1.0)),
                    "ai_ms": float(p["simulation_ms"]),
                    "worst_ms": float(p.get("max_module_ms", 0)),
                })
        for r in self.seconds:
            r["map"] = next((name for a, b, name in self.rounds if a <= r["ms"] <= b), None) or (
                BETWEEN if any(a - EDGE_MS <= r["ms"] <= b + EDGE_MS for a, b, _ in self.rounds) else UNFINISHED)
        return self

    def started(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(self.log.stat().st_ctime))


def pct(values: list[float], q: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(len(v) * q))] if v else 0.0


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    return {
        "minutes": n / 60,
        "speed": sum(r["speed"] for r in rows) / n,
        "full": sum(r["frames"] >= 58 for r in rows) / n,
        "fps": pct([r["frames"] for r in rows], 0.5),
        "fps_low": pct([r["frames"] for r in rows], 0.1),
        "ai": pct([r["ai_ms"] for r in rows], 0.5),
        "worst": pct([r["worst_ms"] for r in rows], 0.5),
    }


HEAD = f"{'':24} {'min':>5} {'speed':>6} {'at 60':>6} {'fps':>4} {'low':>4} {'AI ms':>6} {'hitch':>6}"


def row(label: str, s: dict) -> str:
    return (f"{label[:24]:24} {s['minutes']:5.1f} {s['speed']:5.2f}x {s['full']:6.0%} {s['fps']:4.0f} "
            f"{s['fps_low']:4.0f} {s['ai']:6.1f} {s['worst']:6.1f}")


LEGEND = ("speed: game time per real second (1.00x = normal).  at 60: share of seconds the server kept 60 frames.\n"
          "fps: median server frames per second; low: the worst 10%.  AI ms: bot AI time per second (median).\n"
          "hitch: longest single mod step in a second, median (over 16.7 ms drops a frame).")


def session_settings(s: Session) -> str:
    c = s.config
    return f"bots={c.get('bots', '?')}" if c else "bots=?"


def report_one(s: Session) -> None:
    print(f"{s.log.name}  started {s.started()}  {session_settings(s)}")
    if not s.seconds:
        print("  no match time in this log (menus only, or the match had not started)")
        return
    print(HEAD)
    maps: dict[str, list[dict]] = {}
    for r in s.seconds:
        maps.setdefault(r["map"], []).append(r)
    for name, rows in maps.items():
        print(row(name, summary(rows)))
    if len(maps) > 1:
        print(row("all maps", summary(s.seconds)))
    print("\nseconds by server frame rate:")
    for label, low in BUCKETS:
        hi = {"58+": 999, "50-57": 58, "40-49": 50, "under 40": 40}[label]
        rows = [r for r in s.seconds if low <= r["frames"] < hi]
        if rows:
            share = len(rows) / len(s.seconds)
            speed = sum(r["speed"] for r in rows) / len(rows)
            print(f"  {label:9} {share:5.0%} of match time, game speed {speed:4.2f}x")
    print("\n" + LEGEND)


def report_many(sessions: list[Session]) -> None:
    print(HEAD.replace(" " * 24, f"{'session':24}", 1) + "  bots   maps")
    for s in sessions:
        label = f"{s.started()} {s.log.stem.removeprefix('runtime_')}"
        if s.seconds:
            maps = ", ".join(dict.fromkeys(r["map"].split()[0] for r in s.seconds
                                           if r["map"] not in (BETWEEN, UNFINISHED)))
            print(row(label, summary(s.seconds)) + f"  {session_settings(s)}  {maps}")
        else:
            print(f"{label:24} {'(no match time)':>42}  {session_settings(s)}")
    print("\n" + LEGEND)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Match performance from the mod's runtime log (read-only).")
    ap.add_argument("log", nargs="?", type=Path, help="a runtime_N.log (default: the newest)")
    ap.add_argument("--sessions", type=int, metavar="N", help="compare the newest N sessions, one line each")
    a = ap.parse_args()
    if a.log:
        report_one(Session(a.log).read())
        return 0
    logs = runtime_logs(reports_dir())
    if not logs:
        print("No runtime logs found in the game's reports folder.")
        return 1
    if a.sessions:
        report_many([Session(p).read() for p in logs[: a.sessions]])
    else:
        report_one(Session(logs[0]).read())
    return 0


if __name__ == "__main__":
    sys.exit(main())
