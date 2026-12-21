"""
mps10_format.py — Korg MINIMA PD-10 (MPS-10) .dat format model.

Pure-data layer (no GUI): record layouts derived from MPS10_MIDIimp.txt
("Parameter No." == byte offset), the number namespaces, and typed
get/set accessors over a mutable bytearray.

Design principle: the GUI edits a record in place as a bytearray and only
the bytes the user actually changes are ever written. Reserved regions and
the header checksum field are preserved verbatim, so a partial/uncertain
field interpretation can never corrupt the rest of the bank.
"""
import struct
import unicodedata

# --- Number namespaces (MIDI Implementation note *8) ---
SAMPLE_USER_BASE = 0x2400      # 0x2400-0x4B0F
SAMPLE_USER_END  = 0x4B0F
SAMPLE_PRESET_END= 0x23FF
INST_USER_BASE   = 0x0BB8      # 0x0BB8-0x1387
INST_USER_END    = 0x1387
INST_PRESET_END  = 0x0BB7
INST_EXP_BASE    = 0x1388      # 0x1388-0x1B57
INST_EXP_END     = 0x1B57
KIT_USER_BASE    = 0x064       # 0x064-0x0C7
KIT_USER_END     = 0x0C7
KIT_PRESET_END   = 0x063

HEADER_SIZE   = 0x200
SAMPLE_REC    = 0x40           # 64
INST_REC      = 0x220          # 544
KIT_REC       = 0x370          # 880
CATEGORY_REC  = 26

SAMPLE_COUNT  = 10000
INST_COUNT    = 2000
KIT_COUNT     = 100
CATEGORY_COUNT= 128

# --- Shared enum option lists ---
ONOFF   = [(0, "Off"), (1, "On")]
VALID   = [(0x00, "valid"), (0xFF, "invalid")]
CURVE7  = [(0, "Linear"), (1, "Exp1"), (2, "Exp2"), (3, "Exp3"),
           (4, "Log1"), (5, "Log2"), (6, "Log3")]
PADNUM  = ([(i, "PAD %d" % (i + 1)) for i in range(10)] +
           [(0x0A + i, "TRG %s" % c) for i, c in enumerate("ABCD")] +
           [(0x0E, "Pedal")])
PADNUM_FF = [(0xFF, "No Assign")] + PADNUM
BPM_BASE_BLOCK = ([(i, "OSC1 Block %s" % c) for i, c in enumerate("ABCDEFGH")] +
                  [(0x08 + i, "OSC2 Block %s" % c) for i, c in enumerate("ABCDEFGH")])
NOTE_DELAY = [(0, "Off"), (1, "8"), (2, "16"), (3, "32"), (4, "64"),
              (5, "Hi"), (6, "8t"), (7, "16t"), (8, "32t"), (9, "64t")]
SWITCH_FUNC = [(0, "Global"), (1, "KIT+"), (2, "KIT-"), (3, "IFX1 On/Off"),
               (4, "IFX2 On/Off"), (5, "LooperPlay Start/Stop"),
               (6, "LooperRec Start/Stop"), (7, "Tap Tempo"), (8, "SOUND OFF"),
               (9, "PAD Exchange")]
PEDAL_FUNC  = [(0, "Global"), (1, "Looper Volume"), (2, "Filter Cutoff"),
               (3, "Reverb Mix"), (4, "PAD Decay"), (5, "PAD Pitch")]
EQ_DEST     = [(0, "Off"), (1, "IFX1"), (2, "IFX2")]
OSC_ROUTE   = [(0, "Global"), (1, "Main"), (2, "Sub")]
PAD_MODE    = [(0, "Normal"), (1, "Exclusive1"), (2, "Exclusive2"), (3, "Series"),
               (4, "Random"), (5, "Latest"), (6, "Link Main"), (7, "Link Follow")]
TRIGGER_TYPE= [(0, "Shot"), (1, "Alternate")]
MONO_POLY   = [(0, "Poly"), (1, "Mono"), (2, "Repeat")]
POLARITY    = [(0, "-"), (1, "+")]

