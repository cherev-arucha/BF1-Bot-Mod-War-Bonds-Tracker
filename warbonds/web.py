"""War Bonds window: the shop and delivery controls as a page in an Edge app window.

A small web server on 127.0.0.1 (only this PC can reach it) serves warbonds/ui/index.html and a JSON API; Edge shows
it as a standalone window with no tabs or address bar. Edge's engine (WebView2) ships with Windows 11, so nothing
needs installing. Without Edge, the page opens in the default browser instead.

Delivery does not run in this window: it is the background service (warbonds/service.py). The window starts it
when it opens (and again if it ends while the window is open, e.g. between game sessions); once the window is
closed it carries on until the game closes. Stop in the window turns it off until Start is pressed.

Security: the server only listens on 127.0.0.1, accepts only Host 127.0.0.1:<port>, and every API call must carry
a random token that only the window's address holds (in the #fragment, which browsers never send to servers).

usage (from the app folder):  pythonw -m warbonds.web            (War Bonds.bat does this)
                              python -m warbonds.web --browser   (use the default browser, keep the console)
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import assignments, bank, battlepacks, delivery, paths, service, shop

UI = Path(__file__).resolve().parent / "ui" / "index.html"
WINDOW_FILE = service.DATA / ".window.json"     # port and token of the open window, for a second launch
WINDOW_MUTEX = service.WINDOW_MUTEX
RESTART_EVERY = 15.0  # seconds between attempts to start delivery while the window is open
IDLE_EXIT = 20.0      # seconds without the page polling (after its window closed) before the server exits
EDGE_PROFILE = Path(os.environ.get("LOCALAPPDATA", str(bank.APP_DIR / "data"))) / "WarBonds" / "edge"
CREATE_NO_WINDOW = 0x08000000

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = wt.HANDLE
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
_k32.CloseHandle.argtypes = [wt.HANDLE]
ERROR_ALREADY_EXISTS = 183


# --- state for the page --------------------------------------------------------------------------------------

def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except (OSError, paths.GameNotFound):
        return 0.0


class State:
    """Builds the page's data; re-reads the database, purchases and store list only when they change."""

    def __init__(self):
        self.lock = threading.Lock()
        self.key = None
        self.cached: dict = {}
        self.akey = None
        self.acached: dict = {}
        self.bkey = None
        self.bcached: dict = {}
        self.bdb = None

    def shop_state(self) -> dict:
        try:
            db = bank.default_db_path()
        except paths.GameNotFound as e:
            return {"error": str(e)}
        key = (_mtime(db), _mtime(bank.PURCHASES_FILE), _mtime(shop.STORE_ITEMS))
        with self.lock:
            if key == self.key:
                return self.cached
            try:
                bal = bank.balance(db)
                items = shop.load_items()
            except (FileNotFoundError, sqlite3.Error, shop.ShopError, LookupError, ValueError, OSError) as e:
                return {"error": f"Could not read your profile: {e}"}
            p = bal.profile
            bought = {int(x["index"]) for x in bank.load_purchases() if x.get("identity") == p.identity}
            classes = []
            for c in bank.CLASSES:
                r, score, per = shop.class_rank(p, c), int(p.class_scores.get(c, 0)), shop.SCORE_PER_CLASS_RANK[c]
                top = r >= shop.MAX_CLASS_RANK
                classes.append({"key": c, "rank": r, "max": shop.MAX_CLASS_RANK, "score": score,
                                "from": r * per, "to": None if top else (r + 1) * per})
            rows = []
            for it in items.values():
                st = shop.status(it, p, bought, bal.available)
                kind = ("bought" if st == "bought" else "owned" if st.startswith("owned") else
                        "hidden" if st.startswith("hidden") else "available" if st == "available" else
                        "poor" if st == "not enough bonds" else "locked")
                rows.append({"index": it["index"], "name": it["display_name"], "internal": it["internal_name"],
                             "cls": it["class"] or "any", "slot": it["slot"], "price": it["price"],
                             "rank": it["class_rank"], "status": st, "kind": kind})
            self.cached = {
                "profile": {"name": p.name, "rank": p.rank, "earned": bal.earned, "spent": bal.spent,
                            "available": bal.available, "next_bonus": bank.bonds_for_rank(p.rank + 1)},
                "classes": classes,
                "items": rows,
                "gates": shop.ENFORCE_CLASS_RANK,
            }
            self.key = key
            return self.cached

    def assignments_state(self) -> dict:
        """Expansion assignment progress; re-read only when the save, starting point or rewards change."""
        try:
            db = bank.default_db_path()
        except paths.GameNotFound:
            return {"tracking": False, "list": [], "earned": []}
        key = (_mtime(db), _mtime(assignments.STATE_FILE), _mtime(assignments.REWARDS_FILE))
        with self.lock:
            if key != self.akey:
                try:
                    self.acached = assignments.summary(db)
                except (OSError, sqlite3.Error, LookupError, ValueError) as e:
                    self.acached = {"tracking": False, "list": [], "earned": [], "error": str(e)}
                self.akey = key
            return self.acached

    def battlepacks_state(self) -> dict:
        """Packs, Scrap and skins; rolls for end-of-round packs when the save changes, re-read only on a change."""
        try:
            db = bank.default_db_path()
        except paths.GameNotFound:
            return {"error": "Battlefield 1 was not found."}
        with self.lock:
            try:
                if _mtime(db) != self.bdb:
                    self.bdb = _mtime(db)
                    battlepacks.sync(db, service.Log().say)
                key = (_mtime(db), _mtime(battlepacks.STATE_FILE), _mtime(bank.PURCHASES_FILE),
                       _mtime(assignments.REWARDS_FILE))
                if key != self.bkey:
                    self.bcached, self.bkey = battlepacks.summary(db), key
            except (OSError, sqlite3.Error, LookupError, ValueError, battlepacks.BattlepackError) as e:
                return {"error": f"Could not read Battlepacks: {e}"}
            return self.bcached

    def full(self) -> dict:
        out = dict(self.shop_state())
        out["assignments"] = self.assignments_state()
        out["battlepacks"] = self.battlepacks_state()
        out["delivery"] = service.read_status()
        out["delivery"]["paused_by_you"] = DELIVERY["paused_by_you"]
        out["log"] = service.read_log(80)
        out["settings"] = settings_state()
        out["settings"]["refunds"] = shop.refunds_allowed()
        return out

    def reset(self) -> None:
        with self.lock:
            self.key = None


