"""
tests/test_bank.py — tests for the mps10_bank.Bank edit/backup/save model.

Hermetic: a synthetic bank lives in a temp dir, so every write (save_kind,
save_copy, load-time backup) lands in temp. The real bank is only read by
TestRealBank, which skips cleanly when it is absent. Nothing here ever writes
to the real bank.
"""
import os
import sys
import struct
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_bank as G                      # noqa: E402
import mps10_backup as MB           # noqa: E402
import helpers                      # noqa: E402


class TestBankSynth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='mps10_bank_')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        # fresh copy per test so writes do not leak between tests
        self.work = tempfile.mkdtemp(prefix='mps10_work_', dir=self.tmp)
        self.dir = helpers.synth_bank(self.work, with_wavs=True)
        self.bank = G.Bank(self.dir, backup_on_load=False)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_load_all_buffers(self):
        for kind in G.Bank.FILES:
            self.assertIsNotNone(self.bank.buf[kind], kind)
        # sizes match the on-disk files
        for kind, fn in G.Bank.FILES.items():
            disk = os.path.getsize(os.path.join(self.dir, fn))
            self.assertEqual(len(self.bank.buf[kind]), disk, kind)

    def test_load_backup_on_load(self):
        b = G.Bank(self.dir, backup_on_load=True)
        self.assertIsNotNone(b.backup_path)
        self.assertTrue(os.path.isdir(b.backup_path))
        files = os.listdir(b.backup_path)
        for fn in G.Bank.FILES.values():
            self.assertIn(fn, files)
        self.assertIn('manifest.json', files)

    def test_backup_dedup_and_force(self):
        p1 = MB.create_backup(self.dir, 'load')
        p2 = MB.create_backup(self.dir, 'load')      # identical content
        self.assertEqual(p1, p2)                      # de-duplicated
        p3 = MB.create_backup(self.dir, 'load', force=True)
        self.assertNotEqual(p1, p3)                    # forced => new folder

    def test_changed_bytes_zero_on_fresh(self):
        for kind in G.Bank.FILES:
            self.assertEqual(self.bank.changed_bytes(kind), 0, kind)
        self.assertEqual(self.bank.dirty, set())

    def test_mark_dirty(self):
        self.bank.mark_dirty('kit')
        self.assertTrue(self.bank.is_dirty('kit'))
        self.assertIn('kit', self.bank.dirty)

    def test_edit_then_changed_bytes(self):
        # record 0, KIT Level (offset 24, u8): 0x00 -> 50  => 1 byte changed
        base = F.record_offset('kit', 0)
        F.set_field(self.bank.buf['kit'], base + 24, 'u8', 50)
        self.bank.mark_dirty('kit')
        self.assertEqual(self.bank.changed_bytes('kit'), 1)

    def test_wav_map_built(self):
        # synthetic bank has SAMPLE/0000-0002.WAV (1000/2000/3000 frames)
        self.assertEqual(sorted(self.bank.wav_by_frames.keys()),
                         [1000, 2000, 3000])
        self.assertEqual(len(self.bank.wav_files), 3)

    def test_save_copy_updates_checksum_and_only_edits(self):
        base = F.record_offset('kit', 0)
        F.set_field(self.bank.buf['kit'], base + 24, 'u8', 50)   # 1 byte
        out = tempfile.mkdtemp(dir=self.tmp)
        try:
            written = self.bank.save_copy(out)
            self.assertIn('user_kit.dat', written)
            orig = open(os.path.join(self.dir, 'user_kit.dat'), 'rb').read()
            new = open(os.path.join(out, 'user_kit.dat'), 'rb').read()
            self.assertEqual(len(orig), len(new))
            diff = [i for i in range(len(orig)) if orig[i] != new[i]]
            # only the edited byte and the checksum (u16 at 0x10) change
            self.assertEqual([i for i in diff if i >= 0x200], [base + 24])
            self.assertTrue(set(diff) - {base + 24} <= {0x10, 0x11})
            self.assertTrue(F.verify_checksum(new))
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_save_kind_writes_and_backs_up(self):
        base = F.record_offset('kit', 0)
        F.set_field(self.bank.buf['kit'], base + 24, 'u8', 77)
        self.bank.mark_dirty('kit')
        src = os.path.join(self.dir, 'user_kit.dat')
        before = open(src, 'rb').read()
        bpath, note = self.bank.save_kind('kit')
        after = open(src, 'rb').read()
        self.assertNotEqual(before, after)                 # file changed
        self.assertIn('checksum recomputed', note)
        self.assertIsNotNone(bpath)                        # backup made
        self.assertTrue(os.path.isfile(bpath))
        self.assertFalse(self.bank.is_dirty('kit'))       # dirty cleared
        # backup is byte-identical to the pre-save file
        self.assertEqual(open(bpath, 'rb').read(), before)


class TestRealBank(unittest.TestCase):
    """Read-only integration against the real User02 export. Skips if absent.
    Never writes to the real bank (backup_on_load=False, no save calls)."""

    @classmethod
    def setUpClass(cls):
        cls.dir = helpers.real_bank()
        if cls.dir is None:
            raise unittest.SkipTest('real bank not present')

    def test_load(self):
        b = G.Bank(self.dir, backup_on_load=False)
        for kind in ('sample', 'instrument', 'kit'):
            self.assertIsNotNone(b.buf[kind], kind)

    def test_wav_map_resolves(self):
        b = G.Bank(self.dir, backup_on_load=False)
        self.assertGreater(len(b.wav_files), 0)
        self.assertGreater(len(b.wav_by_frames), 0)

    def test_has_valid_records(self):
        b = G.Bank(self.dir, backup_on_load=False)
        for kind in ('sample', 'instrument', 'kit'):
            n = sum(1 for i in range(F.RECORD_COUNT[kind])
                    if F.is_valid(b.buf[kind], kind, i))
            self.assertGreater(n, 0, '%s has no valid records' % kind)


if __name__ == '__main__':
    unittest.main()
