"""
mps10_import.py — build MPS-10 samples, INSTs and kits from folders of WAVs.

No GUI here; mps10_gui.py drives it. Three steps, each usable on its own:

1. **Plan an INST** from 1+ WAV files (`plan_inst`): the files are grouped into
   velocity groups (a ``V3`` folder or ``_V3`` in the file name; otherwise, in
   "auto" mode, numbered files become velocity layers) and round robins
   (``_a``/``_b`` ... inside a group), then fitted into the device's limits:
   8 sample blocks per OSC, velocity layers filled from block A with the
   loudest layer first, exactly like INSTs made on the MPS-10 itself.
   With more than 8 blocks' worth of material, OSC2 can hold the softer half
   (``use_osc2``): OSC1 is faded out below the split velocity and OSC2 above
   it with each OSC's velocity curve. That trick is not yet verified on the
   device, so it is optional.
2. **Find INSTs in a folder tree** (`scan_folder`): a folder whose subfolders
   are velocity folders (``... V1``, ``... V2``) is one INST; any other folder
   with WAVs in it is one INST, or one INST per file when it looks like a
   loop folder (``LOOP`` in the path or ``_120_BPM`` in the names).
3. **Apply** (`apply_plan`, `make_kits`): copy the WAVs used into the bank's
   SAMPLE folder, create the sample records (WAV number == sample number, as
   in every export we have seen), create the INSTs, and lay INSTs out on kit
   pads by drum type (kick, snare, toms, cymbals, hi-hat ...).

Nothing here writes the .dat files; the edits stay in the in-memory Bank
until the user presses WRITE / Save copy. Copied WAVs are recorded in
``bank.new_wavs`` so Revert can delete them again.
"""
import os
import re
import shutil
import wave

import mps10_format as F
import mps10_settings as S

MAX_BLOCKS = 8
NAME_OK = re.compile(r'[^A-Za-z0-9 _\-\.\+\(\)#&]')
VEL_DIR = re.compile(r'(?:^|[\s_\-])V(\d{1,2})$', re.I)
VEL_FILE = re.compile(r'(?:^|[\s_\-])V(\d{1,2})(?=[\s_\-]|$)', re.I)
RR_FILE = re.compile(r'[\s_\-]([a-zA-Z])$')
NUM_TAIL = re.compile(r'[\s_\-](\d{1,3})$')
BPM_FILE = re.compile(r'(\d{2,3}(?:\.\d+)?)[\s_\-]?BPM', re.I)


def is_wav(name):
    return name.lower().endswith('.wav') and not name.startswith('._')


def clean_name(s, size=24):
    """Device-safe record name (the manual asks for alphanumeric names)."""
    s = NAME_OK.sub('', s.replace('/', ' ')).strip()
    return (s or 'NONAME')[:size]


def short_name(stem, size=24):
    """Fit a file name into *size* characters without losing the parts that
    tell samples apart: the first token and the last two (e.g. ``V3_a``) are
    kept, vowels are squeezed out of the middle tokens first, then the middle
    is cut. ``JR_SDD2_HAT_A_HALF_OPEN_V1_a`` -> ``JR_SDD2_HAT_A_HLF_OPN_V1_a``
    shortened further if needed."""
    stem = clean_name(stem, 200)
    if len(stem) <= size:
        return stem
    # 'SDD 2 ...' -> 'SDD2 ...' before touching any word
    stem = re.sub(r'(?<=[A-Za-z])[ _](?=\d+(?:[ _\-]|$))', '', stem, count=1)
    if len(stem) <= size:
        return stem
    toks = re.split(r'([_\s\-])', stem)
    words = toks[0::2]
    seps = toks[1::2] + ['']
    keep_tail = 2 if len(words) > 3 else 1

    def join(ws):
        return ''.join(w + seps[i] for i, w in enumerate(ws)).rstrip('_ -')
    mid = list(range(1, len(words) - keep_tail))
    while len(join(words)) > size:
        cands = [i for i in mid if re.search(r'(?<=.)[AEIOUaeiou]', words[i])]
        if not cands:
            break
        i = max(cands, key=lambda k: len(words[k]))
        words[i] = words[i][0] + re.sub(r'[AEIOUaeiou]', '', words[i][1:])
    out = join(words)
    if len(out) > size:
        tail = join(words[-keep_tail:]) if keep_tail else ''
        head = join(words[:-keep_tail])[:size - len(tail) - 1].rstrip('_ -')
        out = (head + '_' + tail)[:size] if head else stem[:size]
    return out


