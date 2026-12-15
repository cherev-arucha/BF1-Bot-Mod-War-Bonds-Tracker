"""Delivery: make purchased items owned in the running game (memory only, never on disk).

How it works (addresses and layouts in docs/findings.md):
1. Your current player object comes from the mod's runtime log (`human_native_client_binding player=...`)
   and must have player vtable rva 0x2b02a40 and 2767 flags. Its own flag list sits at player+0x1cf8.
2. Each purchase's flag index is checked against the game's live GUID -> index map.
3. The two server copies of your list (present during a match) are found by searching the game's heap for
   flag-list holders (vtable rva 0x29d2a28, 2767 flags) identical to your list apart from purchased flags.
   Lists that differ in anything else (e.g. bots' lists) are left alone. The 2 MB heap blocks where copies
   were last found are searched first; the whole heap only if that fails.
4. With --apply / --watch, each purchased flag that is off is switched on: one 32-bit word, re-checked just
   before the write and read back after.

The game rebuilds your lists for each new player object (menu, match load, new round), so use --watch while
playing: it polls the mod's log every second, fixes your own list at once, then the server copies.
Restarting the game restores real ownership.

usage (from the app folder):
    python -m warbonds.delivery            # dry run: show what would change
    python -m warbonds.delivery --apply    # switch purchased flags on, once
    python -m warbonds.delivery --watch    # keep your purchases on while you play
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import sqlite3
import struct
import sys
import threading
import time
import uuid
from pathlib import Path

from . import bank, battlepacks, paths

PROCESS = "BF1OFFLINE.exe"
PLAYER_VTABLE_RVA = 0x2B02A40
FLAGLIST_VTABLE_RVA = 0x29D2A28
LOOKUP_GLOBAL_RVA = 0x392A3F8
FLAG_COUNT = 2767
NWORDS = (FLAG_COUNT + 31) // 32
PLAYER_HOLDER = 0x1CF8      # player + 0x1cf8 = the player's own flag-list holder
HOLDER_WORDS_PTR = 0x08     # holder + 0x08 -> words
HOLDER_COUNT = 0x14         # holder + 0x14 = flag count
BLOCK_SIZE = 0x200000       # server copies have always been found in 2 MB heap blocks
BINDING_RE = re.compile(r"human_native_client_binding player=(?:0x)?([0-9a-fA-F]+) vtable=(?:0x)?2b02a40")

PROCESS_QUERY_INFORMATION, PROCESS_VM_READ, PROCESS_VM_WRITE, PROCESS_VM_OPERATION = 0x0400, 0x0010, 0x0020, 0x0008
MEM_COMMIT, MEM_PRIVATE = 0x1000, 0x20000


class DeliveryError(Exception):
    pass


class _MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", wt.DWORD),
                ("PartitionId", wt.WORD), ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD),
                ("Protect", wt.DWORD), ("Type", wt.DWORD)]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_psapi = ctypes.WinDLL("psapi", use_last_error=True)
_k32.OpenProcess.restype = wt.HANDLE
_k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(_MBI), ctypes.c_size_t]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


_th = ctypes.WinDLL("kernel32", use_last_error=True)
_th.CreateToolhelp32Snapshot.restype = wt.HANDLE
_th.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_th.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_th.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
_th.CloseHandle.argtypes = [wt.HANDLE]
TH32CS_SNAPPROCESS = 0x2
INVALID_HANDLE = wt.HANDLE(-1).value


def find_pid(name: str = PROCESS) -> int | None:
    """Find the game's process id with a process snapshot (no child process, so no console window flashes
    and the game never loses focus)."""
    snap = _th.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE:
        return None
    try:
        e = _PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = _th.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == name.lower():
                return int(e.th32ProcessID)
            ok = _th.Process32NextW(snap, ctypes.byref(e))
        return None
    finally:
        _th.CloseHandle(snap)


class Game:
    def __init__(self, pid: int, write: bool):
        access = PROCESS_QUERY_INFORMATION | PROCESS_VM_READ
        if write:
            access |= PROCESS_VM_WRITE | PROCESS_VM_OPERATION
        self.pid = pid
        self.h = _k32.OpenProcess(access, False, pid)
        if not self.h:
            raise DeliveryError(f"cannot open the game process ({ctypes.get_last_error()})")
        mods = (wt.HMODULE * 1)(); need = wt.DWORD()
        _psapi.EnumProcessModulesEx(self.h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
        self.base = mods[0]

    def close(self):
        _k32.CloseHandle(self.h)

    def read(self, addr: int, n: int) -> bytes:
        buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
        if not _k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) or got.value != n:
            raise DeliveryError(f"read failed at {addr:#x}")
        return buf.raw

    def q(self, addr: int) -> int:
        return struct.unpack("<Q", self.read(addr, 8))[0]

    def i32(self, addr: int) -> int:
        return struct.unpack("<i", self.read(addr, 4))[0]

    def words(self, ptr: int) -> tuple:
        return struct.unpack(f"<{NWORDS}I", self.read(ptr, NWORDS * 4))

    def write_u32(self, addr: int, value: int):
        wrote = ctypes.c_size_t()
        if not _k32.WriteProcessMemory(self.h, ctypes.c_void_p(addr), struct.pack("<I", value), 4, ctypes.byref(wrote)) \
                or wrote.value != 4:
            raise DeliveryError(f"write failed at {addr:#x} ({ctypes.get_last_error()})")

    def _query(self, addr: int):
        mbi = _MBI()
        if not _k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            return None
        return mbi

    @staticmethod
    def _heap(mbi) -> bool:
        return (mbi.State == MEM_COMMIT and mbi.Type == MEM_PRIVATE and not (mbi.Protect & 0x101)
                and bool(mbi.Protect & 0x44))  # PAGE_READWRITE / PAGE_EXECUTE_READWRITE

    def heap_regions(self):
        addr = 0
        while addr < 0x7FFFFFFFFFFF:
            mbi = self._query(addr)
            if mbi is None:
                return
            b, s = mbi.BaseAddress or 0, mbi.RegionSize
            if self._heap(mbi):
                yield b, s
            addr = b + s

    def region_of(self, addr: int):
        """The whole heap region containing addr, as (start, size). A query at addr itself only
        reports from addr's page onward, so walk from the allocation's start instead."""
        mbi = self._query(addr)
        if mbi is None or not self._heap(mbi):
            return None
        a = mbi.AllocationBase or 0
        while a <= addr:
            m = self._query(a)
            if m is None:
                return None
            b, s = m.BaseAddress or 0, m.RegionSize
            if b <= addr < b + s:
                return (b, s) if self._heap(m) else None
            a = b + s
        return None

    def find_qword(self, value: int, regions=None):
        """All 8-aligned addresses holding `value`, in the given regions or the whole heap."""
        needle = struct.pack("<Q", value)
        chunk_size = 1 << 24
        for b, s in (regions if regions is not None else self.heap_regions()):
            for off in range(0, s, chunk_size):
                n = min(chunk_size, s - off)
                buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
                if not _k32.ReadProcessMemory(self.h, ctypes.c_void_p(b + off), buf, n, ctypes.byref(got)):
                    continue
                data = buf.raw[:got.value]
                i = data.find(needle)
                while i >= 0:
                    if (b + off + i) % 8 == 0:
                        yield b + off + i
                    i = data.find(needle, i + 1)

    def live_map(self) -> dict[int, str]:
        """The game's GUID -> flag index tree, returned as index -> GUID."""
        m = self.q(self.base + LOOKUP_GLOBAL_RVA) - 0x248
        header, node, stack, out, guard = m + 0x10, self.q(m + 0x20), [], {}, 0
        while (stack or (node and node != header)) and guard < 100000:
            guard += 1
            while node and node != header:
                stack.append(node); node = self.q(node)
            node = stack.pop()
            out[self.i32(node + 0x30)] = str(uuid.UUID(bytes_le=self.read(node + 0x20, 16)))
            node = self.q(node + 8)
        return out


