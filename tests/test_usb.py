"""
tests/test_usb.py — saving a bank to a USB flash drive (mps10_usb).
"""
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_usb as U               # noqa: E402
from mps10_bank import Bank         # noqa: E402
import helpers                      # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False


class UsbCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_usb_')
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'User02'),
                                      with_wavs=True)
        # junk that must not reach the drive
        os.makedirs(os.path.join(self.dir, '_mps10_backups', 'x'))
        open(os.path.join(self.dir, '_mps10_backups', 'x', 'a.dat'),
             'wb').write(b'x')
        open(os.path.join(self.dir, '.DS_Store'), 'wb').write(b'x')
        os.makedirs(os.path.join(self.dir, 'LOOPER', 'TRACK'))
        open(os.path.join(self.dir, 'LOOPER', 'user_looper.dat'),
             'wb').write(b'L' * 10)
        open(os.path.join(self.dir, 'startup_param.dat'), 'wb').write(b'S')
        self.drive = os.path.join(self.tmp, 'USBDRIVE')
        os.makedirs(os.path.join(self.drive, 'MPS_10'))
        self.bank = Bank(self.dir, backup_on_load=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestUsb(UsbCase):
    def test_names_and_roots(self):
        self.assertEqual(U.clean_bank_name('My Kit/2!'), 'My Kit2')
        self.assertEqual(len(U.clean_bank_name('x' * 40)), U.NAME_MAX)
        d = self.drive
        for p in (d, d + '/MPS_10', d + '/MPS_10/ALL_DATA2',
                  d + '/MPS_10/ALL_DATA2/User01'):
            self.assertEqual(U.drive_root(p), d, p)
        self.assertEqual(U.bank_dir(d, 'A'),
                         os.path.join(d, 'MPS_10', 'ALL_DATA2', 'A'))

    def test_export_layout(self):
        ib = self.bank.buf['instrument']
        F.set_field(ib, F.record_offset('instrument', 0), 'name', 'EDITED', 24)
        self.bank.mark_dirty('instrument')
        p = U.plan(self.bank, self.drive, 'User03')
        self.assertFalse(p['exists'])
        self.assertTrue(p['formatted'])
        self.assertEqual(p['wavs'], 3)
        dest = U.export(self.bank, self.drive, 'User03')
        self.assertEqual(dest, os.path.join(self.drive, 'MPS_10', 'ALL_DATA2',
                                            'User03'))
        got = sorted(os.path.relpath(os.path.join(r, f), dest)
                     for r, _d, fs in os.walk(dest) for f in fs)
        self.assertIn('user_instrument.dat', got)
        self.assertIn(os.path.join('SAMPLE', '0002.WAV'), got)
        self.assertIn(os.path.join('LOOPER', 'user_looper.dat'), got)
        self.assertIn('startup_param.dat', got)
        self.assertFalse(any('_mps10_backups' in g or
                             os.path.basename(g).startswith('.') for g in got))
        for sub in ('SAMPLE', 'LOOPER', 'UTILITY2'):
            self.assertTrue(os.path.isdir(os.path.join(self.drive, 'MPS_10',
                                                       sub)))
        # unsaved edit included, checksum valid
        data = bytearray(open(os.path.join(dest, 'user_instrument.dat'),
                              'rb').read())
        self.assertEqual(F.read_name(data, 'instrument', 0), 'EDITED')
        fixed = bytearray(data)
        F.recompute_checksum(fixed)
        self.assertEqual(data, fixed)
        self.assertEqual(U.existing_banks(self.drive), ['User03'])
        # replacing removes stale files
        open(os.path.join(dest, 'SAMPLE', '9999.WAV'), 'wb').write(b'x')
        open(os.path.join(dest, '._junk'), 'wb').write(b'x')
        self.assertTrue(U.plan(self.bank, self.drive, 'User03')['exists'])
        U.export(self.bank, self.drive, 'User03')
        self.assertFalse(os.path.exists(os.path.join(dest, 'SAMPLE',
                                                     '9999.WAV')))
        self.assertFalse(os.path.exists(os.path.join(dest, '._junk')))

    def test_export_keeps_empty_folders(self):
        os.makedirs(os.path.join(self.dir, 'EXTRA', 'EMPTY'))
        dest = U.export(self.bank, self.drive, 'User04')
        for d in (('LOOPER', 'TRACK'), ('EXTRA', 'EMPTY'), ('SAMPLE',)):
            self.assertTrue(os.path.isdir(os.path.join(dest, *d)), d)

    def test_export_creates_track_folder_when_bank_lacks_it(self):
        os.rmdir(os.path.join(self.dir, 'LOOPER', 'TRACK'))
        dest = U.export(self.bank, self.drive, 'User05')
        self.assertTrue(os.path.isdir(os.path.join(dest, 'LOOPER', 'TRACK')))
        copy = os.path.join(self.tmp, 'copy2')
        self.bank.save_copy(copy)
        self.assertTrue(os.path.isdir(os.path.join(copy, 'LOOPER', 'TRACK')))

    def test_export_fixes_old_sample_records(self):
        sb = self.bank.buf['sample']
        o = F.record_offset('sample', 1)
        sb[o + F.SAMPLE_BYTE48] = 0          # as older versions wrote it
        dest = U.export(self.bank, self.drive, 'User06')
        data = open(os.path.join(dest, 'user_sample.dat'), 'rb').read()
        self.assertEqual(data[o + F.SAMPLE_BYTE48], 100)
        self.assertTrue(F.verify_checksum(data))

    def test_export_fixes_bpm_and_loop(self):
        sb = self.bank.buf['sample']
        o = F.record_offset('sample', 2)
        F.set_field(sb, o + 32, 'u32', 999)      # loop point with Loop Off
        F.set_field(sb, o + 38, 'u16', 0xFFFF)   # Measure Off ...
        F.set_field(sb, o + 40, 'u16', 13500)    # ... with BPM 135
        dest = U.export(self.bank, self.drive, 'User07')
        data = open(os.path.join(dest, 'user_sample.dat'), 'rb').read()
        self.assertEqual(F.get_field(data, o + 32, 'u32'), 0)
        self.assertEqual(F.get_field(data, o + 38, 'u16'), 1)
        self.assertEqual(F.get_field(data, o + 40, 'u16'), 13500)

    def test_plan_warns_over_import_limit(self):
        self.assertNotIn('Import Error',
                         ' '.join(U.plan(self.bank, self.drive, 'X')['warnings']))
        with mock.patch.object(F, 'IMPORT_SAMPLE_LIMIT', 100):
            w = ' '.join(U.plan(self.bank, self.drive, 'X')['warnings'])
        self.assertIn('Import Error', w)

    def test_plan_warnings(self):
        empty = os.path.join(self.tmp, 'BLANK')
        os.makedirs(empty)
        w = ' '.join(U.plan(self.bank, empty, '')['warnings'])
        self.assertIn('name', w)
        self.assertIn('format the drive', w)
        with self.assertRaises(ValueError):
            U.export(self.bank, empty, '')

    def test_save_copy_skips_backups(self):
        dest = os.path.join(self.tmp, 'copy')
        self.bank.save_copy(dest)
        self.assertFalse(os.path.exists(os.path.join(dest, '_mps10_backups')))
        self.assertTrue(os.path.exists(os.path.join(dest, 'LOOPER',
                                                    'user_looper.dat')))


class TestUsbDialog(UsbCase):
    def setUp(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        UsbCase.setUp(self)
        try:
            self.app = G.App(bank_path=self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        UsbCase.tearDown(self)

    def test_dialog_exports(self):
        dlg = self.app.save_to_usb(self.drive + '/MPS_10')
        self.app.update()
        self.assertEqual(dlg.name.get(), 'User02')
        self.assertIn(os.path.join('ALL_DATA2', 'User02'),
                      dlg.info.cget('text'))
        dlg.name.set('Drums 1')
        with mock.patch.object(G.messagebox, 'showinfo') as info:
            dlg.run()
        self.assertTrue(info.called)
        self.assertTrue(os.path.exists(os.path.join(
            self.drive, 'MPS_10', 'ALL_DATA2', 'Drums 1', 'user_kit.dat')))


if __name__ == '__main__':
    unittest.main()
