"""
mps10_browse.py — what the Library view shows: kits, instruments and samples
with the facts that help you find them. No Tk here, so it can be tested
without a display.

- drum_type(): kick, snare, hats ... guessed from the name
- family(): 'SNARE_V3_b' -> ('SNARE', 3, 'b'), so takes of one drum group
- zones(): which samples an instrument plays at which velocity, both
  oscillators together
- Browse: one bank's kits / instruments / samples, how they are linked, how
  big they are and what is wrong with them
"""
import os
import re

import mps10_audio as A
import mps10_format as F
from mps10_bank import Bank

PADS = 15
SOFT = 4            # a gap below this velocity is not worth a warning

# key, title; also the order in the lists
TYPES = [('kick', 'Kicks'), ('snare', 'Snares'), ('tom', 'Toms'),
         ('hat', 'Hi-hats'), ('cymbal', 'Cymbals'), ('perc', 'Percussion'),
         ('loop', 'Loops'), ('other', 'Other')]
TYPE_ORDER = {k: i for i, (k, _t) in enumerate(TYPES)}

# tried in this order: "Cowbell" before "Bell", "Bass" (a kick) last
_WORDS = [(k, re.compile(r'(?<![A-Z])(?:%s)(?![A-Z])' % p)) for k, p in (
    ('loop', r'LOOPS?|BPM'),
    ('perc', r'COW ?BELLS?|(?:HAND ?)?CLAPS?|TAMB(?:OURINE|O)?|SHAKERS?|'
             r'CONGAS?|BONGOS?|TRIANGLE|WOOD ?BLOCKS?|CLAVES?|CHIMES?|GUIRO|'
             r'CABASA|TIMBALES?|PERC(?:USSION)?|SNAPS?|GONGS?|MARACAS?|'
             r'AGOGO|DJEMBE|CAJONG?|TABLA'),
    ('hat', r'HI ?HATS?|HATS?|HH[TCO]?|[CO]HH?'),
    ('cymbal', r'CRASH(?:ES)?|CR|RIDES?|SPLASH|CHINA|CYMBALS?|CYM|BELL'),
    ('snare', r'SNARES?|SNR?|SD|RIM(?:SHOT|CLICK)?S?|(?:SIDE|CROSS|X) ?STICK|'
              r'STICK|FLAMS?'),
    ('tom', r'TOMS?|FLOOR'),
    ('kick', r'KICKS?|KIK|BD|BASS ?DRUM|BASS'))]


def _words(name):
    s = re.sub(r'([a-z])([A-Z])', r'\1 \2', name)       # CheapTrick
    return re.sub(r'[^A-Z0-9]+', ' ', s.upper())


def drum_type(name):
    """Key from TYPES for a kit piece's name; 'other' when nothing fits."""
    s = _words(name)
    for key, pat in _WORDS:
        if pat.search(s):
            return key
    return 'other'


_VEL = re.compile(r'^(.*?)[\s_\-]+V(\d{1,3})(?:[\s_\-]*([a-z]))?$', re.I)
_NUM = re.compile(r'^(.*?)[\s_\-]+(\d{1,3})(?:[\s_\-]*([a-z]))?$')


def family(name):
    """(base name, velocity or take number, round-robin letter). A name
    without a number is its own family: (name, None, '')."""
    for pat in (_VEL, _NUM):
        m = pat.match(name.strip())
        if m and m.group(1):
            return m.group(1), int(m.group(2)), (m.group(3) or '').lower()
    return name.strip(), None, ''


class Zone(object):
    """One velocity range of an instrument: lo-hi, the oscillator it is in
    and the sample numbers that take turns (round robins). layer and first
    say where it is stored: the oscillator's layer record and first block."""
    __slots__ = ('osc', 'lo', 'hi', 'samples', 'layer', 'first')

    def __init__(self, osc, lo, hi, samples, layer=0, first=0):
        self.osc, self.lo, self.hi, self.samples = osc, lo, hi, samples
        self.layer, self.first = layer, first


