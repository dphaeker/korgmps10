"""mps10_trigger.py — the MPS-10's pad trigger settings (how hard you must
hit a pad, and how a hit turns into a velocity).

They live in the UTILITY data (MPS10_MIDIimp.txt TABLE 5), 8 bytes per pad
for PAD1-10, TRG A-D and Pedal:

    +0 Sensitivity 0-100    +1 Threshold 0-100    +2 Retrigger 0-100
    +3 XTalk Cancel 0/1     +4 Curve 0-7          +5..7 reserved

"Curve" is not on the device's PAD Trigger page; only the MIDI
implementation lists it. dave's User02 export had pad 10 on Exp1, which
proves the device stores and keeps it.

The same 1026-byte UTILITY record is:
  * the payload of ``user_global.dat`` in an ALL_DATA2/<bank> folder
    (header "iGLB", one-fold checksum like the other .dat files), and
  * what a SysEx UTILITY dump (object 3, target 0) carries.
Both were compared byte for byte on dave's device (2026-12-11 dump vs
User02/User01 exports): same layout.

Writing over SysEx sends the whole record back, so always start from the
record read from the device (never a default one), or every other Utility
setting would be overwritten too.

Command line:
    python3 utilities/mps10_trigger.py show <bank folder | user_global.dat | .syx>
    python3 utilities/mps10_trigger.py set  <bank folder | user_global.dat> \
        <pad> [sens=N] [thr=N] [retrig=N] [xtalk=on|off] [curve=NAME]
  <pad> is 1-10, A-D, Pedal, or "all". "set" backs the file up first and
  writes the right checksum.
"""
import os
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import mps10_format as F      # noqa: E402

GLOBAL_FILE = 'user_global.dat'
MAGIC = b'iGLB'
RECORD_SIZE = 1026            # TABLE 5 is 1024 bytes + 2 trailing zeros
PAD_STRIDE = 8
NPADS = 15
PAD_NAMES = ['PAD %d' % (i + 1) for i in range(10)] + \
    ['TRG %s' % c for c in 'ABCD'] + ['Pedal']
SHORT = [str(i + 1) for i in range(10)] + list('ABCD') + ['Pedal']

CURVES = ['Linear', 'Exp1', 'Exp2', 'Log1', 'Log2', 'Spline', 'Loud1',
          'Loud2']
# what each curve is expected to do to soft hits (from the usual meaning of
# the names; Korg does not document them, so this is a hint, not a fact)
CURVE_HINT = {
    'Linear': 'straight: velocity follows how hard you hit',
    'Exp1': 'soft hits come out SOFTER (more room for loud dynamics)',
    'Exp2': 'soft hits come out much softer',
    'Log1': 'soft hits come out LOUDER',
    'Log2': 'soft hits come out much louder',
    'Spline': 'S-shape: soft and hard ends flattened, middle steeper',
    'Loud1': 'everything louder, soft hits boosted',
    'Loud2': 'everything much louder (least dynamics)',
}

FIELDS = [            # (key, label, offset in the pad block, max)
    ('sens', 'Sensitivity', 0, 100),
    ('thr', 'Threshold', 1, 100),
    ('retrig', 'Retrigger', 2, 100),
    ('xtalk', 'XTalk Cancel', 3, 1),
    ('curve', 'Curve', 4, len(CURVES) - 1),
]
FIELD = {f[0]: f for f in FIELDS}

# other Utility bytes the trigger page uses
OFS_GLOBAL_CH = 900
OFS_PAD_MIDI = 908            # 4 bytes per pad: channel, note, -, -
OFS_AUTO_WRITE = 990          # "Utility Auto Write" 0 Off / 1 On

# the device's own factory values (from a 2026-12-11 dump after a reset)
FACTORY = [(50, 0, 50, 1, 0)] * 10 + [(70, 12, 60, 1, 0)] * 4 + \
    [(50, 0, 50, 1, 0)]


def pad_index(s):
    """'1'..'10', 'A'..'D', 'Pedal' (any case, 'TRG A', 'PAD 3' ok) -> 0-14."""
    t = str(s).strip().upper().replace('PAD', '').replace('TRG', '').strip()
    if t in ('PEDAL', 'P', '15') and t != '':
        return 14
    if t in 'ABCD' and len(t) == 1:
        return 10 + 'ABCD'.index(t)
    n = int(t)
    if 1 <= n <= 10:
        return n - 1
    raise ValueError('pad must be 1-10, A-D or Pedal, not %r' % s)


def curve_index(s):
    if isinstance(s, int):
        return s
    t = str(s).strip().lower()
    for i, c in enumerate(CURVES):
        if c.lower() == t:
            return i
    if t.isdigit():
        return int(t)
    raise ValueError('curve must be one of %s' % ', '.join(CURVES))


# ------------------------------------------------------------ record ------
def get(rec, pad):
    """The pad's settings as a dict (sens, thr, retrig, xtalk, curve)."""
    b = pad * PAD_STRIDE
    return {k: rec[b + o] for k, _, o, _ in FIELDS}


