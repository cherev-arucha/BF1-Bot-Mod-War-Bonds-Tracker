"""Read-only: find a 32-bit value (4-byte aligned) anywhere readable in the process, including the game image,
and show nearby qwords that point to strings.
usage: python -I u32grep.py <process.exe> <value_hex> [max_hits=30]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re

proc, value = sys.argv[1].lower(), int(sys.argv[2], 16)
max_hits = int(sys.argv[3]) if len(sys.argv) > 3 else 30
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

def cstr(a):
    m = re.match(rb'([\x20-\x7e]{3,})\x00', read(a, 100))
    return m.group(1).decode() if m else None

needle = struct.pack('<I', value)
hits = 0
for b, s in regions():
    for off in range(0, s, 1 << 24):
        chunk = read(b + off, min(1 << 24, s - off))
        i = chunk.find(needle)
        while i >= 0:
            a = b + off + i
            if a % 4 == 0:
                where = f'image rva {a - base:#x}' if base <= a < base + 0xd000000 else 'heap'
                raw = read(a - 32, 72)
                print(f'== {a:#x} ({where})  u32: ' + ' '.join(f'{v:08x}' for v in struct.unpack(f'<{len(raw)//4}I', raw)))
                for j in range(0, len(raw) - 7, 4):
                    q = struct.unpack('<Q', raw[j:j + 8])[0]
                    t = cstr(q) if 0x10000 < q < 0x7fffffffffff else None
                    if t: print(f'   qword at {a - 32 + j:#x} -> "{t[:70]}"')
                hits += 1
                if hits >= max_hits: sys.exit(0)
            i = chunk.find(needle, i + 1)
print(f'{hits} hit(s)')
