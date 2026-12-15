"""mps10_factory.py — the MPS-10's factory (preset) samples and INSTs.

The names of the built-in sounds are not in any Korg document: the preset
list only has kits and INSTs, and Korg's own web editor (mps10.korg.com)
asks the connected device for them. This does the same over SysEx
(MPS10_MIDIimp.txt):

* PARAMETER DUMP REQUEST (72) for object 0 SAMPLE, targets 0x0000-0x23FF
  (Preset Sample1 0x0000-0x1FFF, Preset Sample2 0x2000-0x23FF). The answer
  is the 64-byte TABLE 3 record: name 0-23, End Point 28-31, Loop 36,
  BPM 40-41, Category 42, Flag 43 (FF = no sample in that slot).
* Object 1 INSTRUMENT, targets 0x0000-0x0BB7: 544-byte TABLE 2 record, name
  0-23, Category 28, Flag 29, sample number of each block at 32+84+16*b
  (OSC1) and 288+84+16*b (OSC2).
* Objects 7 / 8 SAMPLE / INSTRUMENT CATEGORY, targets 0-127 (P000-P127):
  TABLE 4, name 0-23, Flag 24.

Reading everything once takes a minute or two; the result is kept in
``factory_catalog.json`` in the repository root (gitignored, it describes
your device). The editor uses it to name preset sounds, to list them in the
library's FACTORY tab and to let INST blocks point at factory samples.

The audio of factory samples never leaves the device: to hear one, the
editor plays it *on* the MPS-10 (see gui/controllers/factory.py).

    python3 utilities/mps10_factory.py show [text]     # list what is known
    python3 utilities/mps10_factory.py read            # read from the MPS-10
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CATALOG_PATH = os.environ.get('MPS10_FACTORY_CATALOG') or \
    os.path.join(ROOT, 'factory_catalog.json')

O_SAMPLE, O_INST, O_SCAT, O_ICAT = 0, 1, 7, 8
SAMPLE_COUNT = 0x2400           # preset samples 0x0000-0x23FF
INST_COUNT = 0x0BB8             # preset INSTs 0x0000-0x0BB7
CAT_COUNT = 128                 # preset categories P000-P127
OSC_BASES = (32, 288)
KEYS = {O_SAMPLE: 'samples', O_INST: 'insts', O_SCAT: 'sample_cats',
        O_ICAT: 'inst_cats'}
COUNTS = {O_SAMPLE: SAMPLE_COUNT, O_INST: INST_COUNT, O_SCAT: CAT_COUNT,
          O_ICAT: CAT_COUNT}


def _name(rec):
    return bytes(rec[:24]).split(b'\x00')[0].decode('ascii', 'replace') \
        .rstrip()


def _u16(rec, o):
    return rec[o] | (rec[o + 1] << 8)


def _u32(rec, o):
    return rec[o] | (rec[o + 1] << 8) | (rec[o + 2] << 16) | (rec[o + 3] << 24)


def parse_sample(rec):
    """TABLE 3 record -> dict, or None for an empty slot."""
    if len(rec) < 44 or rec[43] == 0xFF:
        return None
    bpm = _u16(rec, 40)
    return {'name': _name(rec), 'cat': rec[42], 'frames': _u32(rec, 28) + 1,
            'loop': bool(rec[36]), 'bpm': round(bpm / 100.0, 2)
            if 3000 <= bpm <= 30000 else 0}


def parse_inst(rec):
    """TABLE 2 record -> dict (with the sample numbers its blocks use), or
    None for an empty slot."""
    if len(rec) < 30 or rec[29] == 0xFF:
        return None
    samples = []
    for k, base in enumerate(OSC_BASES):
        if k == 1 and (len(rec) < 28 or not rec[27]):
            break                               # OSC2 off
        for b in range(8):
            o = base + 84 + 16 * b
            if o + 2 <= len(rec):
                sn = _u16(rec, o)
                if sn and sn not in samples:
                    samples.append(sn)
    return {'name': _name(rec), 'cat': rec[28], 'samples': samples}


def parse_cat(rec):
    if len(rec) < 25 or rec[24] == 0xFF:
        return None
    return _name(rec)


class Catalog(object):
    """What is known about the factory sounds. Maps use int keys."""

    def __init__(self, path=CATALOG_PATH):
        self.path = path
        self.samples, self.insts = {}, {}
        self.sample_cats, self.inst_cats = {}, {}
        self.complete = {}              # 'samples' -> True once fully read
        self.system = ''
        self.read_at = ''

    # ---- files -----------------------------------------------------------
    @classmethod
    def load(cls, path=CATALOG_PATH):
        c = cls(path)
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return c
        for key in ('samples', 'insts', 'sample_cats', 'inst_cats'):
            setattr(c, key, {int(k): v for k, v in d.get(key, {}).items()})
        c.complete = dict(d.get('complete', {}))
        c.system = d.get('system', '')
        c.read_at = d.get('read_at', '')
        return c

    def save(self, path=None):
        path = path or self.path
        d = {'about': 'MPS-10 factory sounds, read from the device by '
                      'utilities/mps10_factory.py',
             'system': self.system, 'read_at': self.read_at,
             'complete': self.complete}
        for key in ('samples', 'insts', 'sample_cats', 'inst_cats'):
            d[key] = {str(k): v for k, v in sorted(getattr(self, key).items())}
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(d, fh, indent=0, sort_keys=False)
        os.replace(tmp, path)

    def is_empty(self):
        return not (self.samples or self.insts)

    # ---- names -----------------------------------------------------------
    def sample_name(self, sn):
        s = self.samples.get(sn)
        return s['name'] if s else None

    def inst_name(self, num):
        i = self.insts.get(num)
        return i['name'] if i else None

    def cat_name(self, kind, cat):
        """Category name for a sample ('sample') or INST ('inst') category
        byte: P000-P127 from the catalog, U000-U127 as 'User NNN'."""
        if cat >= 0x80:
            return 'User %03d' % (cat - 0x80)
        cats = self.sample_cats if kind == 'sample' else self.inst_cats
        return cats.get(cat) or 'P%03d' % cat

    def sample_users(self, sn):
        """Factory INSTs that play factory sample *sn*."""
        return sorted(n for n, i in self.insts.items()
                      if sn in i.get('samples', ()))

    def listing(self, kind, text=''):
        """[(number, category name, name)] sorted by category, then
        number; *text* filters on either name. Before the device has been
        read, INSTs come from the printed preset list (preset_list_insts)."""
        if kind == 'inst' and not self.insts:
            t = text.strip().lower()
            return [x for x in preset_list_insts()
                    if not t or t in x[2].lower() or t in x[1].lower()]
        src = self.samples if kind == 'sample' else self.insts
        cat_order = {}
        cats = self.sample_cats if kind == 'sample' else self.inst_cats
        for n, c in enumerate(sorted(cats)):
            cat_order[c] = n
        t = text.strip().lower()
        out = []
        for num, d in src.items():
            cn = self.cat_name(kind, d.get('cat', 0))
            if t and t not in d['name'].lower() and t not in cn.lower():
                continue
            out.append((cat_order.get(d.get('cat', 0), 999), num, cn,
                        d['name']))
        out.sort()
        return [(num, cn, name) for _o, num, cn, name in out]


def preset_list_insts():
    """[(number, category, name)] from Korg's printed preset list
    (MPS-10_Preset_List, via mps10_presets.py): names and categories are
    Korg's, the numbers assume the printed order is the INST order (not yet
    checked on a device). No sample names: the list has none."""
    try:
        import mps10_presets as P
    except Exception:
        return []
    names = getattr(P, 'PRESET_INST_NAMES', [])
    cats = getattr(P, 'PRESET_INST_CATEGORIES', [])
    return [(n, cats[n] if n < len(cats) else '', nm)
            for n, nm in enumerate(names) if n > 0]


_shared = None


def shared(reload=False):
    """The catalog in factory_catalog.json, loaded once and shared (the
    bank's labels and the editor use the same object)."""
    global _shared
    if _shared is None or reload:
        _shared = Catalog.load()
    return _shared


def set_shared(cat):
    global _shared
    _shared = cat


class Reader(object):
    """Reads the catalog from the device, a few requests at a time.

    Drive it from wherever MIDI arrives: ``start(send)`` once, then
    ``feed(parsed)`` for each parsed message (mps10_midi.parse) and
    ``tick()`` every few tens of ms (resends lost requests). ``done`` turns
    True at the end; ``progress()`` gives (done, total)."""

    WINDOW = 32             # requests in flight (Korg's editor: 100)
    TIMEOUT = 1.0           # s before a request is sent again
    TRIES = 3

    def __init__(self, catalog, g=9, parts=(O_SCAT, O_ICAT, O_SAMPLE,
                                             O_INST), clock=time.time):
        self.cat, self.g, self.clock = catalog, g, clock
        self.todo = [(o, t) for o in parts for t in range(COUNTS[o])]
        self.todo.reverse()                         # pop() from the front
        self.total = len(self.todo)
        self.parts = parts
        self.flying = {}                            # (o, t) -> (time, tries)
        self.finished = 0
        self.missed = []
        self.done = False
        self.cancelled = False
        self.send = None
        for o in parts:
            getattr(catalog, KEYS[o]).clear()
            catalog.complete[KEYS[o]] = False

    def start(self, send):
        self.send = send
        self._fill()

    def _request(self, key, tries):
        import mps10_midi as MIDI
        self.flying[key] = (self.clock(), tries)
        self.send(MIDI.dump_request(key[0], key[1], self.g))

    def _fill(self):
        while len(self.flying) < self.WINDOW and self.todo:
            self._request(self.todo.pop(), 1)
        if not self.flying and not self.todo and not self.done:
            self._finish()

    def _finish(self):
        self.done = True
        if not self.cancelled:
            for o in self.parts:
                self.cat.complete[KEYS[o]] = True
        self.cat.read_at = time.strftime('%Y-%m-%d %H:%M')

    def feed(self, m):
        """A parsed MIDI message. True when the reader used it."""
        if self.done or not m or m.get('kind') != 'dump':
            return False
        key = (m['object'], m['target'])
        if key not in self.flying:
            return False
        del self.flying[key]
        rec = m['data']
        o, t = key
        if o == O_SAMPLE:
            v = parse_sample(rec)
        elif o == O_INST:
            v = parse_inst(rec)
        else:
            v = parse_cat(rec)
        if v is not None:
            getattr(self.cat, KEYS[o])[t] = v
        self.finished += 1
        self._fill()
        return True

    def tick(self):
        if self.done or self.send is None:
            return
        now = self.clock()
        for key, (t0, tries) in list(self.flying.items()):
            if now - t0 < self.TIMEOUT:
                continue
            if tries >= self.TRIES:
                del self.flying[key]
                self.missed.append(key)
                self.finished += 1
            else:
                self._request(key, tries + 1)
        self._fill()

    def cancel(self):
        self.cancelled = True
        self.todo = []
        self.flying = {}
        self._finish()

    def progress(self):
        return self.finished, self.total


# ------------------------------------------------------------ CLI ---------
def _read_cli(port=None):
    import mps10_midi as MIDI
    mido = MIDI.backend()
    if mido is None:
        sys.exit(MIDI.INSTALL_HINT)
    ins, outs = MIDI.list_ports(mido)
    out = port or next((n for n in outs if 'MPS' in n.upper()), None)
    inp = next((n for n in ins if 'MPS' in n.upper()), None)
    if not out or not inp:
        sys.exit('No MPS-10 MIDI port found. Ports: %s' % ', '.join(outs))
    c = MIDI.Connection.open(out, inp)
    try:
        c.send(MIDI.inquiry())
        t0 = time.time()
        g = None
        while time.time() - t0 < 3 and g is None:
            for d in c.poll():
                m = MIDI.parse(d)
                if m and m['kind'] == 'identity':
                    g = m['channel']
                    system = m['system']
            time.sleep(0.02)
        if g is None:
            sys.exit('The MPS-10 did not answer on %s.' % out)
        cat = Catalog.load()
        cat.system = system
        r = Reader(cat, g)
        r.start(c.send)
        last = 0
        while not r.done:
            for d in c.poll():
                r.feed(MIDI.parse(d))
            r.tick()
            n, tot = r.progress()
            if n - last >= 200 or r.done:
                last = n
                print('%5d / %d' % (n, tot))
            time.sleep(0.005)
        cat.save()
        print('%d factory samples, %d factory INSTs -> %s' % (
            len(cat.samples), len(cat.insts), cat.path))
    finally:
        c.close()


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    if argv[0] == 'read':
        _read_cli(argv[1] if len(argv) > 1 else None)
        return 0
    if argv[0] == 'show':
        cat = Catalog.load()
        if cat.is_empty():
            print('No catalog yet: run "read" with the MPS-10 connected.')
            return 1
        text = ' '.join(argv[1:])
        for kind, tag in (('inst', 'INST'), ('sample', 'SAMPLE')):
            for num, cn, name in cat.listing(kind, text):
                print('%-6s %5d  %-20s %s' % (tag, num, cn, name))
        return 0
    print(__doc__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
