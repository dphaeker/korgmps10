"""
tests/test_drag_preset.py — dragging velocity points and blocks, importing
an Ableton Drum Rack preset, and hi-hat chokes in the pad preview.
"""
import gzip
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
import mps10_preset as PR           # noqa: E402
from mps10_bank import Bank         # noqa: E402
import helpers                      # noqa: E402
from test_audio import FakePlayer   # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False


def _branch(name, note, choke, zones, vol=1.0):
    parts = ''.join(
        '<MultiSamplePart><VelocityRange><Min Value="%d"/><Max Value="%d"/>'
        '</VelocityRange><SampleRef><FileRef><RelativePath Value="%s"/>'
        '<Path Value="/nowhere/%s"/></FileRef></SampleRef></MultiSamplePart>'
        % (lo, hi, rel, os.path.basename(rel)) for rel, lo, hi in zones)
    return ('<DrumBranchPreset><Name Value="%s"/><DevicePresets><MultiSampler>'
            '<Pitch><TransposeKey><Manual Value="0"/></TransposeKey></Pitch>'
            '%s</MultiSampler></DevicePresets><MixerPreset>'
            '<AudioBranchMixerDevice><Volume><Manual Value="%s"/></Volume>'
            '<Panorama><Manual Value="0"/></Panorama></AudioBranchMixerDevice>'
            '</MixerPreset><BranchInfo><ReceivingNote Value="%d"/>'
            '<ChokeGroup Value="%d"/></BranchInfo></DrumBranchPreset>'
            % (name, parts, vol, note, choke))