def set_(rec, pad, **vals):
    """Change fields of one pad in *rec* (a bytearray). Values are clamped
    to their range. Returns the keys that changed."""
    changed = []
    b = pad * PAD_STRIDE
    for k, v in vals.items():
        if v is None:
            continue
        _, _, o, hi = FIELD[k]
        if k == 'curve':
            v = curve_index(v)
        elif k == 'xtalk' and isinstance(v, str):
            v = 1 if v.strip().lower() in ('on', '1', 'yes', 'true') else 0
        v = max(0, min(hi, int(v)))
        if rec[b + o] != v:
            rec[b + o] = v
            changed.append(k)
    return changed


def pads(rec):
    return [get(rec, p) for p in range(NPADS)]


def pad_note(rec, pad):
    """MIDI note the pad sends (Utility > MIDI)."""
    return rec[OFS_PAD_MIDI + 4 * pad + 1]


def note_to_pad(rec):
    """{note: pad} for the hit monitor."""
    out = {}
    for p in range(NPADS):
        out.setdefault(pad_note(rec, p), p)
    return out


def describe(rec):
    lines = ['%-6s %5s %5s %6s %6s  %s' % ('Pad', 'Sens', 'Thr', 'Retrig',
                                           'XTalk', 'Curve')]
    for p in range(NPADS):
        d = get(rec, p)
        cv = CURVES[d['curve']] if d['curve'] < len(CURVES) else \
            '?%d' % d['curve']
        lines.append('%-6s %5d %5d %6d %6s  %s' % (
            SHORT[p], d['sens'], d['thr'], d['retrig'],
            'On' if d['xtalk'] else 'Off', cv))
    lines.append('Utility Auto Write: %s' %
                 ('On' if rec[OFS_AUTO_WRITE] else 'Off'))
    return '\n'.join(lines)


# ------------------------------------------------------------ files -------
def global_path(path):
    """A bank folder or a user_global.dat -> the user_global.dat path."""
    if os.path.isdir(path):
        return os.path.join(path, GLOBAL_FILE)
    return path


def read_file(path):
    """(whole file as bytearray, record as bytearray) of a user_global.dat."""
    with open(global_path(path), 'rb') as fh:
        data = bytearray(fh.read())
    if data[:4] != MAGIC or len(data) < F.HEADER_SIZE + RECORD_SIZE:
        raise ValueError('%s is not an MPS-10 user_global.dat' % path)
    rec = bytearray(data[F.HEADER_SIZE:F.HEADER_SIZE + RECORD_SIZE])
    return data, rec


def read_record(path):
    """The Utility record from a bank folder, user_global.dat or .syx."""
    if path.lower().endswith('.syx'):
        import mps10_midi as MIDI
        with open(path, 'rb') as fh:
            raw = fh.read()
        start = 0
        while True:
            i = raw.find(b'\xF0', start)
            if i < 0:
                break
            j = raw.find(b'\xF7', i)
            m = MIDI.parse(raw[i:j + 1]) if j > i else None
            if m and m.get('kind') == 'dump' and \
                    m['object'] == MIDI.O_UTILITY:
                return bytearray(m['data'][:RECORD_SIZE])
            start = i + 1
        raise ValueError('%s has no Utility dump' % path)
    return read_file(path)[1]


def build_file(old, rec):
    """New user_global.dat bytes: *old*'s header with *rec* and the
    checksum the device expects."""
    data = bytearray(old[:F.HEADER_SIZE]) + bytearray(rec)
    struct.pack_into('<I', data, 4, len(rec))
    F.recompute_checksum(data)
    return data


def write_file(path, rec, backup=True):
    """Write *rec* into the bank's user_global.dat (backed up first).
    Returns the backup path or None."""
    p = global_path(path)
    old, _ = read_file(p)
    bpath = None
    if backup:
        bdir = os.path.join(os.path.dirname(os.path.abspath(p)),
                            '_mps10_backups')
        os.makedirs(bdir, exist_ok=True)
        bpath = os.path.join(bdir, '%s.%s.bak' % (
            GLOBAL_FILE, time.strftime('%Y%m%d_%H%M%S')))
        shutil.copy2(p, bpath)
    data = build_file(old, rec)
    tmp = p + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(data)
    os.replace(tmp, p)
    return bpath


# ------------------------------------------------------------ CLI ---------
def main(argv):
    if len(argv) < 2 or argv[0] not in ('show', 'set'):
        print(__doc__.split('Command line:')[1])
        return 2
    cmd, path = argv[0], argv[1]
    if cmd == 'show':
        print(describe(read_record(path)))
        return 0
    if len(argv) < 3:
        print('set needs a pad: 1-10, A-D, Pedal or all')
        return 2
    _, rec = read_file(path)
    targets = range(NPADS) if argv[2].lower() == 'all' else \
        [pad_index(argv[2])]
    vals = {}
    for a in argv[3:]:
        k, _, v = a.partition('=')
        if k not in FIELD:
            print('unknown setting %r (use %s)' % (k, ', '.join(FIELD)))
            return 2
        vals[k] = v if k in ('curve', 'xtalk') else int(v)
    changed = 0
    for p in targets:
        changed += bool(set_(rec, p, **vals))
    if not changed:
        print('Nothing to change.')
    else:
        b = write_file(path, rec)
        print('Changed %d pad(s). Backup: %s' % (changed, b))
    print(describe(rec))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError) as e:
        sys.exit('Error: %s' % e)