def category_opts():
    """Category byte: 0x00-0x7F = P000-P127, 0x80-0xFF = U000-U127."""
    return ([(i, "P%03d" % i) for i in range(0x80)] +
            [(0x80 + i, "U%03d" % i) for i in range(0x80)])

def beat_opts():
    """Beat 0x00-0x77: five groups of 24 (best-effort labels)."""
    groups = [("1/2", 24), ("1/4", 24), ("1/8", 24), ("1/8t", 24), ("1/16", 24)]
    out = []
    v = 0
    for denom, n in groups:
        for k in range(1, n + 1):
            out.append((v, "%d/%s" % (k, denom)))
            v += 1
    return out

# --- Field descriptor helpers ---
# A field is a dict: label, off, kind, [opts|rng|scale|note|size], ro
def _f(label, off, kind, **kw):
    d = {"label": label, "off": off, "kind": kind}
    d.update(kw)
    return d

def name_field(label, off=0, size=24):
    return _f(label, off, "name", size=size)

def u8f(label, off, lo=0, hi=255, **kw):
    return _f(label, off, "u8", rng=(lo, hi), **kw)

def s8f(label, off, lo=-128, hi=127, **kw):
    return _f(label, off, "s8", rng=(lo, hi), **kw)

def u16f(label, off, lo=0, hi=65535, **kw):
    return _f(label, off, "u16", rng=(lo, hi), **kw)

def s16f(label, off, lo=-32768, hi=32767, **kw):
    return _f(label, off, "s16", rng=(lo, hi), **kw)

def enumf(label, off, opts, **kw):
    return _f(label, off, "enum", opts=opts, **kw)

def rof(label, off, kind="u32", **kw):
    return _f(label, off, kind, ro=True, **kw)

def u32f(label, off, lo=0, hi=0xFFFFFFFF, **kw):
    return _f(label, off, "u32", rng=(lo, hi), **kw)

# --- SAMPLE record (64 B) — TABLE 3 ---
SAMPLE_FIELDS = [
    name_field("Sample Name", 0, 24),
    u32f("Start Point", 24, note="spec: device can't change this"),
    u32f("End Point", 28, note="spec: device can't change; = WAV frames-1"),
    u32f("Loop Point", 32, note="spec: device can't change this"),
    enumf("Loop On/Off", 36, ONOFF),
    enumf("Beat", 37, beat_opts()),
    u16f("Measure (0xFFFF=Off)", 38, 0, 0xFFFF),
    u16f("BPM (x100)", 40, 3000, 30000, scale=100.0),
    enumf("Category", 42, category_opts()),
    enumf("Flag", 43, VALID),
]

# --- INSTRUMENT record (544 B) — TABLE 2 ---
def _osc_fields(base):
    """OSC1 (base=32) / OSC2 (base=288) sub-fields, offsets absolute."""
    fs = [
        enumf("Trigger Type", base + 0, TRIGGER_TYPE),
        enumf("Mono/Poly", base + 1, MONO_POLY),
        u8f("INST Level", base + 2, 0, 100),
        enumf("Master Tune Enable", base + 3, ONOFF),
        enumf("Velocity Response On/Off", base + 4, ONOFF),
        u8f("Velocity1", base + 5, 1, 127),
        u8f("Velocity2", base + 6, 1, 127),
        u8f("Velocity3", base + 7, 1, 127),
        u8f("Level1", base + 8, 0, 100),
        u8f("Level2", base + 9, 0, 100),
        u8f("Level3", base + 10, 0, 100),
        enumf("Curve A", base + 11, CURVE7),
        enumf("Curve B", base + 12, CURVE7),
    ]
    for i in range(8):   # 8 velocity layers
        lb = base + 20 + 8 * i
        fs.append(enumf("Layer%d Velocity Bottom" % (i + 1), lb,
                        [(0, "Off")] + [(v, str(v)) for v in range(1, 128)]))
        fs.append(u8f("Layer%d Num Of Round Robin" % (i + 1), lb + 1, 0, 7))
    for i in range(8):   # 8 sample blocks A-H
        bb = base + 84 + 16 * i
        blk = "ABCDEFGH"[i]
        fs.append(u16f("Block %s Sample Number" % blk, bb, 0, 0x4B0F))
        fs.append(u8f("Block %s Level" % blk, bb + 4, 0, 100))
        fs.append(s8f("Block %s Transpose" % blk, bb + 5, -24, 12))
        fs.append(u8f("Block %s Tune" % blk, bb + 6, 0, 100))
        fs.append(enumf("Block %s Envelope On/Off" % blk, bb + 7, ONOFF))
        fs.append(u8f("Block %s Attack Time" % blk, bb + 8, 0, 100))
        fs.append(u8f("Block %s Decay Time" % blk, bb + 9, 0, 100))
        fs.append(enumf("Block %s Decay Curve" % blk, bb + 10, CURVE7))
    for i in range(8):   # Block DISP (each 0-7)
        fs.append(enumf("Block DISP %s" % "ABCDEFGH"[i], base + 212 + i,
                        [(v, "Block %s" % c) for v, c in enumerate("ABCDEFGH")]))
    return fs

