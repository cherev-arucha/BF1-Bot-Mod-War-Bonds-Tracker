"""Compare two flag snapshots (CSV with index, owned) against the named catalogue.
usage: python -I compareflags.py <catalogue.csv> <snapshot.csv> <index> [<index> ...]
"""
import csv, sys, collections
cat = {r['index']: r for r in csv.DictReader(open(sys.argv[1]))}
snap = {r['index']: r['owned'] for r in csv.DictReader(open(sys.argv[2]))}
for i in sys.argv[3:]:
    print(f"flag {i:>5} {cat[i]['name']:42} menu={cat[i]['owned']} match={snap[i]}")
added = [i for i in snap if snap[i] == '1' and cat[i]['owned'] == '0']
removed = [i for i in snap if snap[i] == '0' and cat[i]['owned'] == '1']
def kind(n):
    return 'unnamed' if not n else 'skin' if 'Battlepacks' in n else 'variant' if '_Wep_' in n else 'other'
print(f'ON in match but not in menu: {len(added)} -> {dict(collections.Counter(kind(cat[i]["name"]) for i in added))}')
print(f'ON in menu but not in match: {len(removed)}')
print('examples added:', ', '.join(cat[i]['name'] or i for i in added[:30]))
