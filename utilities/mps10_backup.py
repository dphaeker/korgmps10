"""
mps10_backup.py — safe backup of an MPS-10 user bank's .dat files.

A backup is a timestamped folder holding copies of every *.dat in the bank
plus a manifest.json (content hash + file list). create_backup() de-duplicates
by content hash so re-loading an unchanged bank does not pile up folders; pass
force=True for an explicit manual snapshot.

The .dat files are the device state; the SAMPLE/*.WAV audio is *not* copied
(they are large and are separate source files).
"""
import os
import glob
import json
import shutil
import time
import hashlib

import mps10_settings as S

# Folder name for backup snapshots, from settings.json (no longer hard-coded).
BACKUP_ROOT_NAME = S.backup_subdir()


def dat_files(bank_dir):
    """Sorted list of every .dat file directly inside bank_dir."""
    return sorted(glob.glob(os.path.join(bank_dir, '*.dat')))


def content_hash(bank_dir):
    """SHA-256 over (filename + bytes) of all .dat files."""
    h = hashlib.sha256()
    for p in dat_files(bank_dir):
        h.update(os.path.basename(p).encode('utf-8'))
        with open(p, 'rb') as fh:
            h.update(fh.read())
    return h.hexdigest()


def _backup_root(bank_dir):
    root = os.path.join(bank_dir, BACKUP_ROOT_NAME)
    os.makedirs(root, exist_ok=True)
    return root


def _existing_snapshots(root):
    """Newest-first list of snapshot sub-directories that have a manifest."""
    out = []
    for name in sorted(os.listdir(root), reverse=True):
        d = os.path.join(root, name)
        if os.path.isdir(d) and os.path.isfile(os.path.join(d, 'manifest.json')):
            out.append(d)
    return out


def create_backup(bank_dir, label='load', force=False):
    """Snapshot all .dat files. Returns the backup folder path, or None if the
    bank has no .dat files. De-duplicates by content hash unless force=True."""
    bank_dir = os.path.abspath(bank_dir)
    srcs = dat_files(bank_dir)
    if not srcs:
        return None
    root = _backup_root(bank_dir)
    chash = content_hash(bank_dir)
    if not force:
        for d in _existing_snapshots(root):
            try:
                with open(os.path.join(d, 'manifest.json')) as fh:
                    if json.load(fh).get('hash') == chash:
                        return d          # identical snapshot already exists
            except Exception:
                pass
    stamp = time.strftime('%Y%m%d_%H%M%S')
    dest = os.path.join(root, '%s_%s' % (stamp, label))
    base, n = dest, 1
    while os.path.exists(dest):
        dest = '%s_%d' % (base, n)
        n += 1
    os.makedirs(dest)
    for p in srcs:
        shutil.copy2(p, os.path.join(dest, os.path.basename(p)))
    manifest = {
        'hash': chash,
        'label': label,
        'time': stamp,
        'bank': bank_dir,
        'files': [os.path.basename(p) for p in srcs],
    }
    with open(os.path.join(dest, 'manifest.json'), 'w') as fh:
        json.dump(manifest, fh, indent=2)
    return dest


def latest_backup(bank_dir):
    """Newest snapshot folder, or None."""
    snaps = _existing_snapshots(_backup_root(bank_dir))
    return snaps[0] if snaps else None


def list_backups(bank_dir):
    return _existing_snapshots(_backup_root(bank_dir))
