"""Switch ONE flag in a flag list identified by its holder slot (the pointer field).
Guards: the qword before the slot must be the flag-list type (vtable rva), the count at slot+0xc must match,
and every word must equal the reference player's list except the target flag. Writes one 32-bit word, reads back.
usage: python -I setflag_list.py <process.exe> <slot_hex> <list_vtable_rva_hex> <bit_count> <ref_player_hex> <index> <on|off>
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct
proc, slot, lvt, cnt_expect, refp, idx, mode = (sys.argv[1].lower(), int(sys.argv[2], 16), int(sys.argv[3], 16),
                                                int(sys.argv[4]), int(sys.argv[5], 16), int(sys.argv[6]), sys.argv[7])
k32 = ctypes.WinDLL('kernel32', use_last_error=True); psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010 | 0x0020 | 0x0008, False, pid)
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3); base = mods[0]
def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    if not k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)): sys.exit(f'read failed {addr:#x}')
    return buf.raw
q = lambda a: struct.unpack('<Q', read(a, 8))[0]

if q(slot - 8) - base != lvt: sys.exit('ABORT: not a flag-list object')
wp = q(slot); cnt = struct.unpack('<i', read(slot + 0xc, 4))[0]
if cnt != cnt_expect: sys.exit(f'ABORT: count {cnt}')
n = (cnt + 31) // 32
words = struct.unpack(f'<{n}I', read(wp, n * 4))
rwp = q(refp + 0x1d00); ref = struct.unpack(f'<{n}I', read(rwp, n * 4))
bit = 1 << (idx & 31); wi = idx >> 5
mismatch = sum(bin((a ^ b) & (~bit if i == wi else 0xffffffff)).count('1') for i, (a, b) in enumerate(zip(words, ref)))
if mismatch: sys.exit(f'ABORT: list differs from your player list in {mismatch} other flag(s)')
addr = wp + wi * 4; before = words[wi]
new = (before | bit) if mode == 'on' else (before & ~bit)
print(f'list at {wp:#x}: flag {idx} was {"ON" if before & bit else "off"}')
if new != before:
    wrote = ctypes.c_size_t()
    if not k32.WriteProcessMemory(h, ctypes.c_void_p(addr), struct.pack('<I', new), 4, ctypes.byref(wrote)): sys.exit('write failed')
    now = struct.unpack('<I', read(addr, 4))[0]
    print(f'read back: flag is {"ON" if now & bit else "off"}; rest of word unchanged: {(now & ~bit) == (before & ~bit)}')
