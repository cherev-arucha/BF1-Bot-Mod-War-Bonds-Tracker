"""Read-only: find how the game indexes localized strings. Computes candidate 32-bit hashes of a string ID,
searches game memory for them (4-byte aligned), and shows the 32 bytes around each hit, decoding nearby
values as offsets/pointers to strings.
usage: python -I lochash.py <process.exe> <SID> [expected_text]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re

proc, sid = sys.argv[1].lower(), sys.argv[2]
expected = sys.argv[3] if len(sys.argv) > 3 else None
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

M = 0xffffffff
def djb2(s):
    x = 5381
    for c in s: x = (x * 33 + c) & M
    return x
def djb2x(s):
    x = 5381
    for c in s: x = ((x * 33) ^ c) & M
    return x
def fnv1(s):
    x = 0x811c9dc5
    for c in s: x = ((x * 0x01000193) & M) ^ c
    return x
def fnv1a(s):
    x = 0x811c9dc5
    for c in s: x = ((x ^ c) * 0x01000193) & M
    return x

cands = {}
for nm, f in (('djb2', djb2), ('djb2xor', djb2x), ('fnv1', fnv1), ('fnv1a', fnv1a)):
    for case, s in (('as-is', sid), ('lower', sid.lower()), ('upper', sid.upper())):
        cands[struct.pack('<I', f(s.encode()))] = f'{nm}/{case}'
pat = re.compile(b'|'.join(re.escape(k) for k in cands))

def cstr(a):
    m = re.match(rb'([\x20-\x7e\x80-\xff]{3,})\x00', read(a, 160))
    return m.group(1).decode('utf-8', 'replace') if m else None

hits = 0
for b, s in regions():
    for off in range(0, s, 1 << 24):
        chunk = read(b + off, min(1 << 24, s - off))
        for m in pat.finditer(chunk):
            a = b + off + m.start()
            if a % 4: continue
            raw = read(a - 16, 48)
            vals = struct.unpack('<12I', raw) if len(raw) == 48 else ()
            print(f'== {cands[m.group()]} hash {struct.unpack("<I", m.group())[0]:#010x} at {a:#x}')
            print('   u32 around:', ' '.join(f'{v:08x}' for v in vals))
            for i in range(0, 48, 8):
                q = struct.unpack('<Q', raw[i:i + 8])[0]
                t = cstr(q) if 0x10000 < q < 0x7fffffffffff else None
                if t: print(f'   qword at {a - 16 + i:#x} -> "{t[:80]}"')
            hits += 1
            if hits > 40: sys.exit(0)
print(f'{hits} hit(s)')