def wav_info(path):
    """(frames, rate, channels, sample width) or None."""
    try:
        w = wave.open(path)
        info = (w.getnframes(), w.getframerate(), w.getnchannels(),
                w.getsampwidth())
        w.close()
        return info
    except Exception:
        return None


def wav_problem(path):
    """Why a WAV cannot be imported, in plain words ('' when it can)."""
    name = os.path.basename(path)
    try:
        w = wave.open(path)
        n = w.getnframes()
        w.close()
    except OSError as e:
        return '%s could not be opened: %s' % (name, e.strerror or e)
    except Exception as e:
        t = str(e)
        if 'unknown format: 3' in t:
            why = ('is a 32-bit float WAV, which the MPS-10 cannot play. '
                   'Export it as 24-bit PCM')
        elif 'unknown format' in t:
            why = ('is a kind of WAV the editor cannot read (%s). Export it '
                   'as plain 24-bit PCM' % t)
        else:
            why = 'is not a readable WAV file'
        return '%s %s.' % (name, why)
    return '' if n else '%s has no sound in it.' % name


# ------------------------------------------------------------ grouping -----
def _stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]


def velocity_of(path):
    """Velocity number from the parent folder (``SNARE V3``) or the file name
    (``SNARE_V3_a``), else None."""
    m = VEL_DIR.search(os.path.basename(os.path.dirname(path)).strip())
    if m:
        return int(m.group(1))
    m = VEL_FILE.search(_stem(path))
    return int(m.group(1)) if m else None


def group_files(paths, mode='auto'):
    """Group WAVs into velocity groups, soft -> loud, each a list of round
    robins. mode: 'auto' | 'velocity' (every file its own layer) |
    'roundrobin' (one layer, all files are round robins)."""
    paths = sorted(paths, key=lambda p: _natural(p))
    if mode == 'roundrobin':
        return [paths]
    if mode == 'velocity':
        return [[p] for p in paths]
    vel = {}
    untagged = []
    for p in paths:
        v = velocity_of(p)
        if v is None:
            untagged.append(p)
        else:
            vel.setdefault(v, []).append(p)
    groups = [sorted(vel[v], key=lambda p: _natural(_stem(p)))
              for v in sorted(vel)]
    if untagged:
        # numbered files (CRASH_1 .. CRASH_7) read as velocity layers; files
        # with a letter tail (HIT_a, HIT_b) as round robins of one layer
        if all(RR_FILE.search(_stem(p)) for p in untagged) and \
                len(untagged) > 1:
            groups.append(untagged)
        else:
            groups.extend([[p] for p in untagged])
    return groups


def _pick_evenly(items, n):
    """n items spread evenly over the list, always keeping first and last."""
    if n >= len(items):
        return list(items)
    if n == 1:
        return [items[-1]]
    return [items[round(i * (len(items) - 1) / float(n - 1))] for i in range(n)]


def fit_osc(groups, blocks=MAX_BLOCKS):
    """Fit velocity groups (soft -> loud) into one OSC's blocks.
    Returns layers soft -> loud: [[path, ...round robins], ...]."""
    groups = [g for g in groups if g]
    if not groups:
        return []
    groups = _pick_evenly(groups, min(len(groups), blocks))
    n = len(groups)
    rr = [1] * n
    spare = blocks - n
    # hand out spare blocks as extra round robins, loudest layers first
    while spare > 0:
        gave = False
        for i in reversed(range(n)):
            if spare and rr[i] < len(groups[i]):
                rr[i] += 1
                spare -= 1
                gave = True
        if not gave:
            break
    return [g[:rr[i]] for i, g in enumerate(groups)]