INSTRUMENT_FIELDS = [
    name_field("INST Name", 0, 24),
    u8f("INST Level", 24, 0, 100),
    s8f("Transpose", 25, -24, 12),
    enumf("BPM Base Block", 26, BPM_BASE_BLOCK),
    enumf("OSC2 On/Off", 27, ONOFF),
    enumf("Category", 28, category_opts()),
    enumf("Flag", 29, VALID),
] + _osc_fields(32) + _osc_fields(288)

# --- KIT record (880 B) — TABLE 1 ---
def _eq_fields(base, tag):
    return [
        enumf("%s EQ On/Off" % tag, base + 0, ONOFF),
        u8f("%s Input Trim" % tag, base + 1, 0, 100),
        u8f("%s Output Level" % tag, base + 2, 0, 200),
        u8f("%s Low Frequency" % tag, base + 3, 0, 96),
        s8f("%s Low Gain" % tag, base + 4, -36, 36),
        u8f("%s Mid Frequency" % tag, base + 5, 0, 96),
        s8f("%s Mid Gain" % tag, base + 6, -36, 36),
        u8f("%s Mid Q" % tag, base + 7, 0, 95),
        u8f("%s High Frequency" % tag, base + 8, 0, 96),
        s8f("%s High Gain" % tag, base + 9, -36, 36),
    ]

def _fx_struct_fields(base, tag):
    return [u16f("%s Element %d" % (tag, i + 1), base + 2 * i, 0, 65535)
            for i in range(32)]

def _pad_fields(base, i):
    label = ("PAD %d" % (i + 1)) if i < 10 else \
            (("TRG %s" % "ABCD"[i - 10]) if i < 14 else "PEDAL")
    p = base + 16 * i
    return [
        u16f("%s Instrument Number" % label, p, 0, INST_EXP_END),
        u8f("%s Level" % label, p + 4, 0, 100),
        s8f("%s Pan" % label, p + 5, -16, 16),
        s16f("%s Pitch Offset (cents)" % label, p + 6, -2400, 1200),
        enumf("%s Effect Assign" % label, p + 8, EQ_DEST),
        enumf("%s Mode" % label, p + 9, PAD_MODE),
        s8f("%s Decay Time Offset" % label, p + 10, -100, 0),
        enumf("%s OSC1 Out Routing" % label, p + 11, OSC_ROUTE),
        enumf("%s OSC2 Out Routing" % label, p + 12, OSC_ROUTE),
        enumf("%s Trigger Reserve" % label, p + 13, ONOFF),
        u8f("%s Fixed Velocity (0=Off)" % label, p + 14, 0, 127),
    ]

