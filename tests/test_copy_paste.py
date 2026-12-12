"""tests/test_copy_paste.py — copy / paste everywhere, pad drag, editing
several pads, LIST keyboard / inline edit, layers from a folder."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import helpers                      # noqa: E402
import mps10_format as F            # noqa: E402
from test_side_panels import GuiCase, G    # noqa: E402
from test_layer_list import _inst, _shape  # noqa: E402

SB, IB = F.SAMPLE_USER_BASE, F.INST_USER_BASE


class CPCase(GuiCase):
    def pad(self, p, kit=None):
        app = self.app
        o = F.record_offset('kit', app.kit_idx if kit is None else kit) + \
            640 + 16 * p
        return bytes(app.bank.buf['kit'][o:o + 16])


class TestPads(CPCase):
    def test_copy_paste_pad_and_several(self):
        app = self.app
        app.click_pad(0)
        app.copy()
        app.click_pad(4)
        app.paste()
        self.assertEqual(self.pad(4), self.pad(0))
        # several pads keep their places in another kit
        app.sel_pads = {0, 4}
        app.copy()
        self.assertEqual(app.clip['label'], '2 pads')
        app.set_kit(3)
        app.focus_area = 'pad'
        app.paste()
        self.assertEqual(self.pad(0, 3), self.pad(0, 0))
        self.assertEqual(self.pad(4, 3), self.pad(4, 0))
        app.undo()
        self.assertNotEqual(self.pad(0, 3), self.pad(0, 0))

    def test_pad_drag_swap_and_copy(self):
        app = self.app
        a, b = self.pad(0), self.pad(5)
        app.move_pad(0, 5)
        self.assertEqual((self.pad(0), self.pad(5)), (b, a))
        app.move_pad(5, 7, copy=True)
        self.assertEqual(self.pad(7), a)
        self.assertEqual(self.pad(5), a)

    def test_pad_drag_events(self):
        app = self.app
        a = self.pad(0)
        x0, y0, x1, y1 = app.rects[0]
        t0, u0, t1, u1 = app.rects[5]
        ev = lambda x, y, st=0: mock.Mock(x=x - app.unit.canvasx(0),
                                          y=y - app.unit.canvasy(0), state=st)
        app.click_pad(0, ev(x0 + 20, y0 + 20))
        app._pad_motion(ev(x0 + 60, y0 + 40))
        app._pad_motion(ev((t0 + t1) / 2, (u0 + u1) / 2))
        self.assertTrue(app.unit.find_withtag('padghost'))
        app._pad_release(ev((t0 + t1) / 2, (u0 + u1) / 2))
        self.assertEqual(self.pad(5), a)
        self.assertFalse(app.unit.find_withtag('padghost'))

    def test_edit_several_pads_at_once(self):
        app = self.app
        app.set_mode('kit')
        app.click_pad(1)
        shift = mock.Mock(state=0x1, x=0, y=0)
        app.click_pad(2, shift)
        app.click_pad(3, shift)
        app.goto_page(2)            # clicking a pad keeps the page
        self.assertEqual(app.sel_pads, {1, 2, 3})
        self.assertIsInstance(app.page, G.PadEditPage)
        lvl = next(p for p in app.page.params() if p.label == 'PAD Level')
        lvl.set(42)
        app.after_param_change(lvl)
        self.assertEqual([self.pad(p)[4] for p in (1, 2, 3)], [42, 42, 42])

    def test_paste_inst_and_sample_on_pad(self):
        app = self.app
        app.library.lists['inst'].show(self.crash)
        app.library.picked('inst')
        app.copy()
        self.assertEqual(app.clip['kind'], 'inst')
        app.set_mode('kit')
        app.click_pad(6)
        app.paste()
        self.assertEqual(app.pad_inst_number(6), IB + self.crash)


class TestLibrary(CPCase):
    def test_kit_copy_paste(self):
        app = self.app
        lib = app.library
        lib.lists['kit'].show(0)
        lib.picked('kit')
        app.copy()
        other = 5
        app.focus_area = 'lib:kit'
        self.assertEqual(app.paste_label()[:10], 'Paste kit ')
        with mock.patch.object(lib.lists['kit'], 'selected',
                               return_value=other):
            app.paste()
        self.assertEqual(app.kit_idx, other)
        a, z = app._kit_rec(0)
        a5, z5 = app._kit_rec(other)
        self.assertEqual(bytes(app.bank.buf['kit'][a5:z5]),
                         bytes(app.bank.buf['kit'][a:z]))

    def test_inst_paste_duplicates(self):
        app = self.app
        lib = app.library
        lib.lists['inst'].show(self.crash)
        lib.picked('inst')
        app.copy()
        app.paste()
        new = app.inst_idx
        self.assertNotEqual(new, self.crash)
        buf = app.bank.buf['instrument']
        self.assertEqual(_shape(buf, new), _shape(buf, self.crash))
        self.assertTrue(F.read_name(buf, 'instrument', new).endswith(' 2'))


class TestBlocks(CPCase):
    def open_layout(self, ii, bottoms, rr=()):
        app = self.app
        _inst(app.bank.buf['instrument'], ii, bottoms, rr)
        app.set_inst(ii)
        app.osc = 0
        app.set_mode('inst')
        app.goto_page(2)
        app.focus_area = 'blocks'

    def test_copy_blocks_into_another_inst(self):
        app = self.app
        buf = app.bank.buf['instrument']
        self.open_layout(self.crash, [100, 50, 1])
        app.sel_blocks = {(1, 0), (2, 0)}          # two layers
        app.copy()
        self.assertEqual(app.clip['kind'], 'blocks')
        self.open_layout(self.snare, [1])
        app.paste()
        self.assertEqual(_shape(buf, self.snare),
                         [(86, [0]), (43, [1]), (1, [2])])
        # one layer: round robins of the current layer
        app.layer = 0
        app.sel_blocks = set()
        app.block = 0
        app.copy()
        app.paste()
        self.assertEqual(_shape(buf, self.snare)[0], (86, [0, 0]))

    def test_paste_sample_on_blocks(self):
        app = self.app
        buf = app.bank.buf['instrument']
        app.library.lists['sample'].show(2)
        app.focus_area = 'lib:sample'
        app.copy()
        self.open_layout(self.crash, [100, 1])
        app.sel_blocks = {(0, 0), (1, 0)}
        app.paste()
        self.assertEqual([s for _v, (s,) in _shape(buf, self.crash)], [2, 2])

    def test_list_inline_edit_and_keys(self):
        app = self.app
        buf = app.bank.buf['instrument']
        self.open_layout(self.crash, [100, 1])
        app.goto_page(4)
        tv = app.page.tree
        tv.selection_set(['0,0'])
        app.page._sel()
        ent = app.page.edit_cell('1,0', 'level')
        ent.delete(0, 'end')
        ent.insert(0, '55')
        app.update()
        ent.focus_force()
        app.update()
        ent.event_generate('<Return>')
        app.update()
        b = F.record_offset('instrument', self.crash) + F.OSC1_BASE
        self.assertEqual(buf[b + 84 + 16 * 1 + 4], 55)
        self.assertEqual(buf[b + 84 + 4], 100)

    def test_layers_from_folder(self):
        app = self.app
        buf = app.bank.buf['instrument']
        d = os.path.join(self.tmp, 'velo')
        for v in (1, 2, 3):
            os.makedirs(os.path.join(d, 'HIT V%d' % v))
            for t in 'ab':
                helpers.make_wav(os.path.join(d, 'HIT V%d' % v,
                                              'HIT_V%d_%s.wav' % (v, t)))
        self.open_layout(self.crash, [1])
        app.layers_from_folder(d)
        shape = _shape(buf, self.crash)
        self.assertEqual([v for v, _b in shape], [86, 43, 1])
        self.assertEqual(sum(len(b) for _v, b in shape), 6)


if __name__ == '__main__':
    unittest.main()
