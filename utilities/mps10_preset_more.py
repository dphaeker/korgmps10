"""
mps10_preset_more.py — drum presets from Logic, Kontakt and Battery, read
into the same PresetPad objects as the Ableton reader in mps10_preset.py.

    read_exs    Logic Sampler / EXS24          .exs
    read_patch  Logic Drum Machine Designer    .patch (a folder)
    read_ni     Kontakt / Battery 4            .nki / .nbkt

Every reader takes (path, search_root=None), returns [PresetPad] sorted by
note, and raises ValueError when the file is not one it understands.

What is DECODED from the files (checked against the Super Dead Drums
presets: Logic Sampler, two Drum Machine Designer patches, Kontakt 6.7.1 and
Battery 4.3): keys, velocity ranges, sample names, Kontakt / Battery gains,
cell names and voice groups, and the "max voices" of Logic groups.

Decoded, but those presets only hold the neutral value, so the scale is NOT
confirmed: pan (all formats), Logic zone / group volume, the Logic group
"exclusive" number, tuning, zones that span several keys, big-endian .exs.

What is INFERRED: pad names for .exs and .nki (from the WAV names of the
key, see _pad_names), and that a Kontakt voice group the file refers to but
does not describe is a one-voice (choke) group.

Not read: program / channel-strip master volume, envelopes, filters,
effects, scripts; choke for .patch (none found in those files).
"""
import math
import os
import plistlib
import re
import struct

from mps10_preset import PresetPad

_AUDIO = re.compile(r'\.(wav|wave|aif|aiff|aifc|caf|flac|ncw)$', re.I)
_DRUM = re.compile(r'^(kick|bd|snare|sn|sd|hat|hh|hihat|tom|ride|crash|'
                   r'cym|perc|clap|rim|cow|shaker|beat|fill|loop)s?\d*$', re.I)
_HAT = re.compile(r'\b(hh|hat|hihat|hi-hat)', re.I)
_MAX_UNPACKED = 256 * 1024 * 1024


# ------------------------------------------------------------ finding WAVs --
_walks = {}                     # search root -> {lower-case name: [paths]}


def _default_root(preset_dir):
    """The folder to search: the parent of a "presets" folder at or above
    the preset, else two folders up. Never the home folder or above it."""
    d = os.path.abspath(preset_dir)
    home = os.path.abspath(os.path.expanduser('~'))
    chain = [d]
    for _ in range(4):
        up = os.path.dirname(chain[-1])
        if up == chain[-1] or up == home or home.startswith(up + os.sep) \
                or up == os.sep:
            break
        chain.append(up)
    for i, c in enumerate(chain[:-1]):
        if os.path.basename(c).strip('_ ').lower() == 'presets':
            return chain[i + 1]
    return chain[min(2, len(chain) - 1)]


def _index(root):
    if root not in _walks:
        idx = {}
        for d, dirs, files in os.walk(root):
            dirs[:] = sorted(x for x in dirs if not x.startswith('.'))
            for f in sorted(files):
                if not f.startswith('.') and f.lower().endswith('.wav'):
                    idx.setdefault(f.lower(), []).append(os.path.join(d, f))
        _walks[root] = idx
    return _walks[root]


def find_wav(name, preset_dir, search_root=None, folder=''):
    """Path of the WAV called *name* (any stored folders are ignored), or
    None. Looks next to the preset, in a Samples folder beside it, then
    anywhere under *search_root*. When several files there share the name,
    the one whose parent folder is called *folder* wins."""
    name = re.split(r'[\\/]', name)[-1]
    if not name.lower().endswith('.wav') or name.startswith('.'):
        return None
    for d in (preset_dir, os.path.join(preset_dir, 'Samples')):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    hits = _index(os.path.abspath(search_root or
                                  _default_root(preset_dir))).get(
                                      name.lower(), [])
    for p in hits:
        if folder and os.path.basename(os.path.dirname(p)).lower() == \
                folder.lower():
            return p
    return hits[0] if hits else None


# --------------------------------------------------------------- building --
class _Zone(object):
    """One sample zone, whatever the format it came from."""

    def __init__(self, wav, key_lo, key_hi, vel_lo, vel_hi, root=None,
                 gain=1.0, pan=0.0, tune=0.0, choke=0, group='', folder=''):
        self.wav, self.folder = wav, folder
        self.key_lo, self.key_hi = key_lo, key_hi
        self.vel_lo, self.vel_hi = vel_lo, vel_hi
        self.root = root                # None = pitch does not follow keys
        self.gain, self.pan, self.tune = gain, pan, tune
        self.choke, self.group = choke, group


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _tokens(wav):
    return [t for t in re.split(r'[_\s]+', _AUDIO.sub('', wav)) if t]


