"""tests/test_pad_feedback.py — pad clicks keep the page and follow the
layer velocities, LIST rows play, several samples onto several blocks,
and picking / deleting several samples in the library."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_audio as A             # noqa: E402
import mps10_format as F            # noqa: E402
from test_side_panels import GuiCase, G    # noqa: E402
from test_layer_list import _inst, _shape  # noqa: E402

SB, IB = F.SAMPLE_USER_BASE, F.INST_USER_BASE


class FCase(GuiCase):
    def setUp(self):
        GuiCase.setUp(self)
        app = self.app
        self.played = []
        app.player = mock.Mock(
            available=True, playing=[], is_looping=lambda p: False,
            play=lambda path, *a, **k: self.played.append(path))
        app.prefs['audio_on'] = True
        # the snare on pad 1 gets 8 evenly spread layers, one block each
        _inst(app.bank.buf['instrument'], self.snare,
              [113, 97, 81, 65, 49, 33, 17, 1])
        self.nsamp = len(app.bank.valid_indices('sample'))

    def ev(self, p, frac, state=0):
        """A click on pad p, *frac* of the way up from its bottom edge."""
        app = self.app
        x0, y0, x1, y1 = app.rects[p]
        y = y1 - frac * (y1 - y0)
        return mock.Mock(x=(x0 + x1) / 2 - app.unit.canvasx(0),
                         y=y - app.unit.canvasy(0), state=state,
                         widget=app.unit)


class TestPadClicks(FCase):
    def test_click_height_picks_the_layer(self):
        app = self.app
        self.assertEqual(app.prefs['click_velocity_mode'], 'position')
        vs = app.play_pad(0, app.click_velocity(0, self.ev(0, 0.05)))
        self.assertEqual(vs[0][4], 7)                  # soft: block H
        vs = app.play_pad(0, app.click_velocity(0, self.ev(0, 0.98)))
        self.assertEqual(vs[0][4], 0)                  # hard: block A
        # velocity 10 is in the lowest of 8 even layers
        self.assertEqual(A.voices(app.bank, IB + self.snare, 10)[0][4], 7)

    def test_click_keeps_page_and_mode(self):
        app = self.app
        app.set_mode('kit')
        app.goto_page(3)
        app.click_pad(0, self.ev(0, 0.5))
        self.assertEqual((app.mode, app.page_idx['kit']), ('kit', 3))
        app.set_mode('inst')
        app.goto_page(2)
        page = type(app.page)
        app.click_pad(0, self.ev(0, 0.5))
        app.click_pad(0, self.ev(0, 0.5))
        self.assertEqual((app.mode, type(app.page)), ('inst', page))

    def test_double_click_plays_again(self):
        app = self.app
        app.set_mode('kit')
        app.goto_page(1)
        # the double-click binding is there (it replays the pad)
        cmd = app.unit.tag_bind('pad0', '<Double-Button-1>')
        n = len(self.played)
        app.click_pad(0, self.ev(0, 0.5))
        app.click_pad(0, self.ev(0, 0.5))
        self.assertEqual(len(self.played), n + 2)
        self.assertEqual((app.mode, app.page_idx['kit']), ('kit', 1))
        self.assertTrue(cmd)


class TestListAndSamples(FCase):
    def open_list(self):
        app = self.app
        app.set_inst(self.snare)
        app.set_mode('inst')
        i = next(i for i, c in enumerate(G.MODES['inst'])
                 if c is G.LayerListPage)
        app.goto_page(i)
        return app.page

    def test_list_row_click_plays(self):
        page = self.open_list()
        page.tree.selection_set('7,0')
        page._sel()
        self.assertEqual(self.played[-1],
                         self.app.bank.wav_path_for_sample(7))

    def test_several_samples_onto_several_blocks(self):
        app = self.app
        _inst(app.bank.buf['instrument'], self.snare, [113, 60, 1])
        page = self.open_list()
        page.tree.selection_set(['0,0', '1,0', '2,0'])
        page._sel()
        app.set_blocks_samples([SB + 3, SB + 4, SB + 5])
        self.assertEqual(_shape(app.bank.buf['instrument'], self.snare)[:3],
                         [(113, [3]), (60, [4]), (1, [5])])
        # more samples than blocks: the rest become round robins
        app.sel_blocks = {(0, 0)}
        app.set_blocks_samples([SB + 6, SB + 2])
        self.assertEqual(_shape(app.bank.buf['instrument'],
                                self.snare)[0], (113, [6, 2]))
        app.undo()
        app.undo()
        self.assertEqual(_shape(app.bank.buf['instrument'],
                                self.snare)[0], (113, [3]))

    def test_chooser_picks_several(self):
        app = self.app
        got = []
        c = G.Chooser(app, 't', [(1, 'a'), (2, 'b'), (3, 'c')], None,
                      got.append, multi=True)
        c.lb.selection_set(0, 2)
        c.ok()
        self.assertEqual(got, [[1, 2, 3]])

    def test_library_keeps_several_and_acts_on_them(self):
        app, lib = self.app, self.app.library
        self.open_list()
        lb = lib.samples.lb
        lb.selection_clear(0, 'end')
        lb.selection_set(0, 2)
        app.render_lcd()
        lib.sync()
        self.assertEqual(len(lb.curselection()), 3)
        raws = lib.samples.selected_all()
        x, y = 5, lb.bbox(1)[1] + 2
        e = mock.Mock(x=x, y=y, x_root=0, y_root=0)
        with mock.patch.object(tk_menu(), 'tk_popup'):
            lib._menu(e, 'sample')
        labels = [lib._ctx.entrycget(i, 'label')
                  for i in range(lib._ctx.index('end') + 1)
                  if lib._ctx.type(i) == 'command']
        self.assertIn('Delete 3 samples...', labels)
        self.assertEqual(len(lb.curselection()), 3)
        app.focus_area = 'lib:sample'
        app.copy()
        self.assertEqual(app.clip['many'], raws)
        app.focus_area = 'blocks'
        app.sel_blocks = {(0, 0), (1, 0), (2, 0)}
        app.paste()
        self.assertEqual([r[1][0] for r in _shape(
            app.bank.buf['instrument'], self.snare)[:3]], raws)

    def test_delete_several_samples(self):
        app = self.app
        names = [F.read_name(app.bank.buf['sample'], 'sample', i)
                 for i in app.bank.valid_indices('sample')]
        self.assertTrue(app.delete_samples([1, 3], ask=False))
        left = [F.read_name(app.bank.buf['sample'], 'sample', i)
                for i in app.bank.valid_indices('sample')]
        self.assertEqual(left, [n for i, n in enumerate(names)
                                if i not in (1, 3)])
        app.undo()
        self.assertEqual([F.read_name(app.bank.buf['sample'], 'sample', i)
                          for i in app.bank.valid_indices('sample')], names)


class TestOsc2Switch(FCase):
    def test_turn_osc2_off_and_on(self):
        app = self.app
        ib = app.bank.buf['instrument']
        o = F.record_offset('instrument', self.snare)
        ib[o + 27] = 1
        app.set_inst(self.snare)
        app.set_mode('inst')
        app.goto_page(next(i for i, c in enumerate(G.MODES['inst'])
                           if c is G.LayerListPage))
        app.set_osc(1)
        self.assertIn('ON', app.page.osc2_switch.cget('text'))
        app.page.osc2_switch.event_generate('<Button-1>')
        self.assertEqual(ib[o + 27], 0)
        self.assertEqual(app.osc, 0)                   # back to OSC1
        self.assertIn('OFF', app.page.osc2_switch.cget('text'))
        # pad right-click menu turns it back on
        e = mock.Mock(x_root=0, y_root=0)
        with mock.patch.object(tk_menu(), 'tk_popup'):
            app.pad_menu(0, e)
        m = app._pad_ctx
        i = next(i for i in range(m.index('end') + 1)
                 if m.type(i) == 'command' and
                 'OSC2' in m.entrycget(i, 'label'))
        self.assertEqual(m.entrycget(i, 'label'), 'Turn its OSC2 on')
        m.invoke(i)
        self.assertEqual(ib[o + 27], 1)
        app.undo()
        self.assertEqual(ib[o + 27], 0)


class TestLibraryKits(FCase):
    def kit(self, k):
        return self.app._kit_record(k)

    def pick(self, ks):
        """Pretend these kits are picked in the library's kit list."""
        self.app.focus_area = 'lib:kit'
        return mock.patch.object(self.app.library.kits, 'selected_all',
                                 return_value=list(ks))

    def test_copy_move_and_delete_several_kits(self):
        app = self.app
        self.assertEqual(app.library.kits.lb.cget('selectmode'), 'extended')
        a0, a1, a2 = self.kit(0), self.kit(1), self.kit(2)
        e = mock.Mock(x_root=0, y_root=0)
        with self.pick([0, 1]), mock.patch.object(tk_menu(), 'tk_popup'):
            app.library._multi_kit_menu(e)
            m = app.library._ctx
            labels = [m.entrycget(i, 'label')
                      for i in range(m.index('end') + 1)
                      if m.type(i) == 'command']
            self.assertIn('Delete 2 kits (reset to Init Kit)...', labels)
            self.assertIn('Cut 2 kits (to move them)', labels)
            app.copy()
        self.assertEqual(app.clip['kind'], 'kits')
        with self.pick([50]):
            self.assertEqual(app.paste_label(),
                             'Paste 2 kits starting at U051')
            app.paste()
        self.assertEqual((self.kit(50), self.kit(51)), (a0, a1))
        # move: the old slot becomes an Init Kit
        name = lambda k: F.read_name(app.bank.buf['kit'], 'kit', k)
        app.cut_kits([2])
        with self.pick([60]):
            app.paste()
        self.assertEqual(self.kit(60), a2)
        self.assertEqual(name(2), 'Init Kit')
        app.undo()
        self.assertEqual(self.kit(2), a2)
        # delete several at once, one undo step
        self.assertTrue(app.delete_kits([50, 51], ask=False))
        self.assertEqual((name(50), name(51)), ('Init Kit', 'Init Kit'))
        app.undo()
        self.assertEqual((self.kit(50), self.kit(51)), (a0, a1))


def tk_menu():
    import tkinter
    return tkinter.Menu


if __name__ == '__main__':
    unittest.main()
