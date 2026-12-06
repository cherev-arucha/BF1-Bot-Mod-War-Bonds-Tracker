"""Read-only: inspect a player's unlock bit list in the running game.
usage: python -I readbits.py <process.exe> <player_addr_hex> <expected_vtable_rva_hex>
Layout seen in the game's unlock check: words ptr at +0x1d00, bit count (int32) at +0x1d0c.
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct

proc, player, vt_rva = sys.argv[1].lower(), int(sys.argv[2], 16), int(sys.argv[3], 16)
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
base = mods[0]

def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

vt = struct.unpack('<Q', read(player, 8))[0]
print(f'player 0x{player:x}: vtable rva 0x{vt - base:x} (expected 0x{vt_rva:x}) -> {"MATCH" if vt - base == vt_rva else "MISMATCH"}')
hdr = read(player + 0x1d00, 0x10)
words_ptr, = struct.unpack('<Q', hdr[0:8])
a, b = struct.unpack('<ii', hdr[8:16])
print(f'+0x1d00 words ptr 0x{words_ptr:x}; +0x1d08 = {a}; +0x1d0c bit count = {b}')
if 0 < b < 1_000_000 and words_ptr:
    nwords = (b + 31) // 32
    raw = read(words_ptr, nwords * 4)
    words = struct.unpack(f'<{len(raw)//4}I', raw)
    set_bits = [i for i in range(b) if words[i >> 5] >> (i & 31) & 1]
    print(f'read {len(words)} words; {len(set_bits)} of {b} flags are ON')
    runs, start = [], None
    for i in range(b + 1):
        on = i < b and words[i >> 5] >> (i & 31) & 1
        if on and start is None: start = i
        if not on and start is not None: runs.append((start, i - 1)); start = None
    print('ON ranges (first 40):', ', '.join(f'{s}' if s == e else f'{s}-{e}' for s, e in runs[:40]))
k32.CloseHandle(h)
