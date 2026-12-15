"""
tests/test_panel_gui.py — the front-panel editor (mps10_gui.py).

Builds the real window against a synthetic bank in a temp dir, walks every
LCD page of every mode, and drives the controls (pads, VALUE knob, ENTER,
EDIT / EXIT, KIT +/-) checking the bytes they write. Skips cleanly when
tkinter or a display is unavailable. Never touches the real bank.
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
import helpers                      # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover - no tkinter here
    G = None
    _TK = False


def _kit_pad(buf, kit, pad, off):
    return F.record_offset('kit', kit) + 640 + 16 * pad + off


class TestPanelGui(unittest.TestCase):
    def setUp(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        self.tmp = tempfile.mkdtemp(prefix='mps10_panel_')
        self.dir = helpers.synth_bank(self.tmp, with_wavs=True)
        # pad 1 of kit 0 plays user INST 0, pad 2 a preset INST
        kb = bytearray(open(os.path.join(self.dir, 'user_kit.dat'), 'rb').read())
        F.set_field(kb, _kit_pad(kb, 0, 0, 0), 'u16', F.INST_USER_BASE)
        F.set_field(kb, _kit_pad(kb, 0, 1, 0), 'u16', 88)
        open(os.path.join(self.dir, 'user_kit.dat'), 'wb').write(kb)
        try:
            self.app = G.App(bank_path=self.dir)
        except Exception as e:
            shutil.rmtree(self.tmp, ignore_errors=True)
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_every_page_renders(self):
        app = self.app
        for mode, pages in G.MODES.items():
            app.set_mode(mode)
            for i in range(len(pages)):
                app.goto_page(i)
                app.update()
                self.assertIsInstance(app.page, pages[i])
        app.pad_to_inst(0)              # with a user INST selected
        for i in range(len(G.MODES['inst'])):
            app.goto_page(i)
            app.set_osc(1)
            app.update()
        app.sample_idx = 0
        app.set_mode('sample')
        app.goto_page(1)
        app.update()

    def test_pads_show_inst_names_and_led_colours(self):
        app = self.app
        texts = [app.unit.itemcget(i, 'text') for i in app.unit.find_withtag('pads')
                 if app.unit.type(i) == 'text']
        self.assertIn('JR3 KIT', texts)            # user INST 0's name
        self.assertEqual(app.pad_led(0), G.MAGENTA)
        self.assertEqual(app.pad_led(5), G.GREEN)   # unassigned
        o = F.record_offset('instrument', 0)
        app.bank.buf['instrument'][o + F.OSC1_BASE + 1] = 2   # Repeat
        self.assertEqual(app.pad_led(0), G.CYAN)

    def test_click_pad_opens_pad_edit_and_value_knob_writes(self):
        app = self.app
        app.click_pad(3)
        app.goto_page(2)            # clicking a pad keeps the page
        self.assertIsInstance(app.page, G.PadEditPage)
        self.assertEqual(app.pad_idx, 3)
        pl = app.page.plist
        lvl = next(i for i, p in enumerate(pl.params) if p.label == 'PAD Level')
        pl.select(lvl)
        before = app.bank.buf['kit'][_kit_pad(None, 0, 3, 4)]
        app.turn_value(1)
        self.assertEqual(app.bank.buf['kit'][_kit_pad(None, 0, 3, 4)],
                         before + 1)
        self.assertIn('kit', app.bank.dirty)
        self.assertIn('UNSAVED', app.status_var.get())

    def test_pan_and_pitch_formatting(self):
        self.assertEqual(G.fmt_pan(0), 'Center')
        self.assertEqual(G.fmt_pan(-16), 'L16')
        self.assertEqual(G.fmt_cents(-313), '-3.13')
        self.assertEqual(G.parse_cents('+1.50'), 150)

    def test_assign_inst_with_chooser(self):
        app = self.app
        app.click_pad(4)
        app.goto_page(2)            # clicking a pad keeps the page
        pl = app.page.plist
        k = next(i for i, p in enumerate(pl.params) if p.label == 'INST')
        pl.select(k)
        picked = {}

        def fake_chooser(_app, _title, choices, _cur, on_pick, **_kw):
            picked['choices'] = choices
            on_pick(F.INST_USER_BASE + 1)
        with mock.patch('gui.widgets.Chooser', side_effect=fake_chooser):
            app.press_enter()
        self.assertIn((0, '-- OFF --'), picked['choices'])
        self.assertEqual(F.get_field(app.bank.buf['kit'],
                                     _kit_pad(None, 0, 4, 0), 'u16'),
                         F.INST_USER_BASE + 1)

    def test_inst_mode_follows_pad_and_preset_is_explained(self):
        app = self.app
        app.pad_to_inst(0)
        self.assertEqual(app.mode, 'inst')
        self.assertEqual(app.inst_idx, 0)
        app.inst_idx = None
        app.pad_to_inst(1)               # preset INST -> nothing to edit
        self.assertIsNone(app.inst_idx)
        self.assertEqual(app.page.plist.params[0].label, 'Edit user INST')

    def test_block_layout_edits_velocity_layer(self):
        app = self.app
        app.pad_to_inst(0)
        app.goto_page(2)
        pl = app.page.plist
        k = next(i for i, p in enumerate(pl.params)
                 if p.label == 'Bottom Velocity')
        pl.select(k)
        app.turn_value(5)
        o = F.record_offset('instrument', 0) + F.OSC1_BASE + 20
        self.assertEqual(app.bank.buf['instrument'][o], 5)
        self.assertIsInstance(app.page, G.BlockLayoutPage)

    def test_edit_exit_and_kit_buttons(self):
        app = self.app
        self.assertIsInstance(app.page, G.KitTopPage)
        app.press_edit()
        self.assertIsInstance(app.page, G.KitEditPage)
        app.turn_page(1)
        self.assertIsInstance(app.page, G.PadEditPage)
        app.press_exit()
        self.assertIsInstance(app.page, G.KitTopPage)
        app.step_record(1)
        self.assertEqual(app.kit_idx, 1)
        app.step_record(-5)
        self.assertEqual(app.kit_idx, 0)

    def test_inline_name_edit(self):
        app = self.app
        app.goto_page(1)                       # KIT EDIT, cursor on Name
        pl = app.page.plist
        pl.enter()
        ent = pl._edit
        ent.delete(0, 'end')
        ent.insert(0, 'RENAMED KIT')
        pl._commit(True)
        self.assertEqual(F.read_name(app.bank.buf['kit'], 'kit', 0),
                         'RENAMED KIT')

    def test_write_saves_after_confirmation(self):
        app = self.app
        app.click_pad(0)
        app.turn_value(1)                      # PAD# -> moves pad, no write
        app.bank.buf['kit'][_kit_pad(None, 0, 0, 4)] = 42
        app.bank.mark_dirty('kit')
        with mock.patch.object(G.messagebox, 'askokcancel', return_value=True), \
                mock.patch.object(G.messagebox, 'showinfo'):
            app.save()
        data = open(os.path.join(self.dir, 'user_kit.dat'), 'rb').read()
        self.assertEqual(data[_kit_pad(None, 0, 0, 4)], 42)
        self.assertFalse(app.bank.dirty)
        # checksum recomputed for the edited content
        self.assertTrue(F.verify_checksum(data))

    def test_new_instrument_and_import_wav(self):
        app = self.app
        with mock.patch.object(G.simpledialog, 'askstring',
                               return_value='FRESH'):
            app.new_instrument()
        self.assertEqual(app.mode, 'inst')
        self.assertEqual(F.read_name(app.bank.buf['instrument'], 'instrument',
                                     app.inst_idx), 'FRESH')
        src = os.path.join(self.tmp, 'in.wav')
        helpers.make_wav(src, frames=1234, rate=48000)
        with mock.patch.object(G.filedialog, 'askopenfilename',
                               return_value=src), \
                mock.patch.object(G.messagebox, 'showwarning'):
            app.import_wav()
        self.assertEqual(app.sample_idx, 3)
        self.assertIsInstance(app.page, G.SampleEditPage)

    def test_waveform_peaks(self):
        p = os.path.join(self.dir, 'SAMPLE', '0000.WAV')
        peaks, n = G.wav_peaks(p, 50)
        self.assertEqual(n, 1000)
        self.assertEqual(len(peaks), 50)


if __name__ == '__main__':
    unittest.main()
