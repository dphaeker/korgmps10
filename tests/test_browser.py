"""
tests/test_browser.py — the Library view: what it lists (mps10_browse) and
the view itself (gui/browser.py): linked lists, search, editing, dragging.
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

import mps10_browse as BR           # noqa: E402
import mps10_format as F            # noqa: E402
import mps10_import as MI           # noqa: E402
import mps10_settings as S          # noqa: E402
from mps10_bank import Bank         # noqa: E402
from mps10_usage import Usage       # noqa: E402
import helpers                      # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False


class TestNames(unittest.TestCase):
    def test_drum_types(self):
        for name, want in (
                ('JR_SDD3_KICK_V1_d', 'kick'), ('IR_SDD3_BASS', 'kick'),
                ('SLD SNARE', 'snare'), ('SD01-14"x5.5"', 'snare'),
                ('SLD_FLAM_V3', 'snare'), ('Cross Stick', 'snare'),
                ('2TOM', 'tom'), ('SLD_HI_TOM_V10', 'tom'),
                ('JR_SDD3_HH', 'hat'), ('SLD_CLOSED_HAT_V2', 'hat'),
                ('SLD HI HAT LOUD OPEN', 'hat'), ('SLD_RIDE_BELL_V1',
                                                  'cymbal'),
                ('JR_SDD3_FAVE_CR_V4', 'cymbal'), ('Cowbell', 'perc'),
                ('PureChimesCheapTrick', 'perc'), ('Clap-Tropical 2', 'perc'),
                ('Intro_96_BPM', 'loop'), ('SLD_ROOM_TONE', 'other')):
            self.assertEqual(BR.drum_type(name), want, name)

    def test_family(self):
        self.assertEqual(BR.family('SLD_KICK_V7_b'), ('SLD_KICK', 7, 'b'))
        self.assertEqual(BR.family('OPEN_HH_3'), ('OPEN_HH', 3, ''))
        self.assertEqual(BR.family('CRASH_A_V1'), ('CRASH_A', 1, ''))
        self.assertEqual(BR.family('ROOM_TONE'), ('ROOM_TONE', None, ''))

    def test_text(self):
        self.assertEqual(BR.runs([1, 3, 5, 4]), '1, 3-5')
        self.assertEqual([BR.size_text(n) for n in (0, 20, 51200, 4100000,
                                                    160e6)],
                         ['0 KB', '1 KB', '51 KB', '4.1 MB', '160 MB'])


class Case(unittest.TestCase):
    """Two kits: 1 plays the snare (12 layers, split over both oscillators)
    and a built-in sound, 2 plays the snare and the hat. The crash is on no
    kit."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_browser_')
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        bank = Bank(self.dir, backup_on_load=False)
        n = [4000]

        def plan(name, count):
            paths = []
            for i in range(count):
                n[0] += 1
                p = os.path.join(self.tmp, '%s_V%d.wav' % (
                    name.replace(' ', '_'), i + 1))
                helpers.make_wav(p, frames=n[0])
                paths.append(p)
            return MI.apply_plan(bank, MI.InstPlan(name, paths))
        self.snare = plan('My Snare', 12)
        self.hat = plan('My Hat', 3)
        self.crash = plan('My Crash', 2)
        kb = bank.buf['kit']
        for k, name, pads in ((0, 'First', {0: self.snare}),
                              (1, 'Second', {0: self.snare, 9: self.hat})):
            kb[F.record_offset('kit', k) + 26] = 0
            F.set_field(kb, F.record_offset('kit', k), 'name', name, 24)
            for p, ii in pads.items():
                self.put(kb, k, p, F.INST_USER_BASE + ii)
        self.put(kb, 0, 2, 12)
        for k in ('kit', 'instrument', 'sample'):
            bank.mark_dirty(k)
        bank.save_all()
        self.bank = Bank(self.dir, backup_on_load=False)

    @staticmethod
    def put(kb, k, p, num):
        o = F.record_offset('kit', k) + 640 + 16 * p
        F.set_field(kb, o, 'u16', num)
        kb[o + 4] = 100

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestModel(Case):
    def setUp(self):
        Case.setUp(self)
        self.br = BR.Browse(self.bank, Usage(self.bank))

    def test_zones_join_both_oscillators(self):
        z = self.br.inst(self.snare).zones
        self.assertEqual(len(z), 12)
        self.assertEqual((z[0].hi, z[-1].lo), (127, 1))
        for a, b in zip(z, z[1:]):              # no gap, no overlap
            self.assertEqual(a.lo, b.hi + 1)
        names = [self.br.sample(s).name for s in
                 self.br.inst(self.snare).samples]
        self.assertTrue(names[0].endswith('V12'), names)
        self.assertTrue(names[-1].endswith('V1'), names)

    def test_move_a_velocity_edge(self):
        buf = self.bank.buf['instrument']
        for ii in (self.snare, self.hat):
            n = len(BR.zones(buf, ii))
            for i in range(n):
                zs = BR.zones(buf, ii)
                lo, hi = BR.zone_limits(zs, zs[i])
                want = [(z.lo, z.hi) for z in zs]
                for v in (lo, hi, (lo + hi) // 2):
                    if lo == hi:
                        continue            # the softest starts at 1
                    zs = BR.zones(buf, ii)
                    self.assertTrue(BR.set_zone_lo(buf, ii, zs, zs[i], v))
                    want[i] = (v, want[i][1])
                    want[i + 1] = (want[i + 1][0], v - 1)
                    self.assertEqual([(z.lo, z.hi) for z in zs], want)
                    self.assertEqual([(z.lo, z.hi) for z in
                                      BR.zones(buf, ii)], want)

    def test_links(self):
        br = self.br
        self.assertEqual(br.insts_of_kit(1), [self.snare, self.hat])
        self.assertEqual(br.factory_of_kit(0), [12])
        si = br.inst(self.hat).samples[0]
        self.assertEqual(br.kits_of_sample(si), [1])
        self.assertEqual(len(br.samples_of_kit(1)), 15)
        self.assertTrue(br.used('sample', si))
        lone = br.inst(self.crash).samples[0]   # in an INST, but on no kit
        self.assertFalse(br.used('sample', lone))

    def test_match(self):
        br = self.br
        self.assertTrue(br.match('kit', 1, 'hat'))
        self.assertFalse(br.match('kit', 0, 'hat'))
        self.assertTrue(br.match('inst', self.hat, 'my hi-hats'))
        self.assertFalse(br.match('inst', self.hat, status='unused'))
        self.assertTrue(br.match('inst', self.crash, types={'cymbal'}))
        self.assertFalse(br.match('inst', self.crash, types={'kick'}))

    def test_problems(self):
        ib = self.bank.buf['instrument']
        o = F.record_offset('instrument', self.hat) + F.OSC1_BASE
        ib[o + 20 + 8 * 2] = 30                 # softest layer starts at 30
        os.remove(self.bank.wav_path_for_sample(
            self.br.inst(self.crash).samples[0]))
        self.put(self.bank.buf['kit'], 0, 5, F.INST_USER_BASE + 1500)
        br = BR.Browse(self.bank, Usage(self.bank))
        self.assertIn('below velocity 30', br.inst(self.hat).problems[0])
        self.assertIn('no WAV', br.inst(self.crash).problems[0])
        self.assertIn('deleted', br.kit(0).problems[0])
        self.assertEqual(br.inst(self.snare).problems, [])
        self.assertIn(('inst', self.hat), br.problems())

    def test_families(self):
        fam = {b: g for b, _t, g in self.br.families(self.br.sample_ids)}
        self.assertEqual(len(fam['My_Snare']), 12)
        takes = [self.br.sample(i).take for i in fam['My_Snare']]
        self.assertEqual(takes, sorted(takes))


class ViewCase(Case):
    layout = 'browser'

    def setUp(self):
        if not _TK:
            self.skipTest('tkinter unavailable')
        Case.setUp(self)
        self.saved = {}
        for p in (mock.patch.object(G.App, 'save_prefs',
                                    lambda a, u: self.saved.update(u)),
                  mock.patch.dict(S.load(), {'layout': self.layout})):
            p.start()
            self.addCleanup(p.stop)
        try:
            self.app = G.App(bank_path=self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.errors = []
        self.app.report_callback_exception = \
            lambda *a: self.errors.append(a[1])
        self.app.geometry('1200x760')
        self.played = []
        self.app.player = mock.Mock(
            available=True, playing=[],
            play=lambda path, *a, **k: self.played.append(path))
        self.app.player.is_looping.return_value = False
        self.app.player.poll.return_value = False
        self.app.update()
        self.v = self.app.browser

    def tearDown(self):
        try:
            self.app.destroy()
        except Exception:
            pass
        Case.tearDown(self)
        self.assertEqual(self.errors, [])

    def at(self, kind, key):
        """Screen-relative x, y of a row in its list."""
        l = self.v.lists[kind]
        l.see(key)
        self.app.update()
        i = l.index(key)
        return 60, int(l.tops[i] - l.canvas.canvasy(0) + l.rows[i]['h'] / 2)

    def click(self, kind, key, state=0):
        x, y = self.at(kind, key)
        c = self.v.lists[kind].canvas
        c.event_generate('<ButtonPress-1>', x=x, y=y, state=state)
        c.event_generate('<ButtonRelease-1>', x=x, y=y, state=state)
        self.app.update()

    def drag(self, kind, key, pad):
        x, y = self.at(kind, key)
        c, m = self.v.lists[kind].canvas, self.v.map
        x0, y0, x1, y1 = m.rect(pad)
        tx = int(m.winfo_rootx() - c.winfo_rootx() + (x0 + x1) / 2)
        ty = int(m.winfo_rooty() - c.winfo_rooty() + (y0 + y1) / 2)
        c.event_generate('<ButtonPress-1>', x=x, y=y)
        c.event_generate('<B1-Motion>', x=x + 20, y=y + 20)
        c.event_generate('<B1-Motion>', x=tx, y=ty)
        c.event_generate('<ButtonRelease-1>', x=tx, y=ty)
        self.app.update()

    def cell(self, canvas, label, nth=0):
        """A value on a canvas (a list's, the map or the card's grid)."""
        layer = canvas.v
        got = [c for c in layer.cells if c['how'] != 'action' and
               c['what'].label == label]
        return layer, got[nth]

    def value(self, canvas, label, text, nth=0, key='<Return>'):
        """Click a number and type another one."""
        layer, cell = self.cell(canvas, label, nth)
        self.press_at(layer, cell)
        layer.entry.focus_force()
        self.app.update()
        layer.entry.var.set(text)
        layer.entry.event_generate(key)
        self.app.update()

    def press_at(self, layer, cell, to=None):
        """Click a value, or drag it to fraction *to* of its width."""
        c = layer.c
        x0, y0, x1, y1 = cell['rect']
        x = int((x0 + x1) / 2 - c.canvasx(0))
        y = int((y0 + y1) / 2 - c.canvasy(0))
        c.event_generate('<ButtonPress-1>', x=x, y=y)
        if to is not None:
            x = int(round(x0 + (x1 - x0) * to - c.canvasx(0)))
            c.event_generate('<B1-Motion>', x=x, y=y)
            self.app.update()
        c.event_generate('<ButtonRelease-1>', x=x, y=y)
        self.app.update()

    def keys(self, kind):
        return self.v.lists[kind].items()


class TestView(ViewCase):
    def test_opens_on_the_kit(self):
        self.assertTrue(self.v.winfo_ismapped())
        self.assertFalse(self.app.unit.winfo_ismapped())
        self.assertEqual(self.v.focus, ('kit', 0))
        self.assertEqual(self.keys('inst'), [('inst', self.snare),
                                             ('finst', 12)])

    def test_lists_are_linked(self):
        v = self.v
        self.click('kit', ('kit', 1))
        self.assertEqual(self.app.kit_idx, 1)
        self.assertEqual(set(self.keys('inst')), {('inst', self.snare),
                                                  ('inst', self.hat)})
        self.assertEqual(self.played, [])
        self.click('inst', ('inst', self.hat))
        self.assertEqual(self.app.inst_idx, self.hat)
        self.assertEqual([k for _t, k in self.keys('sample')],
                         v.br.inst(self.hat).samples)
        self.assertEqual(v.lists['kit'].marks, {('kit', 1)})
        self.assertEqual(len(self.played), 1)       # a click plays it
        si = v.br.inst(self.hat).samples[1]
        self.click('sample', ('sample', si))
        self.assertEqual(self.app.sample_idx, si)
        self.assertEqual(v.lists['inst'].marks, {('inst', self.hat)})
        self.assertEqual(self.played[-1],
                         self.app.bank.wav_path_for_sample(si))
        self.assertIn('Second', v.trail.cget('text'))
        v.lists['sample'].canvas.focus_force()
        v.lists['sample'].canvas.event_generate('<Escape>')
        self.app.update()
        self.assertIsNone(v.focus)
        self.assertIn(('inst', self.crash), self.keys('inst'))

    def test_search_and_filters(self):
        v = self.v
        v.show_all()
        v.q.set('hat')
        v._search()
        self.assertEqual(self.keys('inst'), [('inst', self.hat)])
        self.assertEqual(self.keys('kit'), [('kit', 1)])
        v.q.set('')
        v.set_status('unused')
        self.assertIn(('inst', self.crash), self.keys('inst'))
        self.assertNotIn(('inst', self.snare), self.keys('inst'))
        v.set_status('all')
        v.toggle_type('snare')
        self.assertEqual(self.keys('inst'), [('inst', self.snare)])
        v.q.set('zzz')
        v._search()
        self.assertEqual(self.keys('inst'), [])
        v.show_all()
        for how in ('name', 'id', 'size'):
            v.set_sort('sample', how)
            self.assertEqual(len(self.keys('sample')), len(v.br.sample_ids))

    def test_rename_is_one_undo_step(self):
        v = self.v
        self.click('inst', ('inst', self.snare))
        v.name_entry.focus_force()
        v.name_entry.var.set('Fat Snare')
        v.name_entry.event_generate('<Return>')
        self.app.update()
        self.assertEqual(v.br.inst(self.snare).name, 'Fat Snare')
        self.assertTrue(v.save_chip.on)
        self.app.undo()
        self.app.update()
        self.assertEqual(v.br.inst(self.snare).name, 'My Snare')

    def test_typed_value_survives_a_click(self):
        v = self.v
        self.click('inst', ('inst', self.snare))
        v.name_entry.focus_force()
        self.app.update()
        v.name_entry.var.set('Typed')
        v.refresh()                         # e.g. the MPS-10 sent something
        self.app.update()
        self.assertEqual(v.name_entry.get(), 'Typed')
        self.click('kit', ('kit', 1))       # no Return pressed
        self.assertEqual(v.br.inst(self.snare).name, 'Typed')
        v.name_entry.focus_force()
        self.app.update()
        v.name_entry.var.set('Kit two')
        with mock.patch('gui.controllers.files.messagebox') as mb:
            mb.askokcancel.return_value = True
            self.app.save()
        self.assertEqual(F.read_name(Bank(self.dir, backup_on_load=False)
                                     .buf['kit'], 'kit', 1), 'Kit two')
        # a value that is no number is refused and put back
        self.click('inst', ('inst', self.snare))
        before = bytes(self.app.bank.buf['instrument'])
        self.value(v.grid, 'Level', 'loud')
        self.assertEqual(bytes(self.app.bank.buf['instrument']), before)

    def test_drag_onto_the_kit(self):
        v = self.v
        v.toggle_group({'key': ('inst', 'rest'), 'open': False})
        self.drag('inst', ('inst', self.crash), 6)
        self.assertEqual(self.app.pad_inst_number(6),
                         F.INST_USER_BASE + self.crash)
        # it is in the kit now, so it moved to the first group
        self.assertIn(self.crash, v.br.insts_of_kit(0))
        self.app.undo()
        self.app.update()
        self.assertEqual(self.app.pad_inst_number(6), 0)
        # swap two places
        m = v.map
        a, b = m.rect(0), m.rect(4)
        m.event_generate('<ButtonPress-1>', x=int(a[0]) + 20,
                         y=int(a[1]) + 10)
        self.app.update()
        m.event_generate('<B1-Motion>', x=int(b[0]) + 20, y=int(b[1]) + 10)
        m.event_generate('<ButtonRelease-1>', x=int(b[0]) + 20,
                         y=int(b[1]) + 10)
        self.app.update()
        self.assertEqual(self.app.pad_inst_number(4),
                         F.INST_USER_BASE + self.snare)

    def test_several_samples_make_an_instrument(self):
        v = self.v
        n = len(v.br.inst_ids)
        v.show_all()
        v.set_sort('sample', 'id')
        self.app.update()
        self.click('sample', ('sample', 0))
        self.click('sample', ('sample', 2), state=1)            # Shift
        self.assertEqual(len(v.lists['sample'].sel), 3)
        self.drag('sample', ('sample', 1), 8)
        self.assertEqual(len(v.br.inst_ids), n + 1)
        num = self.app.pad_inst_number(8)
        self.assertEqual(len(v.br.inst(num - F.INST_USER_BASE).samples), 3)

    def test_copy_paste_and_delete(self):
        v, app = self.v, self.app
        self.click('inst', ('inst', self.crash)) if ('inst', self.crash) in \
            self.keys('inst') else v.picked('inst', ('inst', self.crash),
                                            quiet=True, reveal=True)
        app.copy()
        self.assertEqual(app.clip['idx'], self.crash)
        n = len(v.br.inst_ids)
        app.paste()
        app.update()
        self.assertEqual(len(v.br.inst_ids), n + 1)
        self.assertEqual(v.focus[0], 'inst')        # follows to the copy
        v.picked('inst', ('inst', self.crash), quiet=True, reveal=True)
        with mock.patch('gui.controllers.files.messagebox.askyesno',
                        return_value=True):
            v.delete_picked()
        app.update()
        self.assertFalse(v.br.has('inst', self.crash))

    def test_keys_stay_in_the_view(self):
        """+ / - and arrows must not edit the hidden screen."""
        before = bytes(self.app.bank.buf['kit'])
        v = self.v
        v.lists['kit'].canvas.focus_force()
        for k in ('<plus>', '<minus>', '<Left>', '<o>'):
            v.lists['kit'].canvas.event_generate(k)
            self.app.update()
        self.app.focus_force()
        for k in ('<plus>', '<Right>', '<o>', '<Next>'):
            self.app.event_generate(k)
        self.app.update()
        self.assertEqual(bytes(self.app.bank.buf['kit']), before)
        v.lists['kit'].canvas.focus_force()
        v.lists['kit'].canvas.event_generate('<Down>')
        self.app.update()
        self.assertEqual(self.app.kit_idx, 1)
        # through a sample that sits in several layers
        v.picked('inst', ('inst', self.snare), quiet=True)
        l = v.lists['sample']
        l.canvas.focus_force()
        for _ in range(3):
            l.canvas.event_generate('<Down>')
        self.app.update()
        self.assertEqual(l.cursor, l.items()[2])

    def test_menus_build(self):
        with mock.patch.object(G.tk.Menu, 'tk_popup') as pop:
            for kind, key in (('kit', ('kit', 0)),
                              ('inst', ('inst', self.snare)),
                              ('sample', ('sample', 4))):
                self.v.picked(kind, key, quiet=True, reveal=True)
                self.v.menu([key], at=self.v)
            self.v._sort_menu('inst')
            m = self.v.map
            m._menu(mock.Mock(x=20, y=20, x_root=0, y_root=0))
            self.assertEqual(pop.call_count, 5)

    def test_full_editor_and_back(self):
        app, v = self.app, self.v
        v.open_full(('inst', self.hat))
        app.update()
        self.assertFalse(app.browsing)
        self.assertTrue(app.unit.winfo_ismapped())
        self.assertEqual((app.mode, app.inst_idx), ('inst', self.hat))
        app.set_layout('compact')
        app.set_layout('browser')
        app.update()
        self.assertTrue(v.winfo_ismapped())
        self.assertEqual(self.saved['layout'], 'browser')
        self.assertEqual(self.saved['editor_layout'], 'compact')
        app.toggle_browser()
        app.update()
        self.assertEqual((app.browsing, app.layout), (False, 'compact'))

    def test_no_bank_and_new_bank(self):
        self.app.bank = None
        self.app.render_lcd()
        self.app.update()
        self.assertEqual(self.keys('kit'), [])
        self.app.load_bank(self.dir)
        self.app.update()
        self.assertEqual(self.v.focus, ('kit', 0))


class TestQuickEdits(ViewCase):
    """Changing things right where they are shown."""

    def inst_byte(self, ii, off):
        return self.app.bank.buf['instrument'][
            F.record_offset('instrument', ii) + off]

    def place(self, p, off, k=0):
        return self.app.bank.buf['kit'][
            F.record_offset('kit', k) + 640 + 16 * p + off]

    def test_drag_a_level_in_the_list(self):
        v = self.v
        old = self.inst_byte(self.snare, 24)
        l = v.lists['inst']
        i = l.index(('inst', self.snare))
        rows = [r for r in l.rows if r['kind'] == 'item' and
                r['key'][0] == 'inst']
        layer, cell = self.cell(l, 'Level', rows.index(l.rows[i]))
        before = v.focus
        self.press_at(layer, cell, 0.25)
        self.assertAlmostEqual(self.inst_byte(self.snare, 24), 25, delta=2)
        self.assertEqual(v.focus, before)       # nothing was picked
        self.app.undo()
        self.app.update()
        self.assertEqual(self.inst_byte(self.snare, 24), old)

    def test_kit_level_and_kit_map(self):
        v = self.v
        self.value(v.lists['kit'], 'Level', '55')
        self.assertEqual(self.app.bank.buf['kit'][
            F.record_offset('kit', 0) + 24], 55)
        self.value(v.map, 'Pan', 'L5')
        self.assertEqual(self.place(0, 5), 256 - 5)
        self.played.clear()
        self.press_at(*self.cell(v.map, 'Level'), to=0.4)
        self.assertAlmostEqual(self.place(0, 4), 40, delta=3)
        self.assertTrue(self.played)            # you hear the new level
        self.assertNotEqual(self.app.pad_inst_number(0), 0)

    def test_tab_goes_on_to_the_next_number(self):
        v = self.v
        self.click('inst', ('inst', self.snare))
        self.value(v.grid, 'Level', '61', key='<Tab>')
        self.assertIsNotNone(v.grid.v.entry)
        v.grid.v.entry.var.set('-3')
        v.grid.v.entry.event_generate('<Return>')
        self.app.update()
        self.assertEqual(self.inst_byte(self.snare, 24), 61)
        self.assertEqual(self.inst_byte(self.snare, 25), 253)
        self.assertIsNone(v.grid.v.entry)

    def test_layer_values(self):
        v = self.v
        self.click('inst', ('inst', self.snare))
        l = v.lists['sample']
        self.assertEqual(len(v.br.inst(self.snare).zones), 12)
        self.value(l, 'From velocity', '120')
        zs = v.br.inst(self.snare).zones
        self.assertEqual((zs[0].lo, zs[1].hi), (120, 119))
        self.value(l, 'Level', '70', nth=1)
        z = zs[1]
        self.assertEqual(self.inst_byte(
            self.snare, F.OSC1_BASE + 84 + 16 * z.first + 4), 70)
        # picking the layer shows the same values on the card
        r = [r for r in l.rows if r.get('slot')][1]
        y = int(l.tops[l.rows.index(r)] + 20)
        l.canvas.event_generate('<ButtonPress-1>', x=30, y=y)
        l.canvas.event_generate('<ButtonRelease-1>', x=30, y=y)
        self.app.update()
        self.assertEqual(self.cell(v.grid, 'Level')[1]['what'].get(), 70)
        self.value(v.grid, 'Decay', '33')
        self.assertEqual(self.inst_byte(
            self.snare, F.OSC1_BASE + 84 + 16 * z.first + 9), 33)
        self.assertEqual(self.cell(v.grid, 'Decay')[1]['what'].get(), 33)

    def test_drag_a_velocity_edge(self):
        v = self.v
        v.show_all()
        self.click('inst', ('inst', self.hat))
        zs = v.br.inst(self.hat).zones
        was = zs[0].lo
        bar, w = v.bar, v.bar.winfo_width()
        x = int(round(w * (zs[0].lo - 1) / 127.0))
        bar.event_generate('<ButtonPress-1>', x=x, y=20)
        bar.event_generate('<B1-Motion>', x=int(w * 0.95), y=20)
        self.app.update()
        bar.event_generate('<ButtonRelease-1>', x=int(w * 0.95), y=20)
        self.app.update()
        now = v.br.inst(self.hat).zones
        self.assertAlmostEqual(now[0].lo, 121, delta=2)
        self.assertEqual(now[1].hi, now[0].lo - 1)
        self.assertEqual([z.samples for z in now], [z.samples for z in zs])
        self.app.undo()
        self.app.update()
        self.assertEqual(v.br.inst(self.hat).zones[0].lo, was)

    def test_several_at_once(self):
        v = self.v
        v.show_all()
        self.click('inst', ('inst', self.snare))
        self.click('inst', ('inst', self.crash), state=4)
        self.assertEqual(len(v.lists['inst'].sel), 2)
        self.value(v.grid, 'Level', '42')
        self.assertEqual([self.inst_byte(i, 24) for i in (
            self.snare, self.hat, self.crash)][::2], [42, 42])
        self.assertNotEqual(self.inst_byte(self.hat, 24), 42)
        self.value(v.grid, 'Transpose', '2')
        self.app.undo()
        self.app.update()
        self.assertEqual([self.inst_byte(i, 25) for i in (
            self.snare, self.crash)], [0, 0])

    def test_put_it_on_a_place(self):
        v = self.v
        v.show_all()
        self.click('inst', ('inst', self.crash))
        got = [c for c in v.grid.v.cells if c['how'] == 'action']
        self.assertEqual(len(got), 15)
        self.press_at(v.grid.v, got[5])
        self.assertEqual(self.app.pad_inst_number(5),
                         F.INST_USER_BASE + self.crash)
        self.value(v.grid, 'Level', '33', nth=1)    # now: its place's level
        self.assertEqual(self.place(5, 4), 33)

    def slots(self):
        return [r['slot'] for r in self.v.lists['sample'].rows
                if r.get('slot')]

    def sams(self, ii):
        return [z.samples for z in self.v.br.inst(ii).zones]

    def test_swap_remove_and_add_layers(self):
        v, app = self.v, self.app
        v.show_all()
        self.click('inst', ('inst', self.hat))
        a, b, c = [z[0] for z in self.sams(self.hat)]
        extra = v.br.inst(self.crash).samples[0]
        v.set_sample(self.slots()[1], F.SAMPLE_USER_BASE + extra)
        app.update()
        new = F.SAMPLE_USER_BASE + extra
        self.assertEqual(self.sams(self.hat), [[a], [new], [c]])
        v.remove_layer(self.slots()[1])
        app.update()
        self.assertEqual(self.sams(self.hat), [[a], [c]])
        lo = v.br.inst(self.hat).zones[0].lo
        v.add_layers(self.hat, [extra])
        app.update()
        self.assertEqual(self.sams(self.hat), [[a], [c], [new]])
        self.assertEqual(v.br.inst(self.hat).zones[0].lo, lo)
        with mock.patch('gui.browser.Chooser') as ch:
            v.add_take(self.slots()[0])
            ch.call_args[0][4](new)
        app.update()
        self.assertEqual(self.sams(self.hat), [[a, new], [c], [new]])
        for _ in range(4):
            app.undo()
        app.update()
        self.assertEqual(self.sams(self.hat), [[a], [b], [c]])

    def test_drop_samples_on_instruments_and_layers(self):
        v, app = self.v, self.app
        v.show_all()
        extra = v.br.inst(self.crash).samples[0]
        num = F.SAMPLE_USER_BASE + extra

        def spot(kind, i):
            l = v.lists[kind]
            c = l.canvas
            return c.winfo_rootx() + 40, int(
                c.winfo_rooty() + l.tops[i] - c.canvasy(0) + 15)
        self.click('inst', ('inst', self.hat))
        l = v.lists['inst']
        v.drop([('sample', extra)], *spot(
            'inst', l.index(('inst', self.hat))))
        app.update()
        self.assertEqual(self.sams(self.hat)[-1], [num])
        old = self.sams(self.hat)
        i = [n for n, r in enumerate(v.lists['sample'].rows)
             if r.get('slot')]
        v.show_target([('sample', extra)], *spot('sample', i[0]))
        self.assertIs(v.lists['sample'].over, v.lists['sample'].rows[i[0]])
        v.show_target(None, None, None)
        # one layer onto another: they trade places
        r = v.lists['sample'].rows[i[0]]
        v.picked('sample', r['key'], quiet=True, slot=r['slot'])
        app.update()
        v.drop([r['key']], *spot('sample', i[2]))
        app.update()
        self.assertEqual(self.sams(self.hat),
                         [old[2], old[1], old[0], old[3]])
        # a sample from elsewhere replaces
        v.drop([('sample', extra)], *spot('sample', i[1]))
        app.update()
        self.assertEqual(self.sams(self.hat)[1], [num])

    def test_add_to_a_split_instrument(self):
        v = self.v
        extra = v.br.inst(self.crash).samples[0]
        old = v.br.inst(self.snare).zones
        v.add_layers(self.snare, [extra])
        self.app.update()
        zs = v.br.inst(self.snare).zones
        self.assertEqual(len(zs), 13)
        self.assertEqual([(z.lo, z.hi) for z in zs[:11]],
                         [(z.lo, z.hi) for z in old[:11]])
        self.assertEqual(zs[-1].samples, [F.SAMPLE_USER_BASE + extra])
        self.assertEqual(zs[-1].lo, 1)
        v.add_layers(self.snare, [extra] * 5)       # does not fit: nothing
        self.app.update()
        self.assertEqual(len(v.br.inst(self.snare).zones), 13)

    def test_waveform_start(self):
        v = self.v
        si = v.br.inst(self.hat).samples[0]
        b = self.app.bank.buf['sample']
        o = F.record_offset('sample', si)
        end = F.get_field(b, o + 28, 'u32')
        self.assertGreater(end, 1000)
        v.picked('sample', ('sample', si), quiet=True)
        self.app.update()
        w = v.bar.winfo_width()
        v.bar.event_generate('<ButtonPress-1>', x=1, y=30)
        v.bar.event_generate('<B1-Motion>', x=w // 2, y=30)
        v.bar.event_generate('<ButtonRelease-1>', x=w // 2, y=30)
        self.app.update()
        self.assertAlmostEqual(F.get_field(self.app.bank.buf['sample'],
                                           o + 24, 'u32'), end / 2,
                               delta=end / 50)
        self.app.undo()
        self.app.update()
        self.assertEqual(F.get_field(self.app.bank.buf['sample'], o + 24,
                                     'u32'), 0)


class TestOtherLayouts(ViewCase):
    layout = 'panel'

    def test_starts_in_the_panel(self):
        self.assertFalse(self.app.browsing)
        self.assertTrue(self.app.unit.winfo_ismapped())
        self.app.set_layout('browser')
        self.app.update()
        self.assertEqual(self.v.focus, ('kit', 0))


if __name__ == '__main__':
    unittest.main()