def _pad_names(keyed):
    """{key: name} from the WAV names: words every sample of the preset
    starts with (a pack prefix like JR_SDD) are dropped, then the words all
    layers of the key share are kept without their layer numbers, so
    HAT_A1_OPEN .. HAT_A6_OPEN is "HAT A OPEN". A key with one sample keeps
    its whole name."""
    every = [_tokens(z.wav) for zs in keyed.values() for z in zs]
    cut = 0
    if len({tuple(t) for t in every}) > 1:
        while all(len(t) > cut + 1 for t in every) and \
                len({t[cut].lower() for t in every}) == 1 and \
                every[0][cut].isalpha() and not _DRUM.match(every[0][cut]):
            cut += 1
    out = {}
    for key, zs in keyed.items():
        toks = [_tokens(z.wav)[cut:] for z in zs]
        if len({tuple(t) for t in toks}) == 1:
            words = toks[0]
        else:
            words = []
            for col in zip(*toks):
                bare = {re.sub(r'\d+', '', c).lower() for c in col}
                if len(bare) == 1 and bare != {''}:
                    words.append(re.sub(r'\d+', '', col[0]))
        out[key] = ' '.join(words) or zs[0].group or 'PAD %d' % key[0]
    return out


def _build(zones, preset_dir, search_root, use_group_names=False):
    """[PresetPad]: one pad per key (or per key range)."""
    _walks.clear()              # files may have moved since the last read
    keyed = {}
    for z in zones:
        if z.vel_hi >= 1 and z.vel_lo <= z.vel_hi:
            keyed.setdefault((z.key_lo, z.key_hi), []).append(z)
    names = _pad_names(keyed)
    pads = []
    for (lo, hi), zs in sorted(keyed.items()):
        found, missing = [], 0
        for z in sorted(zs, key=lambda z: (z.vel_lo, z.vel_hi)):
            p = find_wav(z.wav, preset_dir, search_root, z.folder)
            if p:
                found.append((p, _clamp(z.vel_lo, 1, 127),
                              _clamp(z.vel_hi, 1, 127)))
            else:
                missing += 1
        top = max(zs, key=lambda z: z.vel_hi)   # a pad has one level / pan
        note = lo
        if hi > lo and top.root is not None and lo <= top.root <= hi:
            note = top.root
        tr = top.tune + (note - top.root if top.root is not None else 0)
        name = names[(lo, hi)]
        if use_group_names and top.group:
            name = top.group
        pads.append(PresetPad(name, note, top.choke, top.gain,
                              _clamp(top.pan, -1.0, 1.0), tr, found,
                              missing))
    _hats_first(pads)
    return pads


def _hats_first(pads):
    """Renumber choke groups 1, 2, .. with hi-hat groups first: the MPS-10
    has two exclusive groups and kit_modes() uses the two lowest."""
    order = sorted({p.choke for p in pads if p.choke}, key=lambda g: (
        not any(p.choke == g and _HAT.search(p.name) for p in pads), g))
    for p in pads:
        if p.choke:
            p.choke = order.index(p.choke) + 1


# ------------------------------------------------------------- Logic .exs --
# A file is a run of chunks: 84-byte header (u32 signature with the type in
# bits 24-27, u32 payload size, .., "TBOS" at 16, 64-byte name at 20), then
# the payload. Offsets below are into the payload.
def _cstr(b):
    return b.split(b'\0')[0].decode('utf-8', 'replace')


def _exs_chunks(d, pos=0):
    """[(type, name, payload, endian)] from *pos* until the data stops
    looking like chunks."""
    out = []
    while pos + 84 <= len(d):
        magic = d[pos + 16:pos + 20]
        if magic in (b'TBOS', b'JBOS'):
            en = '<'
        elif magic in (b'SOBT', b'SOBJ'):
            en = '>'
        else:
            break
        sig, size = struct.unpack_from(en + 'II', d, pos)
        if pos + 84 + size > len(d):
            break
        out.append(((sig >> 24) & 15, _cstr(d[pos + 20:pos + 84]),
                    d[pos + 84:pos + 84 + size], en))
        pos += 84 + size
    return out


