"""
tests/test_delete.py — deleting kits, INSTs and samples (mps10_delete) and
the library's right-click Delete.
"""
import hashlib
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_delete as MD           # noqa: E402
import mps10_usage as UG            # noqa: E402
from mps10_bank import Bank         # noqa: E402
from test_side_panels import Case, GuiCase   # noqa: E402


def _md5(p):
    return hashlib.md5(open(p, 'rb').read()).hexdigest()


def _blocks(bank):
    return sorted(sn for _o, sn in MD._block_offsets(bank) if sn)


class TestTemplates(unittest.TestCase):
    def test_empty_records_match_device(self):
        s = MD.empty_record('sample', 33)
        self.assertEqual(F.get_field(s, 0, 'name'), 'Sample 9249')
        self.assertEqual(s[43], 0xFF)
        i = MD.empty_record('instrument', 4)
        self.assertEqual(F.get_field(i, 0, 'name'), 'Instrument 3004')
        self.assertEqual(i[29], 0xFF)
        k = MD.empty_record('kit', 7)
        self.assertEqual(F.get_field(k, 0, 'name'), 'Init Kit')
        self.assertEqual(k[26], 0)          # user kits are always valid
        o = 640
        self.assertTrue(all(F.get_field(k, o + 16 * p, 'u16') == 0
                            for p in range(15)))


class TestDeleteKitInst(Case):
    def test_delete_kit(self):
        b = self.bank
        MD.delete_kit(b, 0)
        self.assertEqual(F.read_name(b.buf['kit'], 'kit', 0), 'Init Kit')
        self.assertTrue(F.is_valid(b.buf['kit'], 'kit', 0))
        self.assertEqual(MD.pads_using_inst(b, F.INST_USER_BASE + self.snare),
                         [])
        self.assertTrue(b.is_dirty('kit'))

    def test_delete_inst_switches_pads_off(self):
        b = self.bank
        pads = MD.delete_inst(b, self.snare)
        self.assertEqual(pads, [(0, 0)])
        self.assertFalse(F.is_valid(b.buf['instrument'], 'instrument',
                                    self.snare))
        self.assertEqual(F.read_name(b.buf['instrument'], 'instrument',
                                     self.snare),
                         'Instrument %d' % (F.INST_USER_BASE + self.snare))
        self.assertEqual(F.get_field(b.buf['kit'],
                                     F.record_offset('kit', 0) + 640, 'u16'),
                         0)
        self.assertTrue(b.is_dirty('kit') and b.is_dirty('instrument'))
        b.save_all()
        b2 = Bank(self.dir, backup_on_load=False)
        self.assertNotIn(self.snare, b2.valid_indices('instrument'))


