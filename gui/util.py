"""Small helpers: value formatting, curves, waveform peaks.
"""


import os
import wave

try:
    import mps10_presets as P
except Exception:                                   # generated data is optional
    P = None

from .theme import PAD_LONG


# ------------------------------------------------------------ helpers ------
def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def fmt_pan(v):
    return 'Center' if v == 0 else ('L%d' % -v if v < 0 else 'R%d' % v)


def fmt_signed(v):
    return '%+d' % v


def fmt_cents(v):
    return '%+.2f' % (v / 100.0)


def parse_cents(s):
    return int(round(float(s) * 100))


def fx_name(t):
    if P and t in P.FX_TYPES:
        return P.FX_TYPES[t][0]
    return 'Type %d' % t


FX_OPTS = [(t, '%02d %s' % (t, fx_name(t))) for t in range(81)]


PAD_OPTS = [(i, PAD_LONG[i]) for i in range(15)]


VEL_BOTTOM = [(0, 'Off')] + [(v, str(v)) for v in range(1, 128)]


CC_TRANSPOSE_OFF = -25                       # stored 0xE7


def curve_y(t, curve):
    """Normalised velocity-curve shape for the Velocity page graph."""
    k = {1: 1.6, 2: 2.4, 3: 3.5, 4: 1.6, 5: 2.4, 6: 3.5}.get(curve, 1.0)
    if curve in (1, 2, 3):
        return t ** k
    if curve in (4, 5, 6):
        return 1 - (1 - t) ** k
    return t


_PEAKS = {}


def wav_peaks(path, cols):
    """Min/max envelope of a WAV's first channel, for the waveform view."""
    try:
        key = (path, os.path.getmtime(path), cols)
    except OSError:
        return None
    if key in _PEAKS:
        return _PEAKS[key]
    try:
        w = wave.open(path)
        n, ch, sw = w.getnframes(), w.getnchannels(), w.getsampwidth()
        data = w.readframes(n)
        w.close()
    except Exception:
        return None
    if n == 0:
        return None
    frame = ch * sw
    full = float(1 << (8 * sw - 1))
    out = []
    per = max(1, n // cols)
    stride = max(1, per // 48)
    for c in range(cols):
        lo = hi = 0.0
        start = c * per
        for fi in range(start, min(n, start + per), stride):
            o = fi * frame
            if sw == 1:
                v = (data[o] - 128) / 128.0
            else:
                v = int.from_bytes(data[o:o + sw], 'little', signed=True) / full
            lo, hi = min(lo, v), max(hi, v)
        out.append((lo, hi))
    _PEAKS[key] = (out, n)
    return _PEAKS[key]


def _num(text):
    try:
        return 0, float(str(text).lstrip('+').split()[0])
    except (ValueError, IndexError):
        return 1, str(text).lower()
