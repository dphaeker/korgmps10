"""
tests/test_balance.py — raising quiet drums (mps10_balance), the import
option, the kit action and OSC1's lowest velocity when OSC2 is switched.
"""
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest
import unittest.mock as mock
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_balance as BAL         # noqa: E402
import mps10_format as F            # noqa: E402
import mps10_import as MI           # noqa: E402
import mps10_wavtools as WT         # noqa: E402
from mps10_bank import Bank         # noqa: E402
import helpers                      # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False


def hit(path, amp):
    """A short decaying 16-bit mono drum hit with peak ~*amp* (0-1)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b''.join(struct.pack('<h', int(
            32767 * amp * math.sin(i / 3.0) * math.exp(-i / 400.0)))
            for i in range(2000)))


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_bal_')
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        self.bank = Bank(self.dir, backup_on_load=False)
        src = os.path.join(self.tmp, 'src')
        self.kick = [os.path.join(src, 'KICK_V%d.wav' % i) for i in (1, 2)]
        self.hat = [os.path.join(src, 'HAT_V%d.wav' % i) for i in (1, 2)]
        hit(self.kick[0], 0.5)
        hit(self.kick[1], 0.9)
        hit(self.hat[0], 0.02)
        hit(self.hat[1], 0.05)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make(self, name, paths):
        return MI.apply_plan(self.bank, MI.InstPlan.from_zones(
            name, [(p, 1 + 64 * i, 64 + 63 * i) for i, p in
                   enumerate(paths)], use_osc2=False))

    def peaks(self, ii):
        return sorted(WT.punch(p)[0] for p in
                      BAL.inst_samples(self.bank, ii).values())


class TestBalance(Case):
    def test_quiet_inst_raised_with_one_gain(self):
        k, h = self.make('KICK', self.kick), self.make('HAT', self.hat)
        before = self.peaks(h)
        plan = BAL.plan(self.bank, [k, h])
        self.assertNotIn(k, plan)                  # loud: left alone
        g = plan[h][0]
        self.assertGreater(g, 10)
        BAL.apply(plan)
        after = self.peaks(h)
        for a, b in zip(before, after):            # same gain on each layer
            self.assertAlmostEqual(a - b, before[0] - after[0], delta=0.2)
        self.assertLessEqual(after[-1], BAL.CEILING_DB + 0.1)

    def test_only_limits_to_given_files(self):
        h = self.make('HAT', self.hat)
        self.assertEqual(BAL.plan(self.bank, [h], only=[]), {})

    def test_balance_gains_never_cuts(self):
        g = WT.balance_gains({'a': ['x']}, lambda p: (-1.0, -5.0))
        self.assertEqual(g, {})

    def test_soft_hit_fixes(self):
        h = self.make('HAT', self.hat)
        buf = self.bank.buf['instrument']
        rec = F.record_offset('instrument', h)
        b = rec + F.OSC1_BASE + 20
        low = [b + 8 * li for li in range(8) if buf[b + 8 * li]][-1]
        buf[low] = 65
        buf[rec + 27] = 0
        self.assertEqual(BAL.soft_hit_fixes(self.bank, [h]), [(low, 65)])


@unittest.skipUnless(_TK, 'needs tkinter')
class TestGui(Case):
    def setUp(self):
        super().setUp()
        self.k = self.make('KICK', self.kick)
        self.h = self.make('HAT', self.hat)
        kb = self.bank.buf['kit']
        o = F.record_offset('kit', 0) + 640
        F.set_field(kb, o, 'u16', F.INST_USER_BASE + self.k)
        F.set_field(kb, o + 16, 'u16', F.INST_USER_BASE + self.h)
        self.bank.mark_dirty('kit')
        self.bank.save_all()
        patch = mock.patch.object(G.App, 'save_prefs', lambda a, u: None)
        patch.start()
        self.addCleanup(patch.stop)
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
        super().tearDown()

    def test_balance_kit_and_undo(self):
        app = self.app
        app.kit_idx = 0
        before = self.peaks_app(self.h)
        plan = app.balance_kits()
        self.assertIn(self.h, plan)
        self.assertGreater(self.peaks_app(self.h)[-1], before[-1] + 10)
        app.undo()
        self.assertAlmostEqual(self.peaks_app(self.h)[-1], before[-1],
                               delta=0.01)

    def peaks_app(self, ii):
        return sorted(WT.punch(p)[0] for p in
                      BAL.inst_samples(self.app.bank, ii).values())

    def test_osc2_off_plays_soft_hits(self):
        app = self.app
        buf = app.bank.buf['instrument']
        rec = F.record_offset('instrument', self.h)
        b1, b2 = rec + F.OSC1_BASE + 20, rec + F.OSC2_BASE + 20
        # split like an import: OSC1 65+, OSC2 layers 33 and 1
        buf[b1 + 8] = 0
        buf[b1] = 65
        buf[b2], buf[b2 + 8], buf[b2 + 1], buf[b2 + 9] = 33, 1, 0, 0
        buf[rec + 27] = 1
        app.toggle_osc2(self.h, on=False)
        self.assertEqual(buf[b1], 1)
        app.toggle_osc2(self.h, on=True)
        self.assertEqual(buf[b1], 65)


if __name__ == '__main__':
    unittest.main()
