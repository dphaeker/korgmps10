"""tests/test_factory.py — factory (preset) samples and INSTs: reading their
names from a (fake) MPS-10, the library's FACTORY tab, using them in INSTs
and pads, and hearing them on the device."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_factory as FAC         # noqa: E402
import mps10_format as F            # noqa: E402
import mps10_midi as MIDI           # noqa: E402
from mps10_bank import Bank         # noqa: E402
import helpers                      # noqa: E402


def sample_rec(name, cat=3, frames=48000, valid=True):
    r = bytearray(64)
    r[:len(name)] = name.encode()
    end = frames - 1
    r[28:32] = bytes([end & 0xFF, (end >> 8) & 0xFF, (end >> 16) & 0xFF, 0])
    r[40:42] = bytes([12000 & 0xFF, 12000 >> 8])
    r[42] = cat
    r[43] = 0 if valid else 0xFF
    return bytes(r)


def inst_rec(name, cat=1, samples=(), valid=True):
    r = bytearray(544)
    r[:len(name)] = name.encode()
    r[28] = cat
    r[29] = 0 if valid else 0xFF
    for b, sn in enumerate(samples):
        o = 32 + 84 + 16 * b
        r[o:o + 2] = bytes([sn & 0xFF, sn >> 8])
    return bytes(r)


def cat_rec(name, valid=True):
    r = bytearray(26)
    r[:len(name)] = name.encode()
    r[24] = 0 if valid else 0xFF
    return bytes(r)


# what the fake device holds
SAMPLES = {5: ('BD-Vintage', 3), 6: ('SD-Tight', 4), 0x2001: ('Clap 1', 4)}
INSTS = {2: ('Kick Vintage', 1, (5,)), 7: ('Snare Tight', 2, (6, 0x2001))}
SCATS = {3: 'Kick', 4: 'Snare'}
ICATS = {1: 'BD', 2: 'SD'}


def answer(obj, t, g=9):
    if obj == FAC.O_SAMPLE:
        s = SAMPLES.get(t)
        rec = sample_rec(*s) if s else sample_rec('', valid=False)
    elif obj == FAC.O_INST:
        i = INSTS.get(t)
        rec = inst_rec(*i) if i else inst_rec('', valid=False)
    else:
        n = (SCATS if obj == FAC.O_SCAT else ICATS).get(t)
        rec = cat_rec(n) if n else cat_rec('', valid=False)
    return MIDI.dump(obj, t, rec, g)


SMALL = {FAC.O_SAMPLE: 0x2004, FAC.O_INST: 10, FAC.O_SCAT: 6, FAC.O_ICAT: 4}


class TestParse(unittest.TestCase):
    def test_records(self):
        s = FAC.parse_sample(sample_rec('BD-Vintage', 3, 24000))
        self.assertEqual((s['name'], s['cat'], s['frames'], s['bpm']),
                         ('BD-Vintage', 3, 24000, 120.0))
        self.assertIsNone(FAC.parse_sample(sample_rec('', valid=False)))
        i = FAC.parse_inst(inst_rec('Snare', 2, (6, 6, 9)))
        self.assertEqual((i['name'], i['cat'], i['samples']),
                         ('Snare', 2, [6, 9]))
        self.assertIsNone(FAC.parse_inst(inst_rec('', valid=False)))
        self.assertEqual(FAC.parse_cat(cat_rec('Kick')), 'Kick')


class TestReader(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_fac_')
        self.cat = FAC.Catalog(os.path.join(self.tmp, 'cat.json'))
        p = mock.patch.dict(FAC.COUNTS, SMALL)
        p.start()
        self.addCleanup(p.stop)

    def test_reads_everything_a_few_at_a_time(self):
        sent = []
        r = FAC.Reader(self.cat, 9)
        r.start(sent.append)
        self.assertEqual(len(sent), FAC.Reader.WINDOW)
        while sent:
            q = sent.pop(0)
            self.assertEqual(q[6], 0x72)
            r.feed(MIDI.parse(answer(q[7], (q[8] << 14) | (q[9] << 7) |
                                     q[10])))
        self.assertTrue(r.done)
        self.assertEqual(r.progress(), (r.total, r.total))
        c = self.cat
        self.assertEqual(c.sample_name(0x2001), 'Clap 1')
        self.assertEqual(c.inst_name(7), 'Snare Tight')
        self.assertEqual(c.cat_name('sample', 4), 'Snare')
        self.assertEqual(c.cat_name('inst', 0x81), 'User 001')
        self.assertEqual(c.sample_users(6), [7])
        self.assertEqual([x[2] for x in c.listing('sample')],
                         ['BD-Vintage', 'SD-Tight', 'Clap 1'])
        self.assertEqual(c.listing('inst', 'sd'), [(7, 'SD', 'Snare Tight')])
        c.save()
        again = FAC.Catalog.load(c.path)
        self.assertEqual(again.samples, c.samples)
        self.assertEqual(again.inst_cats, c.inst_cats)
        self.assertTrue(again.complete['samples'])

    def test_lost_requests_are_sent_again_then_skipped(self):
        now = [0.0]
        sent = []
        r = FAC.Reader(self.cat, 9, parts=(FAC.O_ICAT,),
                       clock=lambda: now[0])
        r.start(sent.append)
        first = list(sent)
        now[0] = 1.5
        r.tick()                                # resend all in flight
        self.assertEqual(sent[len(first):], first)
        now[0] = 3.0
        r.tick()
        now[0] = 4.5
        r.tick()                                # 3 tries: give up
        self.assertTrue(r.done)
        self.assertEqual(len(r.missed), SMALL[FAC.O_ICAT])

    def test_bank_labels_use_the_catalog(self):
        self.cat.samples[6] = {'name': 'SD-Tight', 'cat': 4}
        self.cat.insts[7] = {'name': 'Snare Tight', 'cat': 2}
        FAC.set_shared(self.cat)
        self.addCleanup(FAC.set_shared, FAC.Catalog(self.cat.path + 'x'))
        d = helpers.synth_bank(os.path.join(self.tmp, 'bank'))
        b = Bank(d, backup_on_load=False)
        self.assertEqual(b.sample_label(6), 'P0006 SD-Tight')
        self.assertEqual(b.sample_label(9), 'preset #0x0009')
        self.assertEqual(b.inst_label(7), 'Snare Tight')     # no "?"


try:
    from test_side_panels import GuiCase
except Exception:                   # pragma: no cover
    GuiCase = None

IDENT = bytes([0xF0, 0x7E, 0x09, 0x06, 0x02, 0x42, 0x68, 0x01, 0x04, 0x00,
               2, 1, 2, 0, 0xF7])


class FakeDevice(object):
    """Answers dump requests like the MPS-10 (queued, as from MIDI)."""

    def __init__(self):
        self.msgs = []
        self.conn = None
        self.util = bytearray(1026)
        for p in range(15):
            self.util[908 + 4 * p] = 0xFF           # global channel
            self.util[909 + 4 * p] = 60 + p

    def send(self, data):
        data = bytes(data)
        self.msgs.append(data)
        m = MIDI.parse(data)
        if data[0] == 0xF0 and len(data) > 7 and data[6] == 0x72:
            obj = data[7]
            t = (data[8] << 14) | (data[9] << 7) | data[10]
            if obj == MIDI.O_UTILITY:
                self.conn.q.put(MIDI.dump(obj, 0, bytes(self.util), 9))
            elif obj == MIDI.O_CUR_KIT:
                self.conn.q.put(MIDI.dump(obj, 0, bytes(880), 9))
            elif obj in (0, 1, 7, 8):
                self.conn.q.put(answer(obj, t))
        return m

    def close(self):
        pass


if GuiCase is not None:
    class TestFactoryGui(GuiCase):
        def setUp(self):
            GuiCase.setUp(self)
            self.cat = FAC.Catalog(os.path.join(self.tmp, 'cat.json'))
            FAC.set_shared(self.cat)
            self.addCleanup(FAC.set_shared,
                            FAC.Catalog(os.path.join(self.tmp, 'none.json')))
            p = mock.patch.dict(FAC.COUNTS, SMALL)
            p.start()
            self.addCleanup(p.stop)
            w = mock.patch.object(FAC.Reader, 'WINDOW', 400)
            w.start()
            self.addCleanup(w.stop)

        def connect(self, live=True):
            app = self.app
            app.midi_opts.update(live=live, follow_kit=True)
            self.dev = FakeDevice()
            conn = MIDI.Connection(self.dev)
            self.dev.conn = conn
            app.midi_connect('MPS-10', None, conn)
            app.midi_receive(IDENT)
            return conn

        def pump(self, until, secs=5.0):
            t0 = time.time()
            while not until() and time.time() - t0 < secs:
                self.app.update()
                time.sleep(0.01)
            return until()

        def test_read_from_device_fills_the_factory_tab(self):
            app, lib = self.app, self.app.library
            self.connect()
            lib.set_tab(2)
            self.assertIn('Connect it', lib.fac_msg.cget('text'))
            # before the read: INSTs from the printed preset list
            self.assertEqual(lib.finsts.items[2][1], 'SD+Metal 1  '
                             '[SD (Acoustic)]')
            self.assertEqual(lib.fsamples.items, [])
            app.factory_read()
            self.assertTrue(self.pump(lambda: app._fac_reader is None))
            self.assertTrue(os.path.exists(self.cat.path))
            self.assertEqual([r for r, _l in lib.finsts.items], [2, 7])
            self.assertEqual(len(lib.fsamples.items), 3)
            self.assertIn('Clap 1  [Snare]', [l for _r, l in
                                              lib.fsamples.items])
            # sample picker lists factory samples after the user ones
            ch = app.sample_choices()
            self.assertEqual(ch[-1][0], 0x2001)
            self.assertEqual(app.inst_choices()[-1][0], 7)

        def fill(self):
            for n, (nm, c) in SAMPLES.items():
                self.cat.samples[n] = {'name': nm, 'cat': c}
            for n, (nm, c, s) in INSTS.items():
                self.cat.insts[n] = {'name': nm, 'cat': c,
                                     'samples': list(s)}
            self.app.library.fill()

        def test_drop_factory_inst_and_sample(self):
            app = self.app
            self.fill()
            app.set_pad_factory_inst(3, 7)
            self.assertEqual(app.pad_inst_number(3), 7)
            self.assertEqual(app.bank.inst_label(7), 'Snare Tight')
            app.undo()
            self.assertNotEqual(app.pad_inst_number(3), 7)
            # a factory sample on a pad: a new user INST that plays it
            ii = app.new_inst_from_factory([5, 6])
            o = F.record_offset('instrument', ii) + F.OSC1_BASE + 84
            ib = app.bank.buf['instrument']
            used = {F.get_field(ib, o + 16 * b, 'u16') for b in range(8)}
            self.assertTrue({5, 6} <= used)
            self.assertEqual(app.pad_inst_number(app.pad_idx),
                             F.INST_USER_BASE + ii)
            self.assertEqual(F.read_name(ib, 'instrument', ii), 'BD-Vintage')
            # onto a block of the current INST
            app.set_blocks_sample(0x2001, [(0, 0)])
            self.assertEqual(F.get_field(ib, o, 'u16'), 0x2001)
            self.assertIn('Clap 1', app.bank.sample_label(0x2001))

        def test_audition_plays_on_the_device_and_gives_the_pad_back(self):
            app = self.app
            self.fill()
            self.assertFalse(app.audition('finst', 7))      # not connected
            self.connect(live=False)
            n = len(self.dev.msgs)
            app.pad_idx = 2
            app.audition('finst', 7)
            self.assertTrue(self.pump(lambda: any(
                m[0] == 0x99 for m in self.dev.msgs[n:])))
            new = self.dev.msgs[n:]
            kits = [MIDI.parse(m) for m in new if m[0] == 0xF0 and
                    m[6] == 0x73 and m[7] == MIDI.O_CUR_KIT]
            self.assertEqual(F.get_field(kits[-1]['data'], 640 + 32, 'u16'),
                             7)
            self.assertIn(bytes([0x99, 62, 100]), new)        # pad 3 note
            # a factory sample: a one-block INST for that pad
            n = len(self.dev.msgs)
            app.audition('fsample', 6)
            self.assertTrue(self.pump(lambda: any(
                m[0] == 0x99 for m in self.dev.msgs[n:])))
            ci = [MIDI.parse(m) for m in self.dev.msgs[n:]
                  if m[0] == 0xF0 and m[6] == 0x73 and
                  m[7] == MIDI.O_CUR_INST]
            self.assertEqual(ci[0]['target'], 2)
            self.assertEqual(F.get_field(ci[0]['data'], F.OSC1_BASE + 84,
                                         'u16'), 6)
            # later the kit the device had is sent back
            n = len(self.dev.msgs)
            app.audition_restore()
            back = [MIDI.parse(m) for m in self.dev.msgs[n:]
                    if m[0] == 0xF0 and m[6] == 0x73]
            self.assertEqual(back[0]['data'], bytes(880))
            # STOP ALL also silences the device
            app.stop_all()
            self.assertEqual(self.dev.msgs[-1], bytes([0xB9, 120, 0]))

        def test_files_tab_click_plays_the_wav(self):
            lib = self.app.library
            lib.set_folder(self.lib)
            lib.set_tab(1)
            played = []
            with mock.patch.object(self.app.player, 'play',
                                   lambda path, *a, **k: played.append(path)), \
                    mock.patch.object(type(self.app.player), 'available',
                                      True, create=True):
                lib.filelist.lb.selection_set(0)
                lib.picked('file')
            self.assertEqual(played, [lib.filelist.items[0][0]])

        def test_chooser_previews(self):
            from gui.widgets import Chooser
            seen = []
            ch = Chooser(self.app, 'x', [(1, 'a'), (2, 'b')], 1,
                         lambda v: None, on_preview=seen.append)
            ch._move(1)
            self.assertEqual(seen, [2])
            ch.destroy()


if __name__ == '__main__':
    unittest.main()
