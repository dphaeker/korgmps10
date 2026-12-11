"""
tests/test_checksum.py — the 16-bit checksum is unresolved, so the editor
preserves it verbatim. These tests lock that behaviour in and prove the
recompute_checksum() hook is the single drop-in point for a future algorithm.

Hermetic: synthetic banks in a temp dir. Never touches the real bank.
"""
import os
import sys
import struct
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_bank as G                      # noqa: E402
import helpers                      # noqa: E402


class TestChecksumHook(unittest.TestCase):
    def test_recompute_returns_none(self):
        self.assertIsNone(F.recompute_checksum(bytearray(1024)))

    def test_checksum_offset(self):
        self.assertEqual(F.checksum_offset(), 0x10)

    def test_hook_is_pluggable(self):
        orig = F.recompute_checksum
        tmp = tempfile.mkdtemp(prefix='mps10_hook_')
        try:
            F.recompute_checksum = lambda buf: 0xBEEF
            d = helpers.synth_bank(tmp)
            bank = G.Bank(d, backup_on_load=False)
            bank.mark_dirty('kit')
            _bpath, note = bank.save_kind('kit')
            self.assertIn('checksum recomputed', note)
        finally:
            F.recompute_checksum = orig
            shutil.rmtree(tmp, ignore_errors=True)


class TestChecksumPreserved(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_pres_')
        self.dir = helpers.synth_bank(self.tmp)
        self.bank = G.Bank(self.dir, backup_on_load=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_edit_does_not_touch_checksum(self):
        before = bytes(self.bank.buf['kit'][0x10:0x14])
        base = F.record_offset('kit', 0)
        F.set_field(self.bank.buf['kit'], base + 24, 'u8', 50)
        after = bytes(self.bank.buf['kit'][0x10:0x14])
        self.assertEqual(before, after)
        self.assertEqual(struct.unpack_from('<H', after, 0)[0],
                         helpers.CHECKSUM)

    def test_save_copy_preserves_checksum(self):
        base = F.record_offset('kit', 0)
        F.set_field(self.bank.buf['kit'], base + 24, 'u8', 50)
        out = tempfile.mkdtemp(dir=self.tmp)
        try:
            self.bank.save_copy(out)
            new = open(os.path.join(out, 'user_kit.dat'), 'rb').read()
            self.assertEqual(struct.unpack_from('<H', new, 0x10)[0],
                             helpers.CHECKSUM)
        finally:
            shutil.rmtree(out, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