STATE = State()
DELIVERY = {"paused_by_you": False}   # Stop pressed in this window: do not start delivery again until Start
_build_cache: dict = {}


def settings_state() -> dict:
    chosen = paths.chosen_game_dir()
    try:
        d = paths.game_dir()
    except paths.GameNotFound as e:
        return {"game_dir": str(chosen) if chosen else "", "chosen": bool(chosen), "found": False, "note": str(e)}
    key = str(d).lower()
    if key not in _build_cache:  # hashing the game files takes a moment; once per folder per window is enough
        _build_cache[key] = paths.check_build(d)
    ok, msg = _build_cache[key]
    return {"game_dir": str(d), "chosen": bool(chosen), "found": True, "supported": ok,
            "note": f"Supported version ({msg})." if ok else msg[:1].upper() + msg[1:] + "."}


def browse_folder() -> str | None:
    """Windows folder picker (tkinter, in its own thread), on top of the War Bonds window."""
    result: list = []

    def run():
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            start = str(paths.game_dir())
        except paths.GameNotFound:
            start = os.environ.get("ProgramFiles(x86)", "C:\\")
        result.append(filedialog.askdirectory(parent=root, initialdir=start, mustexist=True,
                                              title="Choose your Battlefield 1 folder (the one with BF1OFFLINE.exe)"))
        root.destroy()

    t = threading.Thread(target=run, name="browse")
    t.start()
    t.join()
    return result[0] if result and result[0] else None


