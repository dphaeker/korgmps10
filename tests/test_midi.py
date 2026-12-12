"""tests/test_midi.py — Connected mode: SysEx packing and messages from the
MPS-10 MIDI implementation, and the editor driving a (fake) device."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import mps10_midi as MIDI           # noqa: E402

IB = F.INST_USER_BASE
IDENT = bytes([0xF0, 0x7E, 0x09, 0x06, 0x02, 0x42, 0x68, 0x01, 0x04, 0x00,
               2, 1, 2, 0, 0xF7])


class FakePort(object):
    def __init__(self):
        self.msgs = []
        self.closed = False

    def send(self, data):
        self.msgs.append(bytes(data))

    def close(self):
        self.closed = True


def sysex(msgs, fn=None, obj=None):
    return [m for m in msgs if m[0] == 0xF0 and m[1] == 0x42 and
            (fn is None or m[6] == fn) and (obj is None or m[7] == obj)]


class TestMessages(unittest.TestCase):
    def test_pack_matches_the_spec(self):
        # first byte's top bit goes to bit 0 of the leading byte, etc.
        self.assertEqual(MIDI.pack7(bytes([0x80, 0x01, 0xFF])),
                         bytes([0b101, 0x00, 0x01, 0x7F]))
        data = bytes(range(256)) * 3 + b'\x80'
        self.assertEqual(MIDI.unpack7(MIDI.pack7(data)), data)
        self.assertTrue(all(b < 0x80 for b in MIDI.pack7(data)))
        self.assertEqual(len(MIDI.pack7(bytes(544))), 544 + 78)

    def test_messages(self):
        self.assertEqual(MIDI.kit_change(9, 4), [
            bytes([0xB9, 0, 0]), bytes([0xB9, 0x20, 1]), bytes([0xC9, 4])])
        m = MIDI.dump(MIDI.O_INST, MIDI.USER_INST_BASE + 5, bytes(544), 9)
        self.assertEqual(list(m[:13]), [0xF0, 0x42, 0x39, 0, 1, 0x68, 0x73,
                                        1, 0x00, 0x17, 0x3D, 2, 0])
        self.assertEqual(m[-1], 0xF7)
        p = MIDI.parse(m)
        self.assertEqual((p['kind'], p['object'], p['target'], len(p['data'])),
                         ('dump', 1, 0x0BBD, 544))
        self.assertEqual(MIDI.dump_request(5, 0, 9),
                         bytes([0xF0, 0x42, 0x39, 0, 1, 0x68, 0x72, 5, 0, 0,
                                0, 0, 0, 0xF7]))
        self.assertEqual(MIDI.parse(bytes([0xF0, 0x42, 0x39, 0, 1, 0x68, 0x24,
                                           0x04, 0xF7]))['text'],
                         'busy: a KIT is being edited on the device')
        ident = bytes([0xF0, 0x7E, 0x09, 0x06, 0x02, 0x42, 0x68, 0x01, 0x04,
                       0x00, 2, 1, 2, 0, 0xF7])
        self.assertEqual(MIDI.parse(ident)['system'], '2.01')
        self.assertEqual(MIDI.parse(bytes([0xC9, 7]))['program'], 7)


try:
    from test_side_panels import GuiCase, G
except Exception:                   # pragma: no cover
    GuiCase = None

if GuiCase is not None:
    class TestConnected(GuiCase):
        def connect(self, **opts):
            app = self.app
            app.midi_opts.update(opts)
            self.port = FakePort()
            conn = MIDI.Connection(self.port)
            self.assertIsNotNone(app.midi_connect('MPS-10 CTRL', None, conn))
            self.assertFalse(app.midi_ready())          # until it answers
            app._midi_job = None
            self.assertEqual(app.midi_push(), 0)
            app.midi_receive(IDENT)
            self.assertTrue(app.midi_ready())
            return conn

        def flush(self):
            app = self.app
            for _ in range(4):
                if app._midi_job:
                    app.after_cancel(app._midi_job)
                app._midi_job = None
                app.midi_push()
            if app._midi_job:
                app.after_cancel(app._midi_job)
                app._midi_job = None

        def test_connect_and_kit_follow(self):
            app = self.app
            self.connect(follow_kit=True, live=True)
            self.flush()
            m = self.port.msgs
            self.assertIn(bytes([0xC9, app.kit_idx]), m)
            self.assertEqual(len(sysex(m, 0x73, MIDI.O_CUR_KIT)), 1)
            # pad 1 plays the user snare: its INST goes to the device
            ci = sysex(m, 0x73, MIDI.O_CUR_INST)
            self.assertEqual([x[10] for x in ci], [0])
            # nothing changed: nothing more is sent
            n = len(m)
            self.flush()
            self.assertEqual(len(m), n)
            app.set_kit(3)
            self.flush()
            self.assertIn(bytes([0xC9, 3]), m[n:])
            self.assertEqual(self.app.conn_btn.cget('text')[0], '●')

        def test_live_edit_sends_only_the_inst(self):
            app = self.app
            self.connect()
            self.flush()
            n = len(self.port.msgs)
            ib = app.bank.buf['instrument']
            ib[F.record_offset('instrument', self.snare) + 24] = 77
            app.bank.mark_dirty('instrument')
            app.after_param_change(None)
            self.flush()
            new = self.port.msgs[n:]
            self.assertEqual(len(new), 1)
            p = MIDI.parse(new[0])
            self.assertEqual((p['object'], p['target'], p['data'][24]),
                             (MIDI.O_CUR_INST, 0, 77))

        def test_follow_kit_off_and_live_off(self):
            app = self.app
            self.connect(follow_kit=False, live=False)
            app.set_kit(2)
            self.flush()
            self.assertEqual(self.port.msgs[2:], [])   # only the hello

        def test_device_changes_kit(self):
            app = self.app
            self.connect()
            self.flush()
            app.midi_receive(bytes([0xB9, 0x20, 1]))
            app.midi_receive(bytes([0xC9, 6]))
            self.assertEqual(app.kit_idx, 6)
            n = len(self.port.msgs)
            self.flush()
            self.assertNotIn(bytes([0xC9, 6]), self.port.msgs[n:])

        def test_get_kit_and_write(self):
            app = self.app
            self.connect()
            other = app._kit_record(5)
            app.midi_get_kit()
            self.assertTrue(sysex(self.port.msgs, 0x72, MIDI.O_CUR_KIT))
            app.midi_receive(MIDI.dump(MIDI.O_CUR_KIT, 0, other, 9))
            self.assertEqual(app._kit_record(), other)
            app.undo()
            self.assertNotEqual(app._kit_record(), other)
            app.set_inst(self.snare)
            self.assertTrue(app.midi_write_inst(ask=False))
            w = MIDI.parse(self.port.msgs[-1])
            self.assertEqual((w['object'], w['target']),
                             (MIDI.O_INST, MIDI.USER_INST_BASE + self.snare))
            self.assertTrue(app.midi_write_kit(ask=False))
            w = MIDI.parse(self.port.msgs[-1])
            self.assertEqual((w['object'], w['target']),
                             (MIDI.O_KIT, MIDI.USER_KIT_BASE + app.kit_idx))
            app.midi_disconnect()
            self.assertTrue(self.port.closed)
            self.assertIsNone(app.midi)

        def test_no_answer_and_unplug(self):
            app = self.app
            port = FakePort()
            c = app.midi_connect('Launchkey DAW Out', None,
                                 MIDI.Connection(port))
            app._midi_check_answer(c)
            self.assertEqual(app.midi_info['state'], 'noanswer')
            self.assertIn('No answer', app.conn_btn.cget('text'))
            app.set_kit(4)
            app._midi_job = None
            app.midi_push()
            self.assertEqual(len(port.msgs), 2)      # only the hello
            self.assertFalse(app.midi_write_kit(ask=False))
            # unplugged while connected, back again later
            app.midi_receive(IDENT)
            c.mido = mock.Mock()
            app._midi_t = 49
            with mock.patch.object(MIDI, 'list_ports',
                                   return_value=([], [])):
                app._midi_poll()
            self.assertIsNone(app.midi)
            self.assertIn('unplugged', app.conn_btn.cget('text'))
            again = MIDI.Connection(FakePort())
            app._midi_t = 49
            with mock.patch.object(MIDI, 'list_ports', return_value=(
                    [], ['Launchkey DAW Out'])), \
                    mock.patch.object(MIDI.Connection, 'open',
                                      return_value=again):
                app._midi_poll()
            self.assertIs(app.midi, again)

        def test_window_never_picks_another_device(self):
            app = self.app
            with mock.patch.object(MIDI, 'list_ports', return_value=(
                    ['Launchkey MK3 88 DAW Out'],
                    ['Launchkey MK3 88 DAW In'])):
                w = app.open_connected()
            self.assertEqual(w.v_out.get(), '')
            self.assertIn('not found', w.status.cget('text'))
            with mock.patch.object(MIDI, 'list_ports', return_value=(
                    ['Launchkey MK3 88 DAW Out', 'KORG MPS-10 CTRL OUT'],
                    ['Launchkey MK3 88 DAW In', 'KORG MPS-10 CTRL IN'])):
                w.v_out.set('Launchkey MK3 88 DAW In')
                w.scan()
            self.assertEqual(w.v_out.get(), 'KORG MPS-10 CTRL IN')
            self.assertEqual(w.v_in.get(), 'KORG MPS-10 CTRL OUT')

        def test_window(self):
            app = self.app
            with mock.patch.object(MIDI, 'list_ports',
                                   return_value=(['MPS-10 CTRL'],
                                                 ['MPS-10 CTRL'])):
                w = app.open_connected()
            self.assertEqual(w.v_out.get(), 'MPS-10 CTRL')
            self.connect()
            w.refresh()
            self.assertTrue(w.status.cget('text').startswith('●'))


if __name__ == '__main__':
    unittest.main()
