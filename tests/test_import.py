"""
tests/test_import.py — building INSTs and kits from WAV files (mps10_import).

Works on a synthetic bank and a synthetic drum-library tree in a temp dir.
The GUI dialogs are exercised at the end when tkinter and a display exist.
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
from mps10_bank import Bank         # noqa: E402
import helpers                      # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover - no tkinter here
    G = None
    _TK = False


def _tree(root):
    """A small library shaped like the Jake Reed packs: velocity folders
    with round robins, a numbered leaf folder and a loop folder."""
    def wav(rel, frames=500):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        helpers.make_wav(p, frames=frames)
        return p
    for v in range(1, 12):                       # 11 velocities x 3 RR
        for rr in 'abc':
            wav('ONE SHOTS/LIB KICK/LIB KICK V%d/LIB_KICK_V%d_%s.wav'
                % (v, v, rr), 400 + v * 10 + ord(rr))
    for v in range(1, 3):
        for rr in 'abcd':
            wav('ONE SHOTS/LIB SNARE/LIB SNARE V%d/LIB_SNARE_V%d_%s.wav'
                % (v, v, rr), 600 + v * 10 + ord(rr))
    for n in range(1, 5):
        wav('ONE SHOTS/LIB CRASH/LIB_CRASH_%d.wav' % n, 700 + n)
    for v in range(1, 3):
        wav('ONE SHOTS/LIB HIHAT/LIB HIHAT CLOSED/LIB HIHAT CLOSED V%d/'
            'LIB_HH_CL_V%d_a.wav' % (v, v), 800 + v)
    wav('LOOPS/GROOVE/LIB_GROOVE_1_90_BPM.wav', 900)
    wav('LOOPS/GROOVE/LIB_GROOVE_2_100_BPM.wav', 901)
    return root


class TestNames(unittest.TestCase):
    def test_short_name_keeps_the_telling_parts(self):
        self.assertEqual(MI.short_name('SDD 2 HIHAT A FOOT SPLASH'),
                         'SDD2 HIHAT A FOOT SPLASH')
        n = MI.short_name('JR_SDD2_HAT_A_HALF_OPEN_V1_a')
        self.assertLessEqual(len(n), 24)
        self.assertTrue(n.startswith('JR_') and n.endswith('_V1_a'), n)
        self.assertEqual(MI.short_name('KICK_V1_a'), 'KICK_V1_a')
        self.assertEqual(len(MI.short_name('X' * 40)), 24)

    def test_velocity_bottoms_match_device_insts(self):
        self.assertEqual(MI.velocity_bottoms(8),
                         [1, 17, 33, 49, 65, 81, 97, 113])
        self.assertEqual(MI.velocity_bottoms(1), [1])

    def test_velocity_of(self):
        self.assertEqual(MI.velocity_of('/x/KICK V3/KICK_V3_a.wav'), 3)
        self.assertEqual(MI.velocity_of('/x/KICK/KICK_V10_b.wav'), 10)
        self.assertIsNone(MI.velocity_of('/x/CRASH/CRASH_2.wav'))


class TestGrouping(unittest.TestCase):
    def test_velocity_and_round_robin(self):
        paths = ['/k/K_V%d_%s.wav' % (v, r) for v in (1, 2) for r in 'ab']
        g = MI.group_files(paths)
        self.assertEqual([[os.path.basename(p) for p in x] for x in g],
                         [['K_V1_a.wav', 'K_V1_b.wav'],
                          ['K_V2_a.wav', 'K_V2_b.wav']])

    def test_untagged_files(self):
        nums = ['/c/C_%d.wav' % n for n in range(1, 4)]
        self.assertEqual(len(MI.group_files(nums)), 3)          # 3 layers
        self.assertEqual(len(MI.group_files(nums, 'roundrobin')), 1)
        rr = ['/c/C_a.wav', '/c/C_b.wav']
        self.assertEqual(len(MI.group_files(rr)), 1)            # 1 layer, 2 RR

    def test_fit_osc_uses_spare_blocks_for_round_robins(self):
        groups = [['v%d%s' % (v, r) for r in 'abcd'] for v in range(3)]
        layers = MI.fit_osc(groups)
        self.assertEqual(sum(len(l) for l in layers), 8)
        self.assertEqual([len(l) for l in layers], [2, 3, 3])
        many = [['v%d' % v] for v in range(11)]
        layers = MI.fit_osc(many)
        self.assertEqual(len(layers), 8)
        self.assertEqual(layers[0], ['v0'])
        self.assertEqual(layers[-1], ['v10'])

    def test_plan_osc2_split(self):
        paths = ['/k/K_V%d.wav' % v for v in range(1, 17)]
        p = MI.InstPlan('K', paths, use_osc2=True)
        self.assertTrue(p.osc2)
        self.assertEqual((len(p.soft), len(p.loud)), (8, 8))
        self.assertEqual(p.split, 65)
        self.assertEqual(len(p.used), 16)
        p1 = MI.InstPlan('K', paths, use_osc2=False)
        self.assertFalse(p1.osc2)
        self.assertEqual(len(p1.used), 8)
        lines = MI.plan_lines(p)
        self.assertTrue(lines[0].startswith('OSC1 vel 121-127'), lines[0])
        self.assertIn('OSC2 vel   1-  8', lines[-1])


class BankCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_import_')
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        self.lib = _tree(os.path.join(self.tmp, 'lib'))
        self.bank = Bank(self.dir, backup_on_load=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestScanAndApply(BankCase):
    def test_scan_folder(self):
        plans = {p.name: p for p in MI.scan_folder(self.lib)}
        self.assertEqual(sorted(plans), sorted([
            'LIB KICK', 'LIB SNARE', 'LIB CRASH', 'LIB HIHAT CLOSED',
            'LIB_GROOVE_1_90_BPM', 'LIB_GROOVE_2_100_BPM']))
        self.assertEqual(len(plans['LIB KICK'].used), 16)
        self.assertTrue(plans['LIB KICK'].osc2)
        self.assertEqual(len(plans['LIB CRASH'].loud), 4)
        self.assertTrue(plans['LIB_GROOVE_1_90_BPM'].loop)
        self.assertFalse(plans['LIB_GROOVE_1_90_BPM'].include)
        self.assertTrue(plans['LIB SNARE'].include)

    def test_new_instrument_record_has_device_defaults(self):
        idx = self.bank.new_instrument('BLANK')
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', idx) + F.OSC1_BASE
        self.assertEqual(list(buf[b + 5:b + 8]), [1, 127, 127])
        self.assertEqual(list(buf[b + 8:b + 11]), [1, 100, 100])
        self.assertEqual(buf[b + 20], 1)                 # layer 1 bottom
        self.assertEqual(buf[b + 84 + 4], 100)           # block A level

    def test_apply_plan_writes_samples_and_layers(self):
        plan = [p for p in MI.scan_folder(self.lib) if p.name == 'LIB SNARE'][0]
        cat = MI.ensure_category(self.bank, 'instcategory', 'LIB')
        self.assertEqual(MI.ensure_category(self.bank, 'instcategory', 'lib'),
                         cat)
        idx = MI.apply_plan(self.bank, plan, cat, 0x80, {}, [])
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', idx)
        self.assertEqual(F.read_name(buf, 'instrument', idx), 'LIB SNARE')
        self.assertEqual(buf[o + 28], cat)
        b = o + F.OSC1_BASE
        # 2 velocities x 4 RR: loudest (V2) first
        self.assertEqual((buf[b + 20], buf[b + 21]), (65, 3))
        self.assertEqual((buf[b + 28], buf[b + 29]), (1, 3))
        nums = [F.get_field(buf, b + 84 + 16 * k, 'u16') for k in range(8)]
        self.assertTrue(all(n >= F.SAMPLE_USER_BASE for n in nums))
        sbuf = self.bank.buf['sample']
        first = nums[0] - F.SAMPLE_USER_BASE
        self.assertEqual(F.read_name(sbuf, 'sample', first), 'LIB_SNARE_V2_a')
        # WAV number == sample index, copied into SAMPLE/
        self.assertTrue(os.path.exists(os.path.join(
            self.dir, 'SAMPLE', '%04d.WAV' % first)))
        self.assertEqual(len(self.bank.new_wavs), 8)
        # importing again reuses the identical samples
        MI.apply_plan(self.bank, plan, cat, 0x80, {}, [])
        self.assertEqual(len(self.bank.new_wavs), 8)

    def test_osc2_split_values(self):
        plan = [p for p in MI.scan_folder(self.lib) if p.name == 'LIB KICK'][0]
        idx = MI.apply_plan(self.bank, plan)
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', idx)
        s = plan.split
        self.assertEqual(buf[o + 27], 1)                 # OSC2 on
        b1, b2 = o + F.OSC1_BASE, o + F.OSC2_BASE
        self.assertEqual(list(buf[b1 + 5:b1 + 11]), [1, s - 1, s, 0, 0, 100])
        self.assertEqual(list(buf[b2 + 5:b2 + 11]), [1, s - 1, s, 1, 100, 0])

    def test_loop_plan_is_repeat(self):
        plan = [p for p in MI.scan_folder(self.lib) if p.loop][0]
        idx = MI.apply_plan(self.bank, plan)
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', idx) + F.OSC1_BASE
        self.assertEqual((buf[b], buf[b + 1]), (1, 2))

    def test_make_kits_lays_out_drums(self):
        made = []
        for p in MI.scan_folder(self.lib):
            if p.include:
                made.append((MI.apply_plan(self.bank, p), p.source))
        ids = {src: i for i, src in made}
        kits = MI.make_kits(self.bank, made, 'LIB KIT')
        self.assertEqual(len(kits), 1)
        k = kits[0]
        self.assertNotEqual(k, 0)                         # kit 0 is in use
        kb = self.bank.buf['kit']
        o = F.record_offset('kit', k)
        self.assertEqual(F.read_name(kb, 'kit', k), 'LIB KIT')

        def pad(p):
            return F.get_field(kb, o + 640 + 16 * p, 'u16') - F.INST_USER_BASE
        self.assertEqual(pad(0), ids['LIB SNARE'])
        self.assertEqual(pad(2), ids['LIB KICK'])
        self.assertEqual(pad(10), -F.INST_USER_BASE)      # A-D stay empty
        self.assertEqual(pad(6), ids['LIB CRASH'])
        self.assertEqual(pad(9), ids['LIB HIHAT CLOSED'])

    def test_many_insts_make_more_kits(self):
        insts = [(i, 'THING %d' % i) for i in range(20)]
        pads, left = MI.layout_kit(insts)
        self.assertEqual(len(pads), 15)
        self.assertEqual(len(left), 5)
        # pads 1-10 fill before the triggers and pedal
        pads, left = MI.layout_kit(insts[:10])
        self.assertEqual(sorted(pads), list(range(10)))

    def test_hihat_choke_groups(self):
        self.assertEqual(MI.hat_group('SDD 2 HIHAT A OPEN'), 'A')
        self.assertEqual(MI.hat_group('HH B Closed'), 'B')
        self.assertEqual(MI.hat_group('HH Open'), '')
        self.assertIsNone(MI.hat_group('SDD 2 KICK'))
        self.assertEqual(MI.choke_modes({0: 'HH Closed', 1: 'HH Open',
                                         3: 'HH B Closed', 4: 'HH B Open',
                                         5: 'KICK', 6: 'HAT C'}),
                         {0: 1, 1: 1, 3: 2, 4: 2})
        hats = [(MI.apply_plan(self.bank, MI.InstPlan(n, [p])), n)
                for n, p in (('HIHAT A OPEN', self._one()),
                             ('HIHAT A CLOSED', self._one()))]
        k = MI.make_kits(self.bank, hats, 'HATS')[0]
        kb = self.bank.buf['kit']
        o = F.record_offset('kit', k) + 640
        modes = [kb[o + 16 * p + 9] for p in range(15)]
        self.assertEqual(modes.count(1), 2)                # Exclusive1

    def _one(self):
        return sorted(os.path.join(dp, f) for dp, _d, fs in
                      os.walk(self.lib) for f in fs)[0]

    def test_discard_new_wavs_on_revert(self):
        plan = [p for p in MI.scan_folder(self.lib) if p.name == 'LIB CRASH'][0]
        MI.apply_plan(self.bank, plan)
        copied = list(self.bank.new_wavs)
        self.assertTrue(copied and all(os.path.exists(p) for p in copied))
        self.assertEqual(self.bank.discard_new_wavs(), len(copied))
        self.assertFalse(any(os.path.exists(p) for p in copied))
        # the bank's own WAVs are untouched
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'SAMPLE',
                                                    '0000.WAV')))

    def test_save_copy_is_a_complete_bank(self):
        plan = [p for p in MI.scan_folder(self.lib) if p.name == 'LIB CRASH'][0]
        MI.apply_plan(self.bank, plan)
        dest = os.path.join(self.tmp, 'copy')
        self.bank.save_copy(dest)
        self.assertTrue(os.path.exists(os.path.join(dest,
                                                    'user_instrument.dat')))
        for p in self.bank.new_wavs + [os.path.join(self.dir, 'SAMPLE',
                                                    '0000.WAV')]:
            self.assertTrue(os.path.exists(os.path.join(
                dest, 'SAMPLE', os.path.basename(p))), p)


class TestImportDialogs(BankCase):
    def setUp(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        BankCase.setUp(self)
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
        BankCase.tearDown(self)

    def test_quick_inst_dialog(self):
        app = self.app
        files = sorted(os.path.join(dp, f) for dp, _d, fs in
                       os.walk(os.path.join(self.lib, 'ONE SHOTS', 'LIB SNARE'))
                       for f in fs)
        app.pad_idx = 3
        dlg = app.new_inst_from_wavs(files)
        app.update()
        self.assertEqual(dlg.name.get(), 'LIB SNARE')
        self.assertIn('8 of 8 files', dlg.status.cget('text'))
        dlg.mode.set('velocity')
        dlg.refresh()
        lines = dlg.text.get('1.0', 'end').strip().splitlines()
        self.assertEqual(len(lines), 8)                  # 8 velocity layers
        self.assertIn('vel   1- 16', lines[-1])
        dlg.mode.set('auto')
        with mock.patch.object(G.messagebox, 'showwarning') as warn:
            dlg.create()
        self.assertTrue(warn.called)             # test WAVs are 8 kHz mono
        app.update()
        idx = app.inst_idx
        buf = app.bank.buf['instrument']
        self.assertEqual(F.read_name(buf, 'instrument', idx), 'LIB SNARE')
        self.assertEqual(app.mode, 'inst')
        kb = app.bank.buf['kit']
        self.assertEqual(F.get_field(kb, F.record_offset('kit', app.kit_idx)
                                     + 640 + 16 * 3, 'u16'),
                         F.INST_USER_BASE + idx)

    def test_batch_import_dialog_and_revert(self):
        app = self.app
        dlg = app.import_folder(self.lib)
        app.update()
        self.assertEqual(len(dlg.rows), 6)
        self.assertEqual(len(dlg.chosen()), 4)            # loops unticked
        snare = [r for r in dlg.rows if r['plan'].name == 'LIB SNARE'][0]
        self.assertEqual(snare['pad'].cget('text'), '1')
        snare['name'].set('MY SNARE')
        with mock.patch.object(G.messagebox, 'showinfo') as info, \
                mock.patch.object(G.messagebox, 'showwarning') as warn:
            dlg.run()
        app.update()
        self.assertTrue(info.called or warn.called)
        self.assertEqual(app.mode, 'kit')
        ib = app.bank.buf['instrument']
        names = [F.read_name(ib, 'instrument', i)
                 for i in app.bank.valid_indices('instrument')]
        self.assertIn('MY SNARE', names)
        copied = list(app.bank.new_wavs)
        self.assertTrue(copied)
        with mock.patch.object(G.messagebox, 'askyesno', return_value=True):
            app.revert()
        self.assertFalse(any(os.path.exists(p) for p in copied))
        self.assertFalse(app.bank.dirty)


if __name__ == '__main__':
    unittest.main()
