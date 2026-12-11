"""
mps10_settings.py — machine-specific paths and folder names for the MPS-10 tools.

Personal locations used to be hard-coded throughout the scripts. They now live
in ``settings.json`` in the repository root, which is **gitignored** because it
holds your own iCloud / Korg folder locations. Copy ``settings.example.json``
to ``settings.json`` and set ``korgmps10_dir`` to get started.

Everything degrades gracefully: with no ``settings.json`` the built-in defaults
are used and personal paths resolve to ``''`` (the GUI then asks you to browse,
and the real-bank tests skip), so a fresh clone never crashes — you just point
``korgmps10_dir`` at your export folder.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
# settings.json lives in the repository root, next to mps10_gui.py
ROOT = os.path.dirname(HERE)
SETTINGS_PATH = os.path.join(ROOT, 'settings.json')
EXAMPLE_PATH = os.path.join(ROOT, 'settings.example.json')

# Device export layout below korgmps10_dir, used to derive the default bank.
BANK_SUBPATH = ('MPS_10', 'ALL_DATA2', 'User02')

# Built-in defaults. Personal paths start empty; settings.json overrides them.
DEFAULTS = {
    'korgmps10_dir': '',            # absolute path to your KorgMPS10 export folder
    'default_bank': '',             # optional; '' → derived from korgmps10_dir
    'backup_subdir': '_mps10_backups',
    'sample_subdir': 'SAMPLE',
}

_cache = None


def load(force=False):
    """settings.json merged over DEFAULTS. Cached after the first call."""
    global _cache
    if _cache is not None and not force:
        return _cache
    merged = dict(DEFAULTS)
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                merged.update({k: v for k, v in data.items() if v is not None})
        except (OSError, ValueError):
            pass
    _cache = merged
    return _cache


def get(key, default=None):
    """Value for *key* (settings.json wins over the built-in default)."""
    return load().get(key, DEFAULTS.get(key, default))


def korgmps10_dir():
    """Root KorgMPS10 folder (the iCloud export location). '' if unset."""
    return get('korgmps10_dir') or ''


def default_bank():
    """Default bank dir: explicit 'default_bank', else
    <korgmps10_dir>/MPS_10/ALL_DATA2/User02. '' when korgmps10_dir is unset."""
    bank = get('default_bank')
    if bank:
        return bank
    root = korgmps10_dir()
    if not root:
        return ''
    return os.path.join(root, *BANK_SUBPATH)


def backup_subdir():
    """Folder inside a bank that holds backup snapshots."""
    return get('backup_subdir')


def sample_subdir():
    """Folder inside a bank that holds the sample .WAV files."""
    return get('sample_subdir')

def save(updates):
    """Merge *updates* into settings.json (created if missing) and the
    cache. Used for editor preferences such as the pad sound settings.
    Returns True when the file was written."""
    global _cache
    data = {}
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
    data.update(updates)
    load().update(updates)
    try:
        with open(SETTINGS_PATH, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write('\n')
        return True
    except OSError:
        return False
