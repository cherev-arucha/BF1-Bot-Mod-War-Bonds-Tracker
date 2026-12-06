"""Read-only SQLite overview. usage: python -I dbschema.py <db> [regex]"""
import sqlite3, sys, re
db = sqlite3.connect(f'file:{sys.argv[1]}?mode=ro', uri=True)
pat = re.compile(sys.argv[2], re.I) if len(sys.argv) > 2 else None
for name, sql in db.execute("select name, sql from sqlite_master where type='table' order by name"):
    n = db.execute(f'select count(*) from "{name}"').fetchone()[0]
    if pat and not (pat.search(name) or pat.search(sql or '')):
        continue
    print(f'== {name} ({n} rows)\n   {sql}')
    for row in db.execute(f'select * from "{name}" limit 5'):
        print('   ', tuple(str(v)[:80] for v in row))