def velocity_bottoms(n, lo=1, hi=127):
    """Bottom velocity of n layers soft -> loud between lo and hi; for 8
    layers over 1..127 this gives 1, 17, ... 113 like the device's own INSTs."""
    span = hi - lo + 2
    return [lo + (k * span) // n for k in range(n)]


class InstPlan(object):
    """What one INST will look like before anything is written."""

    def __init__(self, name, paths, mode='auto', use_osc2=True,
                 loop=False):
        self.name = short_name(name)
        self.source = name              # full name, for drum roles
        self.paths = list(paths)
        self.mode = mode
        self.loop = loop
        self.include = True
        groups = group_files(paths, mode)
        self.groups = groups
        total = sum(min(len(g), MAX_BLOCKS) for g in groups)
        self.osc2 = bool(use_osc2) and (len(groups) > MAX_BLOCKS or
                                        (total > MAX_BLOCKS and len(groups) > 1))
        if self.osc2:
            g16 = _pick_evenly(groups, min(len(groups), 2 * MAX_BLOCKS))
            half = len(g16) // 2
            self.soft = fit_osc(g16[:half])          # OSC2
            self.loud = fit_osc(g16[half:])          # OSC1
        else:
            self.soft = []
            self.loud = fit_osc(groups)
        n = len(self.soft) + len(self.loud)
        bottoms = velocity_bottoms(n) if n else []
        self.soft_bottoms = bottoms[:len(self.soft)]
        self.loud_bottoms = bottoms[len(self.soft):]
        self.split = self.loud_bottoms[0] if self.soft and self.loud else None

    @classmethod
    def from_zones(cls, name, zones, use_osc2=True):
        """Plan from velocity zones [(path, vel_min, vel_max)] as a
        sampler preset defines them. Zones with the same range become round
        robins; each chosen layer keeps the zone's own bottom velocity."""
        byrange = {}
        for path, lo, hi in zones:
            byrange.setdefault((int(lo), int(hi)), []).append(path)
        keys = sorted(byrange)
        groups = [byrange[k] for k in keys]
        vmin = {p: k[0] for k in keys for p in byrange[k]}
        plan = cls(name, [], 'auto', False)
        plan.paths = [p for g in groups for p in g]
        plan.groups = groups
        total = sum(min(len(g), MAX_BLOCKS) for g in groups)
        plan.osc2 = bool(use_osc2) and (len(groups) > MAX_BLOCKS or
                                        (total > MAX_BLOCKS and len(groups) > 1))
        if plan.osc2:
            g16 = _pick_evenly(groups, min(len(groups), 2 * MAX_BLOCKS))
            half = len(g16) // 2
            plan.soft, plan.loud = fit_osc(g16[:half]), fit_osc(g16[half:])
        else:
            plan.soft, plan.loud = [], fit_osc(groups)
        bottoms = [vmin[l[0]] for l in plan.soft + plan.loud]
        if bottoms:
            bottoms[0] = 1
            for i in range(1, len(bottoms)):        # keep them rising
                bottoms[i] = max(bottoms[i], bottoms[i - 1] + 1)
        plan.soft_bottoms = bottoms[:len(plan.soft)]
        plan.loud_bottoms = bottoms[len(plan.soft):]
        plan.split = plan.loud_bottoms[0] if plan.soft and plan.loud else None
        return plan

    @property
    def used(self):
        return [p for layer in self.soft + self.loud for p in layer]

    def summary(self):
        def part(layers):
            rr = sorted(set(len(l) for l in layers))
            return '%d vel x %s RR' % (len(layers),
                                        '/'.join(str(r) for r in rr))
        s = part(self.loud)
        if self.soft:
            s = 'OSC1 %s + OSC2 %s (split at %d)' % (s, part(self.soft),
                                                      self.split)
        return '%s, %d of %d files' % (s, len(self.used), len(self.paths))


def plan_lines(plan):
    """Human-readable layout of a plan for previews: one line per velocity
    layer, loudest first, with the WAVs on its blocks (A-H in order)."""
    if not plan.used:
        return ['(no WAV files)']
    out = []

    def osc(label, layers, bottoms, top):
        blk = 0
        for i in reversed(range(len(layers))):         # loudest first
            names = []
            for p in layers[i]:
                names.append('%s %s' % ('ABCDEFGH'[blk], short_name(_stem(p))))
                blk += 1
            rr = '  round robin' if len(layers[i]) > 1 else ''
            out.append('%s vel %3d-%3d%s: %s' % (label, bottoms[i], top, rr,
                                                 ', '.join(names)))
            top = bottoms[i] - 1
    osc('OSC1', plan.loud, plan.loud_bottoms, 127)
    if plan.soft:
        osc('OSC2', plan.soft, plan.soft_bottoms, plan.split - 1)
    left = len(plan.paths) - len(plan.used)
    if left:
        out.append('%d file(s) left out: each OSC holds 8 blocks' % left)
    return out


# ------------------------------------------------------------ scanning -----
def _wavs_in(d):
    try:
        return sorted(os.path.join(d, f) for f in os.listdir(d) if is_wav(f))
    except OSError:
        return []


def _subdirs(d):
    try:
        return sorted(os.path.join(d, f) for f in os.listdir(d)
                      if not f.startswith('.') and
                      os.path.isdir(os.path.join(d, f)))
    except OSError:
        return []


def _has_wavs(d):
    for _root, _dirs, files in os.walk(d):
        if any(is_wav(f) for f in files):
            return True
    return False


def _looks_loop(d, wavs):
    if 'LOOP' in d.upper():
        return True
    return sum(1 for p in wavs if BPM_FILE.search(_stem(p))) > len(wavs) / 2.0


def scan_folder(root, use_osc2=True):
    """Find INSTs in a folder tree. Returns a list of InstPlan."""
    plans = []

    def visit(d):
        subs = [s for s in _subdirs(d) if _has_wavs(s)]
        vel_subs = [s for s in subs if VEL_DIR.search(os.path.basename(s))
                    and not [x for x in _subdirs(s) if _has_wavs(x)]]
        direct = _wavs_in(d)
        if len(vel_subs) >= 2:
            files = [p for s in vel_subs for p in _wavs_in(s)]
            plans.append(InstPlan(os.path.basename(d), files, 'auto',
                                  use_osc2))
            for s in subs:
                if s not in vel_subs:
                    visit(s)
            if direct:
                plans.append(InstPlan(os.path.basename(d) + ' X', direct,
                                      'auto', use_osc2))
            return
        if direct:
            if _looks_loop(d, direct):
                for p in direct:
                    plans.append(InstPlan(_stem(p), [p], 'auto', False,
                                          loop=True))
            else:
                plans.append(InstPlan(os.path.basename(d), direct, 'auto',
                                      use_osc2))
        for s in subs:
            visit(s)

    visit(root)
    # loops are many and rarely wanted all at once: start them unticked
    for p in plans:
        if p.loop:
            p.include = False
    return plans


# ------------------------------------------------------------ applying -----
def ensure_category(bank, kind, name):
    """Category byte (0x80 + index) for a user category called *name* in
    bank buffer *kind* ('instcategory' / 'samplecategory'), created if
    missing. Falls back to 0x80 (U000) when the file is absent or full."""
    buf = bank.buf.get(kind)
    if buf is None or not name:
        return 0x80
    name = clean_name(name)
    for ci in range(F.CATEGORY_COUNT):
        if F.is_valid(buf, 'category', ci) and \
                F.read_name(buf, 'category', ci).lower() == name.lower():
            return 0x80 + ci
    ci = F.find_free_slot(buf, 'category')
    if ci is None:
        return 0x80
    o = F.record_offset('category', ci)
    for i in range(o, o + F.CATEGORY_REC):
        buf[i] = 0
    F.set_field(buf, o, 'name', name, 24)
    buf[o + 24] = 0
    bank.mark_dirty(kind)
    return 0x80 + ci


def _existing_sample(bank, name, frames):
    buf = bank.buf['sample']
    for si in range(F.SAMPLE_COUNT):
        if F.is_valid(buf, 'sample', si) and \
                F.read_name(buf, 'sample', si) == name and \
                F.get_field(buf, F.record_offset('sample', si) + 28,
                            'u32') + 1 == frames:
            return si
    return None


def _free_sample_slot(bank, start=0):
    """First sample index >= start with no record AND no NNNN.WAV on disk,
    so the WAV number can equal the sample number."""
    buf = bank.buf['sample']
    sdir = os.path.join(bank.path, S.sample_subdir())
    for si in range(start, F.SAMPLE_COUNT):
        if F.is_valid(buf, 'sample', si):
            continue
        if os.path.exists(os.path.join(sdir, '%04d.WAV' % si)) or \
                os.path.exists(os.path.join(sdir, '%04d.wav' % si)):
            continue
        return si
    return None


def add_sample(bank, src, category=0x80, cache=None, report=None):
    """Copy *src* into the bank as a new sample (or reuse an identical one
    already there). Returns the sample NUMBER (0x2400 + index)."""
    if cache is not None and src in cache:
        return cache[src]
    why = wav_problem(src)
    if why:
        raise ValueError(why)
    info = wav_info(src)
    if info is None:
        raise ValueError('Not a readable WAV: %s' % src)
    frames, rate, ch, width = info
    name = short_name(_stem(src))
    si = _existing_sample(bank, name, frames)
    if si is None:
        si = _free_sample_slot(bank, getattr(bank, '_next_sample', 0))
        if si is None:
            raise ValueError('No free sample slots left.')
        sdir = os.path.join(bank.path, S.sample_subdir())
        os.makedirs(sdir, exist_ok=True)
        dest = os.path.join(sdir, '%04d.WAV' % si)
        try:
            shutil.copyfile(src, dest)
        except OSError:
            if os.path.exists(dest):         # half a WAV, on a full disk
                os.remove(dest)
            raise
        bank.new_wavs.append(dest)
        if hasattr(bank, 'register_wav'):
            bank.register_wav(dest)
        bpm = 0
        m = BPM_FILE.search(name)
        if m:
            bpm = int(round(float(m.group(1)) * 100))
            if not 3000 <= bpm <= 30000:
                bpm = 0
        F.create_sample_record(bank.buf['sample'], si, name, frames,
                               bpm=bpm, category=category)
        bank.mark_dirty('sample')
        bank._next_sample = si + 1
        if report is not None and (rate, ch, width) != (48000, 2, 3):
            report.append('%s is %d Hz / %d ch / %d-bit (the MPS-10\'s own '
                          'samples are 48 kHz / stereo / 24-bit)'
                          % (os.path.basename(src), rate, ch, 8 * width))
    num = F.SAMPLE_USER_BASE + si
    if cache is not None:
        cache[src] = num
    return num


def _write_osc(buf, o, osc_base, layers, bottoms, numbers):
    """Fill one OSC: layer 1 = loudest, blocks in order from A."""
    b = o + osc_base
    rows = list(zip(layers, bottoms))[::-1]        # loud -> soft
    blk = 0
    for li in range(8):
        if li < len(rows):
            layer, bottom = rows[li]
            buf[b + 20 + 8 * li] = bottom
            buf[b + 21 + 8 * li] = len(layer) - 1
            for path in layer:
                F.set_field(buf, b + 84 + 16 * blk, 'u16', numbers[path])
                blk += 1
        else:
            buf[b + 20 + 8 * li] = 0
            buf[b + 21 + 8 * li] = 0


class BadWav(ValueError):
    """An INST's WAVs cannot be used; others in a batch still can."""


def apply_plan(bank, plan, inst_category=0x80, sample_category=0x80,
               cache=None, report=None):
    """Import the plan's WAVs and create its INST. Returns the INST index."""
    if not bank.is_loaded('instrument') or not bank.is_loaded('sample'):
        raise ValueError('The bank has no instrument or sample file.')
    bad = [w for w in map(wav_problem, plan.used) if w]
    if bad:                         # before anything is copied
        raise BadWav('\n'.join(bad[:5]))
    if F.find_free_slot(bank.buf['instrument'], 'instrument') is None:
        raise ValueError('No free INST slots left.')
    numbers = {}
    for p in plan.used:
        numbers[p] = add_sample(bank, p, sample_category, cache, report)
    buf = bank.buf['instrument']
    idx = F.find_free_slot(buf, 'instrument')
    if idx is None:
        raise ValueError('No free INST slots left.')
    F.create_instrument_record(buf, idx, plan.name, category=inst_category)
    o = F.record_offset('instrument', idx)
    _write_osc(buf, o, F.OSC1_BASE, plan.loud, plan.loud_bottoms, numbers)
    if plan.loop:
        buf[o + F.OSC1_BASE + 1] = 2          # Repeat
        buf[o + F.OSC1_BASE + 0] = 1          # Alternate (required)
    if plan.soft:
        _write_osc(buf, o, F.OSC2_BASE, plan.soft, plan.soft_bottoms, numbers)
        buf[o + 27] = 1                       # OSC2 On
        s = plan.split
        # OSC1 silent below the split, OSC2 silent from the split up
        b1 = o + F.OSC1_BASE
        buf[b1 + 5:b1 + 8] = bytes([1, max(1, s - 1), s])
        buf[b1 + 8:b1 + 11] = bytes([0, 0, 100])
        b2 = o + F.OSC2_BASE
        buf[b2 + 5:b2 + 8] = bytes([1, max(1, s - 1), s])
        buf[b2 + 8:b2 + 11] = bytes([1, 100, 0])
    bank.mark_dirty('instrument')
    return idx


# ------------------------------------------------------------ kits ---------
# Pad indices: 0-9 = pads 1-10, 10-13 = triggers A-D, 14 = pedal. Order of
# preference per drum type follows the preset kits (pad 1 snare, 2 rim,
# 3 kick, 4-6 toms, 7 crash, 8 ride, 9 open hat, 10 closed hat, A kick).
ROLE_PADS = [
    ('kick', ('KICK', 'BD', 'BASS DRUM', 'BASS'), [2]),
    ('rim', ('RIM', 'SIDE', 'STICK', 'XSTICK'), [1]),
    ('snare', ('SNARE', 'SD'), [0]),
    ('tom', ('TOM',), [3, 4, 5]),
    ('crash', ('CRASH', 'SPLASH', 'CHINA'), [6]),
    ('ride', ('RIDE',), [7]),
    ('hhopen', ('OPEN',), [8]),
    ('hhfoot', ('FOOT', 'PEDAL'), []),
    ('hhclosed', ('HIHAT', 'HI HAT', 'HAT', 'HHT', 'HH'), [9]),
]
# pads 1-10 first; triggers A-D and the pedal only when the pads are full
FREE_ORDER = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]


