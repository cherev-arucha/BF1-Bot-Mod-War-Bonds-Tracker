"""Switch ONE ownership flag on or off for the local player in the running game.
Guards: player vtable must match, bit count must match, and the live unlock map must
map <index> to <expected_guid>. Changes only the single 32-bit word holding that flag,
then reads it back. Nothing is written to disk; a game restart rebuilds the flags.
usage: python -I setflag.py <process.exe> <player_hex> <vtable_rva_hex> <bit_count> <index> <expected_guid> <on|off>
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, uuid
proc, player, vt_rva, bitcount, idx, guid, mode = (sys.argv[1].lower(), int(sys.argv[2], 16), int(sys.argv[3], 16),
                                                   int(sys.argv[4]), int(sys.argv[5]), sys.argv[6].lower(), sys.argv[7])
k32 = ctypes.WinDLL('kernel32', use_last_error=True); psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
# QUERY_INFORMATION | VM_READ | VM_WRITE | VM_OPERATION
h = k32.OpenProcess(0x0400 | 0x0010 | 0x0020 | 0x0008, False, pid)
if not h:
    sys.exit(f'OpenProcess failed ({ctypes.get_last_error()})')
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3); base = mods[0]
def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    if not k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)):
        sys.exit(f'read failed at {addr:#x}')
    return buf.raw
q = lambda a: struct.unpack('<Q', read(a, 8))[0]

# guard 1: player object type
if q(player) - base != vt_rva:
    sys.exit('ABORT: player vtable mismatch')
words_ptr = q(player + 0x1d00)
count = struct.unpack('<i', read(player + 0x1d0c, 4))[0]
# guard 2: flag list size
if count != bitcount or not (0 <= idx < count):
    sys.exit(f'ABORT: bit count {count} != expected {bitcount}')
# guard 3: live unlock map maps idx -> expected guid
m = q(base + 0x392a3f8) - 0x248; header = m + 0x10; node = q(m + 0x20); found = None; stack = []
while (stack or (node and node != header)) and found is None:
    while node and node != header:
        stack.append(node); node = q(node)
    node = stack.pop()
    if struct.unpack('<i', read(node + 0x30, 4))[0] == idx:
        found = str(uuid.UUID(bytes_le=read(node + 0x20, 16)))
    node = q(node + 8)
if found != guid:
    sys.exit(f'ABORT: live map has {found} at index {idx}, expected {guid}')

addr = words_ptr + (idx >> 5) * 4
before = struct.unpack('<I', read(addr, 4))[0]
bit = 1 << (idx & 31)
after_wanted = (before | bit) if mode == 'on' else (before & ~bit)
print(f'flag {idx}: word {idx >> 5} at {addr:#x}, bit {idx & 31}; was {"ON" if before & bit else "off"}')
if after_wanted == before:
    print('no change needed')
else:
    wrote = ctypes.c_size_t()
    buf = struct.pack('<I', after_wanted)
    if not k32.WriteProcessMemory(h, ctypes.c_void_p(addr), buf, 4, ctypes.byref(wrote)) or wrote.value != 4:
        sys.exit(f'write failed ({ctypes.get_last_error()})')
    now = struct.unpack('<I', read(addr, 4))[0]
    print(f'read back: flag is {"ON" if now & bit else "off"}; other bits in word unchanged: {(now & ~bit) == (before & ~bit)}')
k32.CloseHandle(h)