def reports_dir(game_dir: Path | None = None) -> Path:
    return (game_dir or paths.game_dir()) / "reports"


class LogTail:
    """Reads only the new part of the mod's runtime log on each poll."""

    def __init__(self, pid: int, game_dir: Path | None = None):
        self.path = reports_dir(game_dir) / f"runtime_{pid}.log"
        self.offset = 0
        self.latest: int | None = None

    CHUNK = 8 << 20   # the log grows past 100 MB per session: read it in pieces, never whole

    def poll(self) -> int | None:
        """Returns the latest logged player address (or None if none yet)."""
        try:
            with open(self.path, "rb") as f:
                while True:
                    f.seek(self.offset)
                    data = f.read(self.CHUNK)
                    cut = data.rfind(b"\n") + 1  # only complete lines
                    if cut == 0:
                        break
                    self.offset += cut
                    if b"human_native_client_binding" in data:
                        for m in BINDING_RE.finditer(data[:cut].decode("utf-8", "replace")):
                            self.latest = int(m.group(1), 16)
                    if len(data) < self.CHUNK:
                        break
        except FileNotFoundError:
            pass
        return self.latest


# Rewards earned through tools/assignments.py (expansion assignments the game never awards offline). Delivered like
# purchases; they cost no bonds and never appear in the shop's purchase list.
REWARDS_FILE = bank.APP_DIR / "data" / "assignment_rewards.json"