def drum_role(name):
    u = ' %s ' % re.sub(r'[_\-]', ' ', name.upper())
    for role, words, _pads in ROLE_PADS:
        if any((' %s ' % w) in u or (w in u and len(w) > 3) for w in words):
            if role == 'hhopen' and not any(h in u for h in ('HAT', 'HH', 'HHT')):
                continue
            if role == 'hhfoot' and not any(h in u for h in ('HAT', 'HH', 'HHT')):
                continue
            return role
    return None


def _tom_rank(name):
    u = name.upper()
    for k, w in enumerate(('HI', 'MID', 'MED', 'LO', 'FLOOR')):
        if re.search(r'\b%s' % w, u):
            return k
    return 9


def layout_kit(insts, template=None):
    """Assign (inst_idx, name) pairs to pads. Returns ({pad: inst_idx},
    leftovers) — leftovers are what did not fit the 15 pads. *template*
    {role: [pads]} (a saved kit template) overrides where roles go."""
    want_of = {r: list(p) for r, _w, p in ROLE_PADS}
    want_of['tom'] = [3, 4, 5]
    want_of.update(template or {})
    pads = {}
    rest = []
    variant = re.compile(r'HALF|TAPE|LITE|DBL|BELL|BUZZ|FLAM|SPLASH|ROLL|ALT')
    insts = sorted(insts, key=lambda x: (bool(variant.search(x[1].upper())),
                                         len(x[1])))
    toms = sorted([x for x in insts if drum_role(x[1]) == 'tom'],
                  key=lambda x: _tom_rank(x[1]))
    for x in insts:
        role = drum_role(x[1])
        if role == 'tom':
            continue
        want = want_of.get(role, [])
        free = [p for p in want if p not in pads]
        if free and not (role == 'snare' and re.search(
                r'BUZZ|FLAM|DBL|ROLL|DRAG|GHOST', x[1].upper())):
            pads[free[0]] = x[0]
        else:
            rest.append(x)
    for x in toms:
        free = [p for p in want_of['tom'] if p not in pads]
        if free:
            pads[free[0]] = x[0]
        else:
            rest.append(x)
    left = []
    for x in rest:
        free = [p for p in FREE_ORDER if p not in pads]
        if free:
            pads[free[0]] = x[0]
        else:
            left.append(x)
    return pads, left


