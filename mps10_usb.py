"""
mps10_usb.py — put a bank on a USB flash drive the way the MPS-10 expects.

The MPS-10 (system 2.x) writes and reads "All User Data" sets here:

    <drive>/MPS_10/ALL_DATA2/<Name>/
        user_kit.dat  user_instrument.dat  user_sample.dat  user_global.dat
        user_instcategory.dat  user_samplecategory.dat  user_recorder.dat
        startup_param.dat  LOOPER/TRACK/  SAMPLE/0000.WAV ...

LOOPER/TRACK/ is created even when empty, as the device does: a set without
it got "Import Error" on the device.

(The owner's manual says ``ALL_DATA``; the folders the device itself wrote
on dave's drive are ``ALL_DATA2`` and ``UTILITY2``, so that is what is used.)
Next to it the device keeps ``MPS_10/SAMPLE`` (WAVs to import),
``MPS_10/LOOPER`` and ``MPS_10/UTILITY2``.

On the device: UTILITY > Import & Export > All User Data > Import, pick the
folder, Execute. That replaces ALL user data on the MPS-10.
"""
import glob
import os
import re
import shutil
import string
import sys

import mps10_bank as MBK
import mps10_format as F
import mps10_settings as S

DEVICE_DIR = 'MPS_10'
ALL_DATA = 'ALL_DATA2'
NAME_MAX = 16
NAME_BAD = re.compile(r'[^A-Za-z0-9 _\-]')


def clean_bank_name(name):
    """Single-byte letters, digits, space, _ and - only (the manual warns
    about other characters), at most NAME_MAX characters."""
    return NAME_BAD.sub('', name or '').strip()[:NAME_MAX].strip()


def find_drives():
    """Mounted removable-looking volumes: [(label, path)]."""
    out = []
    if sys.platform == 'darwin':
        for p in sorted(glob.glob('/Volumes/*')):
            try:
                if os.path.realpath(p) == '/' or not os.path.ismount(p):
                    continue
            except OSError:
                continue
            out.append((os.path.basename(p), p))
    elif sys.platform.startswith('win'):
        for letter in string.ascii_uppercase[3:]:          # skip A-C
            p = '%s:\\' % letter
            if os.path.exists(p):
                out.append((p, p))
    else:
        user = os.environ.get('USER', '')
        for base in ('/media/%s' % user, '/run/media/%s' % user, '/media',
                     '/mnt'):
            for p in sorted(glob.glob(base + '/*')):
                if os.path.ismount(p) and (p, p) not in out:
                    out.append((os.path.basename(p), p))
    return out


def drive_root(path):
    """Accept the drive itself, its MPS_10 folder, ALL_DATA2, or a bank in
    it, and return the drive root."""
    p = os.path.abspath(path.rstrip('/\\') or path)
    parts = []
    head = p
    for _ in range(3):
        parts.append(os.path.basename(head).upper())
        head = os.path.dirname(head)
    if parts[0] == DEVICE_DIR:
        return os.path.dirname(p)
    if parts[0] in (ALL_DATA, 'ALL_DATA') and parts[1] == DEVICE_DIR:
        return os.path.dirname(os.path.dirname(p))
    if parts[1] in (ALL_DATA, 'ALL_DATA') and parts[2] == DEVICE_DIR:
        return os.path.dirname(os.path.dirname(os.path.dirname(p)))
    return p


def bank_dir(root, name):
    return os.path.join(root, DEVICE_DIR, ALL_DATA, name)


def existing_banks(root):
    d = os.path.join(root, DEVICE_DIR, ALL_DATA)
    try:
        return sorted(n for n in os.listdir(d)
                      if not n.startswith('.') and
                      os.path.isdir(os.path.join(d, n)))
    except OSError:
        return []


def bank_subdirs(bank):
    """Relative paths of every folder in the bank (empty ones too), minus
    the editor's backups and hidden folders."""
    skip_dirs = {S.backup_subdir()}
    out = []
    for root, dirs, _files in os.walk(bank.path):
        rel = os.path.relpath(root, bank.path)
        dirs[:] = sorted(d for d in dirs if not d.startswith('.')
                         and not (rel == '.' and d in skip_dirs))
        out.extend(os.path.normpath(os.path.join(rel, d)) for d in dirs)
    return out


def bank_files(bank):
    """[(src, rel)] of the non-.dat files that make up the bank: SAMPLE/,
    LOOPER/, startup_param.dat ... Skips the editor's backups and hidden
    files (.DS_Store, ._*)."""
    own = set(bank.FILES.values())
    skip_dirs = {S.backup_subdir()}
    out = []
    for root, dirs, files in os.walk(bank.path):
        rel = os.path.relpath(root, bank.path)
        dirs[:] = sorted(d for d in dirs if not d.startswith('.')
                         and not (rel == '.' and d in skip_dirs))
        for fn in sorted(files):
            if fn.startswith('.') or (rel == '.' and fn in own):
                continue
            out.append((os.path.join(root, fn),
                        os.path.normpath(os.path.join(rel, fn))))
    return out


