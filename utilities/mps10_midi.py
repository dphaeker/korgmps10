"""mps10_midi.py — talk to a connected MPS-10 over USB MIDI.

Everything here follows the Korg MIDI implementation (MPS10_MIDIimp.txt):

* Kit change: Bank Select MSB 0, LSB 0 preset / 1 user / 2 expansion, then
  Program Change 0-99, on the MIDI channel set on the device's Utility/MIDI
  page. The device only follows it when "Enable Control/Program Change
  Tx/Rx" is on there.
* SysEx header F0 42 3g 00 01 68 (g = global channel), then a function:
  41 parameter change, 72 dump request, 73 dump, 77 object write, 7C editor
  command, 24 result report.
* Objects: 0 sample, 1 INST, 2 kit, 3 utility, 4 current INST (target = pad
  0-14), 5 current kit, 7/8 categories.  Dump data is 7-in-8 packed.
* A dump of a record is the same bytes as the record in the .dat files
  (kit 880, INST 544, sample 64), as checked on dave's device.

Writing the *current* kit / INST (objects 5 / 4) only changes what the
device is playing now; it is lost when another kit is picked unless it is
written. A dump to objects 1 / 2 writes the device's memory.

The port side uses ``mido`` with the ``python-rtmidi`` backend:
    pip3 install mido python-rtmidi
Without them the rest of the editor works and Connected mode says how to
install them.
"""
import queue
import threading

KORG, MODEL = 0x42, (0x00, 0x01, 0x68)

F_PARAM, F_DUMP_REQ, F_DUMP, F_WRITE, F_EDITOR, F_RESULT = \
    0x41, 0x72, 0x73, 0x77, 0x7C, 0x24

O_SAMPLE, O_INST, O_KIT, O_UTILITY, O_CUR_INST, O_CUR_KIT = 0, 1, 2, 3, 4, 5
VERSION = {O_SAMPLE: 0, O_INST: 2, O_KIT: 2, O_UTILITY: 2, O_CUR_INST: 2,
           O_CUR_KIT: 2, 6: 0, 7: 0, 8: 0}

USER_INST_BASE = 0x0BB8
USER_KIT_BASE = 0x064
USER_SAMPLE_BASE = 0x2400

RESULTS = {0x00: 'OK', 0x01: 'wrong data length',
           0x02: 'memory is protected',
           0x03: 'target / parameter does not exist',
           0x04: 'busy: a KIT is being edited on the device',
           0x05: 'busy: an INST is being edited on the device',
           0x06: 'busy: a SAMPLE is being edited on the device',
           0x10: 'editor disconnected', 0x40: 'other error'}

INSTALL_HINT = ('Connected mode needs two Python packages. In Terminal:\n'
                '    pip3 install mido python-rtmidi\n'
                'then start the editor again.')


# ------------------------------------------------------------ packing -----
def pack7(data):
    """8-bit bytes -> MIDI 7-bit bytes: each group of up to 7 bytes becomes
    a byte of their top bits (bit i = byte i) followed by their low 7 bits."""
    out = bytearray()
    data = bytes(data)
    for i in range(0, len(data), 7):
        chunk = data[i:i + 7]
        hi = 0
        for j, b in enumerate(chunk):
            hi |= ((b >> 7) & 1) << j
        out.append(hi)
        out.extend(b & 0x7F for b in chunk)
    return bytes(out)


def unpack7(data):
    out = bytearray()
    data = bytes(data)
    for i in range(0, len(data), 8):
        hi = data[i]
        for j, b in enumerate(data[i + 1:i + 8]):
            out.append(b | (((hi >> j) & 1) << 7))
    return bytes(out)


# ------------------------------------------------------------ messages ----
def _target(t):
    return [(t >> 14) & 0x03, (t >> 7) & 0x7F, t & 0x7F]


def header(g):
    return [0xF0, KORG, 0x30 | (g & 0x0F)] + list(MODEL)


def inquiry(ch=0x7F):
    return bytes([0xF0, 0x7E, ch, 0x06, 0x01, 0xF7])


def dump_request(obj, target, g):
    return bytes(header(g) + [F_DUMP_REQ, obj] + _target(target) +
                 [0, 0, 0xF7])


def dump(obj, target, data, g):
    """PARAMETER DUMP of *data* (the raw record) to object/target."""
    return bytes(header(g) + [F_DUMP, obj] + _target(target) +
                 [VERSION.get(obj, 0), 0] + list(pack7(data)) + [0xF7])


def object_write(obj, target, own, g):
    """OBJECT WRITE REQUEST: store the object into memory slot *target*."""
    return bytes(header(g) + [F_WRITE, obj] + _target(target) +
                 [0, own & 0x0F, 0xF7])


def editor_command(cmd, g):
    return bytes(header(g) + [F_EDITOR, cmd & 0x0F, 0, 0xF7])


def param_change(obj, target, ids, value, g):
    v = value & 0xFFFFFFFF
    return bytes(header(g) + [F_PARAM, obj] + _target(target) +
                 [i & 0x7F for i in ids] +
                 [(v >> 28) & 0x0F, (v >> 21) & 0x7F, (v >> 14) & 0x7F,
                  (v >> 7) & 0x7F, v & 0x7F, 0xF7])


