"""Read-only: get the in-game (English) store name of every War Bond item, from the game's own data in memory.

1. Reads the menu's item catalogue JSON (guid -> nameSid) from memory.
2. Finds the "Global" localization chunk (header magic 0x39000) and reads its (key, text offset) index.
3. key = hash(nameSid), where hash is h = h * 33 + byte, starting at 0xFFFFFFFF (case as-is).
Writes data/store_names.csv (guid, identifier, name_sid, store_name, source) for every catalogue item whose name
resolved, plus (given store_data.csv) the PATTERN_SIDS items the catalogue JSON does not list.
Optionally writes every ID_ string found in memory that names a text (id, text) to <ids_csv> (use - to skip);
that is how the PATTERN_SIDS ids were found.
usage: python -I storenames.py <process.exe> <out_csv> [<ids_csv>|-] [<store_data.csv>]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re, csv

proc, out_csv = sys.argv[1].lower(), sys.argv[2]
ids_csv = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != '-' else None
store_data = sys.argv[4] if len(sys.argv) > 4 else None
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p), ('AllocationProtect', wt.DWORD),
                ('PartitionId', wt.WORD), ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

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

def loc_hash(s):
    x = 0xFFFFFFFF
    for c in s.encode():
        x = (x * 33 + c) & 0xFFFFFFFF
    return x

# The game's text is Latin-1 except for a few bytes in 0x80-0x9f that it uses for punctuation
# (e.g. 'M1909 BenétMercié', 'MORTAR  HE', codex quotes ...).
SPECIAL = {0x82: '–', 0x86: '–', 0x83: '“', 0x84: '”', 0x85: '…'}
def decode(raw):
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return ''.join(SPECIAL.get(b) or bytes([b]).decode('cp1252', 'replace') for b in raw)

# Items the menu's item JSON does not list. Their text ids follow the game's own naming; each one below was checked
# to exist in the game's text table (so the name is the game's text; only the item -> id link is by pattern).
PATTERN_SIDS = {
    'U_Mortar_HE': 'ID_P_INAME_MORTAR_HE',
    'U_BerettaM1915_9mmG': 'ID_P_WNAME_BERETTA19159MMG',
    'U_MauserC96_Wep_Emag': 'ID_P_WNAME_C96_EMAG',
    'U_FRA_FT_Package_20mm': 'ID_P_VNAME_P_LIGHT_FLANKER',
    'U_FRA_FT_Package_75mm': 'ID_P_VNAME_P_LIGHT_HOWITZER',
    'U_GBR_MarkV_Package_AntiTank': 'ID_P_VNAME_P_LANDSHIP_AT',
    'U_GBR_MarkV_Package_SquadSupport': 'ID_P_VNAME_P_LANDSHIP_SQUAD',
    'U_GBR_PierceArrow_Package_AntiAircraft': 'ID_P_VNAME_P_ARTY_AA',
    'U_GBR_PierceArrow_Package_Mortar': 'ID_P_VNAME_P_ARTY_MORTAR',
    'U_GER_A7V_Package_Breakthrough': 'ID_P_VNAME_P_HEAVY_BREAKTHROUGH',
    'U_GER_A7V_Package_Flamethrower': 'ID_P_VNAME_P_HEAVY_FLAMETANK',
    'U_2Seater_Package_AirshipBuster': 'ID_P_VNAME_P_ATTACK_AIRSHIP',
    'U_2Seater_Package_TankHunter': 'ID_P_VNAME_P_ATTACK_ANTITANK',
    'U_Bomber_Package_Firestorm': 'ID_P_VNAME_P_BOMBER_FIRE',
    'U_Bomber_Package_Torpedo': 'ID_P_VNAME_P_BOMBER_TORP',
    'U_Scout_Package_BomberKiller': 'ID_P_VNAME_P_FIGHTER_KILLER',
    'U_Scout_Package_TrenchFighter': 'ID_P_VNAME_P_FIGHTER_TRENCH',
}

item_rx = re.compile(rb'"identifier":\s*(\d+),\s*"guid":\s*"([0-9a-f-]{36})",\s*"nameSid":\s*"(ID_[A-Za-z0-9_]+)"')
id_rx = re.compile(rb'(?<![A-Za-z0-9_])(ID_[A-Za-z0-9_]{3,100})(?![A-Za-z0-9_])')
sids, chunks, all_ids = {}, [], set()
for b, s in regions():
    for off in range(0, s, 1 << 24):
        chunk = read(b + off, min(1 << 24, s - off))
        all_ids.update(m.group(1).decode() for m in id_rx.finditer(chunk))
        for m in item_rx.finditer(chunk):
            sids[(m.group(2).decode(), int(m.group(1)))] = m.group(3).decode()
        i = chunk.find(struct.pack('<I', 0x39000))
        while i >= 0:
            if i % 4 == 0 and i + 20 <= len(chunk):
                magic, size, count, idx_off, str_off = struct.unpack_from('<5I', chunk, i)
                if 1000 < count < 200000 and idx_off + count * 8 <= str_off < size < 0x4000000:
                    chunks.append((count, b + off + i, size, idx_off, str_off))
            i = chunk.find(struct.pack('<I', 0x39000), i + 1)
print(f'catalogue items with nameSid: {len(sids)}; localization chunks: {[(c, hex(a)) for c, a, *_ in chunks]}')

texts = {}
for count, c, size, idx_off, str_off in chunks:
    idx = struct.unpack(f'<{count * 2}I', read(c + idx_off, count * 8))
    blob = read(c + str_off + 8, size - str_off)
    for key, toff in zip(idx[0::2], idx[1::2]):
        if key in texts or toff >= len(blob): continue
        end = blob.find(b'\x00', toff)
        texts[key] = decode(blob[toff:end])

rows = []
for (guid, ident), sid in sorted(sids.items(), key=lambda kv: kv[1]):
    name = texts.get(loc_hash(sid))
    if name: rows.append((guid, ident, sid, name, 'menu catalogue'))
def sid_by_name(internal: str):
    """Text id for a priced item the menu catalogue does not list, derived from its internal name: the game's ids are
    ID_P_<I|W|V>NAME_<NAME> (U_AmmoCrate -> ID_P_INAME_AMMOCRATE). Failing an exact match, the longest id in memory
    whose <NAME> ends the internal name, if only one (U_TrPeriscope -> ID_P_INAME_PERISCOPE)."""
    base = re.sub(r'^U_', '', internal).upper()
    for kind in 'IWV':
        sid = f'ID_P_{kind}NAME_{base}'
        if loc_hash(sid) in texts:
            return sid
    tails = [i for i in all_ids if re.fullmatch(r'ID_P_[IWV]NAME_[A-Z0-9_]{4,}', i) and loc_hash(i) in texts
             and base.endswith(i.split('NAME_', 1)[1]) and not i.split('NAME_', 1)[1].startswith('U_')]
    if not tails:
        return None
    longest = max(len(i) for i in tails)
    best = [i for i in tails if len(i) == longest]
    return best[0] if len(best) == 1 else None

if store_data:
    named = {g for g, *_ in rows}
    for r in csv.DictReader(open(store_data, encoding='utf-8', newline='')):
        if r['guid'] in named or r['price'] == '-1' or not r['name']:
            continue
        sid = PATTERN_SIDS.get(r['name'])
        if sid and loc_hash(sid) in texts:
            rows.append((r['guid'], r['identifier'], sid, texts[loc_hash(sid)], 'game text, id by pattern'))
        elif sid:
            print(f'warning: {sid} not in the text table')
        elif (sid := sid_by_name(r['name'])):
            rows.append((r['guid'], r['identifier'], sid, texts[loc_hash(sid)], 'game text, id by name'))
with open(out_csv, 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f, lineterminator='\n'); w.writerow(['guid', 'identifier', 'name_sid', 'store_name', 'source']); w.writerows(rows)
print(f'wrote {len(rows)} names ({len(sids)} catalogue items + pattern ids) -> {out_csv}')

if ids_csv:
    found = sorted((i, texts[loc_hash(i)]) for i in all_ids if loc_hash(i) in texts)
    with open(ids_csv, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n'); w.writerow(['id', 'text']); w.writerows(found)
    print(f'{len(found)} of {len(all_ids)} ID_ strings in memory name a text -> {ids_csv}')
