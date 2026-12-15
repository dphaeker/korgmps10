"""
tests/helpers.py — shared fixtures for the MPS-10 editor test suite.

Everything here is hermetic: synthetic banks are written to a temp dir and the
real bank is only ever read (integration tests skip cleanly if it is absent).
No test ever writes to the real bank.
"""
import os
import tempfile as _tf
# tests never read or write your real factory_catalog.json
os.environ.setdefault('MPS10_FACTORY_CATALOG', os.path.join(
    _tf.gettempdir(), 'mps10_test_factory_catalog.json'))
import sys
import wave

# Make the project root (korgmps10/) and this tests/ dir importable.
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402

# buffer kind -> (magic, version, form-kind, flag-offset, filename)
SPEC = {
    'sample':         (b'iSMP', 0, 'sample',   43, 'user_sample.dat'),
    'instrument':     (b'iIST', 2, 'instrument', 29, 'user_instrument.dat'),
    'kit':            (b'iUKT', 2, 'kit',      26, 'user_kit.dat'),
    'instcategory':   (b'iICT', 0, 'category', 24, 'user_instcategory.dat'),
    'samplecategory': (b'iSCT', 0, 'category', 24, 'user_samplecategory.dat'),
}

CHECKSUM = None     # default: write the correct checksum for the content


def _header(magic, version, count, recsize, checksum):
    h = bytearray(512)
    h[0:4] = magic
    import struct
    struct.pack_into('<I', h, 4, count * recsize)   # payload size
    struct.pack_into('<I', h, 8, version)
    struct.pack_into('<I', h, 12, count)
    struct.pack_into('<I', h, 16, checksum or 0)    # checksum (low 16 bits)
    return bytes(h)


def synth_dat(kind, valid_names, checksum=CHECKSUM):
    """Full-size .dat bytes for one buffer kind: header + records, every record
    marked invalid (flag 0xFF) except the first len(valid_names) which get a
    name and flag 0x00."""
    magic, version, form, flag_off, _fn = SPEC[kind]
    recsize = F.RECORD_SIZE[form]
    count = F.RECORD_COUNT[form]
    buf = bytearray(512 + count * recsize)
    buf[0:512] = _header(magic, version, count, recsize, checksum)
    for i in range(count):
        buf[512 + i * recsize + flag_off] = 0xFF
    for i, name in enumerate(valid_names):
        o = 512 + i * recsize
        F.set_field(buf, o, 'name', name, 24)
        buf[o + flag_off] = 0x00
    if checksum is None:
        F.recompute_checksum(buf)
    return bytes(buf)


def make_wav(path, frames=1000, rate=8000):
    """Tiny mono 8-bit WAV with a known frame count."""
    w = wave.open(path, 'wb')
    w.setnchannels(1)
    w.setsampwidth(1)
    w.setframerate(rate)
    w.writeframes(b'\x80' * frames)
    w.close()


def synth_bank(dir, checksum=CHECKSUM, with_wavs=False):
    """Create a synthetic bank folder in `dir`. Returns the folder path."""
    os.makedirs(dir, exist_ok=True)
    names = {
        'sample': ('KICK1', 'SNARE', 'HAT'),
        'instrument': ('JR3 KIT', 'PAD INST'),
        'kit': ('USER KIT',),
        'instcategory': ('MY CAT',),
        'samplecategory': ('MY SCAT',),
    }
    for kind, ns in names.items():
        with open(os.path.join(dir, SPEC[kind][4]), 'wb') as fh:
            fh.write(synth_dat(kind, ns, checksum))
    if with_wavs:
        sd = os.path.join(dir, 'SAMPLE')
        os.makedirs(sd, exist_ok=True)
        for i, fr in enumerate((1000, 2000, 3000)):
            make_wav(os.path.join(sd, '%04d.WAV' % i), frames=fr)
    return dir


def real_bank():
    """Path to the real User02 export, or None if not present."""
    import mps10_settings as S
    p = S.default_bank()
    return p if os.path.isdir(p) else None
