"""
tests/test_gui_workflows.py — functional checks for the sample-import and
instrument-creation GUI workflows and the collapsible smart-grouped form.

Builds a real App against a synthetic bank (temp dir); skips cleanly with no
display. Never writes to the real bank.
"""
import os
import sys
import tempfile
import shutil
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
try:
    import mps10_gui_classic as G           # noqa: E402
except Exception:                   # tkinter missing: GUI tests skip
    G = None
import helpers                      # noqa: E402

try:
    import tkinter as tk            # noqa: E402
    _TK = True
except Exception:
    tk = None
    _TK = False
_TK = _TK and G is not None


class TestGuiWorkflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='mps10_gw_')
        cls.dir = helpers.synth_bank(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _build(self, path=None):
        if not _TK:
            self.skipTest('tkinter unavailable')
        try:
            return G.App(bank_path=path or self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)

    @staticmethod
    def _has_button(widget, text):
        for c in widget.winfo_children():
            if isinstance(c, tk.Button) and c.cget('text') == text:
                return True
            if TestGuiWorkflows._has_button(c, text):
                return True
        return False

    def test_import_and_new_buttons_present(self):
        app = self._build()
        try:
            self.assertTrue(
                self._has_button(app.panels['sample'], 'Import WAV…'))
            self.assertTrue(
                self._has_button(app.panels['instrument'], 'New Instrument…'))
            # the Kits panel gets neither button
            self.assertFalse(self._has_button(app.panels['kit'], 'Import WAV…'))
        finally:
            app.destroy()

    def test_sections_collapse_and_expand(self):
        app = self._build()
        try:
            fb = app.panels['instrument'].form
            self.assertTrue(fb._sections, 'form has collapsible sections')
            self.assertTrue(all(s['state']['open'] for s in fb._sections))
            fb.collapse_all()
            self.assertFalse(any(s['state']['open'] for s in fb._sections))
            fb.expand_all()
            self.assertTrue(all(s['state']['open'] for s in fb._sections))
        finally:
            app.destroy()

    def test_new_instrument_creates_record_in_live_bank(self):
        app = self._build()
        try:
            bank = app.bank
            idx = F.find_free_slot(bank.buf['instrument'], 'instrument')
            self.assertEqual(idx, 2)   # synthetic bank has two instruments
            F.create_instrument_record(bank.buf['instrument'], idx, 'GUI TEST')
            bank.mark_dirty('instrument')
            self.assertTrue(
                F.is_valid(bank.buf['instrument'], 'instrument', idx))
            self.assertEqual(
                F.read_name(bank.buf['instrument'], 'instrument', idx),
                'GUI TEST')
            self.assertIn('instrument', bank.dirty)
        finally:
            app.destroy()

    def test_import_wav_workflow(self):
        import unittest.mock as mock
        # fresh bank so the copied WAV does not leak into other tests
        work = tempfile.mkdtemp(prefix='mps10_imp_', dir=self.tmp)
        d = helpers.synth_bank(work)
        app = self._build(d)
        try:
            bank = app.bank
            src = os.path.join(work, 'src', 'my_cymbal.wav')
            os.makedirs(os.path.dirname(src), exist_ok=True)
            helpers.make_wav(src, frames=2500, rate=48000)
            panel = app.panels['sample']
            with mock.patch.object(G.filedialog, 'askopenfilename',
                                   return_value=src), \
                 mock.patch.object(G.messagebox, 'showwarning'), \
                 mock.patch.object(G.messagebox, 'showerror') as err:
                panel.import_wav()
            idx = 3   # synthetic bank has three valid samples
            self.assertTrue(F.is_valid(bank.buf['sample'], 'sample', idx))
            self.assertEqual(
                F.read_name(bank.buf['sample'], 'sample', idx), 'my_cymbal')
            o = F.record_offset('sample', idx)
            self.assertEqual(
                F.get_field(bank.buf['sample'], o + 28, 'u32'), 2499)
            self.assertTrue(
                os.path.exists(os.path.join(d, 'SAMPLE', '0003.WAV')))
            err.assert_not_called()
        finally:
            app.destroy()

    def test_new_instrument_workflow(self):
        import unittest.mock as mock
        app = self._build()
        try:
            bank = app.bank
            panel = app.panels['instrument']
            with mock.patch.object(G.simpledialog, 'askstring',
                                   return_value='MY NEW INST'), \
                 mock.patch.object(G.messagebox, 'showerror') as err:
                panel.new_instrument()
            idx = 2   # synthetic bank has two instruments
            self.assertTrue(
                F.is_valid(bank.buf['instrument'], 'instrument', idx))
            self.assertEqual(
                F.read_name(bank.buf['instrument'], 'instrument', idx),
                'MY NEW INST')
            err.assert_not_called()
        finally:
            app.destroy()


if __name__ == '__main__':
    unittest.main()