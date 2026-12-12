"""tests/test_layout.py — unit geometry and the auto-hiding scroll bars."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    import tkinter as tk            # noqa: E402
    import mps10_gui as G           # noqa: E402
except Exception:                   # pragma: no cover
    G = None


@unittest.skipIf(G is None, 'tkinter unavailable')
class TestGeometry(unittest.TestCase):
    def test_pads_fit_around_panel(self):
        r = G.pad_rects()
        self.assertEqual(r[0][2] - r[0][0], G.SIDE_W)          # pad 1
        self.assertEqual(r[1][2] - r[1][0], G.SIDE_W)          # pad 2
        self.assertLess(r[0][2], G.PANEL_X)
        self.assertGreater(r[1][0], G.PANEL_X + G.PANEL_W)
        self.assertEqual(G.LCD_W, G.PANEL_W - 214)
        for p, (x0, y0, x1, y1) in r.items():
            self.assertTrue(0 < x0 < x1 <= G.WIN_W and 0 < y0 < y1 <
                            G.UNIT_H, p)


@unittest.skipIf(G is None, 'tkinter unavailable')
class TestAutoScrollbar(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest('no display: %s' % e)

    def tearDown(self):
        self.root.destroy()

    def test_hidden_until_used(self):
        f = tk.Frame(self.root)
        f.pack()
        lb = tk.Listbox(f, height=3)
        lb.pack()
        sb = G.AutoScrollbar(f, lb, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        self.root.update()
        self.assertFalse(sb.winfo_ismapped())       # nothing to scroll
        sb._enter()
        self.root.update()
        self.assertFalse(sb.winfo_ismapped())
        sb._leave()
        for i in range(30):
            lb.insert('end', 'item %d' % i)
        self.root.update()
        self.assertFalse(sb.winfo_ismapped())       # not used yet
        sb._enter()                                  # pointer over the list
        self.root.update()
        self.assertTrue(sb.winfo_ismapped())
        sb._leave()
        sb._timeout()
        self.root.update()
        self.assertFalse(sb.winfo_ismapped())       # hides again
        lb.delete(0, 'end')
        self.root.update()
        self.assertFalse(sb.needed())


if __name__ == '__main__':
    unittest.main()


from test_side_panels import GuiCase    # noqa: E402


class TestLayoutSwitch(GuiCase):
    def test_switch_and_back(self):
        app = self.app
        self.assertEqual(app.layout, 'panel')
        saved = []
        app.save_prefs = lambda u: saved.append(u)
        app.set_layout('compact')
        app.update()
        self.assertEqual(saved[-1], {'layout': 'compact'})
        self.assertEqual(app.LCD_W, G.C_LCD_W)
        self.assertIsInstance(app.btn_write, G.FlatButton)
        self.assertTrue(app.lcd.winfo_exists())
        r = app.rects
        self.assertTrue(all(r[p][1] == r[0][1] for p in range(10)))
        # pads, modes and pages still work
        app.click_pad(5)
        app.goto_page(2)            # clicking a pad keeps the page
        self.assertEqual(app.pad_idx, 5)
        self.assertIsInstance(app.page, G.PadEditPage)
        app.set_mode('inst')
        self.assertTrue(app.mode_btns['inst'].lit)
        app._drop_on_pad(6, 'inst', self.crash)
        self.assertEqual(app.pad_inst_number(6),
                         G.F.INST_USER_BASE + self.crash)
        app.undo()
        self.assertEqual(app.pad_inst_number(6), 0)
        app.set_layout('panel')
        app.update()
        self.assertIsInstance(app.btn_write, G.PanelButton)
        self.assertEqual(app.LCD_W, G.LCD_W)
        self.assertEqual(app.v_layout.get(), 'panel')
