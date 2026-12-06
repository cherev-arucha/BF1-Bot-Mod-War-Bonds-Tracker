"""Read-only: search a running process's memory for a phrase (ASCII/UTF-8 and UTF-16LE, case-insensitive)
and print each hit with surrounding context.
usage: python -I memgrep.py <process.exe> <phrase> [context_bytes=200] [max_hits=30]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, re

proc, phrase = sys.argv[1].lower(), sys.argv[2]
ctx = int(sys.argv[3]) if len(sys.argv) > 3 else 200
max_hits = int(sys.argv[4]) if len(sys.argv) > 4 else 30
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p), ('AllocationProtect', wt.DWORD),
                ('PartitionId', wt.WORD), ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pid = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')][0]
h = k32.OpenProcess(0x0400 | 0x0010, False, pid)  # query + read only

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

a8 = re.escape(phrase.encode('utf-8'))
a16 = b''.join(re.escape(c.encode('utf-16-le')) for c in phrase)
pats = [(re.compile(a8, re.I), 'utf8'), (re.compile(a16, re.I), 'utf16')]

def show(raw, enc):
    if enc == 'utf16':
        raw = raw[len(raw) % 2:] if False else raw
        s = raw.decode('utf-16-le', 'replace')
    else:
        s = raw.decode('utf-8', 'replace')
    return re.sub(r'[\x00-\x1f�]', '.', s)

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
hits = 0
CH = 1 << 24
for b, s in regions():
    for off in range(0, s, CH):
        chunk = read(b + off, min(CH, s - off))
        for p, enc in pats:
            for m in p.finditer(chunk):
                a = b + off + m.start()
                lo = a - ctx
                if enc == 'utf16':
                    lo -= ctx; raw = read(lo, ctx * 4 + len(m.group()))
                    if (a - lo) % 2: raw = raw[1:]
                else:
                    raw = read(lo, ctx * 2 + len(m.group()))
                print(f'== {a:#x} [{enc}]\n{show(raw, enc)}\n')
                hits += 1
                if hits >= max_hits:
                    sys.exit(0)
print(f'{hits} hit(s)')
