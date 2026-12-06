"""Read-only look at native_stats. usage: python -I dbstats.py <db>"""
import sqlite3, sys, re, struct, collections
db = sqlite3.connect(f'file:{sys.argv[1]}?mode=ro', uri=True)
rows = db.execute('select name, bits, storage, aggregation from native_stats').fetchall()

def val(bits, storage):
    if storage == 2:  # looks like float32
        return struct.unpack('<f', struct.pack('<I', bits & 0xffffffff))[0]
    return bits

pref = collections.Counter(re.match(r'[a-z]+', n).group() if re.match(r'[a-z]+', n) else n for n, *_ in rows)
print('storage kinds:', collections.Counter(r[2] for r in rows))
print('name prefixes:', ', '.join(f'{k}({v})' for k, v in pref.most_common()))
print('--- names mentioning bond/curr/wallet/coin/wb/scrap/credit/unlock')
for n, b, s, a in rows:
    if re.search(r'bond|curr|wallet|coin|^wb|scrap|credit|unlock|purchase|bought|token', n, re.I):
        print(f'  {n} = {val(b, s)} (storage {s}, agg {a})')
print('--- short non-numbered names (likely singletons)')
for n, b, s, a in sorted(rows):
    if not re.search(r'_\d+$', n):
        print(f'  {n} = {val(b, s)} (storage {s})')