def _exs_sample(name, pay):
    """(file name, parent folder): path at 80, file name at 336."""
    folder = _cstr(pay[80:336]).rstrip('/')
    real = _cstr(pay[336:592]) if len(pay) > 336 else ''
    return (real if _AUDIO.search(real) else name), os.path.basename(folder)


def _s8(b):
    return b - 256 if b > 127 else b


def read_exs(path, search_root=None):
    """Logic Sampler instrument: one pad per key, with each zone's own
    velocity range, volume (dB), pan and tuning, combined with its group's.
    Choke: the group's exclusive number, or a group limited to one voice
    (how the Super Dead Drums hi-hats are set)."""
    with open(path, 'rb') as fh:
        chunks = _exs_chunks(fh.read())
    if not chunks:
        raise ValueError('Not a Logic Sampler (.exs) file: %s' % path)
    groups = [(n, p) for t, n, p, _e in chunks if t == 2]
    samples = [_exs_sample(n, p) for t, n, p, _e in chunks if t == 3]
    zones = []
    for t, _name, b, en in chunks:
        if t != 1 or len(b) < 96:
            continue
        gi, si = struct.unpack_from(en + 'ii', b, 88)
        if not 0 <= si < len(samples):
            continue
        lo, hi = (b[9], b[10]) if b[0] & 8 else (0, 127)
        db, pan, choke, gname = _s8(b[4]), _s8(b[3]), 0, ''
        if 0 <= gi < len(groups) and len(groups[gi][1]) >= 7:
            gname, g = groups[gi]
            db, pan = db + _s8(g[0]), pan + _s8(g[1])
            lo, hi = max(lo, g[5]), min(hi, g[6])
            if g[4]:
                choke = 1000 + g[4]
            elif g[2] == 1:
                choke = 1 + gi
        zones.append(_Zone(
            samples[si][0], min(b[6], b[7]), max(b[6], b[7]), lo, hi,
            root=None if b[0] & 2 else b[1], gain=10 ** (db / 20.0),
            pan=pan / 50.0, tune=_s8(b[80]) + _s8(b[2]) / 100.0,
            choke=choke, group=gname, folder=samples[si][1]))
    return _build(zones, os.path.dirname(os.path.abspath(path)), search_root)


# ----------------------------------------------- Logic Drum Machine Designer
def read_patch(path, search_root=None):
    """Drum Machine Designer .patch folder. data.plist lists the pads (note,
    name and the pad's .cst file); each .cst holds a Quick Sampler, whose
    sample is stored as the same chunks as an .exs. A Quick Sampler plays
    one sample at every velocity, so zones are 1-127. Pads without a sample
    (the kit's own strip, reverb, delay, synth pads) are left out."""
    path = os.path.abspath(path)
    try:
        with open(os.path.join(path, 'data.plist'), 'rb') as fh:
            channels = plistlib.load(fh).get('channels') or []
    except (OSError, plistlib.InvalidFileException, ValueError,
            AttributeError) as e:
        raise ValueError('Not a Logic .patch folder: %s (%s)' % (path, e))
    _walks.clear()
    pdir, pads = os.path.dirname(path), []
    for ch in channels:
        note = ch.get('Channel_metaPluginNoteNr')
        fn = os.path.basename(ch.get('Filename') or '')
        if not note or not fn:
            continue
        try:
            with open(os.path.join(path, fn), 'rb') as fh:
                d = fh.read()
        except OSError:
            continue
        at = d.find(b'TBOS')
        chunks = _exs_chunks(d, at - 16) if at >= 16 else []
        found, missing = [], 0
        for wav, folder in sorted({_exs_sample(n, p) for t, n, p, _e
                                   in chunks if t == 3}):
            p = find_wav(wav, pdir, search_root, folder)
            if p:
                found.append((p, 1, 127))
            else:
                missing += 1
        if not found and not missing:
            continue
        root = [b[1] for t, n, b, _e in chunks
                if t == 1 and n == 'OneShot Zone' and len(b) > 1]
        out_note = ch.get('Channel_metaPluginNoteNrOutput')
        tr = out_note - root[0] if root and out_note is not None else 0
        pads.append(PresetPad(
            (ch.get('Channel_name') or os.path.splitext(fn)[0]).strip(),
            note, 0, 1.0, 0.0, tr, found, missing))
    return sorted(pads, key=lambda p: p.note)


