"""Read-only: find where given GUIDs sit in game memory and show nearby pointers to readable strings.
usage: python -I guidscan.py <process.exe> <map.csv> <index> [<index> ...]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, uuid, csv, re

proc, mapcsv, idxs = sys.argv[1].lower(), sys.argv[2], [int(x) for x in sys.argv[3:]]
guids = {}
for row in csv.DictReader(open(mapcsv)):
    if int(row['index']) in idxs:
        guids[uuid.UUID(row['guid']).bytes_le] = (int(row['index']), row['guid'], row['owned'])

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

def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    return buf.raw[:got.value] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) else b''
def as_string(ptr):
    if not (0x10000 < ptr < 0x7fffffffffff):
        return None
    b = read(ptr, 96)
    m = re.match(rb'([\x20-\x7e]{4,})\x00', b)
    return m.group(1).decode() if m else None

hits = {g: [] for g in guids}
addr, scanned = 0, 0
pat = re.compile(b'|'.join(re.escape(g) for g in guids))
while addr < 0x7fffffffffff:
    mbi = MBI()
    if not k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        break
    base, size = mbi.BaseAddress or 0, mbi.RegionSize
    if mbi.State == 0x1000 and not (mbi.Protect & 0x101) and mbi.Protect & 0xEE:
        for off in range(0, size, 1 << 24):
            chunk = read(base + off, min(1 << 24, size - off) + 15)
            scanned += len(chunk)
            for m in pat.finditer(chunk):
                g = m.group()
                if len(hits[g]) < 6:
                    hits[g].append(base + off + m.start())
    addr = base + size
print(f'scanned {scanned / 1e9:.1f} GB')
for g, (idx, gs, owned) in sorted(guids.items(), key=lambda kv: kv[1][0]):
    print(f'\n== index {idx} guid {gs} owned={owned}: {len(hits[g])} hit(s)')
    for a in hits[g]:
        ctx = read(a - 0x60, 0xe0)
        names = []
        for i in range(0, len(ctx) - 7, 8):
            s = as_string(struct.unpack('<Q', ctx[i:i + 8])[0])
            if s:
                names.append(f'{i - 0x60:+#x}:{s[:80]}')
        print(f'   at {a:#x}: ' + (' | '.join(names) if names else '(no nearby strings)'))
