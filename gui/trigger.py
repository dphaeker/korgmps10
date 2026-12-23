"""Pad Trigger window: the MPS-10's per-pad trigger settings (Sensitivity,
Threshold, Retrigger, XTalk Cancel and the hidden velocity Curve), read and
written over USB MIDI or in a bank's user_global.dat, with an A/B test of
one pad's curve that measures the velocities your hits actually produce.
"""


import os
import statistics
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import mps10_log as L
import mps10_trigger as T

from .theme import (FONT, F_LCD, F_LCD_B, F_LCD_S, F_LCD_TITLE, LCD_BG,
                    LCD_CURSOR, LCD_DIM, LCD_FG, LCD_TAB, WARN)
from .widgets import FlatButton

HIT_KEEP = 40          # hits kept per A/B side


class TriggerWindow(tk.Toplevel):
    """Device > Pad trigger settings."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title('Pad trigger settings (soft hits)')
        self.configure(bg=LCD_BG)
        self.rec = None            # the 1026-byte Utility record
        self.source = None         # 'device' or a user_global.dat path
        self.unsaved = False       # edits not yet sent / saved
        self._send_job = None
        self._loading = False
        self.hits = {'A': [], 'B': []}
        self.last = [None] * T.NPADS
        self.side = None           # 'A' / 'B' while an A/B test runs
        self._build()
        self.bind('<KeyPress-a>', lambda e: self.ab_play('A'))
        self.bind('<KeyPress-b>', lambda e: self.ab_play('B'))
        self.refresh()

    # ---- layout ----------------------------------------------------------
    def _lbl(self, parent, text, fg=LCD_DIM, font=F_LCD_S, **kw):
        return tk.Label(parent, text=text, bg=kw.pop('bg', LCD_BG), fg=fg,
                        font=font, **kw)

    def _build(self):
        pad = dict(padx=12, pady=3)
        self.status = self._lbl(self, '', fg=LCD_FG, font=F_LCD_TITLE,
                                anchor='w')
        self.status.pack(fill='x', padx=12, pady=(10, 2))
        row = tk.Frame(self, bg=LCD_BG)
        row.pack(fill='x', **pad)
        for text, cmd in (('Read from MPS-10', self.read_device),
                          ("Open bank's settings", self.open_bank_file),
                          ('Open file...', self.open_file)):
            FlatButton(row, text, cmd, font=(FONT, 9, 'bold')).pack(
                side='left', padx=(0, 6))
        self.gated = []             # greyed out until settings are loaded
        self.b_send = FlatButton(row, 'Send to MPS-10', self.send_now,
                                 font=(FONT, 9, 'bold'))
        self.b_send.pack(side='left', padx=(12, 6))
        self.b_save = FlatButton(row, 'Save into bank file...',
                                 self.save_file, font=(FONT, 9, 'bold'))
        self.b_save.pack(side='left', padx=(0, 6))
        self.gated += [self.b_send, self.b_save]
        row = tk.Frame(self, bg=LCD_BG)
        row.pack(fill='x', **pad)
        self.v_live = tk.BooleanVar(value=True)
        tk.Checkbutton(row, text='Send each change to the MPS-10 at once',
                       variable=self.v_live, bg=LCD_BG, fg=LCD_FG,
                       selectcolor='#15171c', activebackground=LCD_BG,
                       font=F_LCD_S).pack(side='left')
        self.v_auto = tk.BooleanVar(value=False)
        self.cb_auto = tk.Checkbutton(
            row, text='Utility Auto Write (keep after power off)',
            variable=self.v_auto, command=self._auto_write, bg=LCD_BG,
            fg=LCD_FG, selectcolor='#15171c', activebackground=LCD_BG,
            font=F_LCD_S)
        self.cb_auto.pack(side='left', padx=12)
        self.inputs = [(self.cb_auto, 'normal')]

        grid = tk.Frame(self, bg=LCD_BG)
        grid.pack(fill='x', padx=12, pady=(6, 2))
        heads = ('Pad', 'Sensitivity', 'Threshold', 'Retrigger', 'XTalk',
                 'Curve', 'Last hit', '')
        for c, h in enumerate(heads):
            self._lbl(grid, h, font=(FONT, 10, 'bold')).grid(
                row=0, column=c, sticky='w', padx=4)
        self.vars = []
        self.hit_lbl = []
        for p in range(T.NPADS):
            r = p + 1
            self._lbl(grid, T.PAD_NAMES[p], fg=LCD_FG, font=F_LCD_B,
                      width=7, anchor='w').grid(row=r, column=0, sticky='w')
            v = {}
            for c, key in enumerate(('sens', 'thr', 'retrig'), start=1):
                v[key] = tk.IntVar(value=0)
                sb = tk.Spinbox(grid, from_=0, to=100, width=5,
                                textvariable=v[key],
                                command=lambda p=p, k=key: self._edit(p, k))
                sb.grid(row=r, column=c, sticky='w', padx=4, pady=1)
                self.inputs.append((sb, 'normal'))
                v[key].trace_add('write', lambda *a, p=p, k=key:
                                 self._edit(p, k))
            v['xtalk'] = tk.BooleanVar(value=True)
            xb = FlatButton(grid, 'On', lambda p=p: self._toggle_xtalk(p),
                            width=4, font=(FONT, 9, 'bold'))
            xb.grid(row=r, column=4, padx=4)
            v['xtalk_btn'] = xb
            v['xtalk'].trace_add('write', lambda *a, p=p: self._xtalk_text(p))
            v['curve'] = tk.StringVar(value=T.CURVES[0])
            cb = ttk.Combobox(grid, textvariable=v['curve'], width=8,
                              values=T.CURVES, state='readonly')
            cb.grid(row=r, column=5, sticky='w', padx=4)
            cb.bind('<<ComboboxSelected>>',
                    lambda e, p=p: self._edit(p, 'curve'))
            self.inputs.append((cb, 'readonly'))
            hl = self._lbl(grid, '', fg=LCD_CURSOR, font=F_LCD, width=8,
                           anchor='w')
            hl.grid(row=r, column=6, sticky='w', padx=4)
            self.hit_lbl.append(hl)
            fb = FlatButton(grid, 'Factory', lambda p=p: self.factory(p),
                            font=(FONT, 8))
            fb.grid(row=r, column=7, padx=4)
            self.gated += [xb, fb]
            self.vars.append(v)
        row = tk.Frame(self, bg=LCD_BG)
        row.pack(fill='x', **pad)
        for text, cmd in (('Copy pad 1 to pads 2-10',
                           lambda: self.copy_pad(0, range(1, 10))),
                          ('Most sensitive (all pads)',
                           self.most_sensitive)):
            b = FlatButton(row, text, cmd, font=(FONT, 9))
            b.pack(side='left', padx=(0, 6))
            self.gated.append(b)
        self.curve_hint = self._lbl(row, '', anchor='w')
        self.curve_hint.pack(side='left', padx=8)
        self._build_ab()
        self._lbl(self, (
            'Curve is not on the MPS-10\'s PAD Trigger page; only the MIDI '
            'spec lists it, so the editor\nsets it for you. "Last hit" '
            'shows the velocity the MPS-10 sends for each hit (needs '
            'Connected mode).\nSaving into a bank file takes effect when '
            'that bank is imported with All Data.'),
            bg=LCD_TAB, justify='left', anchor='w').pack(
                fill='x', pady=(8, 0), ipadx=12, ipady=6)

    def _build_ab(self):
        box = tk.Frame(self, bg=LCD_TAB)
        box.pack(fill='x', padx=12, pady=(8, 0))
        self._lbl(box, 'A/B test one pad\'s curve', fg=LCD_FG, font=F_LCD_B,
                  bg=LCD_TAB).grid(row=0, column=0, columnspan=6,
                                   sticky='w', padx=8, pady=(6, 2))
        self._lbl(box, 'Pad', bg=LCD_TAB).grid(row=1, column=0, padx=8,
                                               sticky='w')
        self.v_abpad = tk.StringVar(value=T.PAD_NAMES[0])
        ttk.Combobox(box, textvariable=self.v_abpad, values=T.PAD_NAMES,
                     width=8, state='readonly').grid(row=1, column=1,
                                                     sticky='w')
        self.v_a = tk.StringVar(value='Linear')
        self.v_b = tk.StringVar(value='Log2')
        self.b_side = {}
        for c, (side, var) in enumerate((('A', self.v_a), ('B', self.v_b))):
            col = 2 + c * 2
            ttk.Combobox(box, textvariable=var, values=T.CURVES, width=8,
                         state='readonly').grid(row=1, column=col, padx=4)
            b = FlatButton(box, 'Play %s (%s key)' % (side, side.lower()),
                           lambda s=side: self.ab_play(s),
                           font=(FONT, 9, 'bold'))
            b.grid(row=1, column=col + 1, padx=4)
            self.b_side[side] = b
        b = FlatButton(box, 'Clear hits', self.ab_clear, font=(FONT, 9))
        b.grid(row=1, column=6, padx=8)
        self.gated += list(self.b_side.values()) + [b]
        self.ab_stats = {}
        for r, side in enumerate('AB', start=2):
            lb = self._lbl(box, '', fg=LCD_FG, font=F_LCD, bg=LCD_TAB,
                           anchor='w')
            lb.grid(row=r, column=0, columnspan=7, sticky='w', padx=8)
            self.ab_stats[side] = lb
        self._lbl(box, 'Switch to A, play 10 soft hits, switch to B, play '
                  'the same 10. The side whose quietest hits come out\n'
                  'higher (and never silent) is the better curve for soft '
                  'playing.', bg=LCD_TAB, justify='left').grid(
                      row=4, column=0, columnspan=7, sticky='w', padx=8,
                      pady=(2, 6))

    # ---- state -----------------------------------------------------------
    def load(self, rec, source):
        """Show *rec* (Utility record) that came from *source*."""
        if len(rec) < T.RECORD_SIZE - 2:
            self.app.flash('Pad trigger: got %d bytes, expected %d.'
                           % (len(rec), T.RECORD_SIZE))
            return False
        self.rec = bytearray(rec[:T.RECORD_SIZE]).ljust(T.RECORD_SIZE,
                                                        b'\0')
        self.source = source
        self.unsaved = False
        L.log('Pad trigger: loaded from %s', source)
        self.refresh()
        return True

    def refresh(self):
        self._loading = True
        try:
            for p, v in enumerate(self.vars):
                d = T.get(self.rec, p) if self.rec else \
                    dict(zip(('sens', 'thr', 'retrig', 'xtalk', 'curve'),
                             T.FACTORY[p]))
                for k in ('sens', 'thr', 'retrig'):
                    v[k].set(d[k])
                v['xtalk'].set(bool(d['xtalk']))
                v['curve'].set(T.CURVES[d['curve']] if d['curve'] <
                               len(T.CURVES) else T.CURVES[0])
            if self.rec:
                self.v_auto.set(bool(self.rec[T.OFS_AUTO_WRITE]))
        finally:
            self._loading = False
        for b in self.gated:
            b.set_enabled(self.rec is not None)
        for w, on in self.inputs:
            w.configure(state='disabled' if self.rec is None else on)
        if self.rec is None:
            txt, fg = ('Read the settings from the MPS-10 or open a bank '
                       'first.', WARN)
        elif self.source == 'device':
            txt, fg = 'Settings from the MPS-10', LCD_CURSOR
        else:
            txt, fg = 'Settings from %s' % self._short(self.source), LCD_FG
        if self.unsaved:
            txt += '  (changed, not sent/saved)'
        self.status.configure(text=txt, fg=fg)
        self._ab_show()

    @staticmethod
    def _short(path):
        p = os.path.abspath(path)
        return os.path.join(os.path.basename(os.path.dirname(p)),
                            os.path.basename(p))

    def _edit(self, p, key):
        if self._loading or self.rec is None:
            return
        v = self.vars[p][key]
        try:
            val = v.get()
        except (tk.TclError, ValueError):
            return
        if key == 'xtalk':
            val = int(bool(val))
        if T.set_(self.rec, p, **{key: val}):
            L.log('Pad trigger: %s %s = %s', T.SHORT[p], key, val)
            if key == 'curve':
                self.curve_hint.configure(text='%s: %s' % (
                    val, T.CURVE_HINT.get(val, '')))
            self.changed()

    def _toggle_xtalk(self, p):
        v = self.vars[p]['xtalk']
        v.set(not v.get())
        self._edit(p, 'xtalk')

    def _xtalk_text(self, p):
        on = bool(self.vars[p]['xtalk'].get())
        self.vars[p]['xtalk_btn'].configure(text='On' if on else 'Off',
                                            fg='#e6e6ea' if on else WARN)

    def changed(self):
        self.unsaved = True
        if self.v_live.get() and self.source == 'device' and \
                self.app.midi_ready():
            self._schedule_send()
        self.refresh()

    def _schedule_send(self, ms=150):
        if self._send_job:
            return
        self._send_job = self.after(ms, self.send_now)

    def _auto_write(self):
        if self._loading or self.rec is None:
            return
        self.rec[T.OFS_AUTO_WRITE] = int(self.v_auto.get())
        self.changed()

    def factory(self, p):
        if self.rec is None:
            return
        T.set_(self.rec, p, **dict(zip(
            ('sens', 'thr', 'retrig', 'xtalk', 'curve'), T.FACTORY[p])))
        self.changed()

    def copy_pad(self, src, dests):
        if self.rec is None:
            return
        d = T.get(self.rec, src)
        for p in dests:
            T.set_(self.rec, p, **d)
        self.changed()

    def most_sensitive(self):
        """Sensitivity 100, Threshold 0, XTalk off on every pad. Retrigger
        and Curve stay as they are."""
        if self.rec is None:
            return
        for p in range(T.NPADS):
            T.set_(self.rec, p, sens=100, thr=0, xtalk=0)
        self.changed()

    # ---- device ------------------------------------------------------------
    def read_device(self):
        app = self.app
        if not app.midi_ready():
            app.open_connected()
            app.flash('Connect to the MPS-10 first (Device > Connected '
                      'mode).')
            return False
        app._midi_want_util = app._midi_try(app.midi.request_utility)
        if not app._midi_want_util:
            return False
        self.status.configure(text='Asking the MPS-10...', fg=LCD_DIM)
        return True

    def send_now(self):
        self._send_job = None
        app = self.app
        if self.rec is None:
            return False
        if self.source != 'device':
            messagebox.showinfo(
                'Pad trigger', 'Read the settings from the MPS-10 first, '
                'then change them. (Sending sends every Utility setting, '
                "so it has to start from the MPS-10's own.)", parent=self)
            return False
        if not app.midi_ready():
            app.flash('Not connected to the MPS-10.')
            return False
        if not app._midi_try(app.midi.send_utility, bytes(self.rec)):
            return False
        self.unsaved = False
        L.log('Pad trigger: sent to the MPS-10')
        self.refresh()
        return True

    def on_note(self, note, velocity):
        """A pad hit reported by the MPS-10."""
        if self.rec is None:
            return
        p = T.note_to_pad(self.rec).get(note)
        if p is None:
            return
        self.last[p] = velocity
        self.hit_lbl[p].configure(text=str(velocity))
        if self.side and p == self._ab_pad():
            h = self.hits[self.side]
            h.append(velocity)
            del h[:-HIT_KEEP]
            self._ab_show()

    # ---- files -------------------------------------------------------------
    def open_bank_file(self):
        bank = self.app.bank
        if bank is None:
            return self.open_file()
        if not os.path.exists(T.global_path(bank.path)):
            messagebox.showinfo(
                'Pad trigger', 'This bank has no user_global.dat, the file '
                'with these settings. Read them from the MPS-10, or use '
                'Open file... to take them from another bank.', parent=self)
            return False
        return self.open_path(bank.path)

    def open_file(self):
        p = filedialog.askopenfilename(
            parent=self, title='Open user_global.dat (or a .syx dump)',
            filetypes=[('MPS-10 settings', '*.dat *.syx'), ('All', '*')])
        if p:
            return self.open_path(p)
        return False

    def open_path(self, path):
        try:
            rec = T.read_record(T.global_path(path))
        except (OSError, ValueError) as e:
            messagebox.showerror('Pad trigger', str(e), parent=self)
            return False
        src = T.global_path(path)
        return self.load(rec, src if not src.lower().endswith('.syx')
                         else src)

    def save_file(self, path=None, ask=True):
        if self.rec is None:
            return False
        if path is None:
            if self.source not in (None, 'device') and \
                    not self.source.lower().endswith('.syx'):
                path = self.source
            elif self.app.bank is not None:
                path = T.global_path(self.app.bank.path)
            else:
                path = filedialog.askopenfilename(
                    parent=self, title='Pick the bank\'s user_global.dat',
                    filetypes=[('user_global.dat', '*.dat')])
                if not path:
                    return False
        if ask and not messagebox.askyesno(
                'Pad trigger', 'Write these Utility settings into\n%s?\n\n'
                'The old file is backed up first. They reach the MPS-10 '
                'when that bank is imported with All Data.'
                % self._short(path), parent=self):
            return False
        try:
            T.write_file(path, self.rec)
        except (OSError, ValueError) as e:
            messagebox.showerror('Pad trigger', str(e), parent=self)
            return False
        if self.source != 'device':
            self.source = path
            self.unsaved = False
        self.app.flash('Saved pad trigger settings to %s.'
                       % self._short(path))
        self.refresh()
        return True

    # ---- A/B -----------------------------------------------------------------
    def _ab_pad(self):
        try:
            return T.PAD_NAMES.index(self.v_abpad.get())
        except ValueError:
            return 0

    def ab_play(self, side):
        """Put the A or B curve on the A/B pad (and send it)."""
        if self.rec is None:
            return False
        p = self._ab_pad()
        curve = (self.v_a if side == 'A' else self.v_b).get()
        self.side = side
        T.set_(self.rec, p, curve=curve)
        for s, b in self.b_side.items():
            b.set_lit(s == side)
        L.log('Pad trigger: A/B %s = %s on %s', side, curve, T.SHORT[p])
        self.unsaved = True
        if self.source == 'device' and self.app.midi_ready():
            self.send_now()
        self.refresh()
        return True

    def ab_clear(self):
        self.hits = {'A': [], 'B': []}
        self._ab_show()

    def _ab_show(self):
        for side in 'AB':
            h = self.hits[side]
            cur = (self.v_a if side == 'A' else self.v_b).get()
            mark = '▶ ' if side == self.side else '   '
            if not h:
                txt = '%s%s (%s): no hits yet' % (mark, side, cur)
            else:
                low = sorted(h)[:max(1, len(h) // 4)]
                txt = ('%s%s (%s): %d hits, quietest %d, quiet quarter avg '
                       '%.0f, median %.0f' % (
                           mark, side, cur, len(h), min(h),
                           sum(low) / len(low), statistics.median(h)))
            self.ab_stats[side].configure(text=txt)

    def ab_summary(self):
        """(min A, min B) of the hits so far, None where there are none."""
        return tuple(min(self.hits[s]) if self.hits[s] else None
                     for s in 'AB')