KIT_FIELDS = [
    name_field("KIT Name", 0, 24),
    u8f("KIT Level", 24, 0, 100),
    enumf("BPM Base PAD Number", 25, PADNUM_FF),
    enumf("Type", 26, VALID),
    enumf("PAD Transpose", 42, ONOFF),
    enumf("CC Filter On/Off", 46, ONOFF),
    s8f("CC Cutoff Offset", 47, -100, 100),
    s8f("CC Resonance Offset", 48, -100, 100),
    u8f("CC Filter Assign", 49, 0, 8),
    enumf("CC Effect On/Off", 50, ONOFF),
    s8f("CC Param1 Offset", 51, -100, 100),
    s8f("CC Param2 Offset", 52, -100, 100),
    u8f("CC Effect Assign", 53, 0, 8),
    u8f("CC Transition", 54, 0, 100),
    u8f("CC Filter Transition", 55, 0, 100),
    u8f("CC Effect Transition", 56, 0, 100),
]
for _i in range(15):                       # 15 CC pads (On/Off, 4-byte stride)
    KIT_FIELDS.append(enumf("CC Pad%d On/Off" % (_i + 1), 60 + 4 * _i, ONOFF))
for _i in range(4):                        # CC transposes 1-4 (0xE7=Off)
    KIT_FIELDS.append(s8f("CC Transpose%d" % (_i + 1), 120 + _i, -24, 12,
                          note="0xE7=Off"))
KIT_FIELDS += [
    enumf("Note Delay On/Off", 124, ONOFF),
    enumf("Note Delay CC Pad1", 125, NOTE_DELAY),
    enumf("Note Delay CC Pad2", 126, NOTE_DELAY),
    enumf("Note Delay CC Pad3", 127, NOTE_DELAY),
    enumf("Note Delay CC Pad4", 128, NOTE_DELAY),
    u8f("Note Delay Length", 129, 1, 4),
    u8f("Rhythm Pattern 1", 130, 1, 9),
    u8f("Rhythm Pattern 2", 131, 1, 9),
    u8f("Rhythm Pattern 3", 132, 1, 9),
    u8f("Rhythm Pattern 4", 133, 1, 9),
    u8f("Rhythm Pattern 5 CC Pad4", 134, 1, 9),
]
for _s in range(2):                        # assignable switch 1 & 2
    b = 180 + 8 * _s
    KIT_FIELDS += [
        enumf("Switch%d Function" % (_s + 1), b, SWITCH_FUNC),
        enumf("Switch%d Polarity" % (_s + 1), b + 1, POLARITY),
        enumf("Switch%d Exchange PAD1" % (_s + 1), b + 2, PADNUM),
        enumf("Switch%d Exchange PAD2" % (_s + 1), b + 3, PADNUM),
    ]
KIT_FIELDS += [                            # assignable pedal
    enumf("Pedal Function", 196, PEDAL_FUNC),
    s8f("Pedal Min", 197, -100, 100),
    s8f("Pedal Max", 198, -100, 100),
    enumf("Pedal Curve", 199, CURVE7),
    enumf("Pedal PAD Number", 200, PADNUM),
    enumf("Pedal PAD Exchange On/Off", 201, ONOFF),
    enumf("Pedal Polarity", 202, POLARITY),
    u8f("Pedal Position", 203, 1, 99),
    enumf("Pedal Exchange PAD1", 204, PADNUM),
    enumf("Pedal Exchange PAD2", 205, PADNUM),
]
KIT_FIELDS += _eq_fields(212, "EQ->IFX1")   # kit EQ routing sections
KIT_FIELDS += _eq_fields(228, "EQ->IFX2")
KIT_FIELDS += _eq_fields(244, "EQ->Main")
for _e, eb in ((1, 260), (2, 336)):         # insert effects 1 & 2
    KIT_FIELDS += [
        enumf("IFX%d On/Off" % _e, eb, ONOFF),
        u8f("IFX%d Input Trim" % _e, eb + 1, 0, 100),
        u8f("IFX%d Output Level" % _e, eb + 2, 0, 100),
        u8f("IFX%d Preset Effect Type" % _e, eb + 3, 0, 80),
    ]
    KIT_FIELDS += _fx_struct_fields(eb + 12, "IFX%d Param" % _e)
