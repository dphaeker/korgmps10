"""
tests/test_log.py — the per-run log file (mps10_log) and what the editor
writes to it.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_log as L               # noqa: E402
import helpers                      # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_log_')
        self.out = os.path.join(self.tmp, 'output')
        L.stop()

    def tearDown(self):
        L.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def text(self):
        with open(L.path, encoding='utf-8') as fh:
            return fh.read()


class TestLogFiles(Case):
    def test_output_dir_is_run_folder(self):
        self.assertEqual(L.output_dir(), os.path.join(ROOT, 'output'))

    def test_one_file_per_run_keeps_ten(self):
        os.makedirs(self.out)
        for i in range(12):
            p = os.path.join(self.out, 'mps10_2026010%d-0000%02d.log'
                             % (1 + i // 10, i))
            open(p, 'w').close()
        p = L.start(self.out)
        self.assertEqual(L.start(self.out), p)      # same run, same file
        left = L.logs(self.out)
        self.assertEqual(len(left), 10)
        self.assertIn(p, left)
        L.log('hello %s', 'there')
        self.assertIn('hello there', self.text())

    def test_nothing_written_before_start(self):
        L.log('nothing')
        self.assertIsNone(L.path)
        self.assertFalse(os.path.exists(self.out))

    def test_two_runs_same_second(self):
        with mock.patch.object(time, 'strftime', return_value='X'):
            a = L.start(self.out)
            L.stop()
            b = L.start(self.out)
        self.assertNotEqual(a, b)


@unittest.skipUnless(_TK, 'needs tkinter')
class TestEditorLog(Case):
    def setUp(self):
        super().setUp()
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        patch = mock.patch.object(G.App, 'save_prefs', lambda a, u: None)
        patch.start()
        self.addCleanup(patch.stop)
        L.start(self.out)
        try:
            self.app = G.App(bank_path=self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.app.update()

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        super().tearDown()

    def test_actions_changes_menus_errors(self):
        app = self.app
        app.set_mode('inst')
        app.bank.buf['kit'][0x200] = ord('Z')       # kit 0's name
        app.commit('Rename kit')
        menu = G.Menu(app, tearoff=0)
        hit = []
        menu.add_command(label='Do it', command=lambda: hit.append(1))
        menu.invoke(0)
        with mock.patch('sys.stderr'):
            app.report_callback_exception(ValueError, ValueError('boom'),
                                          None)
        t = self.text()
        self.assertIn("load_bank(", t)
        self.assertIn("set_mode('inst')", t)
        self.assertIn('Change: Rename kit -> kit 0', t)
        self.assertIn('Menu: Do it', t)
        self.assertEqual(hit, [1])
        self.assertIn('ERROR in the editor: ValueError: boom', t)


if __name__ == '__main__':
    unittest.main()
