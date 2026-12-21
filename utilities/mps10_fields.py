"""mps10_fields.py — record fields as data, for the table views, A/B
compare, "set to default", batch rename, kit templates and velocity
presets. No Tk here, so all of it can be tested without a display.

A Field reads and writes one value of a record: Field(key, label, off,
kind, opts, lo, hi). *off* is relative to the record start (for pad fields:
relative to the pad's 16 bytes, see pad_field()).
"""
import re

import mps10_format as F
import mps10_delete as MD

PAN_TEXT = {0: 'C'}


class Field(object):
    def __init__(self, key, label, off, kind='u8', opts=None, lo=None,
                 hi=None, scale=None, width=60, size=24):
        self.key, self.label, self.off, self.kind = key, label, off, kind
        self.opts = opts
        self.size = size
        rng = {'u8': (0, 255), 's8': (-128, 127), 'u16': (0, 65535),
               's16': (-32768, 32767), 'u32': (0, 0xFFFFFFFF)}
        dlo, dhi = rng.get(kind, (0, 0))
        self.lo = dlo if lo is None else lo
        self.hi = dhi if hi is None else hi
        self.scale = scale              # e.g. 100 for BPM x100
        self.width = width

    # raw value <-> buffer
    def get(self, buf, rec):
        return F.get_field(buf, rec + self.off, self.kind, self.size)

    def set(self, buf, rec, v):
        if self.kind != 'name':
            v = max(self.lo, min(self.hi, int(v)))
        F.set_field(buf, rec + self.off, self.kind, v, self.size)

    # raw value <-> text
    def fmt(self, v):
        if self.opts:
            return dict(self.opts).get(v, str(v))
        if self.kind == 'name':
            return v
        if self.scale:
            return '%.2f' % (v / float(self.scale))
        return str(v)

    def parse(self, text):
        text = text.strip()
        if self.kind == 'name':
            return text[:self.size]
        if self.opts:
            for raw, lab in self.opts:
                if lab.lower() == text.lower():
                    return raw
            low = [(raw, lab) for raw, lab in self.opts
                   if lab.lower().startswith(text.lower())]
            if len(low) == 1:
                return low[0][0]
        try:
            num = float(text.lstrip('+'))
            int(num)                    # not "inf" or "nan"
        except (ValueError, OverflowError):
            raise ValueError('%s: not a value: %r' % (self.label, text))
        return int(round(num * self.scale)) if self.scale else int(num)


def beat_opts():
    return F.beat_opts() if hasattr(F, 'beat_opts') else None


KIT = [
    Field('name', 'Name', 0, 'name', width=150),
    Field('level', 'Level', 24, 'u8', lo=0, hi=100, width=50),
    Field('bpmpad', 'BPM Pad', 25, 'u8', opts=F.PADNUM_FF, width=80),
]

INST = [
    Field('name', 'Name', 0, 'name', width=170),
    Field('level', 'Level', 24, 'u8', lo=0, hi=100, width=48),
    Field('transpose', 'Transp.', 25, 's8', lo=-24, hi=12, width=56),
    Field('osc2', 'OSC2', 27, 'u8', opts=F.ONOFF, width=44),
]


def osc_fields(osc, base):
    p = 'osc%d_' % osc
    n = 'OSC%d ' % osc
    return [
        Field(p + 'trigger', n + 'Trigger', base + 0, opts=F.TRIGGER_TYPE),
        Field(p + 'level', n + 'Level', base + 2, lo=0, hi=100),
        Field(p + 'vresp', n + 'V Response', base + 4, opts=F.ONOFF),
        Field(p + 'v1', n + 'Velocity 1', base + 5, lo=1, hi=127),
        Field(p + 'v2', n + 'Velocity 2', base + 6, lo=1, hi=127),
        Field(p + 'v3', n + 'Velocity 3', base + 7, lo=1, hi=127),
        Field(p + 'l1', n + 'Level 1', base + 8, lo=0, hi=100),
        Field(p + 'l2', n + 'Level 2', base + 9, lo=0, hi=100),
        Field(p + 'l3', n + 'Level 3', base + 10, lo=0, hi=100),
        Field(p + 'ca', n + 'Curve A', base + 11, opts=F.CURVE7),
        Field(p + 'cb', n + 'Curve B', base + 12, opts=F.CURVE7),
    ] + [f for li in range(8) for f in (
        Field(p + 'vb%d' % li, n + 'Layer %d Bottom' % (li + 1),
              base + 20 + 8 * li),
        Field(p + 'rr%d' % li, n + 'Layer %d RR' % (li + 1),
              base + 21 + 8 * li, lo=0, hi=7))] + \
        [f for b in range(8) for f in (
            Field(p + 's%d' % b, n + 'Block %s Sample' % 'ABCDEFGH'[b],
                  base + 84 + 16 * b, 'u16'),
            Field(p + 'bl%d' % b, n + 'Block %s Level' % 'ABCDEFGH'[b],
                  base + 88 + 16 * b, lo=0, hi=100),
            Field(p + 'bt%d' % b, n + 'Block %s Transpose' % 'ABCDEFGH'[b],
                  base + 89 + 16 * b, 's8', lo=-24, hi=12),
            Field(p + 'bd%d' % b, n + 'Block %s Decay' % 'ABCDEFGH'[b],
                  base + 93 + 16 * b, lo=0, hi=100))]


