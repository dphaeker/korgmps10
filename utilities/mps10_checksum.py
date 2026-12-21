#!/usr/bin/env python3
"""Check or repair the 16-bit header checksum of MPS-10 .dat files.

    python3 mps10_checksum.py check <bank folder or .dat files...>
    python3 mps10_checksum.py fix   <bank folder or .dat files...>

A bank folder is an ALL_DATA2/<Name> folder; every *.dat in it and in LOOPER/
is checked. `fix` rewrites only files whose checksum is wrong, after copying
each one to <bank>/_mps10_backups/<file>.<timestamp>.bak.

The algorithm is documented in mps10_format.compute_checksum.
"""
import glob
import os
import shutil
import sys
import time

import mps10_format as F
import mps10_backup as MB

MAGIC_PREFIX = b'i'          # every checksummed .dat starts with 'i' + 3 letters


def cut_short(path):
    """Why a user_*.dat is not whole ('' if it is, or is another file)."""
    name = os.path.basename(path).lower()
    for kind in F.FILE_MAGIC:
        if name == 'user_%s.dat' % kind:
            with open(path, 'rb') as fh:
                return F.file_problem(kind, fh.read())
    return ''


def find_dat_files(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            for pat in ('*.dat', os.path.join('LOOPER', '*.dat')):
                out.extend(sorted(glob.glob(os.path.join(p, pat))))
        else:
            out.append(p)
    return out


def is_checksummed(data):
    return len(data) >= F.HEADER_SIZE and data[:1] == MAGIC_PREFIX


def check_file(path):
    """(stored, expected) or None if the file has no checksummed header."""
    data = open(path, 'rb').read()
    if not is_checksummed(data):
        return None
    return F.stored_checksum(data), F.compute_checksum(data)


def fix_file(path):
    """Rewrite *path* with the right checksum. Returns the backup path, or
    None if nothing needed fixing."""
    data = bytearray(open(path, 'rb').read())
    if not is_checksummed(data) or F.verify_checksum(data):
        return None
    bank = os.path.dirname(os.path.abspath(path))
    if os.path.basename(bank) == 'LOOPER':
        bank = os.path.dirname(bank)
    bdir = os.path.join(bank, MB.BACKUP_ROOT_NAME)
    os.makedirs(bdir, exist_ok=True)
    bpath = os.path.join(bdir, '%s.%s.bak' % (os.path.basename(path),
                                             time.strftime('%Y%m%d_%H%M%S')))
    shutil.copy2(path, bpath)
    F.recompute_checksum(data)
    with open(path, 'wb') as fh:
        fh.write(data)
    return bpath


def main(argv):
    if len(argv) < 2 or argv[0] not in ('check', 'fix'):
        print(__doc__)
        return 2
    mode, files = argv[0], find_dat_files(argv[1:])
    bad = broken = 0
    if not files:
        print('No .dat files in %s' % ', '.join(argv[1:]))
        return 2
    for f in files:
        if not os.path.isfile(f):
            print('  BAD    no such file: %s' % f)
            broken += 1
            continue
        why = cut_short(f)
        if why:                 # a new checksum would only hide the damage
            print('  BAD    %s %s' % (f, why))
            broken += 1
            continue
        r = check_file(f)
        if r is None:
            print('  skip   %s (no checksum header)' % f)
            continue
        stored, want = r
        if stored == want:
            print('  ok     0x%04X  %s' % (stored, f))
            continue
        bad += 1
        if mode == 'fix':
            b = fix_file(f)
            print('  FIXED  0x%04X -> 0x%04X  %s  (backup: %s)'
                  % (stored, want, f, b))
        else:
            print('  BAD    stored 0x%04X, should be 0x%04X  %s'
                  % (stored, want, f))
    if mode == 'check' and bad:
        print('\n%d file(s) have a wrong checksum. Run with "fix" to repair.'
              % bad)
    if broken:
        print('\n%d file(s) are missing or damaged; "fix" cannot repair '
              'those. Copy them again or use a backup.' % broken)
    return 1 if broken or (bad and mode == 'check') else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
