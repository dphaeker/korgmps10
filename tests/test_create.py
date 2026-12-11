"""
tests/test_create.py — tests for the new-record creation helpers and the
editable region fields added for sample import / instrument creation.

Hermetic: synthetic buffers only; nothing here touches the real bank.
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


class TestFindFreeSlot(unittest.TestCase):
    def test_sample_first_free(self):
        buf = bytearray(helpers.synth_dat('sample', ('KICK1', 'SNARE', 'HAT')))
        self.assertEqual(F.find_free_slot(buf, 'sample'), 3)

    def test_instrument_first_free(self):
        buf = bytearray(helpers.synth_dat('instrument', ('JR3 KIT', 'PAD INST')))
        self.assertEqual(F.find_free_slot(buf, 'instrument'), 2)


class TestRegionFieldsEditable(unittest.TestCase):
    def test_start_end_loop_are_editable_u32(self):
        by_label = {f['label']: f for f in F.SAMPLE_FIELDS}
        for lab in ('Start Point', 'End Point', 'Loop Point'):
            f = by_label[lab]
            self.assertEqual(f['kind'], 'u32', lab)
            self.assertFalse(f.get('ro'), lab)   # no longer read-only


class TestCreateSampleRecord(unittest.TestCase):
    def setUp(self):
        self.buf = bytearray(
            helpers.synth_dat('sample', ('KICK1', 'SNARE', 'HAT')))

    def test_creates_valid_record_with_correct_fields(self):
        idx = F.find_free_slot(self.buf, 'sample')
        F.create_sample_record(self.buf, idx, 'MY CYMBAL', frames=5000,
                               beat=27, measure=0xFFFF, bpm=0, category=0x80)
        o = F.record_offset('sample', idx)
        self.assertTrue(F.is_valid(self.buf, 'sample', idx))
        self.assertEqual(F.read_name(self.buf, 'sample', idx), 'MY CYMBAL')
        self.assertEqual(F.get_field(self.buf, o + 24, 'u32'), 0)        # Start
        self.assertEqual(F.get_field(self.buf, o + 28, 'u32'), 4999)     # End
        self.assertEqual(F.get_field(self.buf, o + 32, 'u32'), 0)        # Loop
        self.assertEqual(self.buf[o + 36], 0)                            # Loop Off
        self.assertEqual(self.buf[o + 37], 27)                           # Beat
        self.assertEqual(F.get_field(self.buf, o + 38, 'u16'), 0xFFFF)   # Measure
        self.assertEqual(F.get_field(self.buf, o + 40, 'u16'), 0)        # BPM
        self.assertEqual(self.buf[o + 42], 0x80)                         # Category
        self.assertEqual(self.buf[o + 43], 0)                            # Flag valid

    def test_bpm_sets_measure(self):
        idx = F.find_free_slot(self.buf, 'sample')
        F.create_sample_record(self.buf, idx, 'LOOP', frames=10, bpm=12000)
        o = F.record_offset('sample', idx)
        self.assertEqual(F.get_field(self.buf, o + 38, 'u16'), 1)

    def test_end_plus_one_matches_frames(self):
        # the sample->WAV resolution key: End+1 == WAV frame count
        idx = F.find_free_slot(self.buf, 'sample')
        F.create_sample_record(self.buf, idx, 'X', frames=12345)
        o = F.record_offset('sample', idx)
        self.assertEqual(F.get_field(self.buf, o + 28, 'u32') + 1, 12345)

    def test_name_truncated_to_24(self):
        idx = F.find_free_slot(self.buf, 'sample')
        F.create_sample_record(self.buf, idx, 'Z' * 40, frames=10)
        self.assertEqual(len(F.read_name(self.buf, 'sample', idx)), 24)

    def test_reserved_bytes_cleared(self):
        idx = F.find_free_slot(self.buf, 'sample')
        F.create_sample_record(self.buf, idx, 'X', frames=10)
        o = F.record_offset('sample', idx)
        # bytes 44..63 match a device-made record: all 0 except byte 48 = 100
        want = bytearray(20)
        want[F.SAMPLE_BYTE48 - 44] = 100
        self.assertEqual(bytes(self.buf[o + 44:o + 64]), bytes(want))


class TestCreateInstrumentRecord(unittest.TestCase):
    def setUp(self):
        self.buf = bytearray(
            helpers.synth_dat('instrument', ('JR3 KIT', 'PAD INST')))

    def test_creates_minimal_valid_record(self):
        idx = F.find_free_slot(self.buf, 'instrument')
        F.create_instrument_record(self.buf, idx, 'TEST INST',
                                   category=0x80, level=100)
        o = F.record_offset('instrument', idx)
        self.assertTrue(F.is_valid(self.buf, 'instrument', idx))
        self.assertEqual(F.read_name(self.buf, 'instrument', idx), 'TEST INST')
        self.assertEqual(self.buf[o + 24], 100)    # INST Level
        self.assertEqual(self.buf[o + 28], 0x80)   # Category
        self.assertEqual(self.buf[o + 29], 0)      # Flag valid
        self.assertEqual(self.buf[o + 34], 100)    # OSC1 INST Level

    def test_blocks_start_unassigned(self):
        idx = F.find_free_slot(self.buf, 'instrument')
        F.create_instrument_record(self.buf, idx, 'X')
        o = F.record_offset('instrument', idx)
        # Block A Sample Number (offset 116, u32) starts at 0 (unassigned)
        self.assertEqual(F.get_field(self.buf, o + 116, 'u32'), 0)


if __name__ == '__main__':
    unittest.main()