for _tag, eb, sb in (("Master", 412, 424), ("MFX Reverb", 488, 500),
                     ("MFX Filter", 564, 576)):
    KIT_FIELDS += [
        enumf("%s Effect On/Off" % _tag, eb, ONOFF),
        u8f("%s Input Trim" % _tag, eb + 1, 0, 100),
        u8f("%s Output Level" % _tag, eb + 2, 0, 100),
        u8f("%s Preset Effect Type" % _tag, eb + 3, 0, 80),
    ]
    KIT_FIELDS += _fx_struct_fields(sb, "%s Param" % _tag)
for _i in range(15):                        # 15 pads x 16 B
    KIT_FIELDS += _pad_fields(640, _i)

# --- CATEGORY record (26 B) — TABLE 4 ---
CATEGORY_FIELDS = [
    name_field("Category Name", 0, 24),
    enumf("Flag", 24, VALID),
]

RECORD_FIELDS = {"sample": SAMPLE_FIELDS, "instrument": INSTRUMENT_FIELDS,
                 "kit": KIT_FIELDS, "category": CATEGORY_FIELDS}
RECORD_SIZE   = {"sample": SAMPLE_REC, "instrument": INST_REC,
                 "kit": KIT_REC, "category": CATEGORY_REC}
RECORD_COUNT  = {"sample": SAMPLE_COUNT, "instrument": INST_COUNT,
                 "kit": KIT_COUNT, "category": CATEGORY_COUNT}
RECORD_FILE   = {"sample": "user_sample.dat", "instrument": "user_instrument.dat",
                 "kit": "user_kit.dat", "category": None}
RECORD_NUM_BASE = {"sample": SAMPLE_USER_BASE, "instrument": INST_USER_BASE,
                   "kit": KIT_USER_BASE, "category": 0}

# --- Typed accessors over a bytearray ---
_PUNCT = {0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: '-',
          0x2014: '-', 0x2026: '...', 0x00A0: ' '}


def device_text(s):
    """*s* with only characters a record name can hold (one byte each).
    Curly quotes and long dashes, which macOS types by itself, become plain
    ones; other characters lose their accents or turn into '?'."""
    out = []
    for ch in s.translate(_PUNCT):
        if ord(ch) > 0xFF:
            base = unicodedata.normalize('NFKD', ch)
            ch = ''.join(c for c in base if ord(c) < 0x80) or \
                ('' if unicodedata.combining(ch) else '?')
        out.append(ch)
    return ''.join(out)


def get_field(buf, off, kind, size=24):
    if kind == "name":
        return buf[off:off + size].split(b"\x00")[0].decode("latin1")
    if kind == "u8":  return buf[off]
    if kind == "s8":  return struct.unpack_from("<b", buf, off)[0]
    if kind == "u16": return struct.unpack_from("<H", buf, off)[0]
    if kind == "s16": return struct.unpack_from("<h", buf, off)[0]
    if kind == "u32": return struct.unpack_from("<I", buf, off)[0]
    raise ValueError("unknown kind %r" % kind)

def set_field(buf, off, kind, value, size=24):
    if kind == "name":
        data = device_text(value).encode("latin1")[:size]
        buf[off:off + size] = data + b"\x00" * (size - len(data))
        return
    if kind == "u8":  buf[off] = value & 0xFF; return
    if kind == "s8":  struct.pack_into("<b", buf, off, value); return
    if kind == "u16": struct.pack_into("<H", buf, off, value & 0xFFFF); return
    if kind == "s16": struct.pack_into("<h", buf, off, value); return
    if kind == "u32": struct.pack_into("<I", buf, off, value & 0xFFFFFFFF); return
    raise ValueError("unknown kind %r" % kind)

def record_offset(kind, index):
    return HEADER_SIZE + index * RECORD_SIZE[kind]

