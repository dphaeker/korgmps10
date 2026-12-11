"""
tests/test_checksum.py — the 16-bit .dat header checksum.

The checksum at header 0x10 is an Internet-style checksum of the payload
(little-endian 16-bit words, carry folded back ONCE, inverted). It differs
from RFC 1071 only when that single fold carries again. The vectors below
are real device-made files from an MPS-10 "All User Data" export.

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
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_bank as G              # noqa: E402
import mps10_checksum as C          # noqa: E402
import helpers                      # noqa: E402


def dat(magic, payload, checksum=0, count=1, version=0):
    h = bytearray(0x200)
    h[0:4] = magic
    struct.pack_into('<IIIH', h, 4, len(payload), version, count, checksum)
    return bytearray(h) + bytearray(payload)


# (magic, payload hex, checksum the device wrote)
DEVICE_VECTORS = [
    (b'iSUP', '64' + '00' * 1023, 0xFF9B),          # startup_param (User01)
    (b'iSUP', '68' + '00' * 1023, 0xFF97),          # startup_param (User02)
    (b'iREC', '00010000000000000102020000000000001b0100e02e0000', 0xB31B),
    (b'iLPR', '641b0100cc29030000000000000000000064643000000000000000000100'
              '01000c0054004600000000001e00000000000000000000000000000000000000'
              '0000000000000000000000000000000000000000000000000000500000000000'
              '0000500000000000000050000000000000005000000000000000', 0x2461),
]


class TestAlgorithm(unittest.TestCase):
    def test_device_vectors(self):
        for magic, hx, want in DEVICE_VECTORS:
            buf = dat(magic, bytes.fromhex(hx))
            self.assertEqual(F.compute_checksum(buf), want, magic)

    def test_end_around_carry(self):
        # 0xFFFF + 0x0002 = 0x10001 -> folds to 0x0002 -> ~ = 0xFFFD
        buf = dat(b'iTST', b'\xff\xff\x02\x00')
        self.assertEqual(F.compute_checksum(buf), 0xFFFD)

    def test_single_fold_like_the_device(self):
        # 0xFFFF + 0xFFFF + 0x0001 = 0x1FFFF. One fold: 0xFFFF + 1 = 0x10000,
        # low 16 bits 0x0000, ~ = 0xFFFF. RFC 1071 would fold again (0x0001,
        # ~ = 0xFFFE). The MPS-10 writes and expects the one-fold value; files
        # carrying the RFC value were refused with "Import Error" on import.
        buf = dat(b'iTST', b'\xff\xff\xff\xff\x01\x00')
        self.assertEqual(F.compute_checksum(buf), 0xFFFF)
        self.assertFalse(F.verify_checksum(dat(b'iTST', b'\xff\xff\xff\xff\x01\x00',
                                               checksum=0xFFFE)))

    def test_odd_length_padded(self):
        buf = dat(b'iTST', b'\x01\x02\x03')
        self.assertEqual(F.compute_checksum(buf), ~(0x0201 + 0x0003) & 0xFFFF)

    def test_header_bytes_not_included(self):
        a = dat(b'iTST', b'\x10\x20')
        b = dat(b'iXYZ', b'\x10\x20', checksum=0xABCD, count=7)
        self.assertEqual(F.compute_checksum(a), F.compute_checksum(b))

    def test_recompute_writes_and_verifies(self):
        buf = dat(b'iREC', bytes.fromhex(DEVICE_VECTORS[2][1]), checksum=0x1234)
        self.assertFalse(F.verify_checksum(buf))
        self.assertEqual(F.recompute_checksum(buf), 0xB31B)
        self.assertEqual(buf[0x10:0x14], b'\x1b\xb3\x00\x00')
        self.assertTrue(F.verify_checksum(buf))

    def test_checksum_offset(self):
        self.assertEqual(F.checksum_offset(), 0x10)


class TestBankChecksum(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_cs_')
        self.dir = helpers.synth_bank(self.tmp)
        self.bank = G.Bank(self.dir, backup_on_load=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _edit_kit(self):
        F.set_field(self.bank.buf['kit'], F.record_offset('kit', 0) + 24,
                    'u8', 50)
        self.bank.mark_dirty('kit')

    def test_synthetic_bank_is_valid(self):
        self.assertEqual(self.bank.bad_checksums(), [])
        self.assertFalse(self.bank.needs_save())

    def test_save_kind_recomputes(self):
        self._edit_kit()
        _b, note = self.bank.save_kind('kit')
        self.assertIn('checksum recomputed', note)
        data = open(os.path.join(self.dir, 'user_kit.dat'), 'rb').read()
        self.assertTrue(F.verify_checksum(data))

    def test_save_copy_recomputes(self):
        self._edit_kit()
        out = tempfile.mkdtemp(dir=self.tmp)
        self.bank.save_copy(out)
        for fn in G.Bank.FILES.values():
            data = open(os.path.join(out, fn), 'rb').read()
            self.assertTrue(F.verify_checksum(data), fn)

    def test_bad_checksum_detected_and_fixed_by_save_all(self):
        p = os.path.join(self.dir, 'user_instrument.dat')
        data = bytearray(open(p, 'rb').read())
        struct.pack_into('<H', data, 0x10, F.stored_checksum(data) ^ 0x5555)
        open(p, 'wb').write(data)
        bank = G.Bank(self.dir, backup_on_load=False)
        self.assertEqual(bank.bad_checksums(), ['user_instrument.dat'])
        self.assertTrue(bank.needs_save())
        kinds = [k for k, _b, _n in bank.save_all()]
        self.assertEqual(kinds, ['instrument'])
        self.assertTrue(F.verify_checksum(open(p, 'rb').read()))
        self.assertEqual(bank.bad_checksums(), [])


class TestChecksumCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_cli_')
        self.dir = helpers.synth_bank(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_check_and_fix(self):
        p = os.path.join(self.dir, 'user_kit.dat')
        data = bytearray(open(p, 'rb').read())
        struct.pack_into('<H', data, 0x10, 0)
        open(p, 'wb').write(data)
        with open(os.devnull, 'w') as null:
            old, sys.stdout = sys.stdout, null
            try:
                self.assertEqual(C.main(['check', self.dir]), 1)
                self.assertEqual(C.main(['fix', self.dir]), 0)
                self.assertEqual(C.main(['check', self.dir]), 0)
            finally:
                sys.stdout = old
        fixed = open(p, 'rb').read()
        self.assertTrue(F.verify_checksum(fixed))
        self.assertEqual(fixed[0x200:], bytes(data[0x200:]))   # payload intact
        bdir = os.path.join(self.dir, C.MB.BACKUP_ROOT_NAME)
        self.assertTrue(any(f.startswith('user_kit.dat.')
                            for f in os.listdir(bdir)))


if __name__ == '__main__':
    unittest.main()