HAT_WORD = re.compile(r'\b(?:HI ?HAT|HIHAT|HAT|HH|HHT)\b\s*([A-Z])?(?=\d|\b)')


def hat_group(name):
    """Hi-hat set of an INST name: 'A' for 'HIHAT A OPEN', 'B' for
    'HH B CLOSED', '' for a hat with no letter, None for no hat."""
    u = ' %s ' % re.sub(r'[_\-]', ' ', name.upper())
    m = HAT_WORD.search(u)
    if not m:
        return None
    letter = m.group(1) or ''
    if letter in ('O', 'C', 'F', 'H'):       # OPEN / CLOSED / FOOT / HALF
        rest = u[m.end(1) - 1:].split()
        if rest and len(rest[0]) > 1:
            letter = ''
    return letter


def choke_modes(pads_names):
    """{pad: mode} putting each hi-hat set in its own Exclusive group so a
    closed or foot hat cuts off the open hat, like the device's Pad Mode
    Exclusive1 / Exclusive2 (only two groups exist)."""
    sets = {}
    for pad, name in pads_names.items():
        g = hat_group(name)
        if g is not None:
            sets.setdefault(g, []).append(pad)
    modes = {}
    for n, g in enumerate(sorted(sets)[:2]):
        if len(sets[g]) < 2:
            continue
        for pad in sets[g]:
            modes[pad] = 1 + n                 # Exclusive1 / Exclusive2
    return modes


