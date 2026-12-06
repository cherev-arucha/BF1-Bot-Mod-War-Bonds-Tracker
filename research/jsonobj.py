"""Read-only: print the JSON object that follows '"<key>": {' in game memory (first occurrence(s)).
usage: python -I jsonobj.py <process.exe> <key> [max_objects=1] [max_chars=20000]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess

proc, key = sys.argv[1].lower(), sys.argv[2]
max_obj = int(sys.argv[3]) if len(sys.argv) > 3 else 1
max_chars = int(sys.argv[4]) if len(sys.argv) > 4 else 20000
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

needle = f'"{key}": {{'.encode()
seen, shown = set(), 0
for b, s in regions():
    for off in range(0, s, 1 << 24):
        chunk = read(b + off, min(1 << 24, s - off) + 0x10000)
        i = chunk.find(needle)
        while i >= 0 and i < (1 << 24):
            j, depth = i + len(needle) - 1, 0
            while j < len(chunk):
                c = chunk[j]
                if c == 0x7b: depth += 1
                elif c == 0x7d:
                    depth -= 1
                    if depth == 0: break
                j += 1
            obj = chunk[i:j + 1].decode('utf-8', 'replace')
            if obj not in seen:
                seen.add(obj); shown += 1
                print(f'== {b + off + i:#x}\n{obj[:max_chars]}')
                if shown >= max_obj: sys.exit(0)
            i = chunk.find(needle, i + 1)
