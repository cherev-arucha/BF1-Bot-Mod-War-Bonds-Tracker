"""Read-only: count where well-known hash constants appear in the running game's image (code + data).
usage: python -I consts.py <process.exe>
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct

proc = sys.argv[1].lower()
k32 = ctypes.WinDLL('kernel32', use_last_error=True); psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
class MODINFO(ctypes.Structure):
    _fields_ = [('lpBaseOfDll', ctypes.c_void_p), ('SizeOfImage', wt.DWORD), ('EntryPoint', ctypes.c_void_p)]
psapi.GetModuleInformation.argtypes = [wt.HANDLE, wt.HMODULE, ctypes.POINTER(MODINFO), wt.DWORD]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
mi = MODINFO(); psapi.GetModuleInformation(h, mods[0], ctypes.byref(mi), ctypes.sizeof(mi))
base, size = mi.lpBaseOfDll, mi.SizeOfImage

def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got))
    return buf.raw[:got.value]

img = b''.join(read(base + o, min(1 << 24, size - o)).ljust(min(1 << 24, size - o), b'\x00') for o in range(0, size, 1 << 24))
consts = {
    'fnv32 prime 0x01000193': struct.pack('<I', 0x01000193),
    'fnv32 basis 0x811c9dc5': struct.pack('<I', 0x811c9dc5),
    'fnv64 prime 0x100000001b3': struct.pack('<Q', 0x100000001b3),
    'fnv64 basis': struct.pack('<Q', 0xcbf29ce484222325),
    'murmur2 0x5bd1e995': struct.pack('<I', 0x5bd1e995),
    'murmur3 0xcc9e2d51': struct.pack('<I', 0xcc9e2d51),
    'murmur64a 0xc6a4a7935bd1e995': struct.pack('<Q', 0xc6a4a7935bd1e995),
    'golden 0x9e3779b9': struct.pack('<I', 0x9e3779b9),
    'xxh32 P1 2654435761': struct.pack('<I', 2654435761),
    'mov reg,5381 (b8+r 05 15 00 00)': b'\x05\x15\x00\x00',
    'city k2 0x9ae16a3b2f90404f': struct.pack('<Q', 0x9ae16a3b2f90404f),
    'crc32c poly 0x82f63b78': struct.pack('<I', 0x82f63b78),
}
print(f'image {base:#x} size {size:#x}')
for nm, pat in consts.items():
    hits, i = [], img.find(pat)
    while i >= 0 and len(hits) < 2000:
        hits.append(i); i = img.find(pat, i + 1)
    print(f'{nm:38s} {len(hits):5d}  first rvas: {[hex(x) for x in hits[:6]]}')
