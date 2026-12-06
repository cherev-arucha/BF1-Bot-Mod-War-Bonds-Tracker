"""Read-only: walk the game's sorted unlock table (entry stride 0x50: GUID at +0x0, name ptr at +0x40)
from an anchor entry address, then join with the index map. Also looks up full asset paths where found.
usage: python -I nametable.py <process.exe> <anchor_hex> <map.csv> <out.csv>
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, uuid, csv, re
proc, anchor, mapcsv, out = sys.argv[1].lower(), int(sys.argv[2], 16), sys.argv[3], sys.argv[4]
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    return buf.raw[:got.value] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) else b''
def string_at(ptr):
    if not (0x10000 < ptr < 0x7fffffffffff): return None
    m = re.match(rb'([\x20-\x7e]{2,})\x00', read(ptr, 200))
    return m.group(1).decode() if m else None

STRIDE = 0x50
def entry(a):
    b = read(a, STRIDE)
    if len(b) < STRIDE: return None
    name = string_at(struct.unpack('<Q', b[0x40:0x48])[0])
    return (str(uuid.UUID(bytes_le=b[:16])), name) if name else None

table = {}
for direction in (-1, 1):
    a, misses = anchor, 0
    while misses < 3:
        e = entry(a)
        if e: table[e[0]] = e[1]; misses = 0
        else: misses += 1
        a += direction * STRIDE
print(f'table entries with names: {len(table)}')

rows = list(csv.DictReader(open(mapcsv)))
named = 0
with open(out, 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['index', 'guid', 'owned', 'name'])
    for r in rows:
        n = table.get(r['guid'], '')
        named += bool(n)
        w.writerow([r['index'], r['guid'], r['owned'], n])
print(f'catalogue rows: {len(rows)}; named: {named}; unnamed: {len(rows) - named}')
