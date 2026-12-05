"""Focused checksum battery: non-CRC families (Fletcher/Adler/mod-65535) over
several regions, checked against every known (file -> checksum) pair.
Also extracts the exact byte delta between the two User01 kit copies."""
import glob, os, struct

import mps10_settings as S

ROOT = S.korgmps10_dir()

def files():
    for tag, root in [('U02', ROOT+'/MPS_10/ALL_DATA2/User02'),
                      ('U01', ROOT+'/MPS_10/ALL_DATA2/User01'),
                      ('U01e', ROOT+'/MPS_10_edit/ALL_DATA2/User01')]:
        for f in sorted(glob.glob(root+'/*.dat')):
            yield tag, os.path.basename(f), open(f, 'rb').read()

def regions(b):
    # header checksum field zeroed so it can't feed back on itself
    hdr = bytearray(b[:0x200]); hdr[0x10:0x14] = b'\x00\x00\x00\x00'
    return {
        'payload':      b[0x200:],
        'hdr+payload':  bytes(hdr) + b[0x200:],
        'whole':        b,
        'payload_nohdr':b[0x200:],
    }

# ---- candidate algorithms (return 16-bit or None) ----
def sum_b(x):      return sum(x) & 0xFFFF
def sum_b_65535(x):return sum(x) % 65535
def xor_b(x):
    r = 0
    for v in x: r ^= v
    return r
def words(x, be=False):
    fmt = '>H' if be else '<H'
    n = len(x)//2
    return [struct.unpack_from(fmt, x, i*2)[0] for i in range(n)]
def sum_w(x, be=False): return sum(words(x, be)) & 0xFFFF
def fletcher16_b(x):
    s1 = s2 = 0
    for v in x:
        s1 = (s1 + v) % 255; s2 = (s2 + s1) % 255
    return ((s2 << 8) | s1) & 0xFFFF
def fletcher16_w(x, mod=65535, be=False):
    s1 = s2 = 0
    for w in words(x, be):
        s1 = (s1 + w) % mod; s2 = (s2 + s1) % mod
    return (s2 % 256 << 8 | s1 % 256) & 0xFFFF
def adler16(x):
    s1 = s2 = 1
    for v in x:
        s1 = (s1 + v) % 65521; s2 = (s2 + s1) % 65521
    return (s2 << 16 | s1) & 0xFFFF
def sum_w_65535(x, be=False): return sum(words(x, be)) % 65535

ALGOS = {
    'sum_b': sum_b, 'sum_b%65535': sum_b_65535, 'xor_b': xor_b,
    'sum_wLE': sum_w, 'sum_wBE': lambda x: sum_w(x, True),
    'sum_wLE%65535': sum_w_65535, 'sum_wBE%65535': lambda x: sum_w_65535(x, True),
    'fletch16_b': fletcher16_b,
    'fletch16_w%65535': fletcher16_w,
    'adler16': adler16,
}

print('=== checksum battery: does any algo reproduce the stored 16-bit value? ===')
hits = []
for tag, name, b in files():
    stored = struct.unpack_from('<H', b, 0x10)[0]
    for rname, data in regions(b).items():
        for aname, fn in ALGOS.items():
            try: val = fn(data)
            except Exception: continue
            if val == stored:
                hits.append((tag, name, rname, aname, stored))
if hits:
    for h in hits: print('  HIT', h)
else:
    print('  no match in this battery')

# ---- exact byte delta between the two User01 kit copies ----
print('\n=== User01 vs User01_edit kit byte delta ===')
a = open(ROOT+'/MPS_10/ALL_DATA2/User01/user_kit.dat', 'rb').read()
c = open(ROOT+'/MPS_10_edit/ALL_DATA2/User01/user_kit.dat', 'rb').read()
print('  sizes:', len(a), len(c))
diffs = [i for i in range(min(len(a), len(c))) if a[i] != c[i]]
print('  differing byte count:', len(diffs))
for i in diffs:
    rec = (i - 0x200) // 0x370 if i >= 0x200 else -1
    print('    off 0x%05X  %02X -> %02X   (kit rec %d, in-rec off %d)'
          % (i, a[i], c[i], rec, (i - 0x200) % 0x370 if rec >= 0 else i))
ca = struct.unpack_from('<H', a, 0x10)[0]; cc = struct.unpack_from('<H', c, 0x10)[0]
print('  checksum: 0x%04X -> 0x%04X  (delta %+d / mod65536 %+d)'
      % (ca, cc, cc - ca, (cc - ca) & 0xFFFF))
print('  byte-sum delta: %+d' % (sum(c[0x200:]) - sum(a[0x200:])))
