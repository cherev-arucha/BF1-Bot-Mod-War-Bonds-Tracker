"""Read-only copy of one module's memory from a running process.
Opens the process with QUERY_INFORMATION | VM_READ only; never writes to it.
usage: python -I memdump.py <process.exe> <module.dll> <out.bin>
Unreadable pages are written as zeros so offsets stay aligned with the module base.
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess

proc_name, mod_name, out = sys.argv[1].lower(), sys.argv[2].lower(), sys.argv[3]
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)
PROCESS_QUERY_INFORMATION, PROCESS_VM_READ = 0x0400, 0x0010
MEM_COMMIT, PAGE_NOACCESS, PAGE_GUARD = 0x1000, 0x01, 0x100

class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD),
                ('Protect', wt.DWORD), ('Type', wt.DWORD)]
class MODINFO(ctypes.Structure):
    _fields_ = [('lpBaseOfDll', ctypes.c_void_p), ('SizeOfImage', wt.DWORD), ('EntryPoint', ctypes.c_void_p)]

k32.OpenProcess.restype = wt.HANDLE
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]
psapi.GetModuleBaseNameW.argtypes = [wt.HANDLE, wt.HMODULE, wt.LPWSTR, wt.DWORD]
psapi.GetModuleInformation.argtypes = [wt.HANDLE, wt.HMODULE, ctypes.POINTER(MODINFO), wt.DWORD]

out_csv = subprocess.run(['tasklist', '/fi', f'imagename eq {proc_name}', '/fo', 'csv', '/nh'],
                         capture_output=True, text=True).stdout
pids = [int(l.split('","')[1]) for l in out_csv.splitlines() if l.lower().startswith(f'"{proc_name}"')]
if not pids:
    sys.exit(f'{proc_name} is not running')
pid = pids[0]
h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
if not h:
    sys.exit(f'OpenProcess failed: {ctypes.get_last_error()}')

mods = (wt.HMODULE * 4096)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
base = size = None
for m in mods[:need.value // ctypes.sizeof(wt.HMODULE)]:
    buf = ctypes.create_unicode_buffer(260)
    psapi.GetModuleBaseNameW(h, m, buf, 260)
    if buf.value.lower() == mod_name:
        mi = MODINFO(); psapi.GetModuleInformation(h, m, ctypes.byref(mi), ctypes.sizeof(mi))
        base, size = mi.lpBaseOfDll, mi.SizeOfImage
        break
if base is None:
    sys.exit(f'{mod_name} not loaded in pid {pid}')
print(f'pid {pid}: {mod_name} at 0x{base:x}, image size {size / 1e6:.1f} MB')

readable = 0
with open(out, 'wb') as f:
    addr, end = base, base + size
    while addr < end:
        mbi = MBI()
        if not k32.VirtualQueryEx(h, addr, ctypes.byref(mbi), ctypes.sizeof(mbi)):
            break
        rstart = max(addr, mbi.BaseAddress); rend = min(end, mbi.BaseAddress + mbi.RegionSize)
        n = rend - rstart
        ok = mbi.State == MEM_COMMIT and not (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))
        chunk = b''
        if ok:
            buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
            if k32.ReadProcessMemory(h, rstart, buf, n, ctypes.byref(got)):
                chunk = buf.raw[:got.value]; readable += got.value
        f.write(chunk + b'\0' * (n - len(chunk)))
        addr = rend
k32.CloseHandle(h)
print(f'read {readable / 1e6:.1f} MB of {size / 1e6:.1f} MB -> {out}')