def zones(buf, ii):
    """[Zone] of instrument *ii*, loudest first. Velocities where an
    oscillator's level is 0 do not count, so an instrument split over OSC1
    (hard) and OSC2 (soft) reads as one list."""
    o = F.record_offset('instrument', ii)
    out = []
    for osc, base in ((1, F.OSC1_BASE), (2, F.OSC2_BASE)):
        if osc == 2 and not buf[o + 27]:
            continue
        b = o + base
        layers = A.osc_layers(buf, o, base)
        at = {}                         # first block -> layer record
        for row, r in enumerate(F.osc_block_layout(buf, o, base)):
            if r['velocity_bottom'] and r['cells']:
                at.setdefault(r['cells'][0][2], row)
        vels, levels = buf[b + 5:b + 8], buf[b + 8:b + 11]
        cur = None
        for v in range(1, 128):
            layer = A.pick_layer(layers, v)
            if layer is not None and buf[b + 4] and \
                    A.osc_velocity_level(vels, levels, v) <= 0:
                layer = None
            if layer is None:
                cur = None
            elif cur is not None and cur[0] is layer:
                cur[1].hi = v
            else:
                _bottom, first, rr = layer
                sams = [F.get_field(buf, b + 84 + 16 * (first + k), 'u16')
                        for k in range(rr)]
                cur = (layer, Zone(osc, v, v, sams, at.get(first, 0), first))
                out.append(cur[1])
    out.sort(key=lambda z: (-z.hi, z.osc))
    return out


def stacked(zs):
    """Do the two oscillators sound at the same time anywhere?"""
    return any(a.osc != b.osc and a.lo <= b.hi and b.lo <= a.hi
               for a in zs for b in zs)


def lanes(zs):
    """The zones as rows without overlaps, each loudest first."""
    if stacked(zs):
        return [[z for z in zs if z.osc == n] for n in (1, 2)]
    return [list(zs)]


def _below(zs, z):
    lane = next(l for l in lanes(zs) if z in l)
    i = lane.index(z)
    return lane[i + 1] if i + 1 < len(lane) else None


def zone_limits(zs, z):
    """(lowest, highest) velocity zone *z* can start at."""
    low = _below(zs, z)
    if low is not None:
        return low.lo + 1, z.hi
    return 1, z.hi if z.lo > 1 else 1


def _split_points(buf, o):
    """(hard base, soft base) when one oscillator takes over from the other
    at one velocity (how an import fits more than 8 samples), else None."""
    if not buf[o + 27]:
        return None
    for hard, soft in ((F.OSC1_BASE, F.OSC2_BASE),
                       (F.OSC2_BASE, F.OSC1_BASE)):
        h, s = o + hard, o + soft
        if buf[h + 4] and buf[s + 4] and \
                buf[h + 5:h + 8] == buf[s + 5:s + 8] and \
                buf[h + 7] - buf[h + 6] == 1 and \
                not any(buf[h + 8:h + 10]) and buf[h + 10] and \
                buf[s + 9] and not buf[s + 10]:
            return h, s
    return None


def is_split(buf, ii):
    return _split_points(buf, F.record_offset('instrument', ii)) \
        is not None


def set_zone_lo(buf, ii, zs, z, v):
    """Make zone *z* start at velocity *v*; the softer neighbour ends just
    below. Returns False (nothing changed) when the two oscillators meet
    there in a way this cannot keep."""
    o = F.record_offset('instrument', ii)
    lo, hi = zone_limits(zs, z)
    v = max(lo, min(hi, v))
    low = _below(zs, z)
    base = o + (F.OSC1_BASE if z.osc == 1 else F.OSC2_BASE)
    if low is not None and low.osc != z.osc:
        pts = _split_points(buf, o)
        if pts is None or pts[0] != base:
            return False
        for b in pts:
            buf[b + 6], buf[b + 7] = max(1, v - 1), v
    buf[base + 20 + 8 * z.layer] = v
    z.lo = v
    if low is not None:
        low.hi = v - 1
    return True


class Inst(object):
    """One user instrument, as listed."""

    def __init__(self, br, ii):
        b = br.bank
        buf = b.buf['instrument']
        self.id, self.num = ii, F.INST_USER_BASE + ii
        self.name = F.read_name(buf, 'instrument', ii) or 'U%04d' % ii
        self.zones = zones(buf, ii)
        nums = [n for z in self.zones for n in z.samples if n]
        self.samples = []               # user samples, loudest first
        for n in nums:
            if n >= F.SAMPLE_USER_BASE and \
                    n - F.SAMPLE_USER_BASE not in self.samples:
                self.samples.append(n - F.SAMPLE_USER_BASE)
        self.layers = len(self.zones)
        self.rr = max([len(z.samples) for z in self.zones] or [0])
        self.users = br.usage.inst_users.get(self.num, [])
        self.type = drum_type(self.name)
        if self.type == 'other':        # "JR3 KIT": ask its samples
            kinds = [br.sample(s).type for s in self.samples
                     if br.has_sample(s)]
            if kinds:
                self.type = max(sorted(set(kinds)), key=kinds.count)
        self.problems = self._check(br, nums)

    def _check(self, br, nums):
        if not nums:
            return ['Makes no sound: it has no samples.']
        out = []
        gone = [s for s in self.samples if not br.has_sample(s)]
        if gone:
            out.append('Points at %d deleted sample%s.' % (
                len(gone), '' if len(gone) == 1 else 's'))
        lost = [s for s in self.samples if br.has_sample(s) and
                br.sample(s).problems]
        if lost:
            out.append('%d of its samples %s no WAV file.' % (
                len(lost), 'has' if len(lost) == 1 else 'have'))
        low = min(z.lo for z in self.zones)
        if low > SOFT:
            out.append('Silent on soft hits: nothing plays below velocity '
                       '%d.' % low)
        return out


