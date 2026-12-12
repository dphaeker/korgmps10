"""
tests/test_side_panels.py — the library panel (kits / INSTs / samples lists,
details and usages, drag and drop) and the inspector panel.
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
import mps10_import as MI           # noqa: E402
import mps10_usage as UG            # noqa: E402
from mps10_bank import Bank         # noqa: E402
import helpers                      # noqa: E402
from test_import import _tree       # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_side_')
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        self.lib = _tree(os.path.join(self.tmp, 'lib'))
        bank = Bank(self.dir, backup_on_load=False)
        plans = {p.name: p for p in MI.scan_folder(self.lib)}
        self.snare = MI.apply_plan(bank, plans['LIB SNARE'])
        self.crash = MI.apply_plan(bank, plans['LIB CRASH'])
        kb = bank.buf['kit']
        o = F.record_offset('kit', 0) + 640
        F.set_field(kb, o, 'u16', F.INST_USER_BASE + self.snare)
        kb[o + 4] = 100
        bank.mark_dirty('kit')
        bank.save_all()
        self.bank = Bank(self.dir, backup_on_load=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestUsage(Case):
    def test_usage(self):
        u = UG.Usage(self.bank)
        self.assertIn(F.INST_USER_BASE + self.snare, u.inst_users)
        self.assertEqual(u.inst_users[F.INST_USER_BASE + self.snare], [(0, 0)])
        si = sorted(u.sample_users)[0]
        self.assertTrue(any(x[0] in (self.snare, self.crash)
                            for x in u.sample_users[si]))
        self.assertIn(0, u.unused_samples())          # synthetic KICK1
        self.assertEqual(u.unused_insts(self.bank),
                         [i for i in self.bank.valid_indices('instrument')
                          if i != self.snare])
        ks = [x for s in u.sample_users for x in u.kits_for_sample(s)]
        self.assertTrue(all(k == 0 and p == 0 for k, p, _i in ks))


class GuiCase(Case):
    def setUp(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        Case.setUp(self)
        patch = mock.patch.object(G.App, 'save_prefs', lambda a, u: None)
        patch.start()
        self.addCleanup(patch.stop)
        with mock.patch.object(G.App, 'winfo_screenwidth',
                               return_value=2600):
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
        Case.tearDown(self)


class TestLibrary(GuiCase):
    def test_lists_and_kit_first(self):
        lib = self.app.library
        self.assertTrue(self.app.v_lib.get() and self.app.v_insp.get())
        self.assertEqual(lib.kits.items[0][0], 0)
        # the current kit's INST (snare) is listed first and marked
        self.assertEqual(lib.insts.items[0][0], self.snare)
        self.assertTrue(lib.insts.lb.get(0).startswith('●'))
        u = self.app.usage()
        hot = {s for s, users in u.sample_users.items()
               if any(x[0] == self.snare for x in users)}
        self.assertEqual({r for r, _l in lib.samples.items[:len(hot)]}, hot)

    def test_click_goes_to_items(self):
        app, lib = self.app, self.app.library
        n = [r for r, _l in lib.insts.items].index(self.crash)
        lib.insts.lb.selection_set(n)
        lib.picked('inst')
        self.assertEqual((app.mode, app.inst_idx), ('inst', self.crash))
        self.assertIn('Not on any kit pad', lib.details.get('1.0', 'end'))
        si = lib.samples.items[0][0]
        lib.samples.lb.selection_clear(0, 'end')
        lib.samples.lb.selection_set(0)
        played = []
        app.player = mock.Mock(available=True, playing=[],
                               play=lambda path, *a, **k: played.append(path))
        lib.picked('sample')                 # one click: select and play
        self.assertEqual((app.mode, app.sample_idx), ('inst', si))
        self.assertEqual(played, [app.bank.wav_path_for_sample(si)])
        self.assertIn('Used by', lib.details.get('1.0', 'end'))
        lib.picked('sample', open_it=True)   # double click: SAMPLE screen
        self.assertEqual((app.mode, app.sample_idx), ('sample', si))
        # clicking a pad selects its INST in the list
        app.set_mode('kit')
        app.click_pad(0)
        self.assertEqual(lib.insts.selected(), self.snare)

    def test_unused_filter(self):
        lib = self.app.library
        lib.unused.set(True)
        lib.fill()
        self.assertNotIn(self.snare, [r for r, _l in lib.insts.items])
        self.assertIn(0, [r for r, _l in lib.samples.items])

    def test_drop_inst_and_sample_on_pad(self):
        app = self.app
        app._drop_on_pad(3, 'inst', self.crash)
        self.assertEqual(app.pad_inst_number(3), F.INST_USER_BASE + self.crash)
        n0 = len(app.bank.valid_indices('instrument'))
        ii = app._drop_on_pad(4, 'sample', 1)
        self.assertEqual(len(app.bank.valid_indices('instrument')), n0 + 1)
        ib = app.bank.buf['instrument']
        o = F.record_offset('instrument', ii) + F.OSC1_BASE
        self.assertEqual(F.get_field(ib, o + 84, 'u16'), F.SAMPLE_USER_BASE + 1)
        self.assertEqual(F.read_name(ib, 'instrument', ii), 'SNARE')
        # a WAV file from disk is imported first
        wav = os.path.join(self.lib, 'ONE SHOTS', 'LIB CRASH', 'LIB_CRASH_1.wav')
        ii = app._drop_on_pad(5, 'file', wav)
        self.assertEqual(F.read_name(ib, 'instrument', ii), 'LIB_CRASH_1')

    def test_drop_sample_on_block(self):
        app = self.app
        app.set_inst(self.snare)
        app.mode = 'inst'
        app.page_idx['inst'] = 2
        app.render_lcd()
        app.update()
        page = app.page
        blk = app._drop_on_block(page, (0, 1), 'sample', 2)
        b = F.record_offset('instrument', self.snare) + F.OSC1_BASE
        self.assertEqual(F.get_field(app.bank.buf['instrument'],
                                     b + 84 + 16 * blk, 'u16'),
                         F.SAMPLE_USER_BASE + 2)
        self.assertIsNone(app._drop_on_block(page, (0, 6), 'sample', 2))

    def test_files_tab(self):
        lib = self.app.library
        lib.set_tab(1)
        lib.set_folder(self.lib)
        self.assertTrue(lib.filelist.items)
        lib.filelist.lb.selection_set(0)
        lib.picked('file')
        self.assertIn('Hz', lib.details.get('1.0', 'end'))


class TestInspector(GuiCase):
    def test_sections_follow_pad(self):
        app = self.app
        app.click_pad(0)                               # user INST
        titles = [type(p).__name__ for p in app.inspector.pages]
        self.assertEqual(titles, ['PadEditPage', 'VelocityPage',
                                  'BlockLayoutPage'])
        app.click_pad(5)                               # empty pad
        self.assertEqual([type(p).__name__ for p in app.inspector.pages],
                         ['PadEditPage'])

    def test_toggle_panels(self):
        app = self.app
        app.v_insp.set(False)
        app.toggle_panel('inspector')
        self.assertFalse(app.inspector.winfo_ismapped())
        app.v_lib.set(False)
        app.toggle_panel('library')
        app.update()
        self.assertFalse(app.library.winfo_ismapped())


if __name__ == '__main__':
    unittest.main()
