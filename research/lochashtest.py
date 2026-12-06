"""Read-only: identify the localization key hash. Collects ID_* string keys from game memory, loads the key set of
the localization chunk at <chunk_alloc>, and counts how many keys each candidate hash function reproduces.
usage: python -I lochashtest.py <process.exe> <chunk_alloc_hex>
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re, zlib

proc, alloc = sys.argv[1].lower(), int(sys.argv[2], 16)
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

def regions():
    addr = 0
    while addr < 0x7fffffffffff:
        mbi = MBI()
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)): return
        b, s = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == 0x1000 and not (mbi.Protect & 0x101) and mbi.Protect & 0xEE:
            yield b, s
        addr = b + s

# key set of the chunk
hdr = read(alloc + 0x70, 0x14)
magic, size, count, idx_off, str_off = struct.unpack('<5I', hdr)
assert magic == 0x39000, hex(magic)
idx = read(alloc + 0x70 + idx_off, count * 8)
keys = set(struct.unpack(f'<{count * 2}I', idx)[0::2])
print(f'chunk keys: {len(keys)}')

sids = set()
rx = re.compile(rb'(?<![A-Za-z0-9_])(ID_[A-Z0-9_]{4,80})(?![A-Za-z0-9_])')
for b, s in regions():
    for off in range(0, s, 1 << 24):
        for m in rx.finditer(read(b + off, min(1 << 24, s - off))):
            sids.add(m.group(1).decode())
    if len(sids) > 200000: break
print(f'ID_ strings in memory: {len(sids)}')

M = 0xffffffff
def djb2(s, x=5381):
    for c in s: x = (x * 33 + c) & M
    return x
def djb2x(s, x=5381):
    for c in s: x = ((x * 33) ^ c) & M
    return x
def fnv1(s, x=0x811c9dc5):
    for c in s: x = ((x * 0x01000193) & M) ^ c
    return x
def fnv1a(s, x=0x811c9dc5):
    for c in s: x = ((x ^ c) * 0x01000193) & M
    return x
def fnv64(s, a=False):
    x = 0xcbf29ce484222325
    for c in s:
        x = (((x ^ c) * 0x100000001b3) if a else ((x * 0x100000001b3) ^ c)) & 0xffffffffffffffff
    return x
def murmur2(data, seed=0):
    m, r = 0x5bd1e995, 24; n = len(data); hh = (seed ^ n) & M; i = 0
    while n - i >= 4:
        k = struct.unpack('<I', data[i:i+4])[0]; k = (k * m) & M; k ^= k >> r; k = (k * m) & M
        hh = (hh * m) & M; hh ^= k; i += 4
    rem = n - i
    if rem == 3: hh ^= data[i+2] << 16
    if rem >= 2: hh ^= data[i+1] << 8
    if rem >= 1: hh ^= data[i]; hh = (hh * m) & M
    hh ^= hh >> 13; hh = (hh * m) & M; hh ^= hh >> 15
    return hh
fns = {
    'djb2': djb2, 'djb2xor': djb2x, 'fnv1': fnv1, 'fnv1a': fnv1a, 'crc32': lambda s: zlib.crc32(s) & M,
    'fnv1_64lo': lambda s: fnv64(s) & M, 'fnv1a_64lo': lambda s: fnv64(s, True) & M,
    'fnv1_64hi': lambda s: fnv64(s) >> 32, 'fnv1a_64hi': lambda s: fnv64(s, True) >> 32, 'murmur2': murmur2,
}
sample = sorted(sids)
for nm, f in fns.items():
    for case in ('as-is', 'lower', 'upper'):
        conv = {'as-is': str, 'lower': str.lower, 'upper': str.upper}[case]
        n = sum(1 for s in sample if f(conv(s).encode()) in keys)
        if n: print(f'{nm:12s} {case:6s}: {n} of {len(sample)} keys found')
print('done')
