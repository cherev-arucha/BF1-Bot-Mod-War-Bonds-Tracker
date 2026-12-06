"""Read-only: look for currency fields in mod db + reports. usage: python -I dbcurrency.py <db> <reports_dir>"""
import sqlite3, sys, json, re, os, glob
pat = re.compile(rb'(?i)war.?bond|currency|wallet|scrap')
db_path, rep = sys.argv[1], sys.argv[2]
raw = open(db_path, 'rb').read()
print('db byte hits:', sorted(set(m.group().decode() for m in pat.finditer(raw))) or 'none')
for f in glob.glob(os.path.join(rep, '*.json')):
    b = open(f, 'rb').read()
    print(os.path.basename(f), 'hits:', sorted(set(m.group().decode() for m in pat.finditer(b))) or 'none')
db = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
r = db.execute("select raw_json from rounds where raw_json <> '' limit 1").fetchone()[0]
d = json.loads(r)
print('round report keys:')
for k, v in d.items():
    print('  ', k, '->', list(v.keys())[:30] if isinstance(v, dict) else str(v)[:120])
print('settings:')
for k, v in db.execute('select key, value from settings'):
    print('  ', k, '=', v[:300])
print('award codes by group:', db.execute('select group_id, count(*), group_concat(distinct code) from awards group by group_id').fetchall())