def plan(bank, root, name):
    """What an export would do: dict with dest, files, bytes, free,
    exists, formatted (the drive has an MPS_10 folder), warnings."""
    name = clean_bank_name(name)
    dest = bank_dir(root, name) if name else ''
    files = bank_files(bank)
    size = sum(os.path.getsize(s) for s, _r in files)
    size += sum(len(b) for b in bank.buf.values() if b is not None)
    try:
        free = shutil.disk_usage(root).free
    except OSError:
        free = None
    info = {'name': name, 'dest': dest, 'files': len(files) +
            sum(1 for b in bank.buf.values() if b is not None),
            'wavs': sum(1 for _s, r in files if r.upper().endswith('.WAV')),
            'bytes': size, 'free': free,
            'exists': bool(dest) and os.path.isdir(dest),
            'formatted': os.path.isdir(os.path.join(root, DEVICE_DIR)),
            'warnings': []}
    w = info['warnings']
    if not name:
        w.append('Type a name for the bank (letters, numbers, space, _ -).')
    if not os.path.isdir(root):
        w.append('The drive or folder does not exist.')
    if free is not None and free < size:
        w.append('Not enough free space on the drive.')
    wav_bytes = sum(os.path.getsize(s) for s, r in files
                    if r.upper().endswith('.WAV'))
    info['wav_bytes'] = wav_bytes
    if wav_bytes > F.IMPORT_SAMPLE_LIMIT:
        w.append('The samples total %s. The MPS-10 refuses to import an All '
                 'User Data set with more than about %s of samples ("Import '
                 'Error"). Import the WAVs with UTILITY > Import & Export > '
                 'SAMPLE instead, or use fewer samples.'
                 % (human(wav_bytes), human(F.IMPORT_SAMPLE_LIMIT)))
    if not info['formatted']:
        w.append('No MPS_10 folder on this drive yet. The manual says to '
                 'format the drive on the MPS-10 first; the folders will be '
                 'created anyway.')
    if info['exists']:
        w.append('%s already exists on the drive and will be replaced.'
                 % name)
    return info


def _clean_mac_files(top):
    """Remove .DS_Store and AppleDouble ._ files macOS leaves on FAT
    drives; the MPS-10 would list or trip over them."""
    n = 0
    for root, dirs, files in os.walk(top):
        for fn in files:
            if fn == '.DS_Store' or fn.startswith('._'):
                try:
                    os.remove(os.path.join(root, fn))
                    n += 1
                except OSError:
                    pass
    return n


def export(bank, root, name, progress=None):
    """Write the bank (its current, possibly unsaved, state) to
    <root>/MPS_10/ALL_DATA2/<name>/ with fresh checksums. An existing
    folder of that name is replaced. *progress(done, total)* is called as
    files are copied. Returns the destination folder."""
    name = clean_bank_name(name)
    if not name:
        raise ValueError('The bank needs a name.')
    if not os.path.isdir(root):
        raise ValueError('No such drive or folder: %s' % root)
    dest = bank_dir(root, name)
    if os.path.abspath(dest) == os.path.abspath(bank.path):
        raise ValueError('That is the bank you are editing; use WRITE.')
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    for sub in ('SAMPLE', 'LOOPER', 'UTILITY2'):      # as the device makes
        os.makedirs(os.path.join(root, DEVICE_DIR, sub), exist_ok=True)
    files = bank_files(bank)
    total = len(files)
    for i, (src, rel) in enumerate(files):
        dst = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)              # data only: no Mac metadata
        if progress and (i % 10 == 0 or i == total - 1):
            progress(i + 1, total)
    for rel in bank_subdirs(bank):              # empty folders too
        os.makedirs(os.path.join(dest, rel), exist_ok=True)
    os.makedirs(os.path.join(dest, S.sample_subdir()), exist_ok=True)
    MBK.ensure_device_dirs(dest)                # LOOPER/TRACK, SAMPLE
    for kind, buf in bank.buf.items():
        if buf is None:
            continue
        out = bytearray(buf)
        F.device_fixups(kind, out)
        F.recompute_checksum(out)
        with open(os.path.join(dest, bank.FILES[kind]), 'wb') as fh:
            fh.write(out)
    _clean_mac_files(os.path.join(root, DEVICE_DIR))
    return dest


def human(n):
    if n is None:
        return '?'
    for unit in ('bytes', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return ('%d %s' % (n, unit)) if unit == 'bytes' else \
                ('%.1f %s' % (n, unit))
        n /= 1024.0
