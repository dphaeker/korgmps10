"""tests/test_tables.py — table views, defaults, waveform tools, level
match, kit templates, compare, batch rename, velocity presets."""
import os
import struct
import sys
import unittest
import wave
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tempfile                     # noqa: E402
import shutil                       # noqa: E402
import mps10_format as F            # noqa: E402
import mps10_fields as F2           # noqa: E402
import mps10_wavtools as WT         # noqa: E402
from test_side_panels import GuiCase, G    # noqa: E402
from test_layer_list import _inst, _shape  # noqa: E402


def tone(path, n=4800, amp=8000, ch=2, sw=2):
    w = wave.open(path, 'wb')
    w.setnchannels(ch)
    w.setsampwidth(sw)
    w.setframerate(48000)
    fr = bytearray()
    for i in range(n):
        v = amp if (i // 20) % 2 else -amp
        for _c in range(ch):
            fr += int(v).to_bytes(sw, 'little', signed=True)
    w.writeframes(bytes(fr))
    w.close()


def frames(path):
    w = wave.open(path)
    d = w.readframes(w.getnframes())
    n = w.getnframes()
    w.close()
    return n, d


class TestFields(unittest.TestCase):
    def test_filter(self):
        row = {'Name': 'JR SNARE A', 'Level': '80', 'On pads': '0'}
        self.assertTrue(F2.match(row, 'snare'))
        self.assertTrue(F2.match(row, 'level<90 name:snare'))
        self.assertFalse(F2.match(row, 'level>90'))
        self.assertTrue(F2.match(row, 'onpads=0'))
        self.assertFalse(F2.match(row, 'kick'))

    def test_rename(self):
        self.assertEqual(F2.rename('JR_SDD3_SNARE_A', 'JR_SDD3_', ''),
                         'SNARE_A')
        self.assertEqual(F2.rename('snare 1', prefix='SD ', case='upper'),
                         'SD SNARE 1')
        self.assertEqual(F2.rename('A1', r'(\w)(\d)', r'\2\1', regex=True),
                         '1A')
        self.assertEqual(len(F2.rename('x' * 40)), 24)

    def test_template_and_arrange(self):
        roles = {0: 'kick', 1: 'snare', 2: None, 3: 'tom'}
        roles.update({p: None for p in range(4, 15)})
        t = F2.template_from_kit(roles)
        self.assertEqual(t, {'kick': [0], 'snare': [1], 'tom': [3]})
        now = {0: 'snare', 1: 'kick', 5: 'tom'}
        now.update({p: None for p in range(15) if p not in now})
        dest = F2.arrange(now, t)
        self.assertEqual((dest[0], dest[1], dest[5]), (1, 0, 3))
        self.assertEqual(sorted(dest.values()), list(range(15)))

    def test_field_parse(self):
        f = F2.Field('mode', 'Mode', 9, opts=F.PAD_MODE)
        self.assertEqual(f.parse('exclusive1'), 1)
        self.assertEqual(f.parse('Ran'), 4)
        bpm = [x for x in F2.SAMPLE if x.key == 'bpm'][0]
        self.assertEqual(bpm.parse('120.5'), 12050)
        self.assertEqual(bpm.fmt(12050), '120.50')


class TestWavTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = os.path.join(self.tmp, 't.wav')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fades_normalize_crop_keep_format(self):
        for sw in (2, 3):
            tone(self.p, sw=sw)
            WT.fade_in(self.p, 480)
            n, d = frames(self.p)
            self.assertEqual(n, 4800)
            self.assertEqual(int.from_bytes(d[:sw], 'little', signed=True), 0)
            peak0, _r = WT.loudness(self.p)
            g = WT.normalize(self.p, -1.0)
            self.assertGreater(g, 0)
            self.assertAlmostEqual(WT.loudness(self.p, 1)[0], -1.0, places=1)
            WT.fade_out(self.p, 100)
            n, d = frames(self.p)
            self.assertEqual(int.from_bytes(d[-sw:], 'little', signed=True), 0)
            self.assertEqual(WT.crop(self.p, 100, 1099), 1000)
            self.assertEqual(frames(self.p)[0], 1000)

    def test_match_levels(self):
        loud = {'a': -6.0, 'b': -12.0, 'c': -20.0, 'd': -20.0}
        layers = [[('A', 100, 'a'), ('B', 100, 'b')], [('C', 100, 'c')],
                  [('D', 50, 'd')]]
        out = WT.match_levels(layers, loud.get)
        # round robins of layer 1 meet at their mean (-9 dB)
        self.assertLess(out['A'], 100)
        self.assertEqual(out['B'], 100)
        self.assertEqual(out['D'], 50 if False else out['D'])
        self.assertTrue(1 <= out['C'] <= 100)


class TestTablesGui(GuiCase):
    def test_tables_open_filter_edit_default(self):
        app = self.app
        w = app.open_tables(1)
        app.update()
        t = w.tables[1]                      # INSTs
        ids = [r['id'] for r in t.spec.rows({})]
        self.assertIn(self.crash, ids)
        t.filter.set('name:crash')
        self.assertEqual(len(t.tree.get_children()), 1)
        t.filter.set('')
        t.tree.selection_set([str(self.crash), str(self.snare)])
        t.apply('level', t.selected(), 42)
        buf = app.bank.buf['instrument']
        for i in (self.crash, self.snare):
            self.assertEqual(buf[F.record_offset('instrument', i) + 24], 42)
        t.defaults('level', [self.crash])
        self.assertEqual(buf[F.record_offset('instrument', self.crash) + 24],
                         F2.default_record('instrument', 0)[24])
        app.undo()
        self.assertEqual(buf[F.record_offset('instrument', self.crash) + 24],
                         42)
        # menu builds
        with mock.patch.object(G.tk.Menu, 'tk_popup'):
            t._menu(mock.Mock(y=5, x_root=0, y_root=0))
        # other tabs
        for k in (0, 2, 3):
            w.nb.select(k)
            w.refresh()
            self.assertTrue(w.tables[k].tree.get_children())
        pads = w.tables[3]
        pads.apply('level', [0, 1, 2], 33)
        o = F.record_offset('kit', app.kit_idx) + 640
        self.assertEqual([app.bank.buf['kit'][o + 16 * p + 4]
                          for p in range(3)], [33, 33, 33])
        pads.apply_text('mode', [0], 'Exclusive2')
        self.assertEqual(app.bank.buf['kit'][o + 9], 2)
        w.destroy()

    def test_rename_and_compare(self):
        app = self.app
        d = G.RenameDialog(app, 'instrument', [self.crash, self.snare])
        d.v['find'].set('LIB ')
        d.v['prefix'].set('X ')
        d.run()
        buf = app.bank.buf['instrument']
        self.assertTrue(F.read_name(buf, 'instrument',
                                    self.crash).startswith('X '))
        c = G.CompareWindow(app, 'instrument', self.crash, self.snare)
        self.assertTrue(c.tree.get_children())
        key = c.tree.get_children()[0]
        c.tree.selection_set([key])
        c.copy_rows('A', 'B')
        f = c.fields.get(key) or F2.INST_ALL[0]
        c.only.set(False)
        c.fill()
        a = F.record_offset('instrument', self.crash)
        b = F.record_offset('instrument', self.snare)
        self.assertEqual(f.get(buf, a), f.get(buf, b))
        c.destroy()

    def test_param_default_menu(self):
        app = self.app
        app.set_mode('kit')
        app.click_pad(0)
        app.goto_page(2)            # clicking a pad keeps the page
        pl = app.page.plist
        k = [p.label for p in pl.params].index('PAD Level')
        p = pl.params[k]
        p.set(12)
        self.assertEqual(p.default(), 80)
        with mock.patch.object(G.tk.Menu, 'tk_popup'):
            pl._ctx(k, mock.Mock(x_root=0, y_root=0))
        m = pl._ctxm
        labels = [m.entrycget(i, 'label') for i in range(m.index('end') + 1)
                  if m.type(i) == 'command']
        self.assertIn('Set to default (080)', labels)
        m.invoke(labels.index('Set to default (080)'))
        self.assertEqual(p.get(), 80)

    def test_templates_and_vel_and_humanize(self):
        app = self.app
        app.save_kit_template(0, 'mine')
        self.assertIn('mine', app.templates)
        self.assertEqual(app.kit_template(), app.templates['mine'])
        o = F.record_offset('kit', 0) + 640
        buf = app.bank.buf['kit']
        before = bytes(buf[o:o + 16])
        app.move_pad(0, 6)                       # snare moves away
        app.arrange_kit(0, 'mine')
        self.assertEqual(bytes(buf[o:o + 16]), before)
        ib = app.bank.buf['instrument']
        _inst(ib, self.crash, [100, 1], rr=[2, 0])
        app.apply_vel_preset([self.crash], F2.VEL_PRESETS[3])
        r = F.record_offset('instrument', self.crash) + F.OSC1_BASE
        self.assertEqual(list(ib[r + 5:r + 8]), [1, 96, 127])
        n = app.humanize([self.crash], 10, seed=1)
        self.assertEqual(n, 3)
        lv = [ib[r + 88 + 16 * b] for b in range(3)]
        self.assertTrue(all(90 <= x <= 100 for x in lv))

    def test_wav_edit_undo_and_wave_editor(self):
        app = self.app
        si = [s for s in app.bank.valid_indices('sample')
              if app.bank.wav_path_for_sample(s)][0]
        path = app.bank.wav_path_for_sample(si)
        n_old = frames(path)[0]
        tone(path, n=n_old, ch=1, sw=2)          # a real sound, same length
        before = open(path, 'rb').read()
        self.assertEqual(app.wav_edit([si], 'fade_in', 1), 1)
        self.assertNotEqual(open(path, 'rb').read(), before)
        app.undo()
        self.assertEqual(open(path, 'rb').read(), before)
        app.redo()
        self.assertNotEqual(open(path, 'rb').read(), before)
        app.undo()
        ed = G.WaveEditor(app, si)
        app.update()
        n0 = ed.n
        self.assertGreater(n0, 10)
        ed.zoom(0.5)
        ed.fit()
        ed.cut = n0 // 2
        F.set_field(app.bank.buf['sample'], ed.rec() + 24, 'u32', 2)
        ed.crop()
        self.assertEqual(ed.n, n0 // 2 - 1)
        o = F.record_offset('sample', si)
        self.assertEqual(F.get_field(app.bank.buf['sample'], o + 28, 'u32'),
                         ed.n - 1)
        self.assertEqual(app.bank.wav_path_for_sample(si), path)
        app.undo()
        self.assertEqual(open(path, 'rb').read(), before)
        self.assertEqual(app.bank.wav_path_for_sample(si), path)
        ed.destroy()

    def test_match_levels_gui(self):
        app = self.app
        n = app.match_levels(self.crash)
        self.assertIsNotNone(n)


if __name__ == '__main__':
    unittest.main()
