"""
mps10_audio.py — hear a pad from the editor.

Works out which WAVs a user INST would play for a velocity (velocity layer,
round robin, OSC1/OSC2 velocity levels, INST / OSC / block / pad levels) and
plays them with the computer's own command-line player, so only the Python
standard library is needed:

- macOS: ``afplay`` (volume per sound)
- Linux: ``paplay`` (volume per sound) or ``aplay``
- Windows: ``winsound`` (one sound at a time, no volume)

This is a preview, not the MPS-10's engine: transpose, tune, envelopes,
filters and effects are not applied. Preset INSTs live in the device's ROM
and cannot be played.
"""
import os
import shutil
import subprocess
import sys

import mps10_format as F

DEFAULTS = {
    'audio_on': True,
    'click_velocity_mode': 'position',  # 'fixed' | 'position'
    'click_velocity': 100,
    'volume': 80,                        # 0-100, master
    'round_robin': True,
    'use_pad_fixed_velocity': True,
}


# ------------------------------------------------------------ what to play --
def osc_velocity_level(vels, levels, v):
    """OSC level (0-100) for velocity *v* from the OSC's 3-point velocity
    curve: Velocity 1-3 with Level 1-3, linear between the points."""
    pts = sorted(zip(vels, levels))
    if v <= pts[0][0]:
        return pts[0][1]
    for (v0, l0), (v1, l1) in zip(pts, pts[1:]):
        if v <= v1:
            if v1 == v0:
                return l1
            return l0 + (l1 - l0) * (v - v0) / float(v1 - v0)
    return pts[-1][1]


def osc_layers(buf, o, osc_base):
    """[(bottom_velocity, first_block, rr_count)] for the used layers of an
    OSC, in stored order (layer 1 first). A layer with bottom 0 is unused."""
    b = o + osc_base
    out = []
    blk = 0
    for li in range(8):
        bottom = buf[b + 20 + 8 * li]
        rr = buf[b + 21 + 8 * li] + 1
        if bottom and blk < 8:                     # unused layers still
            out.append((bottom, blk, min(rr, 8 - blk)))   # take blocks
        blk += rr
    return out


def pick_layer(layers, v):
    """The layer that sounds at velocity v: the one with the highest bottom
    velocity that is still <= v."""
    best = None
    for layer in layers:
        if layer[0] <= v and (best is None or layer[0] > best[0]):
            best = layer
    return best


def voices(bank, inst_num, velocity, rr_counter=None, pad_level=100):
    """What a user INST plays at *velocity*: [(wav_path, gain 0-1, loop,
    osc, block)] — one entry per sounding OSC. *rr_counter* is a dict the
    caller keeps between hits so round robins advance. [] for presets,
    OFF and missing data."""
    if not (F.INST_USER_BASE <= inst_num <= F.INST_USER_END):
        return []
    buf = bank.buf.get('instrument')
    ii = inst_num - F.INST_USER_BASE
    if buf is None or not F.is_valid(buf, 'instrument', ii):
        return []
    o = F.record_offset('instrument', ii)
    inst_level = buf[o + 24] / 100.0
    out = []
    oscs = [(0, F.OSC1_BASE)] + ([(1, F.OSC2_BASE)] if buf[o + 27] else [])
    for osc, base in oscs:
        b = o + base
        layer = pick_layer(osc_layers(buf, o, base), velocity)
        if layer is None:
            continue
        if buf[b + 4]:                             # velocity response on
            vl = osc_velocity_level(buf[b + 5:b + 8], buf[b + 8:b + 11],
                                    velocity) / 100.0
        else:
            vl = 1.0
        if vl <= 0:
            continue
        bottom, first, rr = layer
        k = 0
        if rr > 1 and rr_counter is not None:
            key = (ii, osc, bottom)
            k = rr_counter.get(key, 0) % rr
            rr_counter[key] = k + 1
        blk = min(first + k, 7)
        bb = b + 84 + 16 * blk
        num = F.get_field(buf, bb, 'u16')
        if num < F.SAMPLE_USER_BASE:
            continue                               # preset sample / empty
        si = num - F.SAMPLE_USER_BASE
        path = bank.wav_path_for_sample(si)
        if not path or not os.path.exists(path):
            continue
        gain = inst_level * (buf[b + 2] / 100.0) * vl * \
            (buf[bb + 4] / 100.0) * (pad_level / 100.0)
        loop = buf[b + 1] == 2                     # Repeat
        out.append((path, max(0.0, min(1.0, gain)), loop, osc, blk))
    return out


# ------------------------------------------------------------ players -------
class Player(object):
    """Starts sounds with the system's player and can stop them all.
    Each sound is (process, pad, path, gain, loop); looping sounds are
    restarted by poll() until stopped."""

    def __init__(self):
        self.kind = self._detect()
        self.playing = []          # dicts: proc, pad, path, gain, loop

    @staticmethod
    def _detect():
        if sys.platform == 'darwin' and shutil.which('afplay'):
            return 'afplay'
        if sys.platform.startswith('win'):
            try:
                import winsound            # noqa: F401
                return 'winsound'
            except ImportError:
                return None
        if shutil.which('paplay'):
            return 'paplay'
        if shutil.which('aplay'):
            return 'aplay'
        return None

    @property
    def available(self):
        return self.kind is not None

    def describe(self):
        return {'afplay': 'afplay (macOS)', 'paplay': 'paplay (PulseAudio)',
                'aplay': 'aplay (ALSA, no volume)',
                'winsound': 'winsound (one sound at a time, no volume)'
                }.get(self.kind, 'none found')

    def _start(self, path, gain, loop=False):
        if self.kind == 'afplay':
            return subprocess.Popen(['afplay', '-v', '%.3f' % gain, path],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        if self.kind == 'paplay':
            return subprocess.Popen(['paplay', '--volume=%d'
                                     % int(gain * 65536), path],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        if self.kind == 'aplay':
            return subprocess.Popen(['aplay', '-q', path],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        if self.kind == 'winsound':
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME |
                               winsound.SND_ASYNC |
                               (winsound.SND_LOOP if loop else 0))
            return None
        return None

    def play(self, path, gain=1.0, pad=None, loop=False):
        if not self.available or gain <= 0:
            return False
        if self.kind == 'winsound':
            self.playing = []
        try:
            proc = self._start(path, gain, loop)
        except (OSError, RuntimeError):     # player gone, or a bad file
            return False
        self.playing.append({'proc': proc, 'pad': pad, 'path': path,
                             'gain': gain, 'loop': loop})
        return True

    def is_looping(self, pad):
        return any(s['loop'] and s['pad'] == pad for s in self.playing)

    def stop_pad(self, pad):
        keep = []
        for s in self.playing:
            if s['pad'] == pad:
                self._kill(s)
            else:
                keep.append(s)
        self.playing = keep

    def stop_all(self):
        for s in self.playing:
            self._kill(s)
        self.playing = []
        if self.kind == 'winsound':
            try:
                import winsound
                winsound.PlaySound(None, 0)
            except Exception:
                pass

    def _kill(self, s):
        p = s.get('proc')
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass

    def poll(self):
        """Drop finished sounds and restart finished loops. Returns True
        while anything is playing (as far as we can tell)."""
        keep = []
        for s in self.playing:
            p = s['proc']
            done = p is not None and p.poll() is not None
            if done and s['loop']:
                s['proc'] = self._start(s['path'], s['gain'])
                done = False
            if p is None and not s['loop'] and self.kind == 'winsound':
                done = True                     # can't tell; assume short
            if not done:
                keep.append(s)
        self.playing = keep
        return bool(self.playing)
