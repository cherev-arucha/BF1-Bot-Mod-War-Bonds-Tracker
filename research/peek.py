"""Read-only pointer peeker for the running game.
usage: python -I peek.py <process.exe> <expr> ...
expr forms: 'g:<rva>' = qword at base+rva; 'q:<addr>' = qword at addr; 'vt:<addr>' = vtable rva + first 8 entry rvas
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct
proc = sys.argv[1].lower()
k32 = ctypes.WinDLL('kernel32', use_last_error=True); psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3); base = mods[0]
def q(addr):
    buf = ctypes.create_string_buffer(8); got = ctypes.c_size_t()
    return struct.unpack('<Q', buf.raw)[0] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, 8, ctypes.byref(got)) else None
for e in sys.argv[2:]:
    kind, v = e.split(':'); v = int(v, 16)
    if kind == 'g':
        r = q(base + v); print(f'g:{v:x} -> {r and hex(r)}')
    elif kind == 'q':
        r = q(v); print(f'q:{v:x} -> {r and hex(r)}')
    elif kind == 'vt':
        vt = q(v); ents = [q(vt + 8 * i) for i in range(8)]
        print(f'vt of {v:x}: rva {vt - base:x}; entries: ' + ', '.join(f'{x - base:x}' if x else '?' for x in ents))