INST_ALL = INST + [Field('category', 'Category', 28)] + \
    osc_fields(1, F.OSC1_BASE) + osc_fields(2, F.OSC2_BASE)

SAMPLE = [
    Field('name', 'Name', 0, 'name', width=200),
    Field('start', 'Start', 24, 'u32', width=70),
    Field('end', 'End', 28, 'u32', width=70),
    Field('loop', 'Loop Pt', 32, 'u32', width=70),
    Field('looped', 'Loop', 36, 'u8', opts=[(0, 'OneShot'), (1, 'Loop')],
          width=64),
    Field('bpm', 'BPM', 40, 'u16', lo=0, hi=30000, scale=100, width=60),
    Field('measure', 'Measure', 38, 'u16', width=60),
]

PAD = [   # relative to the pad's 16 bytes
    Field('inst', 'INST', 0, 'u16', width=170),
    Field('level', 'Level', 4, 'u8', lo=0, hi=100, width=48),
    Field('pan', 'Pan', 5, 's8', lo=-16, hi=16, width=44),
    Field('pitch', 'Pitch (c)', 6, 's16', lo=-2400, hi=1200, width=64),
    Field('ifx', 'IFX', 8, 'u8', opts=F.EQ_DEST, width=48),
    Field('mode', 'Mode', 9, 'u8', opts=F.PAD_MODE, width=84),
    Field('decay', 'Decay', 10, 's8', lo=-100, hi=0, width=48),
    Field('out1', 'OSC1 Out', 11, 'u8', opts=F.OSC_ROUTE, width=64),
    Field('out2', 'OSC2 Out', 12, 'u8', opts=F.OSC_ROUTE, width=64),
    Field('reserve', 'Reserve', 13, 'u8', opts=F.ONOFF, width=56),
    Field('fixvel', 'Fixed Vel', 14, 'u8', lo=0, hi=127, width=60),
]

KIT_ALL = KIT + [Field('pad%d_%s' % (p, f.key),
                       '%s %s' % (F.PADNUM[p][1], f.label),
                       640 + 16 * p + f.off, f.kind, f.opts, f.lo, f.hi)
                 for p in range(15) for f in PAD]

FIELDS = {'kit': KIT, 'instrument': INST, 'sample': SAMPLE}
ALL_FIELDS = {'kit': KIT_ALL, 'instrument': INST_ALL, 'sample': SAMPLE}


def pad_offset(kit, p):
    return F.record_offset('kit', kit) + 640 + 16 * p


# ----------------------------------------------------------- defaults
def default_record(kind, idx):
    """The device's own default for a record slot (Init Kit for kits)."""
    return MD.empty_record(kind, idx)


def default_value(kind, idx, off, storage, size=24):
    """Default of the field at record offset *off* (pads: 640 + 16p + x)."""
    rec = default_record(kind, idx)
    return F.get_field(rec, off, storage, size)


# ------------------------------------------------------------- filters
_TOK = re.compile(r'(\w+)\s*(<=|>=|!=|=|:|<|>)\s*("[^"]*"|\S+)')


