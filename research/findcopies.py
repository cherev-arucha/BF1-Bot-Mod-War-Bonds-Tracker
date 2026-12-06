"""Read-only: find other copies of a player's unlock flag words in game memory,
then find objects that point at each copy and show the int fields next to that pointer.
usage: python -I findcopies.py <process.exe> <player_hex> <clear_index_or_-1>
(clear_index lets us search for the copy as it was before our own edit)
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, struct, re
proc, player, clear = sys.argv[1].lower(), int(sys.argv[2], 16), int(sys.argv[3])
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
def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    return buf.raw[:got.value] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) else b''
q = lambda a: struct.unpack('<Q', read(a, 8))[0]

wp = q(player + 0x1d00); cnt = struct.unpack('<i', read(player + 0x1d0c, 4))[0]
nwords = (cnt + 31) // 32
words = list(struct.unpack(f'<{nwords}I', read(wp, nwords * 4)))
if clear >= 0:
    words[clear >> 5] &= ~(1 << (clear & 31))
orig = struct.pack(f'<{nwords}I', *words)
print(f'client list at {wp:#x}, {cnt} flags, {sum(bin(w).count("1") for w in words)} on (searching pre-edit pattern)')

def regions():
    addr = 0
    while addr < 0x7fffffffffff:
        mbi = MBI()
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)): return
        b, s = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == 0x1000 and not (mbi.Protect & 0x101) and mbi.Protect & 0xEE:
            yield b, s
        addr = b + s

# pass 1: exact copies of the pre-edit words (search by a 64-byte prefix, then verify; also allow near matches)
prefix = orig[:64]
copies = []
for b, s in regions():
    for off in range(0, s, 1 << 24):
        chunk = read(b + off, min(1 << 24, s - off) + len(orig))
        start = 0
        while True:
            i = chunk.find(prefix, start)
            if i < 0: break
            a = b + off + i
            if a != wp and a not in [c[0] for c in copies]:
                full = read(a, len(orig))
                diff = sum(bin(x ^ y).count('1') for x, y in zip(struct.unpack(f'<{nwords}I', full), words)) if len(full) == len(orig) else -1
                copies.append((a, diff))
            start = i + 4
print(f'other copies found: {len(copies)}')
for a, d in copies[:10]:
    print(f'   copy at {a:#x}: differs from your client list by {d} flag(s)')

# pass 2: who points at each copy? show nearby ints (looking for the 2767 count)
targets = {struct.pack('<Q', a): a for a, _ in copies[:10]}
if targets:
    pat = re.compile(b'|'.join(re.escape(t) for t in targets))
    for b, s in regions():
        for off in range(0, s, 1 << 24):
            chunk = read(b + off, min(1 << 24, s - off))
            for m in pat.finditer(chunk):
                if (b + off + m.start()) % 8: continue
                ref = b + off + m.start()
                ints = struct.unpack('<4i', read(ref + 8, 16))
                print(f'   pointer to copy {targets[m.group()]:#x} at {ref:#x}; next ints: {ints}')
