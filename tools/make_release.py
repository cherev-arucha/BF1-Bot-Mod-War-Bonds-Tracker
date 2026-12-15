"""Build a player release zip: dist/WarBonds-<date>.zip.

Includes only what players need: the app code, the store data, the launcher and the guides. Leaves out the research
tools, this machine's purchases and settings, and caches. The unlock catalogue's "owned" column (a snapshot of one
player's menu) is reset to 0.

usage (from the app folder):  python tools/make_release.py
"""
from __future__ import annotations

import csv
import io
import sys
import time
import zipfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
TOP = "WarBonds"
FILES = [
    "War Bonds.bat",
    "PLAYER GUIDE.md",
    "README.md",
    "data/store_items.csv",
    "data/store_names.csv",
    "data/store_data.csv",
    "data/assignment_goals.json",
    "data/battlepack_skins.csv",
    "docs/findings.md",
    "docs/class_rank_research.md",
]
NEVER = {"data/purchases.json", "data/settings.json", "data/delivery_status.json", "data/delivery.log",
         "data/assignments.json", "data/assignment_rewards.json", "data/assignments_undo.jsonl",
         "data/battlepacks.json", "data/.battlepacks.lock"}


def catalogue_without_ownership() -> bytes:
    with open(APP / "data" / "unlock_catalogue.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    for r in rows:
        r["owned"] = "0"
        w.writerow(r)
    return out.getvalue().encode("utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    dist = APP / "dist"
    dist.mkdir(exist_ok=True)
    target = dist / f"WarBonds-{time.strftime('%Y%m%d')}.zip"
    names = []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for py in sorted((APP / "warbonds").glob("*.py")) + sorted((APP / "warbonds" / "ui").glob("*.html")):
            rel = py.relative_to(APP).as_posix()
            names.append(rel)
            z.write(py, f"{TOP}/{rel}")
        for rel in FILES:
            assert rel not in NEVER
            z.write(APP / rel, f"{TOP}/{rel}")
            names.append(rel)
        z.writestr(f"{TOP}/data/unlock_catalogue.csv", catalogue_without_ownership())
        names.append("data/unlock_catalogue.csv (owned reset)")
    print(f"wrote {target} ({target.stat().st_size // 1024} KB):")
    for n in names:
        print("  " + n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