# ------------------------------------------------------- Kontakt / Battery --
def _fastlz(src, size):
    """Unpack a FastLZ block (level 1 or 2) to *size* bytes."""
    out, i, level2 = bytearray(), 0, src[0] >> 5 == 1
    if src[0] >> 5 > 1:
        raise ValueError('not FastLZ')
    while i < len(src) and len(out) < size:
        c = src[i] & 31 if i == 0 else src[i]
        i += 1
        if c < 32:                              # literal run
            out += src[i:i + c + 1]
            i += c + 1
            continue
        n, dist = c >> 5, (c & 31) << 8         # match
        if n == 7:
            while True:
                b = src[i]
                i += 1
                n += b
                if not level2 or b != 255:
                    break
        b = src[i]
        i += 1
        if level2 and b == 255 and dist == 31 << 8:
            dist = 8191 + (src[i] << 8) + src[i + 1]
            i += 2
        else:
            dist += b
        n, start = n + 2, len(out) - dist - 1
        if start < 0:
            raise ValueError('bad FastLZ data')
        if dist + 1 >= n:
            out += out[start:start + n]
        else:                                   # overlapping: repeats
            pat = bytes(out[start:])
            out += (pat * (n // len(pat) + 1))[:n]
    if len(out) != size:
        raise ValueError('FastLZ data ends early')
    return bytes(out)


def _ni_find(d, kind):
    """Position of the data record of *kind* (not a mere reference to it),
    or -1: tag, kind, version 1, u64 length, then a nested tag."""
    tag, t = b'DSIN' + struct.pack('<II', kind, 1), -1
    while True:
        t = d.find(tag, t + 1)
        if t < 8 or d[t + 20:t + 24] == b'DSIN':
            return t if t >= 8 else -1


def _ni_payload(d):
    """The Kontakt chunk data inside an NI "hsin" container file."""
    if d[12:16] != b'hsin':
        raise ValueError('Not a Kontakt 5+ / Battery 4 preset (older '
                         'versions and monoliths are not supported).')
    t = _ni_find(d, 0x73)
    if t < 0 or d[t + 40:t + 41] != b'\x01':
        raise ValueError('No packed preset in this file (it may be '
                         'encrypted).')
    size, packed = struct.unpack_from('<II', d, t + 41)
    if size > _MAX_UNPACKED or t + 49 + packed > len(d) or not packed:
        raise ValueError('Damaged or encrypted preset.')
    x = _fastlz(d[t + 49:t + 49 + packed], size)
    t = _ni_find(x, 0x6d)
    if t < 0:
        raise ValueError('No Kontakt / Battery data in this preset.')
    end = t - 8 + struct.unpack_from('<Q', x, t - 8)[0]
    return x[t + 36:end]


def _ni_chunks(b, pos, end):
    """{id: data} of u16 id, u32 length, data records (first of each id)."""
    out = {}
    while pos + 6 <= end:
        i, n = struct.unpack_from('<HI', b, pos)
        if pos + 6 + n > end:
            break
        out.setdefault(i, b[pos + 6:pos + 6 + n])
        pos += 6 + n
    return out


def _ni_object(b, p):
    """(public fields, children, next position) of a structured object:
    u8 1, u16 version, then private, public and child data, each with a u32
    length."""
    if b[p] != 1:
        raise ValueError('unexpected object')
    p, parts = p + 3, []
    for _ in range(3):
        n = struct.unpack_from('<I', b, p)[0]
        if p + 4 + n > len(b):
            raise ValueError('object runs past the end')
        parts.append(b[p + 4:p + 4 + n])
        p += 4 + n
    return parts[1], parts[2], p


def _ni_str(b, p):
    n = struct.unpack_from('<I', b, p)[0]
    if p + 4 + 2 * n > len(b):
        raise ValueError('string runs past the end')
    return b[p + 4:p + 4 + 2 * n].decode('utf-16-le', 'replace'), \
        p + 4 + 2 * n


def _ni_files(b):
    """[(file name, parent folder)] from the file table: u16 version, the
    special files, then the samples. A path is a count of segments: 3 = up
    one folder, 2 = folder, 4 = file (the last two with a name)."""
    p = 2

    def paths(p):
        n = struct.unpack_from('<I', b, p)[0]
        p, out = p + 4, []
        for _ in range(n):
            k = struct.unpack_from('<I', b, p)[0]
            p, name, folder = p + 4, '', ''
            for _ in range(k):
                kind = b[p]
                p += 1
                if kind in (0, 3):
                    continue
                if kind not in (1, 2, 4):
                    raise ValueError('path segment %d' % kind)
                s, p = _ni_str(b, p)
                if kind == 4:
                    name = s
                else:
                    folder = s
            out.append((name, folder))
        return out, p

    _special, p = paths(p)
    return paths(p)[0]


def _ni_voices(b):
    """{voice group number: max voices}. Record 0 is the instrument's own,
    then a 128-bit mask says which of groups 1.. are stored."""
    def rec(p):
        _name, p = _ni_str(b, p + 3)
        return struct.unpack_from('<I', b, p + 3)[0], p + 15
    try:
        _v, p = rec(0)
        mask = int.from_bytes(b[p:p + 16], 'little')
        p, out = p + 16, {}
        for i in range(128):
            if mask >> i & 1:
                out[i + 1], p = rec(p)
        return out
    except (struct.error, ValueError, IndexError):
        return {}


def read_ni(path, search_root=None):
    """Kontakt .nki or Battery 4 .nbkt. Both are an NI container around the
    same FastLZ-packed Kontakt program, and everything that matters here is
    decoded from it: key and velocity range, root key, gain, pan and tuning
    of each zone, the gain, pan, tuning and key tracking of its group
    (Battery: its cell), and the file it plays. No velocity is guessed.

    Choke: groups in a voice group of one voice. Names: the cell name for
    Battery, the WAV names for Kontakt (its groups span several keys)."""
    with open(path, 'rb') as fh:
        d = fh.read()
    try:
        b = _ni_payload(d)
        top = _ni_chunks(b, 20, len(b))
        if 0x28 not in top or 0x4b not in top:
            raise ValueError('No single instrument in this preset.')
        _pub, kids, _p = _ni_object(top[0x28], 0)
        prog = _ni_chunks(kids, 0, len(kids))
        files = _ni_files(top[0x4b])
        voices = _ni_voices(prog.get(0x32, b''))

        g, groups, p = prog.get(0x33, b'\0' * 4), [], 4
        for _ in range(struct.unpack_from('<I', g, 0)[0]):
            pub, _kids, p = _ni_object(g, p)
            name, q = _ni_str(pub, 0)
            vol, pan, tune = struct.unpack_from('<fff', pub, q)
            vg = struct.unpack_from('<i', pub, q + 22)[0]
            groups.append((name, vol, pan, tune, bool(pub[q + 12]),
                           vg if vg > 0 and voices.get(vg, 1) == 1 else 0))

        z, zones, p = prog.get(0x34, b'\0' * 4), [], 4
        for _ in range(struct.unpack_from('<I', z, 0)[0]):
            gi = struct.unpack_from('<I', z, p)[0]
            pub, _kids, p = _ni_object(z, p + 4)
            vlo, vhi, klo, khi = struct.unpack_from('<4H', pub, 12)
            root, vol, pan, tune = struct.unpack_from('<Hfff', pub, 28)
            fi = struct.unpack_from('<I', pub, 48)[0]
            if not (vlo <= vhi <= 127 and klo <= khi <= 127 and root <= 127
                    and 0 <= vol < 100 and 0 < tune < 100):
                raise ValueError('zone layout of another version')
            if fi >= len(files) or gi >= len(groups):
                raise ValueError('zone points at a missing file or group')
            name, gvol, gpan, gtune, track, choke = groups[gi]
            zones.append(_Zone(
                files[fi][0], klo, khi, vlo, vhi,
                root=root if track else None, gain=vol * gvol,
                pan=pan + gpan,
                tune=12 * math.log(tune * gtune, 2) if gtune > 0 else 0.0,
                choke=choke, group=name, folder=files[fi][1]))
    except (struct.error, IndexError) as e:
        raise ValueError('Cannot read this preset: %s (%s)' % (path, e))
    return _build(zones, os.path.dirname(os.path.abspath(path)), search_root,
                  use_group_names=path.lower().endswith('.nbkt'))


READERS = {'.exs': read_exs, '.patch': read_patch, '.nki': read_ni,
           '.nbkt': read_ni}


# ------------------------------------------------- small writers for tests --
def _exs_chunk(kind, name, payload):
    return struct.pack('<III4x', 0x101 | kind << 24, len(payload), 0) + \
        b'TBOS' + name.encode()[:63].ljust(64, b'\0') + payload


def _make_exs(zones, groups=(('GROUP', 0),)):
    """Bytes of an .exs. *zones*: dicts with wav, key and optionally lo, hi,
    key_hi, root, db, pan (-50..50), coarse, fine, group (index).
    *groups*: (name, max voices) pairs, 0 = not limited. The result also
    works as the sampler part of a .cst when some bytes are put before it."""
    out = _exs_chunk(0, 'TEST', bytes(88))
    for i, z in enumerate(zones):
        b = bytearray(148)
        key = z['key']
        b[0:11] = bytes([9, z.get('root', key), z.get('fine', 0) & 255,
                         z.get('pan', 0) & 255, z.get('db', 0) & 255, 0,
                         key, z.get('key_hi', key), 0, z.get('lo', 0),
                         z.get('hi', 127)])
        b[80] = z.get('coarse', 0) & 255
        struct.pack_into('<ii', b, 88, z.get('group', 0), i)
        out += _exs_chunk(1, os.path.splitext(z['wav'])[0], bytes(b))
    for name, voices in groups:
        out += _exs_chunk(2, name, bytes([0, 0, voices, 1, 0, 0, 127]) +
                          bytes(133))
    for z in zones:
        b = bytearray(600)
        wav = z['wav'].encode()
        b[336:336 + len(wav)] = wav
        out += _exs_chunk(3, z['wav'], bytes(b))
    return out


def _make_hsin(payload_bytes):
    """Bytes of an .nki / .nbkt around Kontakt chunk data (what
    _make_ni_payload returns), packed as literal-only FastLZ."""
    def tag(kind):
        return b'DSIN' + struct.pack('<II', kind, 1)
    inner = struct.pack('<QI4s', 0, 1, b'hsin') + bytes(24)
    inner += struct.pack('<Q', len(payload_bytes) + 44) + tag(0x6d) + \
        struct.pack('<Q', 24) + tag(1) + bytes(4) + payload_bytes
    packed = b''.join(bytes([len(inner[i:i + 32]) - 1]) + inner[i:i + 32]
                      for i in range(0, len(inner), 32))
    d = struct.pack('<QI4s', 0, 1, b'hsin') + bytes(24) + tag(0x73) + \
        struct.pack('<Q', 24) + tag(1) + struct.pack('<II', 1, 1) + b'\x01'
    return d + struct.pack('<II', len(inner), len(packed)) + packed


def _make_ni_payload(zones, groups=(('GROUP', 1.0, 0),)):
    """Kontakt chunk data for _make_hsin. *zones*: dicts with wav, key and
    optionally lo, hi, key_hi, root, vol, pan, tune, group (index).
    *groups*: (name, gain, voice group) — 0 = none, others choke."""
    def s(t):
        return struct.pack('<I', len(t)) + t.encode('utf-16-le')

    def obj(pub, kids=b''):
        return b'\x01' + struct.pack('<HII', 0x9a, 0, len(pub)) + pub + \
            struct.pack('<I', len(kids)) + kids

    def chunk(i, b):
        return struct.pack('<HI', i, len(b)) + b
    g = struct.pack('<I', len(groups))
    for name, gain, vg in groups:
        g += obj(s(name) + struct.pack('<fff', gain, 0, 1) + b'\1\0\0\1' +
                 bytes(4) + b'\xff\xff' + struct.pack('<i', vg or -1) +
                 bytes(13))
    zs = struct.pack('<I', len(zones))
    files = struct.pack('<HII', 2, 0, len(zones))
    for i, z in enumerate(zones):
        key = z['key']
        pub = struct.pack('<IIi4H8x', 0, 0, -1, z.get('lo', 1),
                          z.get('hi', 127), key, z.get('key_hi', key))
        pub += struct.pack('<Hfff', z.get('root', key), z.get('vol', 1.0),
                           z.get('pan', 0.0), z.get('tune', 1.0))
        pub += b'\0\1' + struct.pack('<iI', -1, i) + bytes(34)
        zs += struct.pack('<I', z.get('group', 0)) + obj(pub)
        files += struct.pack('<I', 1) + b'\x04' + s(z['wav'])
    body = chunk(0x28, obj(s('TEST'), chunk(0x33, g) + chunk(0x34, zs))) + \
        chunk(0x4b, files)
    return struct.pack('<IIIQ', 1, 1, 1, len(body)) + body