def read_name(buf, kind, index):
    return get_field(buf, record_offset(kind, index), "name", 24)

def is_valid(buf, kind, index):
    """Flag/Type byte: 0x00 = valid."""
    flag_off = {"sample": 43, "instrument": 29, "kit": 26, "category": 24}[kind]
    return get_field(buf, record_offset(kind, index) + flag_off, "u8") == 0x00

# --- Checksum ---
# The 16-bit value at header 0x10 is an Internet-style (RFC 1071) checksum of
# the payload read as little-endian 16-bit words (an odd final byte is padded
# with 0x00), with one quirk: the MPS-10 folds the carry back ONCE, not until
# no carry is left. Sum all words, fold once ((s & 0xFFFF) + (s >> 16)), keep
# the low 16 bits and invert. When that single fold itself carries, the device
# value is 1 higher than the textbook RFC 1071 value. This was found from
# device-made files (Zserww 7FEF, Zser34 E275, where RFC 1071 gives 7FEE and
# E274) and confirmed by the import bisect: of 26 test banks, every one that
# imported had one-fold checksums and every one that failed ("Import Error")
# had at least one file carrying the RFC 1071 value instead. The payload is everything after the 512-byte header; its length
# is the u32 at header 0x04. Bytes 0x12-0x13 stay 0x00. Verified against every
# device-made .dat in two All User Data exports (kit, instrument, sample, both
# categories, global, recorder, startup_param, LOOPER/user_looper).
HEADER_SIZE = 0x200


def checksum_offset():
    return 0x10


def _payload(buf):
    n = struct.unpack_from('<I', buf, 4)[0] if len(buf) >= 8 else 0
    avail = len(buf) - HEADER_SIZE
    if not 0 < n <= avail:
        n = max(avail, 0)
    return bytes(buf[HEADER_SIZE:HEADER_SIZE + n])


