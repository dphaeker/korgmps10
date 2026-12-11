"""
tests/test_audio.py — hearing pads (mps10_audio) and the menus / STOP ALL.

No sound is made: the player is replaced by a recorder.
"""
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_import as MI           # noqa: E402
import mps10_audio as A             # noqa: E402
from mps10_bank import Bank         # noqa: E402
import helpers                      # noqa: E402
from test_import import _tree       # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False


class FakePlayer(A.Player):
    def __init__(self):
        self.kind = 'fake'
        self.playing = []
        self.started = []

    def _start(self, path, gain, loop=False):
        self.started.append((os.path.basename(path), round(gain, 3), loop))
        return None

    def poll(self):
        return bool(self.playing)


class AudioCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_audio_')
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        self.lib = _tree(os.path.join(self.tmp, 'lib'))
        self.bank = Bank(self.dir, backup_on_load=False)
        self.plans = {p.name: p for p in MI.scan_folder(self.lib)}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def inst(self, name):
        p = self.plans[name]
        p.include = True
        return F.INST_USER_BASE + MI.apply_plan(self.bank, p)


class TestVoices(AudioCase):
    def test_velocity_curve(self):
        self.assertEqual(A.osc_velocity_level([1, 127, 127], [1, 100, 100],
                                              127), 100)
        self.assertAlmostEqual(A.osc_velocity_level(
            [1, 127, 127], [1, 100, 100], 64), 50.5)
        self.assertEqual(A.osc_velocity_level([1, 64, 65], [0, 0, 100], 30), 0)

    def test_layer_and_round_robin(self):
        num = self.inst('LIB SNARE')                 # 2 vel x 4 RR
        rr = {}
        loud = [os.path.basename(A.voices(self.bank, num, 120, rr)[0][0])
                for _ in range(5)]
        names = [MI.short_name(os.path.splitext(n)[0]) for n in loud]
        sbuf = self.bank.buf['sample']
        # map WAV -> sample name to check which velocity layer played
        played = []
        for n in loud:
            si = int(os.path.splitext(n)[0])
            played.append(F.read_name(sbuf, 'sample', si))
        self.assertEqual(played, ['LIB_SNARE_V2_a', 'LIB_SNARE_V2_b',
                                  'LIB_SNARE_V2_c', 'LIB_SNARE_V2_d',
                                  'LIB_SNARE_V2_a'])
        soft = A.voices(self.bank, num, 10, None)
        si = int(os.path.splitext(os.path.basename(soft[0][0]))[0])
        self.assertEqual(F.read_name(sbuf, 'sample', si), 'LIB_SNARE_V1_a')
        self.assertEqual(len(names), 5)

    def test_osc2_split_plays_one_osc(self):
        num = self.inst('LIB KICK')
        split = self.plans['LIB KICK'].split
        hi = A.voices(self.bank, num, 127)
        lo = A.voices(self.bank, num, 1)
        self.assertEqual([v[3] for v in hi], [0])
        self.assertEqual([v[3] for v in lo], [1])
        self.assertEqual([v[3] for v in A.voices(self.bank, num, split)], [0])

    def test_gain_and_loop(self):
        num = self.inst('LIB_GROOVE_1_90_BPM')
        v = A.voices(self.bank, num, 127, pad_level=50)
        self.assertTrue(v[0][2])                     # Repeat -> loop
        self.assertAlmostEqual(v[0][1], 0.5)

    def test_presets_and_off_are_silent(self):
        self.assertEqual(A.voices(self.bank, 0, 100), [])
        self.assertEqual(A.voices(self.bank, 88, 100), [])

    def test_player_loops_and_stop(self):
        pl = FakePlayer()
        pl.play('/x/a.wav', 0.5, pad=1, loop=True)
        pl.play('/x/b.wav', 0.5, pad=2)
        self.assertTrue(pl.is_looping(1))
        pl.stop_pad(1)
        self.assertFalse(pl.is_looping(1))
        pl.stop_all()
        self.assertEqual(pl.playing, [])


class TestPadSoundGui(AudioCase):
    def setUp(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        AudioCase.setUp(self)
        snare = self.inst('LIB SNARE')
        loop = self.inst('LIB_GROOVE_1_90_BPM')
        kb = self.bank.buf['kit']
        o = F.record_offset('kit', 0) + 640
        F.set_field(kb, o, 'u16', snare)
        kb[o + 4] = 100
        F.set_field(kb, o + 16 * 2, 'u16', loop)
        kb[o + 16 * 2 + 4] = 100
        F.set_field(kb, o + 16 * 1, 'u16', 88)      # preset
        self.bank.mark_dirty('kit')
        self.bank.save_all()
        self.saved = []
        patch = mock.patch.object(G.App, 'save_prefs',
                                  lambda app, u: self.saved.append(u))
        patch.start()
        self.addCleanup(patch.stop)
        try:
            self.app = G.App(bank_path=self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.app.player = FakePlayer()
        self.app.prefs.update(A.DEFAULTS)
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        AudioCase.tearDown(self)

    def test_click_plays_and_stop_all(self):
        app = self.app
        app.set_click_velocity(127)
        app.click_pad(0)
        self.assertEqual(len(app.player.started), 1)
        self.assertEqual(app.unit.itemcget(app.stop_led, 'fill'), G.LED_RED)
        # loop pad toggles: first click starts, second stops
        app.click_pad(2)
        self.assertTrue(app.player.is_looping(2))
        app.click_pad(2)
        self.assertFalse(app.player.is_looping(2))
        app.click_pad(2)
        app.stop_all()
        self.assertEqual(app.player.playing, [])
        self.assertEqual(app.unit.itemcget(app.stop_led, 'fill'), G.LED_OFF)

    def test_preset_pad_explains(self):
        app = self.app
        app.click_pad(1)
        self.assertEqual(app.player.started, [])
        self.assertIn('inside the MPS-10', app.status_var.get())

    def test_velocity_settings(self):
        app = self.app
        app.set_click_velocity('position')
        x0, y0, x1, y1 = app.rects[0]
        ev = mock.Mock(y=y0 + 1)
        self.assertGreater(app.click_velocity(0, ev), 120)
        ev = mock.Mock(y=y1 - 1)
        self.assertLess(app.click_velocity(0, ev), 5)
        app.set_click_velocity(40)
        self.assertEqual(app.click_velocity(0, ev), 40)
        # the pad's own Fixed Velocity wins when enabled
        o = F.record_offset('kit', 0) + 640
        app.bank.buf['kit'][o + 14] = 77
        self.assertEqual(app.click_velocity(0), 77)
        app.set_pref('use_pad_fixed_velocity', False)
        self.assertEqual(app.click_velocity(0), 40)
        self.assertIn({'use_pad_fixed_velocity': False}, self.saved)
        app.set_pref('audio_on', False)
        app.click_pad(0)
        self.assertEqual(app.player.started, [])
        self.assertIn('Sound off', app.sound_var.get())

    def test_menus(self):
        labels = [self.app.menubar.entrycget(i, 'label') for i in (1, 2, 3)]
        self.assertEqual(labels, ['File', 'Edit', 'Settings'])


if __name__ == '__main__':
    unittest.main()