def match(row, text):
    """Does *row* ({column key/label: text}) pass the filter *text*?
    Words match anywhere; key=value, key:value (contains), key<n, key>n,
    key!=value match one column (by key or label, any case)."""
    text = (text or '').strip()
    if not text:
        return True
    cols = {}
    for k, v in row.items():
        cols[k.lower()] = v
    rest = text
    for m in _TOK.finditer(text):
        key, op, val = m.group(1).lower(), m.group(2), m.group(3).strip('"')
        rest = rest.replace(m.group(0), ' ')
        cands = [v for k, v in cols.items() if k == key or
                 k.replace(' ', '').startswith(key)]
        if not cands:
            return False
        cell = str(cands[0])
        if op in ('<', '>', '<=', '>='):
            try:
                a, b = float(cell.lstrip('+')), float(val)
            except ValueError:
                return False
            if not {'<': a < b, '>': a > b, '<=': a <= b,
                    '>=': a >= b}[op]:
                return False
        elif op == '=':
            if cell.lower() != val.lower():
                return False
        elif op == '!=':
            if cell.lower() == val.lower():
                return False
        elif val.lower() not in cell.lower():
            return False
    hay = ' '.join(str(v) for v in row.values()).lower()
    return all(w.lower() in hay for w in rest.split())


# -------------------------------------------------------------- rename
def rename(name, find='', replace='', regex=False, prefix='', suffix='',
           case='', strip=True, size=24):
    """Batch-rename one name. case: '' | 'upper' | 'lower' | 'title'."""
    out = name
    if find:
        if regex:
            out = re.sub(find, replace, out)
        else:
            out = out.replace(find, replace)
    out = prefix + out + suffix
    if case == 'upper':
        out = out.upper()
    elif case == 'lower':
        out = out.lower()
    elif case == 'title':
        out = out.title()
    if strip:
        out = re.sub(r'\s+', ' ', out).strip(' _-')
    return out.encode('ascii', 'replace').decode('ascii')[:size]


# ------------------------------------------------------- compare A / B
def compare(buf_a, rec_a, buf_b, rec_b, fields):
    """[(field, value A, value B, differs)] for every field."""
    out = []
    for f in fields:
        a, b = f.get(buf_a, rec_a), f.get(buf_b, rec_b)
        out.append((f, a, b, a != b))
    return out


# ------------------------------------------------------ kit templates
def template_from_kit(roles_by_pad):
    """{pad: role or None} -> template {role: [pads in order]}."""
    t = {}
    for p in sorted(roles_by_pad):
        r = roles_by_pad[p]
        if r:
            t.setdefault(r, []).append(p)
    return t


def arrange(roles_by_pad, template):
    """Where each pad should go: {from pad: to pad}, a permutation of the
    15 pads. Pads whose role the template names go to its pads (in order);
    everything else keeps its place when free, else takes a free pad."""
    dest = {}
    taken = set()
    for role, want in template.items():
        srcs = [p for p in sorted(roles_by_pad) if roles_by_pad[p] == role]
        for p, q in zip(srcs, [w for w in want if 0 <= w < 15]):
            if q not in taken:
                dest[p] = q
                taken.add(q)
    rest = [p for p in range(15) if p not in dest]
    free = [q for q in range(15) if q not in taken]
    for p in list(rest):
        if p in free:
            dest[p] = p
            free.remove(p)
            rest.remove(p)
    for p, q in zip(rest, free):
        dest[p] = q
    return dest


# ---------------------------------------------------- velocity presets
VEL_PRESETS = [
    # name, V Response, (vel 1, 2, 3), (level 1, 2, 3), (curve A, curve B)
    ('Linear (device default)', 1, (1, 127, 127), (0, 100, 100), (0, 0)),
    ('Natural', 1, (1, 64, 127), (10, 60, 100), (4, 1)),
    ('Soft touch (loud early)', 1, (1, 40, 127), (25, 80, 100), (4, 4)),
    ('Hard touch (loud late)', 1, (1, 96, 127), (0, 40, 100), (1, 1)),
    ('Compressed', 1, (1, 64, 127), (50, 80, 100), (0, 0)),
    ('No dynamics (always full)', 0, (1, 127, 127), (100, 100, 100), (0, 0)),
]


def apply_vel_preset(buf, rec, osc_base, preset):
    _n, vr, vels, lvls, curves = preset
    b = rec + osc_base
    buf[b + 4] = vr
    buf[b + 5:b + 8] = bytes(vels)
    buf[b + 8:b + 11] = bytes(lvls)
    buf[b + 11:b + 13] = bytes(curves)
