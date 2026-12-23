"""Factory sounds: read their names from the MPS-10, and hear them on it.

The factory samples' audio stays inside the device, so "hearing" one means
asking the connected MPS-10 to play it:

* a factory INST: the device's current kit gets a copy with the selected pad
  set to that INST (CURRENT KIT dump), then a Note On for that pad;
* a factory sample: the selected pad's current INST becomes a one-block INST
  playing that sample (CURRENT INSTRUMENT dump), then a Note On.

Nothing is written to the device's memory. A few seconds after the last
audition the kit the device had before is sent back (and, in live mode, the
editor's INSTs again), so the pad plays what it did before.
"""


import tkinter as tk
from tkinter import ttk

import mps10_factory as FAC
import mps10_format as F
import mps10_log as L
import mps10_midi as MIDI

from ..theme import F_LCD, F_LCD_S, LCD_BG, LCD_DIM, LCD_FG, PAD_LONG


RESTORE_MS = 4000           # give the pad back this long after the last one
NOTE_MS = 1500              # Note Off after this


class FactoryReadWindow(tk.Toplevel):
    """Progress of Device > Read factory sounds."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title('Read factory sounds from the MPS-10')
        self.configure(bg=LCD_BG)
        self.transient(app)
        tk.Label(self, text='Reading the names of the factory samples and '
                 'INSTs from the MPS-10.\nThis takes a minute or two and '
                 'is only needed once.', bg=LCD_BG, fg=LCD_FG, font=F_LCD_S,
                 justify='left').pack(padx=14, pady=(12, 6), anchor='w')
        self.bar = ttk.Progressbar(self, length=380, mode='determinate')
        self.bar.pack(padx=14, pady=4)
        self.lab = tk.Label(self, text='', bg=LCD_BG, fg=LCD_DIM,
                            font=F_LCD_S)
        self.lab.pack(padx=14, anchor='w')
        self.btn = tk.Button(self, text='Cancel', command=self.cancel)
        self.btn.pack(pady=(6, 12))
        self.protocol('WM_DELETE_WINDOW', self.cancel)

    def update_progress(self, done, total, samples, insts):
        try:
            self.bar.configure(maximum=max(1, total), value=done)
            self.lab.configure(text='%d / %d   found %d samples, %d INSTs'
                               % (done, total, samples, insts))
        except tk.TclError:
            pass

    def finished(self, text):
        try:
            self.lab.configure(text=text)
            self.btn.configure(text='Close', command=self.destroy)
        except tk.TclError:
            pass

    def cancel(self):
        self.app.factory_read_cancel()
        try:
            self.destroy()
        except tk.TclError:
            pass


class FactoryMixin(object):
    """Factory (preset) samples and INSTs: catalog and device audition."""

    # ---- catalog -----------------------------------------------------------
    @property
    def factory(self):
        return FAC.shared()

    def factory_read(self):
        """Device > Read factory sounds: ask the MPS-10 for every preset
        sample, INST and category name."""
        if not self._need_midi():
            return None
        if getattr(self, '_fac_reader', None) is not None:
            return self._fac_reader
        cat = self.factory
        cat.system = self.midi_info.get('system', '')
        r = self._fac_reader = FAC.Reader(cat, self.midi.g)
        self._fac_win = FactoryReadWindow(self)
        L.log('factory: reading %d records', r.total)
        r.start(self.midi.send)
        self._factory_tick()
        return r

    def factory_read_cancel(self):
        r = getattr(self, '_fac_reader', None)
        if r is not None and not r.done:
            r.cancel()
            self._factory_done()

    def _factory_tick(self):
        r = getattr(self, '_fac_reader', None)
        if r is None:
            return
        if self.midi is None:
            r.cancel()
        else:
            for data in self.midi.poll():   # faster than the 40 ms poll
                self.midi_receive(data)
        r.tick()
        w = getattr(self, '_fac_win', None)
        if w is not None:
            n, tot = r.progress()
            w.update_progress(n, tot, len(self.factory.samples),
                              len(self.factory.insts))
        if r.done:
            return self._factory_done()
        try:
            self._fac_job = self.after(10, self._factory_tick)
        except tk.TclError:
            pass

    def _factory_done(self):
        r, self._fac_reader = self._fac_reader, None
        cat = self.factory
        try:
            cat.save()
        except OSError as e:
            self.flash('Could not save the factory list: %s' % e, 8000)
        text = ('%s: %d factory samples and %d factory INSTs.' % (
            'Stopped' if r.cancelled else 'Done', len(cat.samples),
            len(cat.insts)))
        if r.missed:
            text += ' %d did not answer.' % len(r.missed)
        L.log('factory: %s', text)
        w = getattr(self, '_fac_win', None)
        if w is not None:
            w.finished(text)
        self.flash(text, 8000)
        if getattr(self, 'library', None) is not None:
            self.library.fill()
        self.render_lcd()

    def factory_receive(self, m):
        """MIDI.parse result from the device. True when it was ours."""
        r = getattr(self, '_fac_reader', None)
        if r is not None and r.feed(m):
            return True
        if m['kind'] == 'dump' and m['object'] == MIDI.O_UTILITY and \
                getattr(self, '_aud_want_util', False):
            self._aud_want_util = False
            self._aud_notes = self._pad_notes_from(m['data'])
            self._audition_go()
            return True
        if m['kind'] == 'dump' and m['object'] == MIDI.O_CUR_KIT and \
                getattr(self, '_aud_want_kit', False):
            self._aud_want_kit = False
            if len(m['data']) == F.RECORD_SIZE['kit']:
                self._aud_snap = bytes(m['data'])
            self._audition_go()
            return True
        if m['kind'] == 'result' and r is not None and m['code'] == 3:
            return True             # "target does not exist" while reading
        return False

    # ---- using factory sounds in the bank -----------------------------------
    def set_pad_factory_inst(self, p, num):
        """Pad p of the current kit plays factory INST *num*."""
        if self.bank is None or not self.bank.is_loaded('kit'):
            return None
        self.label_next('Factory INST on %s' % PAD_LONG[p])
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        F.set_field(self.bank.buf['kit'], o, 'u16', num)
        self.bank.mark_dirty('kit')
        self.pad_idx = p
        self.flash('%s now plays %s' % (PAD_LONG[p],
                                        self.bank.inst_label(num)))
        self.after_param_change(None, rebuild=True)
        return num

    def new_inst_from_factory(self, nums):
        """A new user INST playing factory samples *nums* (first =
        loudest layer), put on the selected pad."""
        nums = list(nums)
        if not nums or self.bank is None:
            return None
        self.label_next('New INST from %d factory sample%s' % (
            len(nums), '' if len(nums) == 1 else 's'))
        name = self.factory.sample_name(nums[0]) or 'P%04d' % nums[0]
        try:
            ii = self._inst_from_sample(name, nums[0])
        except ValueError as e:
            return self.flash(str(e))
        if len(nums) > 1:
            self.commit()
            self.add_samples(nums[1:], layer=0, inst=ii,
                             osc_base=F.OSC1_BASE, as_layers=True)
        p = self.pad_idx
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        F.set_field(self.bank.buf['kit'], o, 'u16', F.INST_USER_BASE + ii)
        self.bank.mark_dirty('kit')
        self.set_inst(ii)
        self.flash('New INST U%04d "%s" on %s' % (ii, F.read_name(
            self.bank.buf['instrument'], 'instrument', ii), PAD_LONG[p]))
        self.after_param_change(None, rebuild=True)
        return ii

    # ---- hearing factory sounds on the device ------------------------------
    def factory_sample_choices(self):
        cat = self.factory
        return [(num, 'P%04d  %s  [%s]' % (num, name, cn))
                for num, cn, name in cat.listing('sample')]

    def factory_inst_choices(self):
        if not self.factory.insts:      # caller falls back to the preset list
            return []
        return [(num, 'P%04d  %s  [%s]' % (num, name, cn))
                for num, cn, name in self.factory.listing('inst')]

    @staticmethod
    def _pad_notes_from(util):
        """{pad: (channel or None for global, note)} from a Utility record
        (TABLE 5: pad MIDI channel at 908 + 4p, note at 909 + 4p)."""
        out = {}
        for p in range(15):
            o = 908 + 4 * p
            if o + 1 < len(util):
                ch = util[o]
                out[p] = (None if ch == 0xFF else ch & 0x0F, util[o + 1])
        return out

    def audition(self, kind, num, pad=None):
        """Play factory sample / INST *num* on the MPS-10 through *pad*
        (default: the selected pad). kind: 'fsample' | 'finst'."""
        if not self.midi_ready():
            self.flash('Factory sounds play on the MPS-10 itself: connect it '
                       'first (Device > Connected mode).', 6000)
            return False
        self._aud_req = (kind, num, self.pad_idx if pad is None else pad)
        if getattr(self, '_aud_notes', None) is None:
            self._aud_want_util = True
            self.midi.request_utility()
            return True
        self._audition_go()
        return True

    def _audition_go(self):
        req = getattr(self, '_aud_req', None)
        c = self.midi
        if req is None or c is None or not self.midi_ready():
            return
        if getattr(self, '_aud_want_util', False) or \
                getattr(self, '_aud_want_kit', False):
            return                          # waiting for the device
        if getattr(self, '_aud_snap', None) is None:
            if self.midi_opts.get('live') and self.bank is not None and \
                    self.bank.is_loaded('kit'):
                self._aud_snap = self._kit_record()     # device == editor
            else:
                self._aud_want_kit = True
                c.request_current_kit()
                return
        kind, num, p = req
        self._aud_req = None
        try:
            if kind == 'finst':
                rec = bytearray(self._aud_snap)
                o = 640 + 16 * p
                rec[o:o + 2] = bytes([num & 0xFF, (num >> 8) & 0xFF])
                c.send_current_kit(bytes(rec))
                what = self.factory.inst_name(num) or 'INST P%04d' % num
            else:
                c.send_current_inst(p, self.audition_inst_record(num))
                what = self.factory.sample_name(num) or \
                    'sample P%04d' % num
            self._aud_dirty = True
            self._cancel_job('_aud_note_job')
            self._aud_note_job = self.after(80, lambda: self._aud_note(p))
        except Exception as e:
            return self.flash('MIDI send failed: %s' % e, 8000)
        self._cancel_job('_aud_restore_job')
        self._aud_restore_job = self.after(RESTORE_MS, self.audition_restore)
        self.flash('Playing %s on the MPS-10 (%s)' % (what, PAD_LONG[p]))

    @staticmethod
    def audition_inst_record(sn):
        """A one-block INST record that plays sample number *sn*."""
        size = F.RECORD_SIZE['instrument']
        base = F.record_offset('instrument', 0)
        buf = bytearray(base + size)
        F.create_instrument_record(buf, 0, 'Audition')
        F.set_field(buf, base + F.OSC1_BASE + 84, 'u16', sn)
        return bytes(buf[base:base + size])

    def _aud_note(self, p, off=False):
        self._aud_note_job = None
        c = self.midi
        if c is None:
            return
        ch, note = (self._aud_notes or {}).get(p, (None, 36 + p))
        ch = c.g if ch is None else ch
        try:
            if off:
                c.send(bytes([0x80 | ch, note, 64]))
                return
            c.send(bytes([0x90 | ch, note, 100]))
        except Exception:
            return
        self._aud_note_job = self.after(NOTE_MS,
                                        lambda: self._aud_note(p, True))

    def audition_restore(self):
        """Give the borrowed pad back: resend the kit the device had."""
        self._cancel_job('_aud_restore_job')
        snap, self._aud_snap = getattr(self, '_aud_snap', None), None
        if not getattr(self, '_aud_dirty', False):
            return
        self._aud_dirty = False
        c = self.midi
        if c is None or snap is None or not self.midi_ready():
            return
        try:
            c.send_current_kit(snap)
        except Exception:
            return
        sent = self._midi_sent       # the pads reloaded: send INSTs again
        sent['kitrec'] = snap
        for key in [x for x in sent if isinstance(x, int)]:
            del sent[key]
        self.midi_schedule()

    def device_sound_off(self):
        """All Sound Off on the device (STOP ALL while connected)."""
        c = self.midi
        if c is None or not self.midi_ready():
            return
        try:
            c.send(bytes([0xB0 | (c.ch & 0x0F), 120, 0]))
        except Exception:
            pass

    def play_pad_on_device(self, p, velocity):
        """Hit pad p on the device (for pads that play factory INSTs)."""
        if not self.midi_ready():
            return False
        if getattr(self, '_aud_notes', None) is None:
            self._aud_want_util = True
            self._aud_req = None
            self.midi.request_utility()
            self.flash('Asking the MPS-10 for its pad notes, click again.')
            return True
        ch, note = self._aud_notes.get(p, (None, 36 + p))
        c = self.midi
        ch = c.g if ch is None else ch
        try:
            c.send(bytes([0x90 | ch, note, max(1, min(127, velocity))]))
        except Exception:
            return False
        self.after(NOTE_MS, lambda: c.send(bytes([0x80 | ch, note, 64]))
                   if self.midi is c else None)
        return True
