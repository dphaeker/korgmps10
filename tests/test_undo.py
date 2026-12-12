"""
tests/test_undo.py — undo / redo (mps10_undo command history) on its own and
wired into the editor.
"""
import hashlib
import os
import random
import sys
import time
import unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_import as MI           # noqa: E402
import mps10_delete as MD           # noqa: E402
import mps10_undo as UN             # noqa: E402
from mps10_bank import Bank         # noqa: E402
from test_side_panels import Case, GuiCase, G   # noqa: E402
import helpers                      # noqa: E402


def _snap(bank):
    return {k: bytes(b) for k, b in bank.buf.items() if b is not None}


def _md5(p):
    return hashlib.md5(open(p, 'rb').read()).hexdigest()


def _pad_inst(bank, k, p):
    return F.get_field(bank.buf['kit'], F.record_offset('kit', k) + 640 +
                       16 * p, 'u16')


class TestDiff(unittest.TestCase):
    def test_diff_runs_roundtrip(self):
        rnd = random.Random(7)
        for _ in range(50):
            old = bytearray(rnd.getrandbits(8) for _ in range(rnd.randint(
                0, 700)))
            new = bytearray(old)
            for _ in range(rnd.randint(0, 12)):
                if not new:
                    break
                i = rnd.randrange(len(new))
                j = min(len(new), i + rnd.randint(1, 90))
                new[i:j] = bytes(rnd.getrandbits(8) for _ in range(j - i))
            runs = UN.diff_runs(old, new)
            a = bytearray(old)
            for s, o, n in runs:
                self.assertEqual(bytes(a[s:s + len(o)]), o)
                a[s:s + len(n)] = n
            self.assertEqual(a, new)
            b = bytearray(new)
            for s, o, n in runs:
                b[s:s + len(o)] = o
            self.assertEqual(b, old)


class TestHistory(Case):
    def test_commit_undo_redo(self):
        b = self.bank
        h = UN.History(b)
        self.assertIsNone(h.commit('nothing'))
        s0 = _snap(b)
        o = F.record_offset('kit', 0) + 640 + 4
        b.buf['kit'][o] = 7
        b.mark_dirty('kit')
        st = h.commit('Set level')
        self.assertEqual(st.label, 'Set level')
        s1 = _snap(b)
        F.set_field(b.buf['instrument'], F.record_offset('instrument',
                                                         self.snare),
                    'name', 'CHANGED')
        h.commit('Rename', merge=False)
        s2 = _snap(b)
        self.assertEqual(h.undo().label, 'Rename')
        self.assertEqual(_snap(b), s1)
        self.assertEqual(h.undo().label, 'Set level')
        self.assertEqual(_snap(b), s0)
        self.assertEqual(b.dirty, set())       # back to what is on disk
        self.assertIsNone(h.undo())
        h.redo()
        h.redo()
        self.assertEqual(_snap(b), s2)
        self.assertEqual(b.dirty, {'kit', 'instrument'})
        # a new edit after undo drops the redo branch
        h.undo()
        b.buf['kit'][o] = 9
        h.commit('Other')
        self.assertFalse(h.can_redo())

    def test_quick_repeats_merge(self):
        b = self.bank
        h = UN.History(b)
        o = F.record_offset('kit', 0) + 640 + 4
        s0 = _snap(b)
        for v in (10, 11, 12, 13):
            b.buf['kit'][o] = v
            h.commit('Change PAD Level')
        self.assertEqual(len(h.undo_stack), 1)
        h.undo()
        self.assertEqual(_snap(b), s0)
        # the same edit after a pause is a new step
        b.buf['kit'][o] = 20
        h.commit('Change PAD Level')
        h.undo_stack[-1].time -= 5
        b.buf['kit'][o] = 21
        h.commit('Change PAD Level')
        self.assertEqual(len(h.undo_stack), 2)

    def test_imported_wav_is_parked_and_restored(self):
        b = self.bank
        h = UN.History(b)
        src = os.path.join(self.tmp, 'NEW HIT.wav')
        helpers.make_wav(src, frames=777)
        num = MI.add_sample(b, src)
        si = num - F.SAMPLE_USER_BASE
        dest = os.path.join(self.dir, 'SAMPLE', '%04d.WAV' % si)
        self.assertTrue(os.path.exists(dest))
        st = h.commit('Import WAV')
        self.assertEqual(len(st.moves), 1)
        h.undo()
        self.assertFalse(os.path.exists(dest))
        self.assertFalse(F.is_valid(b.buf['sample'], 'sample', si))
        self.assertNotIn(dest, b.new_wavs)
        h.redo()
        self.assertTrue(os.path.exists(dest))
        self.assertEqual(b.wav_for_sample(si), '%04d.WAV' % si)
        self.assertIn(dest, b.new_wavs)
        # undo again: the freed slot is used by the next import
        h.undo()
        other = os.path.join(self.tmp, 'OTHER.wav')
        helpers.make_wav(other, frames=555)
        self.assertEqual(MI.add_sample(b, other), num)
        self.assertEqual(h.commit('Import other').label, 'Import other')
        self.assertFalse(h.can_redo())

    def test_sample_delete_undo_restores_files_and_saves(self):
        b = self.bank
        h = UN.History(b)
        valid = b.valid_indices('sample')
        sums = {i: _md5(b.wav_path_for_sample(i)) for i in valid}
        names = {i: F.read_name(b.buf['sample'], 'sample', i) for i in valid}
        blocks = sorted(sn for _o, sn in MD._block_offsets(b))
        res = MD.delete_sample(b, valid[0])
        h.commit('Delete sample', saved=True, merge=False,
                 moves=[UN.FileMove(a, z) for a, z in res['moves']])
        h.undo()
        self.assertFalse(b.dirty)                 # saved again
        b2 = Bank(self.dir, backup_on_load=False)
        self.assertEqual(b2.valid_indices('sample'), valid)
        for i in valid:
            self.assertEqual(F.read_name(b2.buf['sample'], 'sample', i),
                             names[i])
            self.assertEqual(_md5(b2.wav_path_for_sample(i)), sums[i])
        self.assertEqual(sorted(sn for _o, sn in MD._block_offsets(b2)),
                         blocks)
        h.redo()
        b3 = Bank(self.dir, backup_on_load=False)
        self.assertEqual(len(b3.valid_indices('sample')), len(valid) - 1)
        self.assertEqual(_md5(b3.wav_path_for_sample(0)), sums[valid[1]])


