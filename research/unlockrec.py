"""Read-only: find objects that reference an unlock's internal name string, and dump them with
pointer targets resolved (strings, nested objects one level deep). Used to learn the unlock asset layout.
usage: python -I unlockrec.py <process.exe> <internal_name> [dump_bytes=0x100]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, re, struct

proc, name = sys.argv[1].lower(), sys.argv[2]
span = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x100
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

def scan(pattern, align=1, limit=50):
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

def cstr(a):
    m = re.match(rb'([\x20-\x7e]{3,})\x00', read(a, 120))
    return m.group(1).decode() if m else None

def desc(v, depth=1):
    if base <= v < base + 0xd000000:
        return f'image rva {v - base:#x}'
    if 0x10000 < v < 0x7fffffffffff:
        s = cstr(v)
        if s: return f'-> "{s}"'
        if depth:
            inner = read(v, 0x40)
            if len(inner) == 0x40:
                parts = []
                for i in range(0, 0x40, 8):
                    w = struct.unpack('<Q', inner[i:i + 8])[0]
                    d = desc(w, 0)
                    if d: parts.append(f'+{i:#x} {d}')
                if parts: return '-> obj {' + '; '.join(parts) + '}'
    return ''

strs = scan(re.compile(re.escape(name.encode()) + b'\x00'), limit=20)
print(f'string "{name}" at: {[hex(a) for a in strs]}')
refs = []
for a in strs:
    refs += scan(re.compile(re.escape(struct.pack('<Q', a))), align=8, limit=20)
print(f'pointers to it: {[hex(r) for r in refs]}')
for r in refs[:6]:
    lo = r - span // 2
    raw = read(lo, span)
    print(f'\n== object around pointer at {r:#x}')
    for i in range(0, len(raw) - 7, 8):
        v = struct.unpack('<Q', raw[i:i + 8])[0]
        lo32, hi32 = struct.unpack('<ii', raw[i:i + 8])
        mark = ' <== name ptr' if lo + i == r else ''
        print(f'  {lo + i:#x} (+{lo + i - r:+#06x}): {v:#018x}  ints({lo32},{hi32})  {desc(v)}{mark}')
