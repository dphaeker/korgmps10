"""The Connected mode window (MPS-10 over USB MIDI).
"""


import tkinter as tk
from tkinter import ttk

import mps10_midi as MIDI
import mps10_settings as S

from .theme import (
    FONT, F_LCD, F_LCD_S, F_LCD_TITLE, LCD_BG, LCD_CURSOR, LCD_DIM, LCD_FG,
    LCD_TAB, WARN)
from .util import clamp
from .widgets import FlatButton


class ConnectedWindow(tk.Toplevel):
    """Connected mode: pick the MPS-10's MIDI ports, connect, and choose
    what follows what."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title('Connected mode: MPS-10 over USB')
        self.configure(bg=LCD_BG)
        self.transient(app)
        pad = dict(padx=12, pady=3)
        self.status = tk.Label(self, text='', bg=LCD_BG, fg=LCD_FG,
                               font=F_LCD_TITLE, anchor='w')
        self.status.pack(fill='x', padx=12, pady=(10, 4))
        self.mido = MIDI.backend()
        if self.mido is None:
            tk.Label(self, text=MIDI.INSTALL_HINT, bg=LCD_BG, fg=WARN,
                     font=F_LCD, justify='left', anchor='w').pack(
                         fill='x', **pad)
        row = tk.Frame(self, bg=LCD_BG)
        row.pack(fill='x', **pad)
        tk.Label(row, text='Send to', bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S,
                 width=9, anchor='w').grid(row=0, column=0, sticky='w')
        tk.Label(row, text='Listen to', bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S,
                 width=9, anchor='w').grid(row=1, column=0, sticky='w')
        self.v_out, self.v_in = tk.StringVar(), tk.StringVar()
        self.cb_out = ttk.Combobox(row, textvariable=self.v_out, width=38,
                                   state='readonly')
        self.cb_in = ttk.Combobox(row, textvariable=self.v_in, width=38,
                                  state='readonly')
        self.cb_out.grid(row=0, column=1, sticky='w', pady=2)
        self.cb_in.grid(row=1, column=1, sticky='w', pady=2)
        FlatButton(row, 'Refresh', self.rescan, font=(FONT, 9, 'bold')).grid(
            row=0, column=2, padx=6)
        self.btn = FlatButton(row, 'Connect', self.toggle,
                              font=(FONT, 10, 'bold'))
        self.btn.grid(row=1, column=2, padx=6)
        o = app.midi_opts
        self.v_kit = tk.BooleanVar(value=bool(o.get('follow_kit')))
        self.v_live = tk.BooleanVar(value=bool(o.get('live')))
        self.v_dev = tk.BooleanVar(value=bool(o.get('follow_device')))
        for text, var, key in (
                ("Picking a kit here switches the MPS-10 to that kit",
                 self.v_kit, 'follow_kit'),
                ('Live edits: the MPS-10 plays the kit and INSTs as you '
                 'edit them here', self.v_live, 'live'),
                ('Changing the kit on the MPS-10 picks it here too',
                 self.v_dev, 'follow_device')):
            tk.Checkbutton(self, text=text, variable=var, bg=LCD_BG,
                           fg=LCD_FG, selectcolor='#15171c',
                           activebackground=LCD_BG, font=F_LCD, anchor='w',
                           command=lambda v=var, k=key: app.midi_set_opt(
                               k, v.get())).pack(fill='x', **pad)
        row = tk.Frame(self, bg=LCD_BG)
        row.pack(fill='x', **pad)
        tk.Label(row, text='MIDI channel (Utility > MIDI on the MPS-10)',
                 bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S).pack(side='left')
        self.v_ch = tk.IntVar(value=int(o.get('channel', 10)))
        tk.Spinbox(row, from_=1, to=16, width=4, textvariable=self.v_ch,
                   command=self._channel).pack(side='left', padx=6)
        row = tk.Frame(self, bg=LCD_BG)
        row.pack(fill='x', padx=12, pady=(8, 3))
        self.gated = []             # greyed out until connected
        for text, cmd, needs in (
                ('Send kit + INSTs now', app.midi_send_now, 'kit'),
                ('Write INST to MPS-10...', app.midi_write_inst, 'inst'),
                ('Write kit to MPS-10...', app.midi_write_kit, 'kit'),
                ("Get MPS-10's kit", app.midi_get_kit, 'kit'),
                ('Pad trigger...', app.open_trigger, None)):
            b = FlatButton(row, text, cmd, font=(FONT, 9, 'bold'))
            b.pack(side='left', padx=(0, 6))
            if needs:
                self.gated.append((b, needs))
        tk.Label(self, text=(
            'Kit switching needs "Enable Control/Program Change Tx/Rx" on '
            'the MPS-10 (UTILITY > MIDI).\nLive edits change what the '
            "MPS-10 plays now; they stay on the device only if you write "
            'them.\nSamples (the audio) cannot go over MIDI: the MPS-10 '
            'must already have this bank\'s\nsamples, so import the bank '
            'from a USB flash drive first.'),
            bg=LCD_TAB, fg=LCD_DIM, font=F_LCD_S, justify='left',
            anchor='w').pack(fill='x', padx=0, pady=(8, 0), ipadx=12,
                             ipady=6)
        self.scan()
        self.refresh()

    def _channel(self):
        try:
            ch = clamp(int(self.v_ch.get()), 1, 16)
        except (ValueError, tk.TclError):
            return
        self.app.midi_set_opt('channel', ch)
        if self.app.midi is not None:
            self.app.midi.ch = ch - 1

    def rescan(self):
        self.scan()
        n = len(self.cb_out['values'])
        self.app.flash('Found %d MIDI port%s%s.' % (
            n, '' if n == 1 else 's', '' if self.found else
            ', none of them an MPS-10'))

    def scan(self):
        ins, outs = MIDI.list_ports(self.mido)
        self.cb_out['values'], self.cb_in['values'] = outs, ins
        saved = S.get('midi') or {}
        mps = lambda n: 'MPS' in n.upper()
        self.found = any(mps(n) for n in outs)
        for var, names, key in ((self.v_out, outs, 'out'),
                                (self.v_in, ins, 'inp')):
            cur, want = var.get(), saved.get(key)
            if self.found:       # an MPS-10 port beats any other choice
                pick = next((n for n in (cur, want) if n in names and
                             mps(n)), next(n for n in names if mps(n)) if
                            any(mps(n) for n in names) else '')
            else:                # never guess another device
                pick = cur if cur in names else ''
            var.set(pick)
        self.refresh()

    def toggle(self):
        app = self.app
        if app.midi is not None:
            app.midi_disconnect()
        elif not self.v_out.get():
            self.status.configure(text='No MIDI port found: is the MPS-10 '
                                  'plugged in and on?', fg=WARN)
            return
        else:
            app.midi_connect(self.v_out.get(), self.v_in.get() or None)
        self.refresh()

    def refresh(self):
        app = self.app
        info = app.midi_info
        state = info.get('state') if app.midi is not None else None
        if state == 'ok':
            txt = '● Connected to the MPS-10 on %s' % info.get('port')
            if info.get('system'):
                txt += '  (system %s, global channel %d)' % (
                    info['system'], info.get('channel', 0) + 1)
            self.status.configure(text=txt, fg=LCD_CURSOR)
        elif state == 'waiting':
            self.status.configure(text='◌ Waiting for the MPS-10 to answer '
                                  'on %s...' % info.get('port'), fg=LCD_DIM)
        elif state == 'noanswer':
            self.status.configure(text='○ No answer on %s. Pick the MPS-10 '
                                  'port (or switch it on) and connect again.'
                                  % info.get('port'), fg=WARN)
        elif getattr(app, '_midi_lost', None):
            self.status.configure(text='○ MPS-10 unplugged. It reconnects '
                                  'when it comes back.', fg=WARN)
        elif not getattr(self, 'found', True):
            self.status.configure(text='○ MPS-10 not found. Plug it in with '
                                  'USB, switch it on, press Refresh.',
                                  fg=WARN)
        else:
            self.status.configure(text='○ Not connected', fg=LCD_DIM)
        self.btn.configure(text='Disconnect' if app.midi is not None
                           else 'Connect')
        self.gate()

    def gate(self):
        for b, needs in self.gated:
            b.set_enabled(self.app.midi_can(needs))
