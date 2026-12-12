"""
mps10_preset.py — read a drum-kit preset from another sampler so it can be
turned into MPS-10 INSTs and a kit.

Supported (``read_preset`` picks the reader by extension):

* Ableton Live Drum Rack ``.adg`` (here): gzipped XML, so every pad gives its
  name, MIDI note, choke group, volume, pan, transpose and its sample zones
  with velocity ranges and the WAV paths (relative to the preset).
* Logic Sampler ``.exs``, Logic Drum Machine Designer ``.patch`` bundles,
  Kontakt ``.nki`` and Battery 4 ``.nbkt``: see mps10_preset_more.py.
* Trigger 2 ``.tci`` is packed in a way that cannot be read; not supported.

Choke groups map to the MPS-10's Pad Mode Exclusive1 / Exclusive2 (the
device has two groups): striking a closed hat cuts off the open hat.
"""
import gzip
import math
import os
import xml.etree.ElementTree as ET

import mps10_import as MI

EXTS = ('.adg', '.xml')


class PresetPad(object):
    def __init__(self, name, note, choke, volume, pan, transpose, zones,
                 missing):
        self.name = name
        self.note = note
        self.choke = choke            # 0 = none, 1.. = group
        self.volume = volume          # linear gain, 1.0 = 0 dB
        self.pan = pan                # -1 .. 1
        self.transpose = transpose    # semitones
        self.zones = zones            # [(path, vel_min, vel_max)]
        self.missing = missing        # zones whose WAV was not found

    def pad_values(self):
        """MPS-10 pad Level / Pan / Pitch Offset for this pad. Level 80 is
        the device default; the chain volume scales it (in dB)."""
        db = 20 * math.log10(self.volume) if self.volume > 0 else -60
        level = int(round(80 * 10 ** (db / 40.0)))   # gentle: 6 dB ~ x1.4
        return {'level': max(0, min(100, level)),
                'pan': int(round(self.pan * 16)),
                'pitch': int(round(self.transpose * 100))}


def _val(el, path, default=None, cast=str):
    x = el.find(path)
    if x is None or x.get('Value') is None:
        return default
    try:
        return cast(x.get('Value'))
    except ValueError:
        return default


def _read_xml(path):
    with open(path, 'rb') as fh:
        head = fh.read(2)
    opener = gzip.open if head == b'\x1f\x8b' else open
    with opener(path, 'rb') as fh:
        return ET.parse(fh).getroot()


def _resolve(fileref, preset_dir, search_root=None):
    """WAV path for a FileRef: relative to the preset first, then the
    absolute path, then by file name under *search_root*."""
    rel = _val(fileref, 'RelativePath', '')
    absp = _val(fileref, 'Path', '')
    cands = []
    if rel:
        cands.append(os.path.normpath(os.path.join(
            preset_dir, rel.replace('\\', '/'))))
    if absp:
        cands.append(absp)
    for c in cands:
        if os.path.isfile(c):
            return c, True
    name = os.path.basename((rel or absp).replace('\\', '/'))
    if search_root and name:
        for root, _d, files in os.walk(search_root):
            if name in files:
                return os.path.join(root, name), True
    return (cands[0] if cands else name), False


