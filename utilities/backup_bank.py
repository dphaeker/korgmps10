"""
backup_bank.py — make a backup of an MPS-10 user bank's .dat files.

Usage:
    python3 utilities/backup_bank.py [BANK_DIR] [--force] [--list]

BANK_DIR defaults to the bank set in settings.json. --force makes a new snapshot
even if one with identical content already exists. --list shows existing
snapshots.
"""
import os
import sys

import mps10_backup as B
import mps10_settings as S


def main(argv):
    args = [a for a in argv if not a.startswith('--')]
    force = '--force' in argv
    show_list = '--list' in argv
    bank = os.path.abspath(args[0]) if args else S.default_bank()

    if not os.path.isdir(bank):
        print('Not a folder: %s' % bank)
        return 2

    if show_list:
        snaps = B.list_backups(bank)
        if not snaps:
            print('No backups yet for: %s' % bank)
        for d in snaps:
            print('  %s' % os.path.basename(d))
        return 0

    dest = B.create_backup(bank, label='manual', force=force)
    if dest is None:
        print('No .dat files found in %s — nothing to back up.' % bank)
        return 1
    n = len(B.dat_files(dest))
    print('Backup created (%d .dat files):' % n)
    print('  %s' % dest)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
