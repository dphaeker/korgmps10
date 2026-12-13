"""mps10_wavtools.py — small, dependency-free WAV helpers for the editor:
loudness (peak / RMS in dBFS), fades and normalize. PCM 8/16/24/32-bit,
any channel count. Fades and normalize rewrite the file in place and keep
its format, frame count and header layout (the WAV <-> sample record match
uses the frame count, so it must not change).
"""
import array
import math
import sys
import wave

_BIG = sys.byteorder == 'big'


def _read(path):
    w = wave.open(path, 'rb')
    try:
        params = w.getparams()
        data = w.readframes(params.nframes)
    finally:
        w.close()
    return params, data


def _to_ints(data, sw):
    """Samples as a list of ints (8-bit made signed)."""
    if sw == 1:
        return [b - 128 for b in data]
    if sw in (2, 4):
        a = array.array('h' if sw == 2 else 'i')
        a.frombytes(data[:len(data) - len(data) % sw])
        if _BIG:
            a.byteswap()
        return a.tolist()
    if sw == 3:
        out = []
        for o in range(0, len(data) - 2, 3):
            v = data[o] | (data[o + 1] << 8) | (data[o + 2] << 16)
            out.append(v - 0x1000000 if v & 0x800000 else v)
        return out
    raise ValueError('Unsupported sample width: %d bytes' % sw)


def _from_ints(vals, sw):
    if sw == 1:
        return bytes((v + 128) & 0xFF for v in vals)
    if sw in (2, 4):
        a = array.array('h' if sw == 2 else 'i', vals)
        if _BIG:
            a.byteswap()
        return a.tobytes()
    out = bytearray(len(vals) * 3)
    for i, v in enumerate(vals):
        v &= 0xFFFFFF
        out[3 * i] = v & 0xFF
        out[3 * i + 1] = (v >> 8) & 0xFF
        out[3 * i + 2] = v >> 16
    return bytes(out)


def _full(sw):
    return float(1 << (8 * sw - 1))


def _write(path, params, vals):
    w = wave.open(path, 'wb')
    try:
        w.setparams(params)
        w.writeframes(_from_ints(vals, params.sampwidth))
    finally:
        w.close()


def _db(x):
    return 20.0 * math.log10(x) if x > 0 else -120.0


def loudness(path, stride_frames=4):
    """(peak dBFS, RMS dBFS) of the whole file (every few frames)."""
    params, data = _read(path)
    vals = _to_ints(data, params.sampwidth)
    if not vals:
        return -120.0, -120.0
    step = max(1, params.nchannels * stride_frames)
    full = _full(params.sampwidth)
    peak = max(abs(v) for v in vals) / full
    sub = vals[::step] or vals
    rms = math.sqrt(sum(v * v for v in sub) / float(len(sub))) / full
    return _db(peak), _db(rms)


def _clip(v, lim):
    return lim - 1 if v >= lim else (-lim if v < -lim else v)


def _gain_ramp(path, gain_at):
    """Multiply frame i by gain_at(i, n) and write the file back."""
    params, data = _read(path)
    sw, ch, n = params.sampwidth, params.nchannels, params.nframes
    vals = _to_ints(data, sw)
    lim = int(_full(sw))
    for i in range(n):
        g = gain_at(i, n)
        if g == 1.0:
            continue
        o = i * ch
        for c in range(ch):
            vals[o + c] = _clip(int(round(vals[o + c] * g)), lim)
    _write(path, params, vals)
    return n


def fade_in(path, frames):
    frames = max(1, int(frames))
    return _gain_ramp(path, lambda i, n: min(1.0, i / float(frames)))


def fade_out(path, frames):
    frames = max(1, int(frames))
    return _gain_ramp(path, lambda i, n: min(1.0, (n - 1 - i) /
                                             float(frames)))


def normalize(path, target_db=-0.3):
    """Scale so the peak reaches *target_db* dBFS. Returns the gain in dB."""
    peak, _rms = loudness(path, 1)
    if peak <= -119:
        return 0.0
    gain_db = target_db - peak
    g = 10 ** (gain_db / 20.0)
    _gain_ramp(path, lambda i, n: g)
    return gain_db


