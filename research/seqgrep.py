"""Read-only: search all readable game memory (image and heap) for short numeric sequences, as int32, float32 and
float64, and print each hit with the 16 values around it. Used to look for rank tables.
usage: python -I seqgrep.py <process.exe> <v1,v2[,v3...]> [<v1,v2,...> ...]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re

proc = sys.argv[1].lower()
seqs = [[float(x) for x in a.split(',')] for a in sys.argv[2:]]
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
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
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

pats = []
for sq in seqs:
    for kind, fmt, width in (('i32', 'i', 4), ('f32', 'f', 4), ('f64', 'd', 8)):
        vals = [int(v) for v in sq] if kind == 'i32' else sq
        pats.append((kind, width, sq, struct.pack(f'<{len(vals)}{fmt}', *vals)))
big = re.compile(b'|'.join(re.escape(p[3]) for p in pats))
lookup = {p[3]: p for p in pats}
hits = 0
for b, s in regions():
    for off in range(0, s, 1 << 24):
        chunk = read(b + off, min(1 << 24, s - off))
        for m in big.finditer(chunk):
            kind, width, sq, _ = lookup[m.group()]
            a = b + off + m.start()
            if a % width: continue
            fmt = {'i32': 'i', 'f32': 'f', 'f64': 'd'}[kind]
            raw = read(a - 4 * width, 16 * width)
            vals = struct.unpack(f'<{len(raw) // width}{fmt}', raw[:len(raw) // width * width])
            where = f'image rva {a - base:#x}' if base <= a < base + 0xd000000 else 'heap'
            print(f'== {kind} {sq[:3]} at {a:#x} ({where}): ' + ', '.join(f'{v:g}' for v in vals))
            hits += 1
            if hits > 60: sys.exit(0)
print(f'{hits} hit(s)')
