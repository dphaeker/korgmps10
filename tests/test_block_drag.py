"""tests/test_block_drag.py — LAYOUT grid: drag highlight, round robins."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from test_side_panels import GuiCase, G    # noqa: E402

F = G.F if G else None


def _set_layers(app, ii, bottoms):
    buf = app.bank.buf['instrument']
    b = F.record_offset('instrument', ii) + F.OSC1_BASE
    for li in range(8):
        buf[b + 20 + 8 * li:b + 28 + 8 * li] = bytes(8)
        if li < len(bottoms):
            buf[b + 20 + 8 * li] = bottoms[li]
    for k in range(8):
        F.set_field(buf, b + 84 + 16 * k, 'u16', F.SAMPLE_USER_BASE + k)
    return buf, b


class TestBlockDrag(GuiCase):
    def page(self, ii, bottoms):
        app = self.app
        buf, b = _set_layers(app, ii, bottoms)
        app.set_inst(ii)
        app.osc = 0
        app.set_mode('inst')
        app.goto_page(2)
        self.assertIsInstance(app.page, G.BlockLayoutPage)
        return app.page, buf, b

    def test_last_layer_into_round_robin(self):
        pg, buf, b = self.page(self.crash, [113, 97, 81, 65, 49, 33, 17, 1])
        ok, rc, text = pg.drop_plan((7, 0), (0, 4))
        self.assertTrue(ok)
        self.assertEqual(rc, (0, 1))                 # lands right after A
        self.assertIn('round robin 2', text)
        self.assertIn('layer 8 goes away', text)
        pg.hilite((ok, rc, text))
        self.assertTrue(pg.grid.find_withtag('hot'))
        pg.move_block((7, 0), (0, 4))
        rows = pg.layout()
        self.assertEqual([r['velocity_bottom'] for r in rows],
                         [113, 97, 81, 65, 49, 33, 1, 0])
        self.assertEqual([c[3] - F.SAMPLE_USER_BASE for c in rows[0]['cells']],
                         [0, 7])
        self.assertEqual(len(rows[6]['cells']), 1)

    def test_middle_layer_moves_layers_up(self):
        pg, buf, b = self.page(self.crash, [100, 60, 1])
        pg.move_block((1, 0), (2, 3))                 # layer 2 -> layer 3
        rows = pg.layout()
        self.assertEqual([r['velocity_bottom'] for r in rows[:3]],
                         [100, 1, 0])
        self.assertEqual([c[3] - F.SAMPLE_USER_BASE for c in rows[1]['cells']],
                         [2, 1])

    def test_swap_and_off_layer(self):
        pg, buf, b = self.page(self.crash, [64, 1])
        self.assertIn('Swap', pg.drop_plan((0, 0), (1, 0))[2])
        buf[b + 21] = 6                       # layer 1: 7 blocks, layer 2: 1
        ok, _rc, text = pg.drop_plan((0, 0), (4, 0))
        self.assertFalse(ok)
        self.assertIn('off', text)
        pg.hilite(None)                               # selected block's name
        txt = [pg.grid.itemcget(i, 'text') for i in pg.grid.find_withtag('hot')]
        self.assertTrue(any(t.startswith('Block A') for t in txt), txt)


if __name__ == '__main__':
    unittest.main()