def load_rewards() -> list[dict]:
    try:
        return json.loads(REWARDS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def load_wanted(identity: str, skins: bool = True) -> dict[int, str]:
    """Flag index -> GUID for this player: purchases, earned assignment rewards, Battlepack skins and melee weapons."""
    wanted = {int(p["index"]): p["guid"] for p in bank.load_purchases() if p.get("identity") == identity}
    for r in load_rewards():
        if r.get("identity") == identity:
            wanted.setdefault(int(r["index"]), r["guid"])
    if skins:
        try:
            for i, guid in battlepacks.owned_unlocks(identity).items():
                wanted.setdefault(i, guid)
        except OSError:
            pass
    return wanted


def bit_of(words: tuple, idx: int) -> bool:
    return bool(words[idx >> 5] >> (idx & 31) & 1)


def mask_out(words: tuple, indexes) -> tuple:
    w = list(words)
    for i in indexes:
        w[i >> 5] &= ~(1 << (i & 31))
    return tuple(w)


class Deliverer:
    def __init__(self, apply: bool, say=print):
        self.apply, self.say = apply, say
        self.game: Game | None = None
        self.log: LogTail | None = None
        self.player: int | None = None
        self.lists: list[int] = []         # holders of your lists (own + server copies)
        self.hot_regions: set = set()      # heap blocks where server copies were last found
        self.wanted: dict[int, str] = {}
        self.verified: set = set()         # flag indexes checked against the live map
        self._identity: tuple | None = None    # (database mtime, identity): re-read only when the database changes
        self._wanted_key: tuple | None = None  # (identity, purchases, rewards and Battlepacks file times)

    # --- setup -------------------------------------------------------------------------------
    def attach(self) -> bool:
        pid = find_pid()
        if pid is None:
            self.detach()
            return False
        if self.game is None or self.game.pid != pid:
            self.detach()
            exe = paths.process_exe(pid)
            if exe is None:
                raise DeliveryError("cannot read the game's location")
            if self.apply:
                # never open the game for writing unless its files are the verified build
                ok, msg = paths.check_build(exe.parent)
                if not ok:
                    raise DeliveryError(msg)
            self.game = Game(pid, write=self.apply)
            self.log = LogTail(pid, exe.parent)
        return True

    def detach(self):
        if self.game:
            self.game.close()
        self.game, self.log, self.player, self.lists = None, None, None, []

    @staticmethod
    def _mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except FileNotFoundError:
            return 0.0

    def load_purchases(self):
        # called every second in game: re-read the database and purchases only when they change
        db = bank.default_db_path()
        db_m = self._mtime(db)
        if self._identity is None or self._identity[0] != db_m:
            self._identity = (db_m, bank.read_profile(db).identity)
        key = (self._identity[1], self._mtime(bank.PURCHASES_FILE), self._mtime(REWARDS_FILE),
               self._mtime(battlepacks.STATE_FILE))
        if key != self._wanted_key:
            self.wanted, self._wanted_key = load_wanted(key[0]), key
        new = set(self.wanted) - self.verified
        if new:
            live = self.game.live_map()
            for idx in new:
                if live.get(idx) != self.wanted[idx]:
                    raise DeliveryError(f"flag {idx} maps to {live.get(idx)} in the game, "
                                        f"expected {self.wanted[idx]}; nothing changed")
            self.verified |= new

    # --- lists -------------------------------------------------------------------------------
    def valid_player(self, p: int) -> bool:
        try:
            g = self.game
            return (g.q(p) - g.base == PLAYER_VTABLE_RVA
                    and g.q(p + PLAYER_HOLDER) - g.base == FLAGLIST_VTABLE_RVA
                    and g.i32(p + PLAYER_HOLDER + HOLDER_COUNT) == FLAG_COUNT)
        except DeliveryError:
            return False

    def holder_words(self, holder: int):
        g = self.game
        if g.q(holder) - g.base != FLAGLIST_VTABLE_RVA or g.i32(holder + HOLDER_COUNT) != FLAG_COUNT:
            return None
        wp = g.q(holder + HOLDER_WORDS_PTR)
        return wp, g.words(wp)

    def reference(self):
        own = self.holder_words(self.player + PLAYER_HOLDER)
        if own is None:
            raise DeliveryError("player list vanished")
        return mask_out(own[1], self.wanted)

    def find_copies(self, regions=None) -> list[int]:
        ref, own, found = self.reference(), self.player + PLAYER_HOLDER, []
        for holder in self.game.find_qword(self.game.base + FLAGLIST_VTABLE_RVA, regions):
            if holder == own:
                continue
            try:
                hw = self.holder_words(holder)
            except DeliveryError:
                continue
            if hw and mask_out(hw[1], self.wanted) == ref:
                found.append(holder)
        return found

    def search_server_copies(self, full_if_needed: bool = True, quiet: bool = False):
        """Find the server copies: known blocks first, then all 2 MB heap blocks (where every copy has been
        found so far; ~1 s), then the whole heap (~20 s) only if still missing."""
        t = time.time()
        regions = [r for r in self.hot_regions if self.game.region_of(r[0]) == r]
        copies = self.find_copies(regions) if regions else []
        where = "known blocks"
        if len(copies) < 2 and full_if_needed:
            copies, where = self.find_copies([r for r in self.game.heap_regions() if r[1] == BLOCK_SIZE]), "2 MB blocks"
            if len(copies) < 2:
                copies, where = self.find_copies(), "whole heap"
        for c in copies:
            r = self.game.region_of(c)
            if r:
                self.hot_regions.add(r)
        self.lists = [self.player + PLAYER_HOLDER] + copies
        if not quiet:
            self.say(f"  server copies: {len(copies)} (searched {where}, {time.time() - t:.1f} s)")

    # --- switching ---------------------------------------------------------------------------
    def fix(self, holder: int) -> tuple[int, int]:
        """Returns (purchased flags on, switched now) for one list; writes only with apply."""
        hw = self.holder_words(holder)
        if hw is None:
            return -1, 0
        wp, words = hw
        on, switched = 0, 0
        for idx in sorted(self.wanted):
            if bit_of(words, idx):
                on += 1
                continue
            if not self.apply:
                continue
            addr = wp + (idx >> 5) * 4
            # re-check just before writing: same holder type, same words, flag still off
            if self.game.q(holder) - self.game.base != FLAGLIST_VTABLE_RVA or self.game.q(holder + HOLDER_WORDS_PTR) != wp:
                raise DeliveryError(f"list {wp:#x} changed before writing; stopped")
            before = struct.unpack("<I", self.game.read(addr, 4))[0]
            bit = 1 << (idx & 31)
            if not before & bit:
                self.game.write_u32(addr, before | bit)
                now = struct.unpack("<I", self.game.read(addr, 4))[0]
                if not now & bit or (now & ~bit) != (before & ~bit):
                    raise DeliveryError(f"read-back mismatch at {addr:#x}; stopped")
                switched += 1
            on += 1
        return on, switched

    def fix_all(self) -> int:
        total = 0
        for holder in list(self.lists):
            on, sw = self.fix(holder)
            if on < 0:
                self.lists.remove(holder)
                continue
            total += sw
            if not self.apply and on < len(self.wanted):
                self.say(f"  list at {holder:#x}: {on}/{len(self.wanted)} on; would switch on the rest")
        return total

    # --- entry points --------------------------------------------------------------------------
    def once(self):
        if not self.attach():
            raise DeliveryError("the game is not running")
        self.load_purchases()
        if not self.wanted:
            self.say("No purchases to deliver.")
            return
        p = self.log.poll()
        if p is None or not self.valid_player(p):
            raise DeliveryError("no live player in the mod's log yet (wait for the menu to load, then retry)")
        self.player = p
        self.say(f"Player object {p:#x}")
        self.search_server_copies()
        n = self.fix_all()
        self.say(f"Switched on: {n} flag(s)." if self.apply else "Dry run: nothing changed. Add --apply to switch on.")

    def tick(self):
        if not self.attach():
            return "game not running"
        self.load_purchases()
        if not self.wanted:
            return "no purchases"
        p = self.log.poll()
        if p is not None and p != self.player and self.valid_player(p):
            self.player = p
            self.lists = [p + PLAYER_HOLDER]
            n = self.fix_all()  # own list first: the item shows in menus within a second
            self.say(time.strftime("%H:%M:%S") + f" new player {p:#x}: own list, switched on {n}")
            self.search_server_copies()
            n = self.fix_all()
            self.say(time.strftime("%H:%M:%S") + f"   server copies done, switched on {n}")
        elif self.player is not None:
            if not self.valid_player(self.player):
                self.player, self.lists = None, []
                return "player gone; waiting for the next one in the log"
            n = self.fix_all()
            if n:
                self.say(time.strftime("%H:%M:%S") + f" re-applied {n} flag(s) the game had reset")
        return "ok"


class AlreadyRunning(DeliveryError):
    pass


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = wt.HANDLE
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.OpenMutexW.restype = wt.HANDLE
_k32.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
ERROR_ALREADY_EXISTS = 183
MUTEX_NAME = "Local\\WarBondsDeliveryWatcher"
SYNCHRONIZE = 0x00100000


def is_running() -> bool:
    """True if a delivery watcher (background service, window or terminal) is running."""
    h = _k32.OpenMutexW(SYNCHRONIZE, False, MUTEX_NAME)
    if h:
        _k32.CloseHandle(h)
        return True
    return False


def single_instance():
    """Only one watcher may run at a time (terminal or app). Returns a handle to close when done."""
    h = _k32.CreateMutexW(None, False, MUTEX_NAME)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        _k32.CloseHandle(h)
        raise AlreadyRunning("another delivery watcher is already running (close it first)")
    return h


def watch(interval: float = 1.0, rescan_every: float = 60.0, retry_after=(15.0, 45.0),
          say=print, stop: threading.Event | None = None, on_status=None, idle_interval: float = 1.0):
    """Keep purchases on until stop is set (or Ctrl+C). say() gets log lines; on_status() gets the current
    state: "game not running", "no purchases", "ok", "player gone; ...", "waiting: ...".
    idle_interval: seconds between checks while the game is not running (the background service uses more)."""
    stop = stop or threading.Event()
    mutex = single_instance()
    say("Keeping your purchases on while you play." + ("" if on_status else " Ctrl+C to stop."))
    d = Deliverer(apply=True, say=say)
    last_status, last_rescan, player_seen, seen_at, retries = None, time.time(), None, 0.0, []
    try:
        while not stop.is_set():
            try:
                status = d.tick()
                if d.player != player_seen:
                    player_seen, seen_at = d.player, time.time()
                    retries = list(retry_after) if d.player and len(d.lists) < 3 else []
                if status == "ok" and d.player:
                    full = bool(retries) and time.time() - seen_at >= retries[0] and len(d.lists) < 3
                    # server copies may appear after the player (match still loading): retry the whole heap
                    # twice; otherwise only re-check the known heap blocks once a minute
                    if full or time.time() - last_rescan > rescan_every:
                        if full:
                            retries.pop(0)
                        last_rescan = time.time()
                        before = len(d.lists)
                        d.search_server_copies(full_if_needed=full, quiet=not full)
                        if len(d.lists) != before:
                            n = d.fix_all()
                            say(time.strftime("%H:%M:%S") + f" lists changed ({before} -> {len(d.lists)}), switched on {n}")
            except (DeliveryError, OSError, sqlite3.Error) as e:
                status = f"waiting: {e}"
            if on_status:
                on_status(status, len(d.lists))
            if status not in ("ok", last_status):
                say(time.strftime("%H:%M:%S") + " " + status)
            last_status = status
            stop.wait(idle_interval if status == "game not running" else interval)
    finally:
        d.detach()
        _k32.CloseHandle(mutex)
        say("Delivery stopped.")


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser(prog="python -m warbonds.delivery")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="switch purchased flags on (once)")
    g.add_argument("--watch", action="store_true", help="keep purchases on while the game runs")
    a = ap.parse_args(argv[1:])
    try:
        if a.watch:
            watch()
        else:
            t = time.time()
            Deliverer(apply=a.apply).once()
            print(f"({time.time() - t:.0f} s)")
        return 0
    except KeyboardInterrupt:
        return 0
    except (DeliveryError, FileNotFoundError, LookupError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
