"""Read-only: run a regex over all readable game memory and print distinct matches (groups joined by ' | ').
usage: python -I rxscan.py <process.exe> <regex> [max_distinct=400]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, re

proc, rx = sys.argv[1].lower(), re.compile(sys.argv[2].encode(), re.S)
max_n = int(sys.argv[3]) if len(sys.argv) > 3 else 400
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

found = {}
for b, s in regions():
    for off in range(0, s, 1 << 24):
        for m in rx.finditer(read(b + off, min(1 << 24, s - off))):
            k = ' | '.join(g.decode('utf-8', 'replace') for g in m.groups()) if m.groups() else m.group().decode('utf-8', 'replace')
            if k not in found:
                found[k] = b + off + m.start()
                if len(found) >= max_n: break
for k, a in found.items():
    print(f'{a:#x}  {k}')
print(f'{len(found)} distinct')
