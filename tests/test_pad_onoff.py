"""tests/test_pad_onoff.py — turning pads off and back on."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from test_side_panels import GuiCase, G    # noqa: E402


class TestPadOnOff(GuiCase):
    def test_off_and_back_on_restores_inst(self):
        app = self.app
        U = G.F.INST_USER_BASE
        app.set_pad_inst(6, U + self.crash)
        self.assertEqual(app.pad_inst_number(6), U + self.crash)
        app.set_inst(None)
        app.toggle_pad(6)
        self.assertEqual(app.pad_inst_number(6), 0)
        app.toggle_pad(6)                       # back to what it had
        self.assertEqual(app.pad_inst_number(6), U + self.crash)
        app.undo()
        self.assertEqual(app.pad_inst_number(6), 0)
        app.undo()
        self.assertEqual(app.pad_inst_number(6), U + self.crash)

    def test_on_uses_edited_inst_else_asks(self):
        app = self.app
        U = G.F.INST_USER_BASE
        self.assertEqual(app.pad_inst_number(7), 0)
        app.set_inst(self.crash)
        app.toggle_pad(7)
        self.assertEqual(app.pad_inst_number(7), U + self.crash)
        app.set_pad_inst(8, 0)
        app.set_inst(None)
        with mock.patch('gui.controllers.pads.Chooser') as ch:
            app.toggle_pad(8)                   # nothing known: ask
            self.assertTrue(ch.called)
            ch.call_args[0][4](U + self.crash)  # user picks the crash
        self.assertEqual(app.pad_inst_number(8), U + self.crash)

    def test_pad_edit_line_and_menu(self):
        app = self.app
        app.edit_pad(6)
        self.assertIsInstance(app.page, G.PadEditPage)
        labels = [p.label for p in app.page.params()]
        self.assertIn('Pad On/Off (O key)', labels)
        ev = mock.Mock(x_root=10, y_root=10)
        with mock.patch.object(G.tk.Menu, 'tk_popup'):
            app.pad_menu(6, ev)
        m = app._pad_ctx
        items = [m.entrycget(i, 'label') for i in range(m.index('end') + 1)
                 if m.type(i) == 'command']
        self.assertTrue(items[0].startswith('Turn PAD'), items)
        self.assertTrue(any(i.startswith('Choose INST') for i in items))

    def test_inst_page_offers_put_on_off_pad(self):
        app = self.app
        app.set_pad_inst(6, 0)
        app.set_inst(None)
        app.pad_idx = 6
        app.set_mode('inst')
        labels = [p.label for p in app.page.plist.params]
        self.assertTrue(any(l.startswith('Put INST on') for l in labels),
                        labels)


if __name__ == '__main__':
    unittest.main()