def compute_checksum(buf):
    """The checksum the MPS-10 expects for *buf* (a whole .dat file)."""
    p = _payload(buf)
    if len(p) % 2:
        p += b'\0'
    s = sum(struct.unpack('<%dH' % (len(p) // 2), p))
    s = (s & 0xFFFF) + (s >> 16)     # one fold only, like the device
    return ~s & 0xFFFF


def stored_checksum(buf):
    return struct.unpack_from('<H', buf, checksum_offset())[0]


def verify_checksum(buf):
    """True if the stored checksum matches the payload."""
    return stored_checksum(buf) == compute_checksum(buf)


def recompute_checksum(buf):
    """Write the correct checksum into *buf* (a bytearray) and return it."""
    cs = compute_checksum(buf)
    struct.pack_into('<H', buf, checksum_offset(), cs)
    return cs


def file_problem(kind, data):
    """Why *data* is not a whole user_<kind>.dat ('' when it is). A file cut
    short by an interrupted copy would otherwise fail much later."""
    if data[:4] != FILE_MAGIC[kind]:
        return 'is not an MPS-10 file of this kind'
    form = 'category' if kind.endswith('category') else kind
    need = HEADER_SIZE + RECORD_COUNT[form] * RECORD_SIZE[form]
    if len(data) < need:
        return 'is cut short (%d of %d bytes)' % (len(data), need)
    return ''


FILE_MAGIC = {'sample': b'iSMP', 'instrument': b'iIST', 'kit': b'iUKT',
              'instcategory': b'iICT', 'samplecategory': b'iSCT'}


# --- New-record creation helpers ---
OSC1_BASE = 32                   # record offset of OSC1 within an instrument
OSC2_BASE = 288                  # record offset of OSC2 within an instrument


def find_free_slot(buf, kind):
    """Index of the first invalid (free) record slot, or None if full."""
    for i in range(RECORD_COUNT[kind]):
        if not is_valid(buf, kind, i):
            return i
    return None


def _clear_record(buf, kind, idx):
    o = record_offset(kind, idx)
    for i in range(o, o + RECORD_SIZE[kind]):
        buf[i] = 0


def create_sample_record(buf, idx, name, frames,
                         beat=27, measure=0xFFFF, bpm=0, category=0x80):
    """Write a fresh sample record. End Point = frames-1 so the record
    resolves to a WAV whose frame count == frames. Returns idx."""
    _clear_record(buf, 'sample', idx)
    o = record_offset('sample', idx)
    set_field(buf, o, 'name', name, 24)
    set_field(buf, o + 24, 'u32', 0)                     # Start Point
    set_field(buf, o + 28, 'u32', max(0, frames - 1))    # End Point
    set_field(buf, o + 32, 'u32', 0)                     # Loop Point
    buf[o + 36] = 0                                      # Loop Off
    buf[o + 37] = beat
    if bpm and measure == 0xFFFF:
        measure = 1          # the device never stores a BPM with Measure Off
    set_field(buf, o + 38, 'u16', measure)
    set_field(buf, o + 40, 'u16', bpm)
    buf[o + 42] = category
    buf[o + 43] = 0                                      # Flag: valid
    buf[o + SAMPLE_BYTE48] = 100                         # as the device writes
    return idx


# Byte 48 of a sample record is not in the MIDI spec (the SysEx record ends at
# 47) but the MPS-10 writes 100 there in every record it makes, valid or
# empty. Records with 0 there were only ever written by older versions of this
# editor.
SAMPLE_BYTE48 = 48


def device_fixups(kind, buf):
    """Bring records written by older editor versions in line with what
    the device writes. Returns the number of records changed."""
    if kind != 'sample':
        return 0
    n = 0
    for i in range(RECORD_COUNT['sample']):
        o = record_offset('sample', i)
        if o + RECORD_SIZE['sample'] > len(buf):
            break
        if buf[o + 43] != 0x00:
            continue
        changed = False
        if buf[o + SAMPLE_BYTE48] == 0:
            buf[o + SAMPLE_BYTE48] = 100
            changed = True
        # A BPM with Measure Off was rejected on import (device test 13);
        # the device itself stores Measure 1 with a BPM.
        if get_field(buf, o + 40, 'u16') and \
                get_field(buf, o + 38, 'u16') == 0xFFFF:
            set_field(buf, o + 38, 'u16', 1)
            changed = True
        # Loop Off with a Loop Point is never written by the device and was
        # rejected together with the case above (device test 5).
        if buf[o + 36] == 0 and get_field(buf, o + 32, 'u32'):
            set_field(buf, o + 32, 'u32', 0)
            changed = True
        n += changed
    return n


def _init_osc(buf, o, osc_base, level=100):
    """Device defaults for one OSC, copied from INSTs made on the MPS-10:
    Shot / Poly, level 100, velocity response On with a linear 1..127 curve
    (Level 1 -> 100), one velocity layer from velocity 1, blocks at level 100
    with Decay 100 / Decay Curve 2, Block DISP A-H."""
    b = o + osc_base
    buf[b + 0] = 0                 # Trigger: Shot
    buf[b + 1] = 0                 # Poly
    buf[b + 2] = level             # OSC level
    buf[b + 3] = 0                 # Master Tune: Disable
    buf[b + 4] = 1                 # Velocity response On
    buf[b + 5:b + 8] = bytes([1, 127, 127])      # Velocity 1-3
    buf[b + 8:b + 11] = bytes([1, 100, 100])     # Level 1-3
    buf[b + 11] = buf[b + 12] = 0  # Curve A/B Linear
    for i in range(8):             # layer 1 from velocity 1, others Off
        buf[b + 20 + 8 * i] = 1 if i == 0 else 0
        buf[b + 21 + 8 * i] = 0
    for i in range(8):
        bb = b + 84 + 16 * i
        set_field(buf, bb, 'u16', 0)
        buf[bb + 4] = 100          # level
        buf[bb + 5] = 0            # transpose
        buf[bb + 6] = 0            # tune
        buf[bb + 7] = 0            # envelope off
        buf[bb + 8] = 0            # attack
        buf[bb + 9] = 100          # decay
        buf[bb + 10] = 2           # decay curve
    for i in range(8):
        buf[b + 212 + i] = i       # Block DISP A-H


def create_instrument_record(buf, idx, name, category=0x80, level=100):
    """Write a fresh instrument record with the device's defaults (see
    _init_osc): name, INST Level, Category, valid flag, OSC1 on and OSC2 off,
    no samples assigned yet. Returns idx.

    (Before 2026-12 this zeroed the velocity curve, which made new INSTs
    silent on the device.)"""
    _clear_record(buf, 'instrument', idx)
    o = record_offset('instrument', idx)
    set_field(buf, o, 'name', name, 24)
    buf[o + 24] = level          # INST Level
    buf[o + 25] = 0              # Transpose
    buf[o + 26] = 0              # BPM refer: OSC1 Block A
    buf[o + 27] = 0              # OSC2 Off
    buf[o + 28] = category       # Category
    buf[o + 29] = 0              # Flag: valid
    _init_osc(buf, o, OSC1_BASE, level)
    _init_osc(buf, o, OSC2_BASE, 100)
    return idx


# --- Block Layout: velocity layers x round robin x sample blocks ---
# Owner's manual "INST / Block Layout Edit": the device shows a grid with
# velocity on the Y axis and Round Robin on the X axis, configured from up to
# eight SAMPLE blocks (A-H). Each velocity layer stores a Velocity Bottom plus
# a Num Of Round Robin (0-7), where N means N+1 round-robin "sets"; the blocks
# fill the velocity layers in order, so a layer with N round robins consumes
# N+1 consecutive blocks and its round-robin column R maps to that block.
#
# NOTE: this sequential model is verified against SNARE/HH/BASS (8 layers x 1
# set = blocks A-H). 2TOM (1 layer, 2 blocks) does not fit it exactly, so the
# GUI surfaces the live layout and flags records that don't match.



def osc_velocity_layers(buf, rec_off, osc_base):
    """[(VelocityBottom, NumOfRoundRobin) x 8] for one OSC of an instrument.

    *rec_off* is the record's absolute offset in *buf* (record_offset(...));
    *osc_base* is OSC1_BASE or OSC2_BASE."""
    return [(get_field(buf, rec_off + osc_base + 20 + 8 * i, 'u8'),
             get_field(buf, rec_off + osc_base + 21 + 8 * i, 'u8'))
            for i in range(8)]


def osc_block_sample_numbers(buf, rec_off, osc_base):
    """[SampleNumber x 8] for one OSC's sample blocks A-H."""
    return [get_field(buf, rec_off + osc_base + 84 + 16 * b, 'u16')
            for b in range(8)]


def osc_block_layout(buf, rec_off, osc_base):
    """Map one OSC onto the device's Block Layout grid (velocity x round robin).

    Returns 8 row dicts, one per velocity layer 1-8:
        {'layer': int, 'velocity_bottom': int, 'round_robins': int,
         'cells': [(col, block_letter, block_index, sample_number), ...]}
    where *round_robins* = NumOfRoundRobin+1 (the number of sets) and *cells*
    lists the grid positions that layer occupies. Blocks fill the layers in
    order; a layer with N round robins uses N+1 consecutive blocks. Columns or
    rows that fall outside the eight blocks are omitted (the grid grays them).
    """
    layers = osc_velocity_layers(buf, rec_off, osc_base)
    samples = osc_block_sample_numbers(buf, rec_off, osc_base)
    rows = []
    cursor = 0                   # next block index to assign
    for i, (vb, rr) in enumerate(layers):
        sets = rr + 1
        cells = []
        for col in range(sets):
            bi = cursor + col
            if bi < 8:
                cells.append((col, 'ABCDEFGH'[bi], bi, samples[bi]))
        cursor += sets
        rows.append({'layer': i + 1, 'velocity_bottom': vb,
                     'round_robins': sets, 'cells': cells})
    return rows
