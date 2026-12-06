"""Fast static string grep (ASCII + UTF-16LE). usage: python -I strgrep.py <file> <regex> [exclude_regex]"""
import re, sys
data = open(sys.argv[1], 'rb').read()
pat = re.compile(sys.argv[2], re.I)
exc = re.compile(sys.argv[3]) if len(sys.argv) > 3 else None
seen = set()
for rx, enc in ((rb'[\x20-\x7e]{4,}', 'ascii'), (rb'(?:[\x20-\x7e]\x00){4,}', 'utf-16-le')):
    for m in re.finditer(rx, data):
        s = m.group().decode(enc)
        if s in seen or not pat.search(s) or (exc and exc.search(s)):
            continue
        seen.add(s)
        print(f'{enc[:5]} 0x{m.start():08x}: {s[:200]}')