class TestDeleteSample(Case):
    def test_delete_used_sample_renumbers(self):
        b = self.bank
        valid = b.valid_indices('sample')
        u = UG.Usage(b)
        si = min(u.sample_users)              # a sample an INST plays
        later = [i for i in valid if i > si]
        self.assertTrue(later)
        names = {i: F.read_name(b.buf['sample'], 'sample', i) for i in later}
        sums = {i: _md5(b.wav_path_for_sample(i)) for i in later}
        gone = _md5(b.wav_path_for_sample(si))
        before = _blocks(b)
        n_used = before.count(F.SAMPLE_USER_BASE + si)
        self.assertGreater(n_used, 0)
        res = MD.delete_sample(b, si)
        self.assertEqual(res['cleared'], n_used)
        self.assertEqual(res['moved'], len(later))
        self.assertFalse(b.dirty)             # saved right away
        # reload from disk: contiguous, records and WAVs moved together
        b2 = Bank(self.dir, backup_on_load=False)
        v2 = b2.valid_indices('sample')
        self.assertEqual(v2, list(range(len(valid) - 1)))
        top = valid[-1]
        self.assertEqual(F.read_name(b2.buf['sample'], 'sample', top),
                         'Sample %d' % (F.SAMPLE_USER_BASE + top))
        sdir = os.path.join(self.dir, 'SAMPLE')
        self.assertFalse(os.path.exists(os.path.join(sdir, '%04d.WAV' % top)))
        for i in later:
            self.assertEqual(F.read_name(b2.buf['sample'], 'sample', i - 1),
                             names[i])
            self.assertEqual(b2.wav_for_sample(i - 1), '%04d.WAV' % (i - 1))
            self.assertEqual(_md5(os.path.join(sdir, '%04d.WAV' % (i - 1))),
                             sums[i])
        # INST blocks: deleted -> 0, later ones shifted down by one
        want = sorted(sn - 1 if sn > F.SAMPLE_USER_BASE + si else sn
                      for sn in before if sn != F.SAMPLE_USER_BASE + si)
        self.assertEqual(_blocks(b2), want)
        # the WAV and a .dat snapshot are kept
        self.assertTrue(os.path.exists(res['wav']))
        self.assertEqual(_md5(res['wav']), gone)
        self.assertTrue(res['backup'] and os.path.isdir(res['backup']))
        self.assertEqual(b2.bad_checksums(), [])

    def test_delete_last_sample(self):
        b = self.bank
        top = b.valid_indices('sample')[-1]
        res = MD.delete_sample(b, top)
        self.assertEqual(res['moved'], 0)
        self.assertNotIn(top, Bank(self.dir, backup_on_load=False)
                         .valid_indices('sample'))

    def test_refuses_empty_or_blocked(self):
        b = self.bank
        free = F.find_free_slot(b.buf['sample'], 'sample')
        self.assertRaises(ValueError, MD.delete_sample, b, free)
        # an unrelated file sitting where a sample must move to
        top = b.valid_indices('sample')[-1]
        sdir = os.path.join(self.dir, 'SAMPLE')
        os.rename(os.path.join(sdir, '%04d.WAV' % (top - 1)),
                  os.path.join(sdir, 'moved.WAV'))
        b.build_wav_map()
        open(os.path.join(sdir, '%04d.WAV' % (top - 1)), 'wb').write(b'x')
        _m, _w, problems = MD.sample_delete_plan(b, 0)
        self.assertTrue(problems)


class TestGuiDelete(GuiCase):
    def test_menu_and_delete_items(self):
        app, lib = self.app, self.app.library
        # right-click menu builds and offers Delete
        lb = lib.insts.lb
        lb.update()
        bbox = lb.bbox(0)

        class E(object):
            y = bbox[1] + 2
            x_root = y_root = 0
        orig = G.tk.Menu.tk_popup
        G.tk.Menu.tk_popup = lambda *a, **k: None
        try:
            lib._menu(E(), 'inst')
        finally:
            G.tk.Menu.tk_popup = orig
        labels = [lib._ctx.entrycget(i, 'label')
                  for i in range(lib._ctx.index('end') + 1)
                  if lib._ctx.type(i) == 'command']
        self.assertTrue(any(l.startswith('Delete INST') for l in labels))
        # delete INST: pad goes off, list drops it
        self.assertTrue(app.delete_item('inst', self.snare, ask=False))
        self.assertNotIn(self.snare, [r for r, _l in lib.insts.items])
        self.assertEqual(app.pad_inst_number(0), 0)
        # delete a sample: saved, list shorter
        n = len(lib.samples.items)
        app.sample_idx = 1
        self.assertTrue(app.delete_item('sample', 0, ask=False))
        self.assertEqual(len(lib.samples.items), n - 1)
        self.assertEqual(app.sample_idx, 0)
        self.assertFalse(app.bank.dirty)
        # reset a kit
        self.assertTrue(app.delete_item('kit', 1, ask=False))
        self.assertIn('Init Kit', lib.kits.lb.get(1))


try:
    import mps10_gui as G           # noqa: E402
except Exception:                   # pragma: no cover
    G = None

if __name__ == '__main__':
    unittest.main()