class Sample(object):
    """One user sample, as listed."""

    def __init__(self, br, si):
        b = br.bank
        buf = b.buf['sample']
        o = F.record_offset('sample', si)
        self.id, self.num = si, F.SAMPLE_USER_BASE + si
        self.name = F.read_name(buf, 'sample', si) or 'Sample %04d' % si
        self.type = drum_type(self.name)
        self.base, self.take, self.robin = family(self.name)
        self.path = b.wav_path_for_sample(si)
        self.secs = (F.get_field(buf, o + 28, 'u32') + 1) / 48000.0
        try:
            self.bytes = os.path.getsize(self.path) if self.path else 0
        except OSError:
            self.bytes = 0
        self.users = sorted({u[0] for u in
                             br.usage.sample_users.get(si, [])})
        self.problems = [] if self.bytes else ['Its WAV file is missing.']


class Kit(object):
    """One kit slot, as listed. pads = [(pad, instrument number, type)]."""

    def __init__(self, br, k):
        b = br.bank
        buf = b.buf['kit']
        self.id = k
        self.name = F.read_name(buf, 'kit', k) or 'Kit %d' % (k + 1)
        o = F.record_offset('kit', k) + 640
        self.pads = []
        bad = []
        for p in range(PADS):
            num = F.get_field(buf, o + 16 * p, 'u16')
            if num:
                self.pads.append((p, num, br.inst_type(num)))
                if Bank.inst_kind(num) == 'user' and \
                        not br.has_inst(num - F.INST_USER_BASE):
                    bad.append(p)
        self.empty = not self.pads and self.name.lower() == 'init kit'
        self.problems = ['%d pad%s a deleted instrument.' % (
            len(bad), ' plays' if len(bad) == 1 else 's play')] if bad else []


