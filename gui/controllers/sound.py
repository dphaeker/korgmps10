"""Auditioning on the computer: click velocity, playing pads, stopping sounds,
sound settings.
"""


import os
from tkinter import simpledialog

import mps10_audio as A
import mps10_format as F
import mps10_settings as S
from mps10_bank import Bank

from ..theme import LED_OFF, LED_RED, PAD_LONG
from ..util import clamp


class SoundMixin(object):
    """Auditioning on the computer: click velocity, playing pads, stopping sounds, sound settings."""

    # ---- sound ---------------------------------------------------------
    def _vel_key(self):
        if self.prefs['click_velocity_mode'] == 'position':
            return 'position'
        return str(int(self.prefs['click_velocity']))

    def _update_sound_label(self):
        if not hasattr(self, 'sound_var'):
            return
        if not self.prefs['audio_on']:
            txt = 'Sound off'
        elif not self.player.available:
            txt = 'No audio player found'
        elif self.prefs['click_velocity_mode'] == 'position':
            txt = 'Click velocity: by position   Volume %d%%' % \
                self.prefs['volume']
        else:
            txt = 'Click velocity %d   Volume %d%%' % (
                self.prefs['click_velocity'], self.prefs['volume'])
        self.sound_var.set(txt)

    def save_prefs(self, updates):
        S.save(updates)

    def set_pref(self, key, value):
        self.prefs[key] = value
        self.save_prefs({key: value})
        if key == 'audio_on' and not value:
            self.stop_all()
        self._update_sound_label()

    def set_click_velocity(self, v):
        if v == 'position':
            self.prefs['click_velocity_mode'] = 'position'
        else:
            self.prefs['click_velocity_mode'] = 'fixed'
            self.prefs['click_velocity'] = clamp(int(v), 1, 127)
        self.save_prefs({'click_velocity_mode':
                         self.prefs['click_velocity_mode'],
                         'click_velocity': self.prefs['click_velocity']})
        if hasattr(self, 'v_vel'):
            self.v_vel.set(self._vel_key())
        self._update_sound_label()

    def ask_click_velocity(self):
        v = simpledialog.askinteger('Click velocity', 'Velocity for pad '
                                    'clicks (1-127):', minvalue=1,
                                    maxvalue=127, parent=self,
                                    initialvalue=self.prefs['click_velocity'])
        if v:
            self.set_click_velocity(v)
        else:
            self.v_vel.set(self._vel_key())

    def click_velocity(self, p, event=None):
        """Velocity of a pad click: the pad's own Fixed Velocity when set
        (and allowed), else by click height or the fixed setting."""
        if self.prefs['use_pad_fixed_velocity'] and self.bank is not None \
                and self.bank.is_loaded('kit'):
            o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
            fv = self.bank.buf['kit'][o + 14]
            if 1 <= fv <= 127:
                return fv
        if self.prefs['click_velocity_mode'] == 'position' and \
                event is not None:
            x0, y0, x1, y1 = self.rects[p]
            ey = event.y
            if getattr(event, 'widget', None) is self.unit:
                ey = self.unit.canvasy(ey)
            t = (y1 - ey) / float(max(1, y1 - y0))
            return clamp(int(round(1 + 126 * t)), 1, 127)
        return clamp(int(self.prefs['click_velocity']), 1, 127)

    def play_pad(self, p, velocity):
        """Play what pad p plays at *velocity*. A pad that is looping
        (Repeat INST) stops instead, like the device."""
        if not self.prefs['audio_on'] or self.bank is None:
            return []
        if self.player.is_looping(p):
            self.player.stop_pad(p)
            self._update_stop_led()
            return []
        num = self.pad_inst_number(p)
        kind = Bank.inst_kind(num)
        if kind == 'off':
            return []
        if kind != 'user':
            if self.play_pad_on_device(p, velocity):
                self.flash('%s  vel %d  %s (played on the MPS-10)' % (
                    PAD_LONG[p], velocity, self.bank.inst_label(num)))
                return []
            self.flash('%s plays a %s INST: those sounds live inside the '
                       'MPS-10. Connect it (Device > Connected mode) to '
                       'hear them from here.' % (PAD_LONG[p], kind))
            return []
        if not self.player.available:
            self.flash('No audio player found (afplay / paplay / aplay).')
            return []
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        pad_level = self.bank.buf['kit'][o + 4]
        vs = A.voices(self.bank, num, velocity,
                      self.rr_counter if self.prefs['round_robin'] else None,
                      pad_level)
        if not vs:
            if self.play_pad_on_device(p, velocity):   # factory samples
                self.flash('%s  vel %d  (played on the MPS-10)'
                           % (PAD_LONG[p], velocity))
                return []
            self.flash('%s: no WAV to play at velocity %d.'
                       % (PAD_LONG[p], velocity))
            return []
        ib = self.bank.buf['instrument']
        io = F.record_offset('instrument', num - F.INST_USER_BASE)
        mono = any(ib[io + (F.OSC1_BASE, F.OSC2_BASE)[v[3]] + 1] == 1
                   for v in vs)
        if mono:
            self.player.stop_pad(p)
        mode = self.bank.buf['kit'][o + 9]
        if mode in (1, 2):                 # Exclusive1/2: cut the others
            ko = F.record_offset('kit', self.kit_idx) + 640
            for q in range(15):
                if q != p and self.bank.buf['kit'][ko + 16 * q + 9] == mode:
                    self.player.stop_pad(q)
        vol = self.prefs['volume'] / 100.0
        for path, gain, loop, osc, blk in vs:
            self.player.play(path, gain * vol, pad=p, loop=loop)
        self.flash('%s  vel %d  %s' % (PAD_LONG[p], velocity, '  +  '.join(
            'OSC%d %s %s' % (v[3] + 1, 'ABCDEFGH'[v[4]],
                             os.path.basename(v[0])) for v in vs)))
        self._update_stop_led()
        self._schedule_poll()
        return vs

    def stop_all(self):
        self.player.stop_all()
        self.device_sound_off()
        self._update_stop_led()

    def _update_stop_led(self):
        if hasattr(self, 'stop_led'):
            self.unit.itemconfigure(
                self.stop_led, fill=LED_RED if self.player.playing else LED_OFF)

    def _schedule_poll(self):
        if self._poll_job is None:
            self._poll_job = self.after(150, self._poll)

    def _poll(self):
        self._poll_job = None
        busy = self.player.poll()
        self._update_stop_led()
        if busy:
            self._schedule_poll()
