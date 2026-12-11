"""tests/test_block_layout.py — Block-Layout feature tests: the velocity x
round-robin mapping helpers, the Bank sample/WAV resolution, and the GUI grid /
sample combobox / block edit dialog. Hermetic (synthetic banks in a temp dir;
the real bank is never written). GUI tests skip cleanly with no display."""
import os
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
try:
    import mps10_gui_classic as G           # noqa: E402
except Exception:                   # tkinter missing: GUI tests skip
    G = None
import helpers                      # noqa: E402
import mps10_bank as B              # noqa: E402

try:
    import tkinter as tk            # noqa: E402
    _TK = True
except Exception:
    tk = None
    _TK = False
_TK = _TK and G is not None

VB8 = [113, 97, 81, 65, 49, 33, 17, 1]
SN8 = [0x240F, 0x240E, 0x240D, 0x240B, 0x240C, 0x240A, 0x2408, 0x2409]


def _write_snare(buf, idx=0):
    """Write the verified SNARE OSC1 layout: 8 layers x 1 set, blocks V8..V1."""
    o = F.record_offset('instrument', idx)
    for i in range(8):
        F.set_field(buf, o + F.OSC1_BASE + 20 + 8 * i, 'u8', VB8[i])
        F.set_field(buf, o + F.OSC1_BASE + 21 + 8 * i, 'u8', 0)
        F.set_field(buf, o + F.OSC1_BASE + 84 + 16 * i, 'u16', SN8[i])
    return o


class TestOscBlockLayout(unittest.TestCase):
    def setUp(self):
        self.buf = bytearray(helpers.synth_dat('instrument', ('A', 'B')))
        self.o = _write_snare(self.buf, 0)

    def test_velocity_layers_and_block_numbers(self):
        layers = F.osc_velocity_layers(self.buf, self.o, F.OSC1_BASE)
        self.assertEqual([vb for vb, _ in layers], VB8)
        self.assertEqual([rr for _, rr in layers], [0] * 8)
        self.assertEqual(F.osc_block_sample_numbers(self.buf, self.o,
                                                    F.OSC1_BASE), SN8)

    def test_sequential_fill_one_set_per_layer(self):
        for i, row in enumerate(F.osc_block_layout(self.buf, self.o,
                                                   F.OSC1_BASE)):
            self.assertEqual(row['velocity_bottom'], VB8[i])
            self.assertEqual(row['round_robins'], 1)
            col, letter, bidx, sn = row['cells'][0]
            self.assertEqual((col, letter, bidx, sn),
                             (0, 'ABCDEFGH'[i], i, SN8[i]))

    def test_round_robin_consumes_consecutive_blocks(self):
        F.set_field(self.buf, self.o + F.OSC1_BASE + 21, 'u8', 2)  # L1 RR=2
        layout = F.osc_block_layout(self.buf, self.o, F.OSC1_BASE)
        self.assertEqual(layout[0]['round_robins'], 3)
        self.assertEqual([c[1] for c in layout[0]['cells']], ['A', 'B', 'C'])
        self.assertEqual([c[1] for c in layout[1]['cells']], ['D'])

    def test_blocks_beyond_eight_are_omitted(self):
        F.set_field(self.buf, self.o + F.OSC1_BASE + 21, 'u8', 7)  # L1 RR=7
        layout = F.osc_block_layout(self.buf, self.o, F.OSC1_BASE)
        self.assertEqual(len(layout[0]['cells']), 8)
        self.assertEqual(layout[1]['cells'], [])


class TestBankSampleResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='mps10_bs_')
        cls.dir = helpers.synth_bank(cls.tmp, with_wavs=True)
        cls.bank = B.Bank(cls.dir, backup_on_load=False)
        for si, fr in enumerate((1000, 2000, 3000)):
            F.set_field(cls.bank.buf['sample'],
                        F.record_offset('sample', si) + 28, 'u32', fr - 1)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_wav_label_and_number_resolution(self):
        self.assertEqual(self.bank.wav_for_sample(0), '0000.WAV')
        # the sample's own name is the primary label ...
        self.assertEqual(self.bank.sample_label(F.SAMPLE_USER_BASE), 'KICK1')
        self.assertEqual(self.bank.sample_label(0), '')
        self.assertIn('preset', self.bank.sample_label(0x1234))
        # ... falling back to the WAV filename when the name is empty
        F.set_field(self.bank.buf['sample'],
                    F.record_offset('sample', 1), 'name', '', 24)
        self.assertEqual(self.bank.sample_label(F.SAMPLE_USER_BASE + 1),
                         '0001.WAV')
        p = os.path.join(self.dir, 'SAMPLE', '0001.WAV')
        self.assertEqual(self.bank.sample_number_for_wav(p),
                         F.SAMPLE_USER_BASE + 1)
        self.assertIsNone(self.bank.sample_number_for_wav(
            os.path.join(self.dir, 'missing.WAV')))


class TestBlockLayoutGui(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='mps10_bl_')
        cls.dir = helpers.synth_bank(cls.tmp, with_wavs=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _build(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        try:
            return G.App(bank_path=self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)

    def test_grid_only_on_instrument_and_comboboxes_present(self):
        app = self._build()
        try:
            self.assertIsInstance(app.panels['instrument'].grid,
                                  G.BlockLayoutGrid)
            self.assertIsNone(app.panels['sample'].grid)
            self.assertIsNone(app.panels['kit'].grid)
            fb = app.panels['instrument'].form
            self.assertEqual(len([r for r in fb.rows if r[2] == 'sample_num']),
                             16)                      # 8 blocks x OSC1 + OSC2
            app.panels['instrument']._select_index(0)
            self.assertEqual(len(app.panels['instrument'].grid._cells), 64)
        finally:
            app.destroy()

    def test_block_edit_dialog_writes_back(self):
        app = self._build()
        try:
            bank = app.bank
            done = []
            dlg = G.BlockEditDialog(app.panels['instrument'], app, 0,
                                    F.OSC1_BASE, 0, 0, 0,
                                    lambda: done.append(True))
            dlg.vb_var.set(100)
            dlg.rr_var.set(1)
            dlg.level_var.set(80)
            dlg._sample_number = F.SAMPLE_USER_BASE + 1
            dlg.ok()
            o = F.record_offset('instrument', 0)
            buf = bank.buf['instrument']
            self.assertEqual(F.get_field(buf, o + F.OSC1_BASE + 20, 'u8'), 100)
            self.assertEqual(F.get_field(buf, o + F.OSC1_BASE + 21, 'u8'), 1)
            self.assertEqual(F.get_field(buf, o + F.OSC1_BASE + 84, 'u16'),
                             F.SAMPLE_USER_BASE + 1)
            self.assertEqual(F.get_field(buf, o + F.OSC1_BASE + 88, 'u8'), 80)
            self.assertEqual(done, [True])
            self.assertIn('instrument', bank.dirty)
        finally:
            app.destroy()


if __name__ == '__main__':
    unittest.main()