def make_preset(root):
    """A small Drum Rack .adg (gzipped XML) plus its WAVs."""
    rel = '../../SHOTS/%s'
    pads = [('Kick', 92, 0, [('K1.wav', 1, 63), ('K2.wav', 64, 127)]),
            ('Snare', 90, 0, [('S%d.wav' % i, 1 + 7 * i, 7 + 7 * i)
                              for i in range(18)]),
            ('HH Closed', 86, 1, [('H1.wav', 1, 127)]),
            ('HH Open', 82, 1, [('O1.wav', 1, 64), ('O2.wav', 65, 127)]),
            ('Ride', 79, 0, [('R1.wav', 1, 127)])]
    os.makedirs(os.path.join(root, 'SHOTS'))
    n = 0
    xml = '<Ableton><DrumGroupDevice><Branches>'
    for name, note, choke, zones in pads:
        z = []
        for f, lo, hi in zones:
            helpers.make_wav(os.path.join(root, 'SHOTS', f), frames=300 + n)
            n += 1
            z.append((rel % f, lo, hi))
        xml += _branch(name, note, choke, z)
    xml += '</Branches></DrumGroupDevice></Ableton>'
    p = os.path.join(root, '_PRESETS', 'Ableton', 'Test Kit.adg')
    os.makedirs(os.path.dirname(p))
    with gzip.open(p, 'wb') as fh:
        fh.write(xml.encode())
    return p


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_drag_')
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        self.preset = make_preset(os.path.join(self.tmp, 'pack'))
        self.bank = Bank(self.dir, backup_on_load=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestPreset(Case):
    def test_read_adg(self):
        pads = PR.read_adg(self.preset)
        self.assertEqual([p.name for p in pads],
                         ['Kick', 'Snare', 'HH Closed', 'HH Open', 'Ride'])
        self.assertEqual([p.choke for p in pads], [0, 0, 1, 1, 0])
        self.assertTrue(all(os.path.exists(z[0]) for p in pads
                            for z in p.zones))
        self.assertEqual(pads[0].pad_values()['level'], 80)

    def test_plans_keep_preset_velocities(self):
        plans = PR.plans(PR.read_adg(self.preset), use_osc2=False)
        kick = plans[0]
        self.assertEqual(kick.loud_bottoms, [1, 64])
        snare = plans[1]
        self.assertEqual(len(snare.loud), 8)                 # 18 -> 8
        p2 = PR.plans(PR.read_adg(self.preset), use_osc2=True)[1]
        self.assertEqual(len(p2.used), 16)
        self.assertEqual(p2.soft_bottoms[0], 1)

    def test_chokes_become_exclusive(self):
        plans = PR.plans(PR.read_adg(self.preset))
        made = [(MI.apply_plan(self.bank, p), p) for p in plans]
        modes = PR.kit_modes(made)
        k = MI.make_kits(self.bank, [(i, p.source) for i, p in made], 'T',
                         modes=modes)[0]
        kb = self.bank.buf['kit']
        o = F.record_offset('kit', k) + 640
        by_inst = {F.get_field(kb, o + 16 * q, 'u16') - F.INST_USER_BASE:
                   kb[o + 16 * q + 9] for q in range(15)}
        hh = [i for i, p in made if p.name.startswith('HH')]
        self.assertEqual([by_inst[i] for i in hh], [1, 1])
        self.assertEqual(by_inst[made[0][0]], 0)


class GuiCase(Case):
    def setUp(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        Case.setUp(self)
        self.idx = MI.apply_plan(self.bank, MI.InstPlan.from_zones(
            'T', [(os.path.join(self.tmp, 'pack', 'SHOTS', 'S%d.wav' % i),
                   1 + 30 * (i // 2), 30 + 30 * (i // 2)) for i in range(6)],
            use_osc2=False))
        self.bank.save_all()
        patch = mock.patch.object(G.App, 'save_prefs', lambda a, u: None)
        patch.start()
        self.addCleanup(patch.stop)
        try:
            self.app = G.App(bank_path=self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.app.player = FakePlayer()
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        Case.tearDown(self)

    def goto(self, page):
        app = self.app
        app.set_inst(self.idx)
        app.mode = 'inst'
        app.page_idx['inst'] = page
        app.render_lcd()
        app.update()
        return app.page


class TestDrag(GuiCase):
    def test_drag_velocity_point(self):
        pg = self.goto(1)
        buf = self.app.bank.buf['instrument']
        o = F.record_offset('instrument', self.idx) + F.OSC1_BASE
        x = pg.GX0 + pg.GW * (buf[o + 6] - 1) / 126.0
        y = pg.GY0 + pg.GH * (1 - buf[o + 9] / 100.0)
        pg._grab(mock.Mock(x=x, y=y))
        self.assertEqual(pg._held, 1)
        pg._drag(mock.Mock(x=pg.GX0 + pg.GW / 2.0, y=pg.GY0 + pg.GH / 2.0))
        pg._drop(None)
        self.assertEqual(buf[o + 6], 64)
        self.assertEqual(buf[o + 9], 50)
        self.assertIn('instrument', self.app.bank.dirty)
        # can't pass the neighbouring points
        pg = self.app.page
        pg._held = 1
        pg._drag(mock.Mock(x=pg.GX0 + pg.GW + 50, y=pg.GY0))
        self.assertEqual(buf[o + 6], buf[o + 7])

    def test_drag_blocks(self):
        pg = self.goto(2)
        buf = self.app.bank.buf['instrument']
        b = F.record_offset('instrument', self.idx) + F.OSC1_BASE

        def sn(k):
            return F.get_field(buf, b + 84 + 16 * k, 'u16')
        rows = pg.layout()
        self.assertEqual([len(r['cells']) for r in rows[:3]], [2, 2, 2])
        a, c = sn(0), sn(2)
        msg = pg.move_block((0, 0), (1, 0))                 # swap A <-> C
        self.assertIn('Swapped', msg)
        self.assertEqual((sn(0), sn(2)), (c, a))
        before = [sn(k) for k in range(6)]
        msg = pg.move_block((0, 1), (2, 2))                 # B -> layer 3
        self.assertIn('layer 3', msg)
        rows = pg.layout()
        self.assertEqual([len(r['cells']) for r in rows[:3]], [1, 2, 3])
        self.assertEqual(sorted(sn(k) for k in range(6)), sorted(before))
        self.assertEqual(sn(5), before[1])
        # an off layer can't receive; emptying a layer removes it
        self.assertIn('is off', pg.move_block((2, 0), (5, 0)))
        msg = pg.move_block((0, 0), (2, 4))
        self.assertIn('layer 1 removed', msg)
        rows = pg.layout()
        self.assertEqual([len(r['cells']) for r in rows[:2]], [2, 4])
        self.assertEqual(rows[2]['velocity_bottom'], 0)


class TestPresetDialogAndChoke(GuiCase):
    def test_import_preset_dialog(self):
        app = self.app
        dlg = app.import_preset(self.preset)
        app.update()
        self.assertEqual(len(dlg.rows), 5)
        with mock.patch.object(G.messagebox, 'showinfo'), \
                mock.patch.object(G.messagebox, 'showwarning'):
            dlg.run()
        app.update()
        kb = app.bank.buf['kit']
        o = F.record_offset('kit', app.kit_idx) + 640
        names = {app.bank.inst_label(F.get_field(kb, o + 16 * q, 'u16')): q
                 for q in range(15)}
        self.assertIn('HH Open', names)
        self.assertEqual(kb[o + 16 * names['HH Open'] + 9], 1)
        names.pop('-- OFF --', None)
        self.assertTrue(all(q < 10 for q in names.values()), names)

    def test_closed_hat_cuts_open_hat(self):
        app = self.app
        kb = app.bank.buf['kit']
        o = F.record_offset('kit', app.kit_idx) + 640
        for q in (3, 4):
            F.set_field(kb, o + 16 * q, 'u16', F.INST_USER_BASE + self.idx)
            kb[o + 16 * q + 4] = 100
            kb[o + 16 * q + 9] = 1                       # Exclusive1
        app.play_pad(3, 100)
        self.assertTrue(any(s['pad'] == 3 for s in app.player.playing))
        app.play_pad(4, 100)
        self.assertFalse(any(s['pad'] == 3 for s in app.player.playing))
        self.assertTrue(any(s['pad'] == 4 for s in app.player.playing))


if __name__ == '__main__':
    unittest.main()
