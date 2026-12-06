"""Static PyInstaller CArchive/PYZ unpacker. Never executes archive content.
usage: python -I pyi_unpack.py <exe> <outdir>
"""
import sys, os, struct, zlib

exe, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
data = open(exe, 'rb').read()
MAGIC = b'MEI\x0c\x0b\x0a\x0b\x0e'
cookie = data.rfind(MAGIC)
assert cookie >= 0, 'no PyInstaller cookie'
# PyInstaller >= 2.1 cookie: magic(8) len(4) toc_off(4) toc_len(4) pyver(4) pylib(64)
_, pkg_len, toc_off, toc_len, pyver = struct.unpack('!8sIIII', data[cookie:cookie + 24])
pylib = data[cookie + 24:cookie + 88].rstrip(b'\0').decode(errors='replace')
pkg_start = cookie + 88 - pkg_len
print(f'pyver={pyver} pylib={pylib} entries:')
p = pkg_start + toc_off
end = p + toc_len
entries = []
while p < end:
    (elen,) = struct.unpack('!I', data[p:p + 4])
    epos, clen, ulen, cflag, typ = struct.unpack('!IIIBc', data[p + 4:p + 18])
    name = data[p + 18:p + elen].rstrip(b'\0').decode(errors='replace')
    entries.append((name, epos, clen, ulen, cflag, typ.decode()))
    p += elen

def safe(n):
    n = n.replace('\\', '/').lstrip('/')
    parts = [x for x in n.split('/') if x not in ('', '.', '..')]
    return os.path.join(out, *parts) if parts else os.path.join(out, '_unnamed')

for name, epos, clen, ulen, cflag, typ in entries:
    blob = data[pkg_start + epos:pkg_start + epos + clen]
    if cflag:
        try:
            blob = zlib.decompress(blob)
        except Exception:
            pass
    print(f'  [{typ}] {name} ({ulen} bytes)')
    path = safe(name + ('.pyc_body' if typ in 's' else ''))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, 'wb').write(blob)
    if typ == 'z':  # PYZ archive
        pyz = blob
        assert pyz[:4] == b'PYZ\0'
        import marshal
        (toc_pos,) = struct.unpack('!i', pyz[8:12])
        try:
            toc = marshal.loads(pyz[toc_pos:])
        except Exception as e:
            print('   PYZ toc unreadable:', e); continue
        if isinstance(toc, dict):
            toc = list(toc.items())
        zdir = os.path.join(out, '_pyz')
        for mname, info in toc:
            ispkg, pos, length = info[0], info[1], info[2]
            try:
                body = zlib.decompress(pyz[pos:pos + length])
            except Exception:
                body = pyz[pos:pos + length]
            mp = os.path.join(zdir, *str(mname).split('.')) + '.pyc_body'
            os.makedirs(os.path.dirname(mp), exist_ok=True)
            open(mp, 'wb').write(body)
        print(f'   PYZ modules: {len(toc)}')
