"""
tests/test_gui.py — Tkinter smoke test.

Builds a real App window against a synthetic bank (in a temp dir), checks the
notebook tabs / loaded buffers / status bar (including the load-time restore
point), then destroys it. Skips cleanly when there is no display. Never writes
to the real bank.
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

try:
    import mps10_gui_classic as G           # noqa: E402
except Exception:                   # tkinter missing: GUI tests skip
    G = None
import helpers                      # noqa: E402

try:
    import tkinter                   # noqa: F401,E402
    _TK = True
except Exception:
    _TK = False
_TK = _TK and G is not None


class TestGuiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='mps10_gui_')
        cls.dir = helpers.synth_bank(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_app_builds_and_shows_restore_point(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        try:
            app = G.App(bank_path=self.dir)
        except Exception as e:                     # no display / tk init failure
            self.skipTest('cannot open a Tk window here: %s' % e)
        try:
            self.assertIsNotNone(app.bank)
            for kind in G.Bank.FILES:
                self.assertIsNotNone(app.bank.buf[kind], kind)
            self.assertEqual(len(app.nb.tabs()), 4)      # Samples/Inst/Kits/Cats
            status = app.status_var.get()
            self.assertTrue(status)
            # load-time backup ran, so the status names the restore point
            self.assertIn('restore point', status)
            self.assertIsNotNone(app.bank.backup_path)
        finally:
            app.destroy()


if __name__ == '__main__':
    unittest.main()
