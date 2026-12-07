"""Find the Battlefield 1 folder (the one holding BF1OFFLINE.exe, the mod and BF1Offline.db) and check that the game
and mod files are the versions every memory address in this app was verified against.

Folder search order:
1. the BF1_GAME_DIR environment variable;
2. the folder of the running BF1OFFLINE.exe;
3. the folder remembered from last time (data/settings.json);
4. every Steam library (from the registry and libraryfolders.vdf) and the usual EA app / Origin folders.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import winreg
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
SETTINGS_FILE = APP_DIR / "data" / "settings.json"
GAME_EXE = "BF1OFFLINE.exe"
SUBDIR = Path("steamapps") / "common" / "Battlefield 1"
OTHER_DIRS = [
    Path(r"C:\Program Files\EA Games\Battlefield 1"),
    Path(r"C:\Program Files (x86)\Origin Games\Battlefield 1"),
    Path(r"C:\Program Files\Origin Games\Battlefield 1"),
]

# Files every address in this app was verified against (docs/findings.md). Add a build here only after
# re-verifying all addresses for it.
KNOWN_BUILDS = [
    {
        "name": "BF1OFFLINE + BF1 BOT pre-alpha v0.3",
        "BF1OFFLINE.exe": "60D78C35B790751205597F717C1A42D6358EE564A859E28EE920F253E63B4383",
        "dinput8.dll": "4516018D57128B9F563F332DD0148BAFB064581558170DB6907C097C8C10285E",
    },
]


class GameNotFound(FileNotFoundError):
    pass


def is_game_dir(d: Path) -> bool:
    return (d / GAME_EXE).is_file() or (d / "BF1Offline.db").is_file()


# --- running game ------------------------------------------------------------------------------
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wt.HANDLE
_k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_k32.CloseHandle.argtypes = [wt.HANDLE]
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def process_exe(pid: int) -> Path | None:
    h = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return Path(buf.value)
        return None
    finally:
        _k32.CloseHandle(h)


def _running_game_dir() -> Path | None:
    from .delivery import find_pid  # local import: delivery imports bank, which imports this module
    pid = find_pid(GAME_EXE)
    exe = process_exe(pid) if pid else None
    return exe.parent if exe else None


# --- Steam -------------------------------------------------------------------------------------
def steam_libraries() -> list[Path]:
    roots = []
    for hive, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(hive, key) as k:
                roots.append(Path(winreg.QueryValueEx(k, value)[0]))
        except OSError:
            pass
    roots.append(Path(r"C:\Program Files (x86)\Steam"))
    libs = []
    for root in roots:
        libs.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        libs += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    seen, out = set(), []
    for lib in libs:
        key = str(lib).lower()
        if key not in seen:
            seen.add(key)
            out.append(lib)
    return out


# --- remembered folder -------------------------------------------------------------------------
def _load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_settings(s: dict) -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2), encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)


def setting(key: str, default=None):
    """A player setting from data/settings.json (e.g. "refunds")."""
    return _load_settings().get(key, default)


def set_setting(key: str, value) -> None:
    s = _load_settings()
    s[key] = value
    _save_settings(s)


def _remember(d: Path) -> None:
    s = _load_settings()
    if s.get("game_dir") == str(d):
        return
    s["game_dir"] = str(d)
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(s, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
    except OSError:
        pass  # remembering is only a convenience


_cached: Path | None = None


def chosen_game_dir() -> Path | None:
    """The folder the player picked in Settings, if any (it overrides automatic detection)."""
    s = _load_settings()
    return Path(s["game_dir"]) if s.get("game_dir_chosen") and s.get("game_dir") else None


def choose_game_dir(d: Path | None) -> Path | None:
    """Set the player's folder (None = go back to automatic detection). Returns the folder now in use."""
    global _cached
    s = _load_settings()
    if d is None:
        s.pop("game_dir_chosen", None)
    else:
        d = Path(d)
        if not is_game_dir(d):
            raise GameNotFound(f"{d} is not a Battlefield 1 folder: it has no {GAME_EXE} or BF1Offline.db")
        s["game_dir"], s["game_dir_chosen"] = str(d), True
    _save_settings(s)
    _cached = None
    try:
        return game_dir()
    except GameNotFound:
        return None


def game_dir() -> Path:
    """The Battlefield 1 folder. Raises GameNotFound with a hint if it cannot be found.
    Order: BF1_GAME_DIR, the folder chosen in Settings, the running game, the last folder found, then a search."""
    global _cached
    env = os.environ.get("BF1_GAME_DIR")
    if env:
        return Path(env)
    chosen = chosen_game_dir()
    if chosen:
        if is_game_dir(chosen):
            return chosen
        raise GameNotFound(f"The Battlefield 1 folder chosen in Settings ({chosen}) is no longer there. "
                           f"Choose it again in Settings, or switch back to finding it automatically.")
    running = _running_game_dir()
    if running and is_game_dir(running):
        _cached = running
        _remember(running)
        return running
    if _cached and is_game_dir(_cached):
        return _cached
    candidates = []
    saved = _load_settings().get("game_dir")
    if saved:
        candidates.append(Path(saved))
    candidates += [lib / SUBDIR for lib in steam_libraries()] + OTHER_DIRS
    for d in candidates:
        if is_game_dir(d):
            _cached = d
            _remember(d)
            return d
    raise GameNotFound("Battlefield 1 folder not found. Choose it in Settings (the folder that holds "
                       "BF1OFFLINE.exe), or start the game once with War Bonds open.")


# --- fingerprints ------------------------------------------------------------------------------
_hash_cache: dict = {}


def sha256(path: Path) -> str:
    st = path.stat()
    key = (str(path).lower(), st.st_size, st.st_mtime_ns)
    if key not in _hash_cache:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        _hash_cache[key] = h.hexdigest().upper()
    return _hash_cache[key]


def check_build(d: Path) -> tuple[bool, str]:
    """(True, build name) if the game and mod files are a verified build, else (False, what differs)."""
    found = {}
    for name in ("BF1OFFLINE.exe", "dinput8.dll"):
        p = d / name
        found[name] = sha256(p) if p.is_file() else None
    for build in KNOWN_BUILDS:
        if all(found[n] == build[n] for n in found):
            return True, build["name"]
    changed = [n for n in found if found[n] not in {b[n] for b in KNOWN_BUILDS}]
    missing = [n for n in changed if found[n] is None]
    if missing:
        return False, f"{', '.join(missing)} not found in {d}"
    return False, (f"{' and '.join(changed)} differ from the verified version (game or mod updated?); "
                   f"delivery stays off until the memory addresses are re-checked for this version")
