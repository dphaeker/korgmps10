"""The values the Library view offers for a kit, a place in a kit, an
instrument, one of its layers and a sample: the editor's own Params, with
plain names and in the order you reach for them.
"""


import mps10_browse as BR
import mps10_fields as F2
import mps10_format as F

from .pages.base import Page
from .theme import PAD_LONG
from .util import FX_OPTS, fmt_cents, fmt_pan, fmt_signed, parse_cents
from .widgets import Param

CHOKE = [(0, 'Normal'), (1, 'Choke 1'), (2, 'Choke 2'), (3, 'Series'),
         (4, 'Random'), (5, 'Latest'), (6, 'Link main'), (7, 'Link follow')]
EFFECTS = (('Insert 1', 260), ('Insert 2', 336), ('Master FX', 412),
           ('Reverb', 488), ('Filter', 564))
EQS = (('Insert 1 EQ', 212), ('Insert 2 EQ', 228), ('Main EQ', 244))


def parse_pan(s):
    """'L5', 'R5', 'C', -5, 5"""
    s = s.strip().upper()
    if s.startswith('C'):
        return 0
    if s[:1] in ('L', 'R'):
        return int(s[1:]) * (-1 if s[0] == 'L' else 1)
    return int(s)


def _named(params, item):
    for p in params:
        p.item = item
    return params


def kit_params(app, k):
    """(main values, effects)"""
    f = Page(app).fld
    name = F.read_name(app.bank.buf['kit'], 'kit', k)
    main = [f('kit', k, 24, 'Level', lo=0, hi=100),
            f('kit', k, 25, 'Tempo from', opts=F.PADNUM_FF)]
    fx = []
    for lab, base in EFFECTS:
        fx += [f('kit', k, base + 3, lab, opts=FX_OPTS),
               f('kit', k, base, lab + ' on', opts=F.ONOFF),
               f('kit', k, base + 2, lab + ' level', lo=0, hi=100)]
    fx += [f('kit', k, base, lab, opts=F.ONOFF) for lab, base in EQS]
    return _named(main, name), _named(fx, name)


def place_params(app, k, p):
    """What kit *k* does with the instrument on place *p*."""
    f = Page(app).fld
    b = 640 + 16 * p
    return _named([
        f('kit', k, b + 4, 'Level', lo=0, hi=100),
        f('kit', k, b + 5, 'Pan', 's8', lo=-16, hi=16, fmt=fmt_pan,
          parse=parse_pan),
        f('kit', k, b + 6, 'Pitch', 's16', lo=-2400, hi=1200, fmt=fmt_cents,
          parse=parse_cents),
        f('kit', k, b + 10, 'Decay offset', 's8', lo=-100, hi=0),
        f('kit', k, b + 9, 'Choke / mode', opts=CHOKE),
        f('kit', k, b + 8, 'Effect', opts=[(0, 'None'), (1, 'Insert 1'),
                                           (2, 'Insert 2')]),
        f('kit', k, b + 14, 'Fixed velocity', lo=0, hi=127,
          fmt=lambda v: 'Off' if v == 0 else str(v)),
        f('kit', k, b + 13, 'Trigger reserve', opts=F.ONOFF),
        f('kit', k, b + 11, 'OSC1 output', opts=F.OSC_ROUTE),
        f('kit', k, b + 12, 'OSC2 output', opts=F.OSC_ROUTE)],
        PAD_LONG[p].capitalize())


def _curve_param(app, ii):
    """Velocity curve presets as one choice ('Custom' when none fits)."""
    buf = app.bank.buf['instrument']
    o = F.record_offset('instrument', ii)
    split = BR.is_split(buf, ii)
    bases = [F.OSC1_BASE] + ([F.OSC2_BASE] if buf[o + 27] else [])

    def get():
        now = {bytes(buf[o + b + 4:o + b + 13]) for b in bases}
        for n, (_l, vr, vels, lvls, curves) in enumerate(F2.VEL_PRESETS):
            if now == {bytes((vr,)) + bytes(vels) + bytes(lvls) +
                       bytes(curves)}:
                return n
        return -1

    def put(n):
        if n >= 0:
            for b in bases:
                F2.apply_vel_preset(buf, o, b, F2.VEL_PRESETS[n])
            app.bank.mark_dirty('instrument')
    if split:           # the curves are what splits it: not for presets
        return None
    names = [(n, p[0]) for n, p in enumerate(F2.VEL_PRESETS)]
    return Param('Velocity curve', 'enum', get=get, set=put,
                 opts=names + ([(-1, 'Custom')] if get() < 0 else []))