def read_adg(path, search_root=None):
    """[PresetPad] in the rack's order (highest note first, as Live lists
    them). WAVs are looked up next to the preset, then by absolute path,
    then by name under *search_root* (default: two folders up)."""
    root = _read_xml(path)
    pdir = os.path.dirname(os.path.abspath(path))
    if search_root is None:
        search_root = os.path.dirname(os.path.dirname(pdir))
    pads = []
    for br in root.iter('DrumBranchPreset'):
        names = [e.get('Value') for e in br.iter('Name') if e.get('Value')]
        name = (names[0] if names else 'PAD').strip()
        # Live stores a Drum Rack pad's note as 128 - MIDI note (C1 = 36
        # is saved as 92)
        note = _val(br, './/ReceivingNote', None, int)
        note = 128 - note if note else 0
        choke = _val(br, './/ChokeGroup', 0, int)
        mixer = br.find('.//AudioBranchMixerDevice')
        vol = _val(mixer, './/Volume/Manual', 1.0, float) \
            if mixer is not None else 1.0
        pan = _val(mixer, './/Panorama/Manual', 0.0, float) \
            if mixer is not None else 0.0
        sampler = br.find('.//MultiSampler')
        if sampler is None:
            sampler = br.find('.//OriginalSimpler')
        tr = _val(sampler, './/Pitch/TransposeKey/Manual', 0.0, float) \
            if sampler is not None else 0.0
        zones, missing = [], 0
        for mp in br.iter('MultiSamplePart'):
            fr = mp.find('.//SampleRef/FileRef')
            if fr is None:
                continue
            wav, ok = _resolve(fr, pdir, search_root)
            if not MI.is_wav(os.path.basename(wav)):
                continue
            if not ok:
                missing += 1
                continue
            vr = mp.find('VelocityRange')
            lo = _val(vr, 'Min', 1, int) if vr is not None else 1
            hi = _val(vr, 'Max', 127, int) if vr is not None else 127
            zones.append((wav, max(1, lo), max(1, hi)))
        if zones or missing:
            pads.append(PresetPad(name, note, choke, vol, pan, tr, zones,
                                  missing))
    return pads


def _more():
    try:
        import mps10_preset_more as M
        return M
    except ImportError:
        return None


def readers():
    """{extension: reader(path, search_root=None)} for every format."""
    out = {'.adg': read_adg}
    M = _more()
    if M is not None:
        out.update(M.READERS)
    return out


def preset_path(path):
    """A Logic .patch is a folder: a file picked inside one means the
    bundle itself."""
    p = os.path.abspath(path)
    while p and os.path.dirname(p) != p:
        if p.lower().endswith('.patch'):
            return p
        p = os.path.dirname(p)
    return path


def read_preset(path, search_root=None):
    """[PresetPad] from any supported preset; ValueError for a format that
    cannot be read."""
    path = preset_path(path)
    ext = os.path.splitext(path.rstrip('/\\'))[1].lower()
    if ext == '.tci':
        raise ValueError('Trigger 2 instruments (.tci) are packed in a way '
                         'the editor cannot read.')
    fn = readers().get(ext)
    if fn is None:
        raise ValueError('Not a drum preset the editor can read (%s). '
                         'Supported: %s.' % (ext or 'no extension',
                                             ', '.join(sorted(readers()))))
    return fn(path, search_root)


def find_presets(folder):
    """Preset files (and .patch bundles) this module can read, under
    *folder*."""
    exts = tuple(readers())
    out = []
    for root, dirs, files in os.walk(folder):
        for d in sorted(dirs):
            if d.lower().endswith('.patch') and '.patch' in exts:
                out.append(os.path.join(root, d))
        dirs[:] = [d for d in dirs if not d.startswith('.') and
                   not d.lower().endswith('.patch')]
        for f in sorted(files):
            if f.lower().endswith(exts):
                out.append(os.path.join(root, f))
    return out


def plans(pads, use_osc2=True):
    """One MI.InstPlan per preset pad (pad name as the INST name, the
    preset's own velocity zones and round robins). Each plan carries
    .preset_pad."""
    out = []
    for pad in pads:
        if not pad.zones:
            continue
        p = MI.InstPlan.from_zones(pad.name, pad.zones, use_osc2)
        p.preset_pad = pad
        out.append(p)
    return out


def kit_modes(made):
    """{inst_idx: Pad Mode} from the preset's choke groups: the first two
    groups become Exclusive1 / Exclusive2. *made* = [(inst_idx, plan)]."""
    groups = sorted({p.preset_pad.choke for _i, p in made
                     if getattr(p, 'preset_pad', None) and
                     p.preset_pad.choke})
    to_mode = {g: n + 1 for n, g in enumerate(groups[:2])}
    return {ii: to_mode.get(p.preset_pad.choke, 0) for ii, p in made
            if getattr(p, 'preset_pad', None)}
