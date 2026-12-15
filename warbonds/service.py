"""Background delivery: keeps your purchases on for one game session, with no window of its own.

The War Bonds window starts it when it opens. It then runs delivery.watch() on its own, so the window can be
closed, and it ends by itself:
  - after the game closes (once it has seen the game running), or
  - if the game is not running and the War Bonds window has been closed (nothing to wait for).
It also counts the expansion assignments the game doesn't count offline (warbonds/assignments.py): finished ones
are switched on like purchases, and their progress is written to the save when the game closes. And it rolls for
a Battlepack at the end of each round played to the end (warbonds/battlepacks.py).
Nothing starts with Windows. Only one delivery runs at a time (the same lock as the old window and the terminal
watcher).

It reports to two files in data/ so the window can show what it is doing:
    delivery_status.json   current state, rewritten on every change and every HEARTBEAT seconds
    delivery.log           recent activity (trimmed to the last LOG_KEEP lines)

usage (from the app folder):  pythonw -m warbonds.service
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import assignments, bank, battlepacks, delivery

DATA = bank.APP_DIR / "data"
STATUS_FILE = DATA / "delivery_status.json"
LOG_FILE = DATA / "delivery.log"
LOG_KEEP = 400
HEARTBEAT = 15.0           # rewrite the status file at least this often, so readers can tell it is alive
IDLE_INTERVAL = 3.0        # seconds between checks while the game is not running
WINDOW_GRACE = 30.0        # with no game and no window, wait this long before ending (a window may be reopening)
STOP_EVENT = "Local\\WarBondsDeliveryStop"
WINDOW_MUTEX = "Local\\WarBondsWindow"   # held by the War Bonds window (warbonds/web.py)

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateEventW.restype = wt.HANDLE
_k32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
_k32.OpenEventW.restype = wt.HANDLE
_k32.OpenEventW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
_k32.OpenMutexW.restype = wt.HANDLE
_k32.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
_k32.SetEvent.argtypes = [wt.HANDLE]
_k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
_k32.CloseHandle.argtypes = [wt.HANDLE]
EVENT_MODIFY_STATE, SYNCHRONIZE = 0x0002, 0x00100000
CREATE_NO_WINDOW, DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP = 0x08000000, 0x00000008, 0x00000200


# --- what the status means, for players --------------------------------------------------------------------

def describe(status: str, lists: int) -> tuple[str, str]:
    """(light, text) for a watcher status. light: ok | wait | paused."""
    if status == "ok":
        if max(0, lists - 1) >= 2:
            return "ok", "Your items are ready to use in this match."
        return "wait", "Getting your items ready for this match…"
    if status == "game not running":
        return "wait", "Waiting for Battlefield 1 to start."
    if status == "no purchases":
        return "wait", "Nothing to deliver yet: buy something in the shop."
    s = status.replace("waiting: ", "")
    if "verified version" in s:
        return "paused", ("Paused: this version of Battlefield 1 or the bot mod is not supported yet, so War Bonds "
                          "leaves the game alone.")
    if "not found" in s:
        return "paused", "Paused: " + s
    if "no live player" in s or "player gone" in status:
        return "wait", "Waiting for the game to finish loading…"
    return "wait", s[:1].upper() + s[1:]


# --- files ----------------------------------------------------------------------------------------------------

def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".status-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


class Log:
    def __init__(self, path: Path = LOG_FILE):
        self.path = path
        self.lock = threading.Lock()
        self.lines: list[str] = []
        try:
            self.lines = path.read_text(encoding="utf-8").splitlines()[-LOG_KEEP:]
        except OSError:
            pass

    def say(self, line: str) -> None:
        if not line.startswith(tuple("0123456789")):
            line = time.strftime("%H:%M:%S ") + line
        with self.lock:
            try:  # the window adds lines too (Battlepacks): start from the file, not this copy
                self.lines = self.path.read_text(encoding="utf-8").splitlines()[-LOG_KEEP:]
            except OSError:
                pass
            self.lines = (self.lines + [line.strip()])[-LOG_KEEP:]
            try:
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass


def read_status() -> dict:
    """What delivery is doing, for the window. running is checked live (the watcher's lock)."""
    running = delivery.is_running()
    try:
        st = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if not running:
        return {"running": False, "light": "off", "lists": 0,
                "text": "Off. Your items are only in the game while delivery is on."}
    if st.get("pid") and time.time() - st.get("updated", 0) > HEARTBEAT * 3:
        st = {"light": "wait", "text": "Running."}
    if not st:  # the lock is held but there is no status: the old window or a terminal is delivering
        st = {"light": "wait", "text": "On, run by the old War Bonds window or a terminal (status shown there)."}
    st["running"] = True
    return st


def read_log(n: int = 60) -> list[str]:
    try:
        return LOG_FILE.read_text(encoding="utf-8").splitlines()[-n:]
    except OSError:
        return []


# --- start / stop ---------------------------------------------------------------------------------------------

def pythonw() -> str:
    """pythonw.exe to run the service with no console window: the one beside this interpreter, else on PATH."""
    for cand in (str(Path(sys.executable).with_name("pythonw.exe")), shutil.which("pythonw")):
        if cand and Path(cand).exists():
            return cand
    raise FileNotFoundError("pythonw.exe not found; reinstall Python with 'Add python.exe to PATH'")


def start_background() -> None:
    if delivery.is_running():
        return
    subprocess.Popen([pythonw(), "-m", "warbonds.service"], cwd=str(bank.APP_DIR), close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW)


def stop_background() -> bool:
    """Ask the background delivery to stop. False if it is not running as the service (e.g. a terminal)."""
    h = _k32.OpenEventW(EVENT_MODIFY_STATE, False, STOP_EVENT)
    if not h:
        return False
    _k32.SetEvent(h)
    _k32.CloseHandle(h)
    return True


def window_open() -> bool:
    h = _k32.OpenMutexW(SYNCHRONIZE, False, WINDOW_MUTEX)
    if h:
        _k32.CloseHandle(h)
        return True
    return False


# --- the service itself ---------------------------------------------------------------------------------------

def run() -> int:
    log = Log()
    stop = threading.Event()
    ev = _k32.CreateEventW(None, True, False, STOP_EVENT)
    state = {"key": None, "written": 0.0, "game_seen": False, "alone_since": None}
    started = time.time()
    tracker = assignments.Tracker(say=log.say)   # expansion assignments: counted after each round (cheap)
    packs = battlepacks.Watcher(say=log.say)     # a chance of a Battlepack after each round (same save check)

    def on_status(status: str, lists: int) -> None:
        now = time.time()
        if ev and _k32.WaitForSingleObject(ev, 0) == 0:
            stop.set()
        tracker.tick(status != "game not running")
        packs.tick()
        # one game session: end after the game closes, or when there is no game and no window to wait for
        if status != "game not running":
            state["game_seen"], state["alone_since"] = True, None
        elif state["game_seen"]:
            log.say("Battlefield 1 closed; delivery finished for this session.")
            stop.set()
        elif window_open():
            state["alone_since"] = None
        else:
            state["alone_since"] = state["alone_since"] or now
            if now - state["alone_since"] >= WINDOW_GRACE:
                log.say("War Bonds window closed before the game started; delivery stopped.")
                stop.set()
        light, text = describe(status, lists)
        key = (light, text)
        if key != state["key"] or now - state["written"] >= HEARTBEAT:
            state["key"], state["written"] = key, now
            _write_json(STATUS_FILE, {"pid": os.getpid(), "started": started, "updated": now,
                                      "light": light, "text": text, "lists": lists})

    try:
        delivery.watch(say=log.say, stop=stop, on_status=on_status, idle_interval=IDLE_INTERVAL)
    except delivery.AlreadyRunning:
        return 0
    except Exception as e:  # no console to show it: leave it in the log for the window
        log.say(f"Delivery stopped by an error: {e!r}")
        return 1
    finally:
        if ev:
            _k32.CloseHandle(ev)
        if state["written"]:  # only this run's own status file (not a running service's, if this one bowed out)
            try:
                STATUS_FILE.unlink()
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(run())