def inst_params(app, ii):
    f = Page(app).fld
    buf = app.bank.buf['instrument']
    o = F.record_offset('instrument', ii)
    cat = f('instrument', ii, 28, 'Category')
    out = [f('instrument', ii, 24, 'Level', lo=0, hi=100),
           f('instrument', ii, 25, 'Transpose', 's8', lo=-24, hi=12,
             fmt=fmt_signed),
           _curve_param(app, ii),
           f('instrument', ii, F.OSC1_BASE + 1, 'Plays', opts=[
               (0, 'Overlapping'), (1, 'One at a time'), (2, 'Looped')]),
           Param('Category', 'pick', get=cat.get, set=cat.set,
                 choices=lambda: app.category_choices('instcategory'),
                 fmt=lambda v: app.bank.category_name('instcategory', v)),
           f('instrument', ii, 27, 'OSC2', opts=F.ONOFF)]
    if buf[o + 27]:
        out += [f('instrument', ii, F.OSC1_BASE + 2, 'OSC1 level', lo=0,
                  hi=100),
                f('instrument', ii, F.OSC2_BASE + 2, 'OSC2 level', lo=0,
                  hi=100)]
    _whole_inst(app, out[3], o)
    # OSC2 has its own switch in the app: it keeps soft hits sounding
    out[5]._set = lambda v: app.toggle_osc2(ii, bool(v))
    return _named([p for p in out if p], F.read_name(buf, 'instrument', ii))


def _whole_inst(app, prm, o):
    """How it plays is one choice for the instrument, not per oscillator.
    A looped one has to stop on the next hit (Trigger = Alternate), as the
    device has it."""
    buf = app.bank.buf['instrument']

    def put(v):
        for b in [F.OSC1_BASE] + ([F.OSC2_BASE] if buf[o + 27] else []):
            if (v == 2) != (buf[o + b + 1] == 2):
                buf[o + b] = 1 if v == 2 else 0
            buf[o + b + 1] = v
        app.bank.mark_dirty('instrument')
    prm._set = put


def layer_params(app, ii, osc, block):
    """Values of one block (a sample in a layer of an instrument)."""
    f = Page(app).fld
    b = (F.OSC1_BASE if osc == 1 else F.OSC2_BASE) + 84 + 16 * block
    return _named([
        f('instrument', ii, b + 4, 'Level', lo=0, hi=100),
        f('instrument', ii, b + 5, 'Transpose', 's8', lo=-24, hi=12,
          fmt=fmt_signed),
        f('instrument', ii, b + 6, 'Tune', lo=0, hi=100),
        f('instrument', ii, b + 7, 'Envelope', opts=F.ONOFF),
        f('instrument', ii, b + 8, 'Attack', lo=0, hi=100),
        f('instrument', ii, b + 9, 'Decay', lo=0, hi=100),
        f('instrument', ii, b + 10, 'Decay curve', opts=F.CURVE7)],
        'layer in %s' % F.read_name(app.bank.buf['instrument'],
                                    'instrument', ii))


def from_param(app, ii, zones, z):
    """Softest velocity of a layer; its neighbour gives way. None for the
    softest layer when it already starts at 1."""
    lo, hi = BR.zone_limits(zones, z)
    if lo == hi:
        return None

    def put(v):
        if not BR.set_zone_lo(app.bank.buf['instrument'], ii, zones, z, v):
            app.flash('This instrument mixes its two oscillators in its own '
                      'way: set that velocity in the full editor.')
        else:
            app.bank.mark_dirty('instrument')
    p = Param('From velocity', 'num', get=lambda: z.lo, set=put, lo=lo, hi=hi)
    p.item = F.read_name(app.bank.buf['instrument'], 'instrument', ii)
    return p


def sample_params(app, si):
    f = Page(app).fld
    buf = app.bank.buf['sample']
    end = F.get_field(buf, F.record_offset('sample', si) + 28, 'u32')
    cat = f('sample', si, 42, 'Category')
    return _named([
        f('sample', si, 24, 'Start', 'u32', lo=0, hi=end),
        f('sample', si, 36, 'Loop', opts=[(0, 'Off'), (1, 'On')]),
        f('sample', si, 32, 'Loop from', 'u32', lo=0, hi=end),
        f('sample', si, 40, 'BPM', 'u16', lo=0, hi=30000,
          fmt=lambda v: 'Off' if v == 0 else '%.2f' % (v / 100.0),
          parse=lambda s: int(round(float(s) * 100))),
        f('sample', si, 37, 'Beat', opts=F.beat_opts()),
        f('sample', si, 38, 'Measures', 'u16', lo=0, hi=0xFFFF,
          fmt=lambda v: 'Off' if v == 0xFFFF else str(v)),
        Param('Category', 'pick', get=cat.get, set=cat.set,
              choices=lambda: app.category_choices('samplecategory'),
              fmt=lambda v: app.bank.category_name('samplecategory', v))],
        F.read_name(buf, 'sample', si))
