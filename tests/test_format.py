"""
tests/test_format.py — hermetic tests for the mps10_format data model.

No GUI, no real bank, no disk writes. Verifies the record layout, namespaces,
field descriptors (in-range + non-overlapping), typed accessors round-trip,
and the enum option lists.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import helpers                      # noqa: E402


def _field_size(f):
    k = f['kind']
    if k == 'name':
        return f.get('size', 24)
    if k in ('u32', 's32'):
        return 4
    if k in ('u16', 's16'):
        return 2
    return 1                          # u8, s8, enum


def _storage_kind(f):
    return 'u8' if f['kind'] == 'enum' else f['kind']


def _probe_value(f):
    k = f['kind']
    if k == 'name':
        return 'PROBE'
    if k == 'enum':
        return f['opts'][0][0]
    if k == 'u8':
        return 0x7F
    if k == 's8':
        return -0x40
    if k == 'u16':
        return 0xABCD
    if k == 's16':
        return -0x4321
    if k == 'u32':
        return 0x12345678
    raise AssertionError('unhandled kind %r' % k)


class TestNamespaces(unittest.TestCase):
    def test_user_bases(self):
        self.assertEqual(F.SAMPLE_USER_BASE, 0x2400)
        self.assertEqual(F.INST_USER_BASE, 0x0BB8)
        self.assertEqual(F.KIT_USER_BASE, 0x064)

    def test_ranges_are_ordered(self):
        self.assertLess(F.SAMPLE_USER_BASE, F.SAMPLE_USER_END)
        self.assertLess(F.INST_USER_BASE, F.INST_USER_END)
        self.assertLess(F.KIT_USER_BASE, F.KIT_USER_END)

    def test_record_sizes(self):
        self.assertEqual(F.RECORD_SIZE['sample'], 64)
        self.assertEqual(F.RECORD_SIZE['instrument'], 544)
        self.assertEqual(F.RECORD_SIZE['kit'], 880)
        self.assertEqual(F.RECORD_SIZE['category'], 26)

    def test_record_counts(self):
        self.assertEqual(F.RECORD_COUNT['sample'], 10000)
        self.assertEqual(F.RECORD_COUNT['instrument'], 2000)
        self.assertEqual(F.RECORD_COUNT['kit'], 100)
        self.assertEqual(F.RECORD_COUNT['category'], 128)

    def test_record_file_mapping(self):
        self.assertEqual(F.RECORD_FILE['sample'], 'user_sample.dat')
        self.assertEqual(F.RECORD_FILE['instrument'], 'user_instrument.dat')
        self.assertEqual(F.RECORD_FILE['kit'], 'user_kit.dat')
        self.assertIsNone(F.RECORD_FILE['category'])


class TestFieldTables(unittest.TestCase):
    def test_fields_within_record(self):
        for kind, recsize in F.RECORD_SIZE.items():
            for f in F.RECORD_FIELDS[kind]:
                sz = _field_size(f)
                self.assertGreaterEqual(f['off'], 0, (kind, f['label']))
                self.assertLessEqual(f['off'] + sz, recsize,
                                     '%s.%s out of range' % (kind, f['label']))

    def test_no_field_overlap(self):
        for kind, recsize in F.RECORD_SIZE.items():
            ivs = sorted((f['off'], f['off'] + _field_size(f), f['label'])
                         for f in F.RECORD_FIELDS[kind])
            for a, b in zip(ivs, ivs[1:]):
                self.assertLessEqual(a[1], b[0],
                                     '%s overlap %s / %s' % (kind, a, b))

    def test_every_record_has_name_and_flag(self):
        for kind, fields in F.RECORD_FIELDS.items():
            labels = [f['label'] for f in fields]
            self.assertTrue(any(f['kind'] == 'name' for f in fields), kind)
            self.assertTrue(any('Flag' in l or 'Type' in l for l in labels), kind)


class TestAccessors(unittest.TestCase):
    def _roundtrip(self, kind):
        recsize = F.RECORD_SIZE[kind]
        buf = bytearray(F.HEADER_SIZE + recsize)
        base = F.record_offset(kind, 0)
        for f in F.RECORD_FIELDS[kind]:
            sk = _storage_kind(f)
            val = _probe_value(f)
            F.set_field(buf, base + f['off'], sk, val)
            got = F.get_field(buf, base + f['off'], sk)
            self.assertEqual(got, val, '%s.%s' % (kind, f['label']))

    def test_roundtrip_sample(self):
        self._roundtrip('sample')

    def test_roundtrip_instrument(self):
        self._roundtrip('instrument')

    def test_roundtrip_kit(self):
        self._roundtrip('kit')

    def test_roundtrip_category(self):
        self._roundtrip('category')


class TestRecordHelpers(unittest.TestCase):
    def setUp(self):
        self.buf = bytearray(helpers.synth_dat('sample', ('KICK1', 'SNARE')))

    def test_record_offset(self):
        self.assertEqual(F.record_offset('sample', 0), F.HEADER_SIZE)
        self.assertEqual(F.record_offset('sample', 1),
                         F.HEADER_SIZE + F.RECORD_SIZE['sample'])
        self.assertEqual(F.record_offset('kit', 3),
                         F.HEADER_SIZE + 3 * F.RECORD_SIZE['kit'])

    def test_read_name(self):
        self.assertEqual(F.read_name(self.buf, 'sample', 0), 'KICK1')
        self.assertEqual(F.read_name(self.buf, 'sample', 1), 'SNARE')
        self.assertEqual(F.read_name(self.buf, 'sample', 2), '')

    def test_is_valid(self):
        self.assertTrue(F.is_valid(self.buf, 'sample', 0))
        self.assertTrue(F.is_valid(self.buf, 'sample', 1))
        self.assertFalse(F.is_valid(self.buf, 'sample', 2))   # 0xFF flag


class TestEnumLists(unittest.TestCase):
    def test_beat_opts(self):
        opts = F.beat_opts()
        self.assertEqual(len(opts), 120)          # 5 groups x 24
        self.assertEqual([v for v, _ in opts], list(range(120)))
        self.assertTrue(all(isinstance(s, str) for _, s in opts))

    def test_category_opts(self):
        opts = F.category_opts()
        self.assertEqual(len(opts), 256)          # 0x00-0xFF
        self.assertEqual(opts[0], (0, 'P000'))
        self.assertEqual(opts[0x80], (0x80, 'U000'))
        self.assertEqual(opts[0xFF], (0xFF, 'U127'))

    def test_padnum(self):
        self.assertEqual(len(F.PADNUM), 15)       # 10 pads + 4 triggers + pedal
        self.assertEqual(len(F.PADNUM_FF), 16)
        self.assertEqual(F.PADNUM_FF[0], (0xFF, 'No Assign'))

    def test_valid(self):
        self.assertIn((0x00, 'valid'), F.VALID)
        self.assertIn((0xFF, 'invalid'), F.VALID)


if __name__ == '__main__':
    unittest.main()
