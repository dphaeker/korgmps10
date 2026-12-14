"""tests/test_trigger.py — pad trigger settings (Utility record) in
user_global.dat and over SysEx, and the Pad trigger window."""
import os
import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_midi as MIDI           # noqa: E402
import mps10_trigger as T           # noqa: E402

from test_midi import FakePort, IDENT, sysex   # noqa: E402


def utility_record():
    """A Utility record like dave's device after a reset."""
    rec = bytearray(T.RECORD_SIZE)
    for p, vals in enumerate(T.FACTORY):
        T.set_(rec, p, **dict(zip(('sens', 'thr', 'retrig', 'xtalk',
                                   'curve'), vals)))
    for p in range(T.NPADS):
        rec[T.OFS_PAD_MIDI + 4 * p] = 0xFF
        rec[T.OFS_PAD_MIDI + 4 * p + 1] = 36 + p
    rec[988] = 10
    return rec


def global_file(rec):
    h = bytearray(F.HEADER_SIZE)
    h[0:4] = T.MAGIC
    struct.pack_into('<IIII', h, 4, len(rec), 2, 1, 0)
    data = h + rec
    F.recompute_checksum(data)
    return data


class TestRecord(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.rec = utility_record()
        with open(os.path.join(self.dir, T.GLOBAL_FILE), 'wb') as fh:
            fh.write(global_file(self.rec))

    def test_layout_follows_table5(self):
        rec = self.rec
        self.assertEqual(T.get(rec, 0), {'sens': 50, 'thr': 0, 'retrig': 50,
                                         'xtalk': 1, 'curve': 0})
        self.assertEqual(T.get(rec, 10)['thr'], 12)      # TRG A
        T.set_(rec, 9, curve='Log2', sens=150, xtalk='off')
        self.assertEqual(rec[9 * 8:9 * 8 + 5], bytes([100, 0, 50, 0, 4]))
        self.assertEqual(T.pad_note(rec, 3), 39)
        self.assertEqual(T.note_to_pad(rec)[50], 14)
        for s, p in (('1', 0), ('10', 9), ('A', 10), ('trg d', 13),
                     ('Pedal', 14), ('PAD 3', 2)):
            self.assertEqual(T.pad_index(s), p)
        self.assertRaises(ValueError, T.pad_index, '11')
        self.assertEqual(T.curve_index('loud1'), 6)

    def test_file_write_keeps_checksum_and_backs_up(self):
        T.main(['set', self.dir, '10', 'curve=Log2', 'sens=100'])
        data, rec = T.read_file(self.dir)
        self.assertTrue(F.verify_checksum(data))
        self.assertEqual(len(data), F.HEADER_SIZE + T.RECORD_SIZE)
        self.assertEqual(T.get(rec, 9)['curve'], 4)
        self.assertEqual(T.get(rec, 9)['sens'], 100)
        self.assertEqual(T.get(rec, 0)['sens'], 50)          # others kept
        self.assertEqual(rec[988], 10)
        self.assertEqual(len(os.listdir(os.path.join(self.dir,
                                                     '_mps10_backups'))), 1)
        T.main(['set', self.dir, 'all', 'thr=0', 'xtalk=off'])
        _, rec = T.read_file(self.dir)
        self.assertTrue(all(T.get(rec, p)['xtalk'] == 0 for p in range(15)))
        self.assertIn('Log2', T.describe(rec))

    def test_syx_round_trip(self):
        m = MIDI.dump(MIDI.O_UTILITY, 0, bytes(self.rec), 9)
        self.assertEqual(list(m[:13]), [0xF0, 0x42, 0x39, 0, 1, 0x68, 0x73,
                                        3, 0, 0, 0, 2, 0])
        # same size as the dump dave's MPS-10 sent (utility.syx, 1187 B)
        self.assertEqual(len(m), 1187)
        p = os.path.join(self.dir, 'u.syx')
        with open(p, 'wb') as fh:
            fh.write(IDENT + m)
        self.assertEqual(T.read_record(p), self.rec)
        self.assertEqual(MIDI.dump_request(3, 0, 9)[7], 3)
        self.assertEqual(MIDI.parse(bytes([0x99, 40, 12])),
                         {'kind': 'note', 'channel': 9, 'note': 40,
                          'velocity': 12})
        self.assertIsNone(MIDI.parse(bytes([0x99, 40, 0])))


try:
    from test_side_panels import GuiCase
except Exception:                   # pragma: no cover
    GuiCase = None

if GuiCase is not None:
    class TestTriggerWindow(GuiCase):
        def connect(self):
            self.port = FakePort()
            self.app.midi_connect('MPS-10', None, MIDI.Connection(self.port))
            self.app.midi_receive(IDENT)
            self.assertTrue(self.app.midi_ready())

        def device_answers(self, rec):
            req = sysex(self.port.msgs, 0x72, MIDI.O_UTILITY)
            self.assertEqual(len(req), 1)
            self.app.midi_receive(MIDI.dump(MIDI.O_UTILITY, 0, bytes(rec),
                                            9))

        def test_read_edit_send_and_ab(self):
            app = self.app
            self.connect()
            rec = utility_record()
            w = app.open_trigger()
            self.device_answers(rec)
            self.assertEqual(w.source, 'device')
            self.assertEqual(w.vars[10]['thr'].get(), 12)
            n = len(self.port.msgs)
            w.vars[0]['sens'].set(90)          # live: sent after a moment
            self.assertTrue(w._send_job)
            w.after_cancel(w._send_job)
            w.send_now()
            out = sysex(self.port.msgs[n:], 0x73, MIDI.O_UTILITY)
            self.assertEqual(len(out), 1)
            sent = MIDI.parse(out[0])['data']
            self.assertEqual(sent[0], 90)
            self.assertEqual(sent[988], 10)    # rest of Utility untouched
            # A/B on pad 3 (note 38): hits counted per side
            w.v_abpad.set('PAD 3')
            w.v_a.set('Linear')
            w.v_b.set('Loud1')
            w.ab_play('A')
            for v in (3, 9, 20):
                app.midi_receive(bytes([0x99, 38, v]))
            app.midi_receive(bytes([0x99, 36, 64]))    # pad 1, not counted
            w.ab_play('B')
            self.assertEqual(MIDI.parse(sysex(
                self.port.msgs, 0x73, MIDI.O_UTILITY)[-1])['data'][2 * 8 + 4],
                6)
            for v in (25, 31):
                app.midi_receive(bytes([0x99, 38, v]))
            self.assertEqual(w.ab_summary(), (3, 25))
            self.assertEqual(w.hit_lbl[0].cget('text'), '64')
            self.assertIn('quietest 25', w.ab_stats['B'].cget('text'))
            w.most_sensitive()
            self.assertEqual(T.get(w.rec, 13)['thr'], 0)
            self.assertEqual(T.get(w.rec, 13)['xtalk'], 0)

        def test_bank_file(self):
            app = self.app
            with open(os.path.join(app.bank.path, T.GLOBAL_FILE),
                      'wb') as fh:
                fh.write(global_file(utility_record()))
            w = app.open_trigger()
            self.assertEqual(w.source,
                             os.path.join(app.bank.path, T.GLOBAL_FILE))
            w.vars[9]['curve'].set('Log1')
            w._edit(9, 'curve')
            self.assertTrue(w.unsaved)
            with mock.patch('tkinter.messagebox.askyesno',
                            return_value=True):
                self.assertTrue(w.save_file())
            data, rec = T.read_file(app.bank.path)
            self.assertTrue(F.verify_checksum(data))
            self.assertEqual(T.get(rec, 9)['curve'], 3)
            # not connected: Read asks to connect instead
            with mock.patch.object(app, 'open_connected') as oc:
                self.assertFalse(w.read_device())
                oc.assert_called_once()


if __name__ == '__main__':
    unittest.main()
