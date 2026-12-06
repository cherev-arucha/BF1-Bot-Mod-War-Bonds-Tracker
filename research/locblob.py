"""Read-only: locate the localized-text blob holding a known string, then look for an index that points into
it (32-bit offsets from the region/allocation start, or 64-bit pointers), and show the index entries nearby.
usage: python -I locblob.py <process.exe> <exact_text>
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re

proc, text = sys.argv[1].lower(), sys.argv[2]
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

def query(a):
    mbi = MBI(); k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(mbi), ctypes.sizeof(mbi)); return mbi

def regions():
    addr = 0
    while addr < 0x7fffffffffff:
        mbi = MBI()
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)): return
        b, s = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == 0x1000 and not (mbi.Protect & 0x101) and mbi.Protect & 0xEE:
            yield b, s
        addr = b + s

def scan(pattern, align, limit=40):
    out = []
    for b, s in regions():
        for off in range(0, s, 1 << 24):
            chunk = read(b + off, min(1 << 24, s - off))
            for m in pattern.finditer(chunk):
                a = b + off + m.start()
                if a % align == 0:
                    out.append((a, m.group()))
                    if len(out) >= limit: return out
    return out

def cstr(a):
    m = re.match(rb'([^\x00]{1,120})\x00', read(a, 130))
    return m.group(1).decode('utf-8', 'replace') if m else None

needle = b'\x00' + text.encode('utf-8') + b'\x00'
hits = [a + 1 for a, _ in scan(re.compile(re.escape(needle)), 1)]
print(f'isolated copies of "{text}": {len(hits)}')
for a in hits:
    mbi = query(a)
    alloc, rb, rs = mbi.AllocationBase or 0, mbi.BaseAddress or 0, mbi.RegionSize
    # neighbourhood: is this a dense blob of strings?
    before = read(a - 200, 200).split(b'\x00')[-4:-1]
    print(f'\n== {a:#x}  alloc {alloc:#x}  (+{a - alloc:#x})  neighbours: {[x.decode("utf-8", "replace")[:40] for x in before]}')
    cands = {struct.pack('<Q', a): 'ptr64'}
    for nm, b0 in (('off_from_alloc', alloc),):
        cands[struct.pack('<I', a - b0)] = nm
    refs = scan(re.compile(b'|'.join(re.escape(k) for k in cands)), 4, limit=12)
    for r, g in refs:
        kind = cands[g]
        raw = read(r - 24, 56)
        vals = ' '.join(f'{v:08x}' for v in struct.unpack(f'<{len(raw)//4}I', raw))
        print(f'   {kind} ref at {r:#x}: u32 around [{vals}]')
