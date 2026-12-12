"""tests/test_layer_list.py — layout as a list: remove blocks / layers,
edit several blocks at once, LIST page, dropping several samples."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_layout as LY           # noqa: E402
from test_side_panels import GuiCase, G    # noqa: E402

SB = F.SAMPLE_USER_BASE


def _inst(buf, ii, bottoms, rr=()):
    """Layers with *bottoms*, blocks playing samples 0, 1, 2 ..."""
    b = F.record_offset('instrument', ii) + F.OSC1_BASE
    for li in range(8):
        buf[b + 20 + 8 * li:b + 28 + 8 * li] = bytes(8)
        if li < len(bottoms):
            buf[b + 20 + 8 * li] = bottoms[li]
            buf[b + 21 + 8 * li] = rr[li] if li < len(rr) else 0
    for k in range(8):
        F.set_field(buf, b + 84 + 16 * k, 'u16', SB + k)
        buf[b + 84 + 16 * k + 4] = 100
    return b


def _shape(buf, ii):
    rows = F.osc_block_layout(buf, F.record_offset('instrument', ii),
                              F.OSC1_BASE)
    out = []
    for r in rows:
        if not r['velocity_bottom']:
            break
        out.append((r['velocity_bottom'], [c[3] - SB for c in r['cells']]))
    return out


class TestLayoutModel(unittest.TestCase):
    def setUp(self):
        n = 4
        self.buf = bytearray(F.record_offset('instrument', n))
        self.buf += bytes(F.record_offset('instrument', 1) * 2)

    def test_remove_last_layer_moves_velocity(self):
        _inst(self.buf, 0, [100, 60, 1])
        layers, spares = LY.load(self.buf, 0, F.OSC1_BASE)
        gone = LY.remove(layers, [(2, 0)])
        LY.store(self.buf, 0, F.OSC1_BASE, layers, gone + spares)
        self.assertEqual(_shape(self.buf, 0), [(100, [0]), (1, [1])])

    def test_remove_round_robin_and_middle_layer(self):
        _inst(self.buf, 0, [100, 60, 1], rr=[2, 0, 1])   # A B C | D | E F
        layers, spares = LY.load(self.buf, 0, F.OSC1_BASE)
        LY.remove(layers, [(0, 1), (1, 0)])
        LY.store(self.buf, 0, F.OSC1_BASE, layers, spares)
        self.assertEqual(_shape(self.buf, 0), [(100, [0, 2]), (1, [4, 5])])

    def test_cannot_remove_everything(self):
        _inst(self.buf, 0, [1])
        layers, spares = LY.load(self.buf, 0, F.OSC1_BASE)
        LY.remove(layers, [(0, 0)])
        with self.assertRaises(ValueError):
            LY.store(self.buf, 0, F.OSC1_BASE, layers, spares)

    def test_add_round_robins_and_layers(self):
        _inst(self.buf, 0, [1])
        layers, spares = LY.load(self.buf, 0, F.OSC1_BASE)
        tmpl = layers[0]['blocks'][0]
        self.assertEqual(LY.add_round_robins(layers, 0, [SB + 20, SB + 21],
                                             tmpl), 2)
        self.assertEqual(LY.add_layers(layers, 1, [SB + 30] * 9, tmpl), 5)
        LY.store(self.buf, 0, F.OSC1_BASE, layers, spares)
        shape = _shape(self.buf, 0)
        self.assertEqual(shape[0], (107, [0, 20, 21]))
        self.assertEqual([v for v, _b in shape], [107, 86, 65, 43, 22, 1])
        layers, _s = LY.load(self.buf, 0, F.OSC1_BASE)
        self.assertEqual(layers[0]['blocks'][1][4], 100)   # level copied

    def test_spread(self):
        layers = [{'rec': bytes(8), 'blocks': [bytes(16)]} for _ in range(8)]
        LY.spread(layers)
        self.assertEqual([l['rec'][0] for l in layers],
                         [113, 97, 81, 65, 49, 33, 17, 1])


class TestLayerEditing(GuiCase):
    def inst(self, bottoms, rr=()):
        app = self.app
        buf = app.bank.buf['instrument']
        _inst(buf, self.crash, bottoms, rr)
        app.set_inst(self.crash)
        app.osc = 0
        app.set_mode('inst')
        return buf

    def test_remove_selected_blocks_and_undo(self):
        app = self.app
        buf = self.inst([113, 97, 81, 1])
        before = _shape(buf, self.crash)
        app.goto_page(2)
        app.sel_blocks = {(1, 0), (3, 0)}
        app.remove_blocks()
        self.assertEqual(_shape(buf, self.crash), [(113, [0]), (1, [2])])
        app.undo()
        self.assertEqual(_shape(app.bank.buf['instrument'], self.crash),
                         before)

    def test_delete_key_and_menu(self):
        app = self.app
        buf = self.inst([64, 1], rr=[1, 0])
        app.goto_page(2)
        app.layer, app.block = 0, 1
        self.assertEqual(app.target_cells(), [(0, 1)])
        app.remove_blocks()
        self.assertEqual(_shape(buf, self.crash), [(64, [0]), (1, [2])])
        with mock.patch.object(G.tk.Menu, 'tk_popup'):
            app.block_menu(mock.Mock(x_root=0, y_root=0))
        m = app._block_ctx
        labels = [m.entrycget(i, 'label') for i in range(m.index('end') + 1)
                  if m.type(i) == 'command']
        self.assertIn('Remove this block', labels)
        self.assertTrue(any(l.startswith('Remove layer') for l in labels))

    def test_level_and_sample_for_several(self):
        app = self.app
        buf = self.inst([113, 97, 81, 1])
        app.sel_blocks = {(0, 0), (2, 0)}
        app.set_blocks_level(40, app.target_cells())
        b = F.record_offset('instrument', self.crash) + F.OSC1_BASE
        self.assertEqual([buf[b + 84 + 16 * k + 4] for k in range(4)],
                         [40, 100, 40, 100])
        app.set_blocks_sample(SB + 5, [(1, 0), (3, 0)])
        self.assertEqual([s for _v, (s,) in _shape(buf, self.crash)],
                         [0, 5, 2, 5])

    def test_list_page(self):
        app = self.app
        self.inst([100, 1], rr=[2, 0])
        app.goto_page(4)
        self.assertIsInstance(app.page, G.LayerListPage)
        tv = app.page.tree
        self.assertEqual(len(tv.get_children()), 4)
        self.assertEqual(tv.item('0,0')['values'][1], '100-127')
        self.assertEqual(tv.item('1,0')['values'][1], '1-99')
        tv.selection_set(['0,1', '1,0'])
        app.page._sel()
        self.assertEqual(app.sel_blocks, {(0, 1), (1, 0)})
        app.spread_velocities()
        self.assertEqual([v for v, _b in _shape(app.bank.buf['instrument'],
                                                self.crash)], [65, 1])

    def test_drop_several_samples(self):
        app = self.app
        buf = self.inst([64, 1])
        app.goto_page(2)
        pg = app.page
        app._drop_on_block(pg, (0, 0), 'sample', [3, 4, 5])
        self.assertEqual(_shape(buf, self.crash), [(64, [3, 4, 5]), (1, [1])])
        pg = app.page
        app._drop_on_block(pg, (5, 0), 'sample', [6])      # below: new layer
        self.assertEqual([v for v, _b in _shape(buf, self.crash)],
                         [86, 43, 1])

    def test_drop_several_on_pad_makes_round_robins(self):
        app = self.app
        app.set_mode('kit')
        ii = None
        with mock.patch.object(app, 'winfo_containing',
                               return_value=app.unit):
            x0, y0, x1, y1 = app.rects[6]
            ux, uy = app.unit.winfo_rootx(), app.unit.winfo_rooty()
            ii = app.drop_item('sample', [0, 1, 2],
                               ux + int((x0 + x1) / 2), uy + int(y0) + 5)
        self.assertIsNotNone(ii)
        self.assertEqual(app.pad_inst_number(6), F.INST_USER_BASE + ii)
        shape = _shape(app.bank.buf['instrument'], ii)
        self.assertEqual(len(shape), 1)
        self.assertEqual(len(shape[0][1]), 3)


if __name__ == '__main__':
    unittest.main()
