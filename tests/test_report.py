"""
tests/test_report.py — mps10_report: bank-to-text report, linker and diff.

Hermetic: synthetic banks in a temp dir.
"""
import os
import sys
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_report as R            # noqa: E402
import helpers                      # noqa: E402


class TestReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.a = helpers.synth_bank(os.path.join(self.tmp, 'A'), with_wavs=True)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_sections_and_good_checksums(self):
        out = R.report(self.a)
        for sec in ('FILES', 'SAMPLES', 'INSTRUMENTS', 'KITS', 'CHECKS'):
            self.assertIn(sec, out)
        self.assertNotIn('wrong checksum', out)

    def test_flags_wrong_checksum(self):
        p = os.path.join(self.a, 'user_kit.dat')
        b = bytearray(open(p, 'rb').read())
        F.recompute_checksum(b)
        b[0x10] ^= 1
        open(p, 'wb').write(b)
        self.assertIn('user_kit.dat: wrong checksum', R.report(self.a))

    def test_full_and_diff(self):
        self.assertIn('FILES', R.report(self.a, full=True))
        b = os.path.join(self.tmp, 'B')
        shutil.copytree(self.a, b)
        self.assertIsInstance(R.diff(self.a, b), str)
        p = os.path.join(b, 'user_kit.dat')
        buf = bytearray(open(p, 'rb').read())
        buf[F.HEADER_SIZE + 5] ^= 0xFF
        F.recompute_checksum(buf)
        open(p, 'wb').write(buf)
        self.assertNotEqual(R.diff(self.a, self.a), R.diff(self.a, b))


if __name__ == '__main__':
    unittest.main()
