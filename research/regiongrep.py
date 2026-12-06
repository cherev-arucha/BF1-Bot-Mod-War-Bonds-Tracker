"""Static string grep limited to an offset range. usage: python -I regiongrep.py <file> <start_hex> <end_hex> <regex>"""
import re, sys
data = open(sys.argv[1], 'rb').read()[int(sys.argv[2], 16):int(sys.argv[3], 16)]
base = int(sys.argv[2], 16)
pat = re.compile(sys.argv[4])
seen = set()
for rx, enc in ((rb'[\x20-\x7e]{4,}', 'ascii'), (rb'(?:[\x20-\x7e]\x00){4,}', 'utf-16-le')):
    for m in re.finditer(rx, data):
        s = m.group().decode(enc)
        if s in seen or not pat.search(s):
            continue
        seen.add(s)
        print(f'0x{base + m.start():08x}: {s[:260]}')