def kit_change(ch, kit, bank=1):
    """Bank Select + Program Change for kit 0-99 of *bank* (1 = user)."""
    ch &= 0x0F
    return [bytes([0xB0 | ch, 0x00, 0x00]), bytes([0xB0 | ch, 0x20, bank]),
            bytes([0xC0 | ch, kit & 0x7F])]


def parse(msg):
    """A dict describing an incoming message (bytes), or None."""
    m = bytes(msg)
    if not m:
        return None
    st = m[0]
    if st == 0xF0:
        if len(m) >= 15 and m[1] == 0x7E and m[3:5] == b'\x06\x02' and \
                m[5] == KORG:
            return {'kind': 'identity', 'channel': m[2] & 0x0F,
                    'system': '%d.%02d' % (m[10], m[11]),
                    'preset': '%d.%02d' % (m[12], m[13])}
        if len(m) >= 8 and m[1] == KORG and tuple(m[3:6]) == MODEL:
            g, fn = m[2] & 0x0F, m[6]
            if fn == F_RESULT:
                return {'kind': 'result', 'channel': g, 'code': m[7],
                        'text': RESULTS.get(m[7], 'code %02X' % m[7])}
            if fn == F_DUMP and len(m) >= 14:
                obj = m[7]
                t = (m[8] << 14) | (m[9] << 7) | m[10]
                return {'kind': 'dump', 'channel': g, 'object': obj,
                        'target': t, 'data': unpack7(m[13:-1])}
            return {'kind': 'sysex', 'channel': g, 'function': fn}
        return None
    kind = st & 0xF0
    if kind == 0x90 and len(m) >= 3 and m[2] > 0:
        return {'kind': 'note', 'channel': st & 0x0F, 'note': m[1],
                'velocity': m[2]}
    if kind == 0xC0:
        return {'kind': 'program', 'channel': st & 0x0F, 'program': m[1]}
    if kind == 0xB0 and len(m) >= 3:
        return {'kind': 'cc', 'channel': st & 0x0F, 'cc': m[1],
                'value': m[2]}
    return None


# ------------------------------------------------------------ ports -------
def backend():
    """The mido module, or None when it (or rtmidi) is missing."""
    try:
        import mido
        mido.get_output_names()
        return mido
    except Exception:
        return None


def list_ports(mido=None):
    """(input names, output names); the MPS-10 ones first."""
    mido = mido or backend()
    if mido is None:
        return [], []
    key = lambda n: (0 if 'MPS' in n.upper() else 1, n)
    try:
        return (sorted(mido.get_input_names(), key=key),
                sorted(mido.get_output_names(), key=key))
    except Exception:
        return [], []


class Connection(object):
    """An open in/out port pair. Incoming messages are queued from the
    MIDI thread; call poll() from the GUI thread to get them."""

    def __init__(self, out_port, in_port=None, mido=None):
        self.out, self.inp = out_port, in_port
        self.mido = mido
        self.q = queue.Queue()
        self.sent = 0
        self.g = 9                  # global channel (device default 10)
        self.ch = 9                 # kit-change channel
        self._lock = threading.Lock()
        self._sysex = bytearray()
        if in_port is not None and hasattr(in_port, 'callback'):
            in_port.callback = self._on_msg

    @classmethod
    def open(cls, out_name, in_name=None):
        mido = backend()
        if mido is None:
            raise RuntimeError(INSTALL_HINT)
        out = mido.open_output(out_name)
        inp = mido.open_input(in_name) if in_name else None
        return cls(out, inp, mido)

    def _on_msg(self, msg):
        try:
            data = bytes(msg.bytes())
        except Exception:
            return
        self.q.put(data)

    def send(self, data):
        data = bytes(data)
        with self._lock:
            if self.mido is not None:
                self.out.send(self.mido.Message.from_bytes(list(data)))
            else:
                self.out.send(data)     # test double
        self.sent += 1

    def poll(self):
        out = []
        while True:
            try:
                out.append(self.q.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        for p in (self.inp, self.out):
            try:
                if p is not None:
                    p.close()
            except Exception:
                pass

    # ---- what the editor uses -------------------------------------------
    def hello(self):
        self.send(inquiry())
        self.send(editor_command(0, self.g))

    def select_kit(self, k):
        for m in kit_change(self.ch, k, 1):
            self.send(m)

    def send_current_kit(self, rec):
        self.send(dump(O_CUR_KIT, 0, rec, self.g))

    def send_current_inst(self, pad, rec):
        self.send(dump(O_CUR_INST, pad, rec, self.g))

    def write_inst(self, ii, rec):
        """Write INST record *rec* into the device's user INST *ii*."""
        self.send(dump(O_INST, USER_INST_BASE + ii, rec, self.g))

    def write_kit(self, k, rec):
        self.send(dump(O_KIT, USER_KIT_BASE + k, rec, self.g))

    def request_current_kit(self):
        self.send(dump_request(O_CUR_KIT, 0, self.g))

    def request_utility(self):
        """Ask for the Utility record (pad trigger settings and the rest)."""
        self.send(dump_request(O_UTILITY, 0, self.g))

    def send_utility(self, rec):
        """Send a whole Utility record. Start from one the device sent:
        every Utility setting in it is applied, not only the pads."""
        self.send(dump(O_UTILITY, 0, rec, self.g))
