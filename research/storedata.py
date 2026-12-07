"""Read-only: extract the game's own War Bond store data from the unlock record table and join it
to the flag catalogue by GUID.

Record layout (stride 0x50), confirmed 2026-12-03 against the in-game menu:
  +0x00 GUID (16 bytes)          +0x10 identifier (u32; same as the menu item JSON "identifier")
  +0x18 required class rank (int32; -1 = not purchasable)
  +0x20 class-rank stat key ptr ("kr_assault", "kr_medic", ...; otherwise not class-gated)
  +0x28 ptr (unknown list)       +0x30 War Bond price (int32)
  +0x38 ptr (unknown list)       +0x40 internal name ptr ("U_...")

usage: python -I storedata.py <process.exe> <catalogue.csv> <out.csv> [anchor_name=U_Winchester1897_Wep_LowRecoil]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, uuid, csv, re

proc, cat_path, out_path = sys.argv[1].lower(), sys.argv[2], sys.argv[3]
anchor_name = sys.argv[4] if len(sys.argv) > 4 else 'U_Winchester1897_Wep_LowRecoil'
k32 = ctypes.WinDLL('kernel32', use_last_error=True); psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p), ('AllocationProtect', wt.DWORD),
                ('PartitionId', wt.WORD), ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)  # query + read only
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3); base = mods[0]

def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    return buf.raw[:got.value] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) else b''

def regions():
    addr = 0
    while addr < 0x7fffffffffff:
        mbi = MBI()
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)): return
        b, s = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == 0x1000 and not (mbi.Protect & 0x101) and mbi.Protect & 0xEE:
            yield b, s
        addr = b + s

def scan(pattern, align=1, limit=100):
    out = []
    for b, s in regions():
        for off in range(0, s, 1 << 24):
            chunk = read(b + off, min(1 << 24, s - off))
            for m in pattern.finditer(chunk):
                a = b + off + m.start()
                if a % align == 0:
                    out.append(a)
                    if len(out) >= limit: return out
    return out

def string_at(ptr):
    if not (0x10000 < ptr < 0x7fffffffffff): return None
    m = re.match(rb'([\x20-\x7e]{2,})\x00', read(ptr, 200))
    return m.group(1).decode() if m else None

STRIDE = 0x50
def record(a):
    # A record counts if it has an internal name, or if its GUID is a known unlock flag (301 flags have no
    # internal name; skipping them hid their prices, e.g. the Ammo Crate).
    b = read(a, STRIDE)
    if len(b) < STRIDE: return None
    name = string_at(struct.unpack('<Q', b[0x40:0x48])[0])
    if not name and str(uuid.UUID(bytes_le=b[:16])) not in catalogue: return None
    keyp = struct.unpack('<Q', b[0x20:0x28])[0]
    key = string_at(keyp) if not (base <= keyp < base + 0xd000000) else ''
    return {
        'guid': str(uuid.UUID(bytes_le=b[:16])),
        'name': name or '',
        'class_key': key or '',
        'class_rank': struct.unpack('<i', b[0x18:0x1c])[0],
        'price': struct.unpack('<i', b[0x30:0x34])[0],
        'identifier': struct.unpack('<I', b[0x10:0x14])[0],  # = "identifier" in the menu's item JSON
    }

catalogue = {r['guid']: r for r in csv.DictReader(open(cat_path, encoding='utf-8', newline=''))}
anchor_guid = next(g for g, r in catalogue.items() if r['name'] == anchor_name)

# find every table: records whose name ptr points at the anchor name and whose GUID matches the catalogue
tables = []
for s in scan(re.compile(re.escape(anchor_name.encode()) + b'\x00'), limit=20):
    for p in scan(re.compile(re.escape(struct.pack('<Q', s))), align=8, limit=20):
        rec = record(p - 0x40)
        if rec and rec['guid'] == anchor_guid:
            tables.append(p - 0x40)
print(f'tables found at: {[hex(t) for t in tables]}')

per_table = []
for t in tables:
    recs = {}
    for direction in (-1, 1):
        a, misses = t, 0
        while misses < 3:
            r = record(a)
            if r: recs[r['guid']] = r; misses = 0
            else: misses += 1
            a += direction * STRIDE
    matched = sum(g in catalogue for g in recs)
    print(f'  table {t:#x}: {len(recs)} records, {matched} match catalogue GUIDs')
    per_table.append((t, recs))
if not per_table:
    sys.exit('no table found')
# The game keeps several record tables (2026-12-07: 2936, 1763 and 146 records); none holds every flag. The
# gadgets in the small one (Ammo Crate, Medical Crate, grenades, ...) are in no other. Merge them, largest table
# first; a later table only adds GUIDs not yet seen. Only GUIDs in the catalogue are written, which leaves out the
# unrelated memory each walk runs into past a table's end.
recs = {}
for t, table in sorted(per_table, key=lambda tr: -len(tr[1])):
    for g, r in table.items():
        if g in catalogue and g not in recs:
            recs[g] = r
print(f'merged: {len(recs)} of {len(catalogue)} catalogue flags have a record')

with open(out_path, 'w', encoding='utf-8', newline='') as f:
    w = csv.writer(f, lineterminator='\n')
    w.writerow(['index', 'guid', 'name', 'class_key', 'class_rank', 'price', 'identifier'])
    for g, c in sorted(catalogue.items(), key=lambda kv: int(kv[1]['index'])):
        r = recs.get(g)
        if r:
            w.writerow([c['index'], g, r['name'], r['class_key'], r['class_rank'], r['price'], r['identifier']])
print(f'wrote {out_path}')