def frames_and_rate(path):
    w = wave.open(path, 'rb')
    try:
        return w.getnframes(), w.getframerate()
    finally:
        w.close()


# ------------------------------------------------------- level matching
def match_levels(layers, measure):
    """Even loudness for an INST's layout.

    *layers*: loud -> soft, each a list of (key, level 0-100, wav path).
    *measure*: path -> RMS dBFS. Round robins of a layer are matched to the
    layer's mean, and the layers are set to even dB steps between the
    loudest and the softest layer as they are now. Levels are treated as
    linear gain (100 = unity). Returns {key: new level}."""
    eff = []
    for layer in layers:
        row = []
        for key, lvl, path in layer:
            if not path:
                continue
            row.append((key, lvl, measure(path) + _db(max(lvl, 1) / 100.0)))
        eff.append(row)
    means = [sum(e for _k, _l, e in row) / len(row) if row else None
             for row in eff]
    known = [m for m in means if m is not None]
    if not known:
        return {}
    top, bottom = known[0], known[-1]
    n = len(known)
    targets, j = [], 0
    for m in means:
        if m is None:
            targets.append(None)
            continue
        targets.append(top if n == 1 else top + (bottom - top) * j /
                       float(n - 1))
        j += 1
    out = {}
    for row, t in zip(eff, targets):
        for key, lvl, e in row:
            new = max(1, lvl) * 10 ** ((t - e) / 20.0)
            out[key] = int(max(1, min(100, round(new))))
    return out


def crop(path, first, last):
    """Keep frames first..last (inclusive). Returns the new frame count."""
    params, data = _read(path)
    fs = params.nchannels * params.sampwidth
    first = max(0, int(first))
    last = min(params.nframes - 1, int(last))
    if last < first:
        raise ValueError('Nothing left to keep.')
    chunk = data[first * fs:(last + 1) * fs]
    w = wave.open(path, 'wb')
    try:
        w.setparams(params)
        w.writeframes(chunk)
    finally:
        w.close()
    return last - first + 1


def punch(path, window_ms=50.0):
    """(peak dBFS, loudest *window_ms* RMS dBFS): how loud a drum hit
    sounds, which whole-file RMS understates for short sounds like
    hi-hats."""
    params, data = _read(path)
    vals = _to_ints(data, params.sampwidth)
    if not vals:
        return -120.0, -120.0
    full = _full(params.sampwidth)
    ch = max(1, params.nchannels)
    win = max(1, int(params.framerate * window_ms / 1000.0)) * ch
    sq = [v * v for v in vals]
    best = s = sum(sq[:win])
    for i in range(win, len(sq), ch):
        s += sum(sq[i:i + ch]) - sum(sq[i - win:i - win + ch])
        if s > best:
            best = s
    rms = math.sqrt(best / float(min(win, len(sq)))) / full
    return _db(max(abs(v) for v in vals) / full), _db(rms)


def gain(path, db):
    """Scale the whole file by *db* dB."""
    g = 10 ** (db / 20.0)
    return _gain_ramp(path, lambda i, n: g)


def balance_gains(groups, measure, target_db=-14.0, ceiling_db=-1.0,
                  min_db=0.5):
    """{key: gain dB} that raises quiet groups of WAVs (one INST's samples
    each: {key: [paths]}) towards *target_db* loudest-50-ms loudness, one
    gain per group so its velocity layers keep their dynamics, never past
    *ceiling_db* peak. Groups are never turned down; gains under *min_db*
    are left out. *measure(path)* -> (peak dB, punch dB)."""
    out = {}
    for key, paths in groups.items():
        m = [measure(p) for p in paths]
        if not m:
            continue
        peak = max(x[0] for x in m)
        loud = max(x[1] for x in m)
        if loud <= -119:
            continue
        g = min(target_db - loud, ceiling_db - peak)
        if g >= min_db:
            out[key] = round(g, 1)
    return out