class Browse(object):
    """Everything the Library view lists, read from *bank* once. Make a new
    one after an edit; items are worked out when first asked for."""

    def __init__(self, bank, usage):
        self.bank, self.usage = bank, usage
        self.inst_ids = bank.valid_indices('instrument')
        self.sample_ids = bank.valid_indices('sample')
        self.kit_ids = bank.valid_indices('kit')
        self._have = {'inst': set(self.inst_ids),
                      'sample': set(self.sample_ids),
                      'kit': set(self.kit_ids)}
        self._i, self._s, self._k = {}, {}, {}
        self._bad = None

    # ---- items ---------------------------------------------------------
    def has_inst(self, ii):
        return ii in self._have['inst']

    def has_sample(self, si):
        return si in self._have['sample']

    def has(self, kind, raw):
        if kind == 'finst':
            return bool(self.usage.inst_users.get(raw))
        return raw in self._have.get(kind, ())

    def inst(self, ii):
        if ii not in self._i:
            self._i[ii] = Inst(self, ii)
        return self._i[ii]

    def sample(self, si):
        if si not in self._s:
            self._s[si] = Sample(self, si)
        return self._s[si]

    def kit(self, k):
        if k not in self._k:
            self._k[k] = Kit(self, k)
        return self._k[k]

    def item(self, kind, raw):
        return {'inst': self.inst, 'sample': self.sample,
                'kit': self.kit}[kind](raw)

    def inst_type(self, num):
        """Drum type of any instrument number, built-in ones included."""
        if Bank.inst_kind(num) == 'user':
            ii = num - F.INST_USER_BASE
            return self.inst(ii).type if self.has_inst(ii) else 'other'
        return drum_type(self.bank.inst_label(num))

    # ---- links ---------------------------------------------------------
    def insts_of_kit(self, k):
        """User instruments on the kit's pads, in pad order."""
        out = []
        for _p, num, _t in self.kit(k).pads:
            ii = num - F.INST_USER_BASE
            if Bank.inst_kind(num) == 'user' and self.has_inst(ii) and \
                    ii not in out:
                out.append(ii)
        return out

    def factory_of_kit(self, k):
        """Numbers of the instruments built into the MPS-10 on its pads."""
        out = []
        for _p, num, _t in self.kit(k).pads:
            if Bank.inst_kind(num) != 'user' and num not in out:
                out.append(num)
        return out

    def samples_of_kit(self, k):
        return {s for ii in self.insts_of_kit(k)
                for s in self.inst(ii).samples if self.has_sample(s)}

    def pads_of(self, k, num):
        return [p for p, n, _t in self.kit(k).pads if n == num]

    def kits_of_inst(self, num):
        return sorted({k for k, _p in self.usage.inst_users.get(num, [])})

    def kits_of_sample(self, si):
        return sorted({k for ii in self.sample(si).users
                       for k in self.kits_of_inst(F.INST_USER_BASE + ii)})

    # ---- filters -------------------------------------------------------
    def used(self, kind, raw):
        """In use = reachable from a kit: a sample whose instruments are on
        no pad is not in use."""
        if kind == 'kit':
            return not self.kit(raw).empty
        if kind == 'finst':
            return True
        if kind == 'inst':
            return bool(self.inst(raw).users)
        return any(self.inst(ii).users for ii in self.sample(raw).users)

    def text(self, kind, raw):
        """What a search looks through. A kit is also found by the
        instruments on it, an instrument by its type."""
        if kind == 'kit':
            it = self.kit(raw)
            return ' '.join([it.name, 'U%03d' % (raw + 1)] + [
                self.bank.inst_label(n) for _p, n, _t in it.pads]).lower()
        if kind == 'finst':
            name, typ = self.bank.inst_label(raw), self.inst_type(raw)
            tag = 'built-in'
        else:
            it = self.item(kind, raw)
            name, typ, tag = it.name, it.type, '%04d' % raw
        return ' '.join((name, tag, dict(TYPES)[typ])).lower()

    def match(self, kind, raw, query='', status='all', types=()):
        """Does the item pass the search words, the status ('all', 'used',
        'unused', 'problem') and the drum types (empty = every type)?"""
        if status == 'used' and not self.used(kind, raw):
            return False
        if status == 'unused' and self.used(kind, raw):
            return False
        if status == 'problem' and (kind == 'finst' or
                                    not self.item(kind, raw).problems):
            return False
        if types:
            if kind == 'kit':
                if not any(t in types for _p, _n, t in self.kit(raw).pads):
                    return False
            elif (self.inst_type(raw) if kind == 'finst' else
                  self.item(kind, raw).type) not in types:
                return False
        if query:
            hay = self.text(kind, raw)
            return all(w in hay for w in query.lower().split())
        return True

    # ---- groups and totals ---------------------------------------------
    def families(self, ids):
        """[(base name, type, [ids])] of samples that are takes of the same
        drum, by drum type then name; takes in order."""
        groups = {}
        for si in ids:
            s = self.sample(si)
            groups.setdefault((TYPE_ORDER[s.type], s.base.lower()),
                              []).append(si)
        out = []
        for key in sorted(groups):
            g = sorted(groups[key], key=lambda i: (
                self.sample(i).take or 0, self.sample(i).robin, i))
            s = self.sample(g[0])
            out.append((s.base, s.type, g))
        return out

    def problems(self):
        """[(kind, id)] of everything that needs attention."""
        if self._bad is None:
            self._bad = [(kind, i) for kind, ids in (
                ('kit', self.kit_ids), ('inst', self.inst_ids),
                ('sample', self.sample_ids))
                for i in ids if self.item(kind, i).problems]
        return self._bad

    def size(self, ids):
        return sum(self.sample(i).bytes for i in ids)

    def unused_samples(self):
        return [i for i in self.sample_ids if not self.used('sample', i)]


def size_text(n):
    """Bytes for people: '820 KB', '4.1 MB', '160 MB'."""
    if n < 1000 * 1000:
        return '%d KB' % max(1, round(n / 1000.0)) if n else '0 KB'
    mb = n / 1e6
    return '%.1f MB' % mb if mb < 10 else '%d MB' % round(mb)


def runs(nums):
    """'1, 3-5' for [1, 3, 4, 5]."""
    out = []
    for n in sorted(set(nums)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ', '.join('%d' % a if a == b else '%d-%d' % (a, b)
                     for a, b in out)
