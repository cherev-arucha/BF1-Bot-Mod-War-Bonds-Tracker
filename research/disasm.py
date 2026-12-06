"""Static disassembly of a function in a PE file on disk (never executes it).
usage: python -I disasm.py <exe> <rva_hex> [max_instructions]
Annotates rip-relative references with any readable string at the target.
"""
import sys, re, pefile, capstone

exe, rva, count = sys.argv[1], int(sys.argv[2], 16), int(sys.argv[3]) if len(sys.argv) > 3 else 120
pe = pefile.PE(exe, fast_load=True)
base = pe.OPTIONAL_HEADER.ImageBase
data = open(exe, 'rb').read()

def sec_of(r):
    for s in pe.sections:
        if s.VirtualAddress <= r < s.VirtualAddress + max(s.Misc_VirtualSize, s.SizeOfRawData):
            return s
def read_rva(r, n):
    s = sec_of(r)
    if not s:
        return b''
    off = s.PointerToRawData + (r - s.VirtualAddress)
    return data[off:off + n]
def peek_string(r):
    b = read_rva(r, 120)
    m = re.match(rb'([\x20-\x7e]{4,})\x00', b)
    if m:
        return m.group(1).decode()
    m = re.match(rb'((?:[\x20-\x7e]\x00){4,})\x00\x00', b)
    if m:
        return m.group(1).decode('utf-16-le')

s = sec_of(rva)
sname = s.Name.rstrip(b'\x00').decode()
print(f'image base 0x{base:x}; rva 0x{rva:x} in section {sname} '
      f'(chars 0x{s.Characteristics:x})')
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
md.detail = True
code = read_rva(rva, count * 15)
n = 0
for ins in md.disasm(code, base + rva):
    note = ''
    m = re.search(r'\[rip ([+-]) 0x([0-9a-f]+)\]', ins.op_str)
    if m:
        tgt = ins.address + ins.size + (1 if m.group(1) == '+' else -1) * int(m.group(2), 16) - base
        st = peek_string(tgt)
        note = f'  ; -> rva 0x{tgt:x}' + (f' "{st}"' if st else '')
    elif ins.mnemonic in ('call', 'jmp') and ins.op_str.startswith('0x'):
        note = f'  ; -> rva 0x{int(ins.op_str, 16) - base:x}'
    print(f'{ins.address - base:08x}: {ins.mnemonic:7} {ins.op_str}{note}')
    n += 1
    if n >= count or ins.mnemonic == 'int3':
        break
