"""Read-only: walk the game's unlock GUID -> flag-index map and save it.
Map layout from disassembly of rva 0x802b3f0: object = [base+0x392a3f8] - 0x248;
tree header at +0x10, root at +0x20; node: left +0x0, right +0x8, GUID key +0x20 (16 bytes), index +0x30 (int32).
usage: python -I walkmap.py <process.exe> <out.csv> [player_addr_hex]
If a player address is given, also records whether each flag is ON for that player.
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, uuid, csv
proc, out = sys.argv[1].lower(), sys.argv[2]
player = int(sys.argv[3], 16) if len(sys.argv) > 3 else None
k32 = ctypes.WinDLL('kernel32', use_last_error=True); psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3); base = mods[0]
def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    if not k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)):
        raise OSError(f'read failed at {addr:#x}')
    return buf.raw
q = lambda a: struct.unpack('<Q', read(a, 8))[0]

obj = q(base + 0x392a3f8)
m = obj - 0x248
header = m + 0x10
root = q(m + 0x20)
print(f'lookup obj {obj:#x}, map {m:#x}, root {root:#x}')

bits = None
if player:
    wp = q(player + 0x1d00); cnt = struct.unpack('<i', read(player + 0x1d0c, 4))[0]
    raw = read(wp, ((cnt + 31) // 32) * 4); bits = (struct.unpack(f'<{len(raw)//4}I', raw), cnt)

rows, stack, node, guard = [], [], root, 0
while (stack or (node and node != header)) and guard < 100000:
    guard += 1
    while node and node != header:
        stack.append(node); node = q(node)          # go left
    node = stack.pop()
    key = read(node + 0x20, 16); idx = struct.unpack('<i', read(node + 0x30, 4))[0]
    g = str(uuid.UUID(bytes_le=key))
    on = ''
    if bits and 0 <= idx < bits[1]:
        on = (bits[0][idx >> 5] >> (idx & 31)) & 1
    rows.append((idx, g, on))
    node = q(node + 8)                               # go right
rows.sort()
with open(out, 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['index', 'guid', 'owned']); w.writerows(rows)
idxs = [r[0] for r in rows]
print(f'{len(rows)} entries; index range {min(idxs)}..{max(idxs)}; unique indexes {len(set(idxs))}')
if bits:
    print(f'owned per this map: {sum(1 for r in rows if r[2] == 1)}')
print('first 5:', rows[:5])
k32.CloseHandle(h)