# --- HTTP -----------------------------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "WarBonds"
    token = ""
    last_seen = [time.time()]

    def log_message(self, *args):  # pythonw has no console: never write request logs
        pass

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") == f"127.0.0.1:{self.server.server_address[1]}"

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data: dict) -> None:
        self._send(code, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def _api_ok(self) -> bool:
        if not secrets.compare_digest(self.headers.get("X-WB-Token", ""), self.token):
            self._json(403, {"error": "forbidden"})
            return False
        Handler.last_seen[0] = time.time()
        return True

    def do_GET(self):
        if not self._host_ok():
            return self._send(421, b"", "text/plain")
        if self.path in ("/", "/index.html"):
            body = UI.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; "
                             "script-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/api/state":
            if self._api_ok():
                self._json(200, STATE.full())
            return
        self._send(404, b"", "text/plain")

    def do_POST(self):
        if not self._host_ok():
            return self._send(421, b"", "text/plain")
        if not self._api_ok():
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}") if n < 10000 else {}
        except ValueError:
            body = {}
        try:
            if self.path == "/api/buy":
                rec = shop.buy(int(body["index"]))
                return self._json(200, {"ok": f"Bought {rec['display_name']} for {rec['price']} War Bonds."})
            if self.path == "/api/refund":
                rec = shop.refund(int(body["index"]))
                return self._json(200, {"ok": f"Refunded {rec['display_name']} (+{rec['price']} War Bonds)."})
            if self.path == "/api/bp/open":
                got = battlepacks.open_packs(str(body["pack"]), int(body.get("count", 1)))
                return self._json(200, {"ok": "", "opened": got})
            if self.path == "/api/bp/buy":
                r = battlepacks.buy_pack(str(body["pack"]))
                return self._json(200, {"ok": f"Bought a {r['pack'].title()} Battlepack for {r['price']} Scrap."})
            if self.path == "/api/bp/scrap":
                r = battlepacks.scrap_skin(int(body["index"]))
                return self._json(200, {"ok": f"Scrapped {r['skin']} ({r['weapon']}): +{r['scrap']} Scrap."})
            if self.path == "/api/delivery/start":
                DELIVERY["paused_by_you"] = False
                service.start_background()
                return self._json(200, {"ok": "Delivery is on."})
            if self.path == "/api/delivery/stop":
                DELIVERY["paused_by_you"] = True
                if not delivery.is_running():
                    return self._json(200, {"ok": "Delivery is already off."})
                if not service.stop_background():
                    return self._json(409, {"error": "Delivery is running somewhere else (the old window or a "
                                                      "terminal); stop it there."})
                return self._json(200, {"ok": "Delivery turned off. Your items leave the game at the next round."})
            if self.path == "/api/refunds":
                on = bool(body["on"])
                paths.set_setting("refunds", on)
                return self._json(200, {"ok": "Refunds turned on." if on else "Refunds turned off."})
            if self.path == "/api/gamedir":
                d = body.get("path")
                if d == "browse":
                    d = browse_folder()
                    if not d:
                        return self._json(200, {"ok": ""})
                now = paths.choose_game_dir(Path(d) if d else None)
                _build_cache.clear()
                STATE.reset()
                if d:
                    return self._json(200, {"ok": f"Game folder set to {now}."})
                return self._json(200, {"ok": f"Found automatically: {now}." if now else
                                        "Battlefield 1 was not found automatically; choose the folder."})
        except (KeyError, TypeError, ValueError) as e:
            return self._json(400, {"error": f"Bad request: {e}"})
        except (shop.ShopError, battlepacks.BattlepackError, FileNotFoundError, LookupError, sqlite3.Error, OSError,
                subprocess.SubprocessError) as e:
            return self._json(400, {"error": str(e)})
        self._json(404, {"error": "unknown action"})


# --- window ---------------------------------------------------------------------------------------------------

def edge() -> str | None:
    cands = [shutil.which("msedge")]
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if os.environ.get(env):
            cands.append(str(Path(os.environ[env]) / "Microsoft" / "Edge" / "Application" / "msedge.exe"))
    return next((c for c in cands if c and Path(c).is_file()), None)


def open_window(url: str, browser: bool = False):
    """Opens the page; returns the Edge process (alive while its window is open) or None."""
    exe = None if browser else edge()
    if exe is None:
        webbrowser.open(url)
        return None
    EDGE_PROFILE.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={EDGE_PROFILE}", "--window-size=1240,900",
                             "--no-first-run", "--no-default-browser-check", "--disable-sync",
                             "--disable-features=Translate,msEdgeSidebarV2"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=CREATE_NO_WINDOW)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m warbonds.web")
    ap.add_argument("--browser", action="store_true", help="open in the default browser instead of an Edge window")
    a = ap.parse_args(argv[1:])

    mutex = _k32.CreateMutexW(None, False, WINDOW_MUTEX)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        # the window is already open: open another view of it rather than a second server
        try:
            w = json.loads(WINDOW_FILE.read_text(encoding="utf-8"))
            open_window(f"http://127.0.0.1:{w['port']}/#t={w['token']}", a.browser)
            return 0
        except (OSError, ValueError, KeyError):
            pass  # stale: carry on and start a fresh server

    Handler.token = secrets.token_urlsafe(24)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    port = srv.server_address[1]
    service.DATA.mkdir(parents=True, exist_ok=True)
    WINDOW_FILE.write_text(json.dumps({"port": port, "token": Handler.token, "pid": os.getpid()}), encoding="utf-8")
    threading.Thread(target=srv.serve_forever, name="http", daemon=True).start()
    url = f"http://127.0.0.1:{port}/#t={Handler.token}"
    proc = open_window(url, a.browser)
    if a.browser:
        print(f"War Bonds is open in your browser at {url}\nClose this window (or Ctrl+C) to stop it.")
    try:
        Handler.last_seen[0] = time.time()
        last_start = 0.0
        while True:
            # delivery runs whenever this window is open (unless Stop was pressed here); after the window closes
            # it carries on by itself until the game closes
            if not DELIVERY["paused_by_you"] and time.time() - last_start > RESTART_EVERY and not delivery.is_running():
                last_start = time.time()
                try:
                    service.start_background()
                except OSError:
                    pass
            time.sleep(2)
            window_open = proc is not None and proc.poll() is None
            if not window_open and time.time() - Handler.last_seen[0] > IDLE_EXIT:
                break
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        try:
            WINDOW_FILE.unlink()
        except OSError:
            pass
        _k32.CloseHandle(mutex)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
