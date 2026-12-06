"""Read-only: disassemble a small code range from a running process's main module.
Opens the process with QUERY_INFORMATION | VM_READ only and keeps nothing on disk.
usage: python -I memdisasm.py <process.exe> <rva_hex> [max_instr] [follow_calls 0/1]
"""
import ctypes, ctypes.wintypes as wt, sys, subprocess, re, capstone

proc, rva = sys.argv[1].lower(), int(sys.argv[2], 16)
count = int(sys.argv[3]) if len(sys.argv) > 3 else 120
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModulesEx.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD), wt.DWORD]

tl = subprocess.run(['tasklist', '/fi', f'imagename eq {proc}', '/fo', 'csv', '/nh'], capture_output=True, text=True).stdout
pids = [int(l.split('","')[1]) for l in tl.splitlines() if l.lower().startswith(f'"{proc}"')]
if not pids:
    sys.exit(f'{proc} is not running')
h = k32.OpenProcess(0x0400 | 0x0010, False, pids[0])
mods = (wt.HMODULE * 1)(); need = wt.DWORD()
psapi.EnumProcessModulesEx(h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
base = mods[0]  # first module = the exe itself

def read(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got))
    return buf.raw[:got.value]
def peek_string(addr):
    b = read(addr, 120)
    m = re.match(rb'([\x20-\x7e]{4,})\x00', b) or re.match(rb'((?:[\x20-\x7e]\x00){4,})\x00\x00', b)
    if m:
        s = m.group(1)
        return s.decode('utf-16-le') if b'\x00' in s else s.decode()

print(f'pid {pids[0]} base 0x{base:x}')
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
code = read(base + rva, count * 15)
n = 0
for ins in md.disasm(code, base + rva):
    note = ''
    m = re.search(r'\[rip ([+-]) 0x([0-9a-f]+)\]', ins.op_str)
    if m:
        tgt = ins.address + ins.size + (1 if m.group(1) == '+' else -1) * int(m.group(2), 16)
        st = peek_string(tgt)
        note = f'  ; -> rva 0x{tgt - base:x}' + (f' "{st}"' if st else '')
    elif ins.mnemonic.startswith(('call', 'j')) and ins.op_str.startswith('0x'):
        note = f'  ; -> rva 0x{int(ins.op_str, 16) - base:x}'
    print(f'{ins.address - base:08x}: {ins.mnemonic:7} {ins.op_str}{note}')
    n += 1
    if n >= count or (ins.mnemonic in ('ret', 'int3') and n > 3 and ins.mnemonic == 'int3'):
        break
k32.CloseHandle(h)