class TestGuiUndo(GuiCase):
    def test_value_knob_then_undo_redo(self):
        app = self.app
        app.click_pad(0)
        app.goto_page(2)            # clicking a pad keeps the page
        pl = app.page.plist
        lvl = next(i for i, p in enumerate(pl.params)
                   if p.label == 'PAD Level')
        pl.select(lvl)
        o = F.record_offset('kit', 0) + 640 + 4
        before = app.bank.buf['kit'][o]
        app.turn_value(-1)
        app.turn_value(-1)
        self.assertEqual(app.bank.buf['kit'][o], before - 2)
        self.assertIn('Change PAD Level',
                      app.edit_menu.entrycget(0, 'label'))
        app.undo()
        self.assertEqual(app.bank.buf['kit'][o], before)
        self.assertNotIn('kit', app.bank.dirty)
        self.assertIn('Undo', app.status_var.get())
        app.redo()
        self.assertEqual(app.bank.buf['kit'][o], before - 2)

    def test_undo_delete_inst_and_kit(self):
        app = self.app
        num = F.INST_USER_BASE + self.snare
        self.assertEqual(_pad_inst(app.bank, 0, 0), num)
        app.delete_item('inst', self.snare, ask=False)
        self.assertEqual(_pad_inst(app.bank, 0, 0), 0)
        app.delete_item('kit', 1, ask=False)
        app.undo()                                  # kit back
        app.undo()                                  # INST back on its pad
        self.assertTrue(F.is_valid(app.bank.buf['instrument'], 'instrument',
                                   self.snare))
        self.assertEqual(_pad_inst(app.bank, 0, 0), num)
        self.assertIn(self.snare, [r for r, _l in app.library.insts.items])
        app.redo()
        self.assertEqual(_pad_inst(app.bank, 0, 0), 0)

    def test_drop_and_keys(self):
        app = self.app
        app._drop_on_pad(5, 'inst', self.crash)
        self.assertEqual(_pad_inst(app.bank, 0, 5),
                         F.INST_USER_BASE + self.crash)
        self.assertTrue(app.history.undo_label().startswith('Drop inst'))
        app.event_generate('<Control-z>')
        app.update()
        self.assertEqual(_pad_inst(app.bank, 0, 5), 0)
        app.event_generate('<Control-y>')
        app.update()
        self.assertEqual(_pad_inst(app.bank, 0, 5),
                         F.INST_USER_BASE + self.crash)

    def test_revert_clears_history(self):
        app = self.app
        app._drop_on_pad(5, 'inst', self.crash)
        with mock.patch.object(G.messagebox, 'askyesno', return_value=True):
            app.revert()
        self.assertFalse(app.history.can_undo())
        self.assertEqual(app.edit_menu.entrycget(0, 'state'), 'disabled')


if __name__ == '__main__':
    unittest.main()
