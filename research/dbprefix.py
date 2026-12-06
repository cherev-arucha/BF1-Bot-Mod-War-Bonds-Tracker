"""Read-only: sample native_stats per prefix. usage: python -I dbprefix.py <db>"""
import sqlite3, sys, re, struct, collections
db = sqlite3.connect(f'file:{sys.argv[1]}?mode=ro', uri=True)
rows = db.execute('select name, bits, storage, aggregation from native_stats order by name').fetchall()
f = lambda b: struct.unpack('<f', struct.pack('<I', b & 0xffffffff))[0]
groups = collections.defaultdict(list)
for r in rows:
    m = re.match(r'[a-z]+', r[0])
    groups[m.group() if m else r[0]].append(r)
for p, rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
    nz = [r for r in rs if r[1]]
    st = collections.Counter(r[2] for r in rs)
    print(f'{p}: {len(rs)} rows, {len(nz)} non-zero, storage {dict(st)}')
    for n, b, s, a in (nz[:4] or rs[:2]):
        print(f'    {n:28} bits={b:<11} asfloat={f(b):<12.6g} storage={s} agg={a}')
print('--- storage 3 rows')
for r in rows:
    if r[2] == 3:
        print('   ', r)