def free_kit_slot(bank, exclude=()):
    """A kit slot that is safe to fill: invalid, or still the untouched
    'Init Kit' with no pads assigned."""
    buf = bank.buf['kit']
    for k in range(F.KIT_COUNT):
        if k in exclude:
            continue
        o = F.record_offset('kit', k)
        if not F.is_valid(buf, 'kit', k):
            return k
        if F.read_name(buf, 'kit', k).strip().lower() == 'init kit' and \
                all(F.get_field(buf, o + 640 + 16 * p, 'u16') == 0
                    for p in range(15)):
            return k
    return None


def _template_kit(bank):
    buf = bank.buf['kit']
    for k in range(F.KIT_COUNT):
        if F.is_valid(buf, 'kit', k) and \
                F.read_name(buf, 'kit', k).strip().lower() == 'init kit':
            o = F.record_offset('kit', k)
            return bytes(buf[o:o + F.KIT_REC])
    return None


def make_kits(bank, insts, name, chokes=True, modes=None, pad_values=None,
              template=None):
    """Create as many kits as needed for [(inst_idx, inst_name)], named
    *name*, *name* 2 ... Returns the kit indices. *modes* {inst_idx: Pad
    Mode} overrides the automatic hi-hat chokes; *pad_values* {inst_idx:
    {'level': 0-100, 'pan': -16..16, 'pitch': cents}} sets pad values."""
    if not bank.is_loaded('kit'):
        raise ValueError('The bank has no kit file.')
    buf = bank.buf['kit']
    tmpl = _template_kit(bank)
    made = []
    todo = list(insts)
    n = 1
    while todo:
        k = free_kit_slot(bank, made)
        if k is None:
            raise ValueError('No free kit slots (all 100 are in use).')
        o = F.record_offset('kit', k)
        if tmpl:
            buf[o:o + F.KIT_REC] = tmpl
        else:
            buf[o:o + F.KIT_REC] = bytes(F.KIT_REC)
            buf[o + 24] = 100
            buf[o + 25] = 0xFF
            for p in range(15):
                buf[o + 640 + 16 * p + 4] = 80
        F.set_field(buf, o, 'name', clean_name(name if n == 1 else
                                               '%s %d' % (name[:21], n)), 24)
        buf[o + 26] = 0
        names = dict(todo)
        pads, todo = layout_kit(todo, template)
        for p in range(15):
            F.set_field(buf, o + 640 + 16 * p, 'u16', 0)
            buf[o + 640 + 16 * p + 9] = 0             # Pad Mode Normal
        for p, ii in pads.items():
            F.set_field(buf, o + 640 + 16 * p, 'u16', F.INST_USER_BASE + ii)
        if modes is not None:
            for p, ii in pads.items():
                buf[o + 640 + 16 * p + 9] = modes.get(ii, 0)
        elif chokes:
            for p, mode in choke_modes({p: names[ii] for p, ii in
                                        pads.items()}).items():
                buf[o + 640 + 16 * p + 9] = mode
        for p, ii in pads.items():
            v = (pad_values or {}).get(ii)
            if not v:
                continue
            po = o + 640 + 16 * p
            if 'level' in v:
                buf[po + 4] = max(0, min(100, int(v['level'])))
            if 'pan' in v:
                F.set_field(buf, po + 5, 's8', max(-16, min(16, int(v['pan']))))
            if 'pitch' in v:
                F.set_field(buf, po + 6, 's16',
                            max(-2400, min(1200, int(v['pitch']))))
        made.append(k)
        n += 1
    bank.mark_dirty('kit')
    return made
