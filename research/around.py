"""Read-only: show qwords around addresses, marking pointers into the game image (rva) or to strings.
usage: python -I around.py <process.exe> <addr_hex> [<addr_hex> ...]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re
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
def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    return buf.raw[:got.value] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) else b''
def desc(v):
    if base <= v < base + 0xd000000:
        return f'image rva {v - base:#x}'
    if 0x10000 < v < 0x7fffffffffff:
        m = re.match(rb'([\x20-\x7e]{4,})\x00', read(v, 80))
        if m: return f'-> "{m.group(1).decode()[:60]}"'
    return ''
for a in sys.argv[2:]:
    a = int(a, 16)
    print(f'== around {a:#x}')
    raw = read(a - 0x1e00, 0x1e40)
    lo = a - 0x1e00
    # print the nearest image pointers (likely vtables) scanning backwards from a
    vts = []
    for off in range(len(raw) - 8, -1, -8):
        v = struct.unpack('<Q', raw[off:off + 8])[0]
        if base <= v < base + 0xd000000 and len(vts) < 4:
            vts.append((lo + off, v - base))
    for addr, rva in vts:
        print(f'   image pointer at {addr:#x} (copy-ptr minus {a - addr:#x}): rva {rva:#x}')
    for off in range(0x1e00 - 0x20, 0x1e20, 8):
        v = struct.unpack('<Q', raw[off:off + 8])[0]
        print(f'   {lo + off:#x}: {v:#018x} {desc(v)}')
