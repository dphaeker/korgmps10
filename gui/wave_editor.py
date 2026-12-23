"""The waveform editor window.
"""


import os
import tkinter as tk
import wave
from tkinter import simpledialog

import mps10_format as F
import mps10_import as MI

from .theme import (
    FONT, F_LCD_S, LCD_BG, LCD_CURSOR, LCD_CYAN, LCD_DIM, LCD_FG, MAGENTA,
    PANEL_BG)
from .widgets import FlatButton


class WaveEditor(tk.Toplevel):
    """Waveform of one sample: zoom, drag Start / Loop markers (record
    values), drag the crop-end marker and crop, fades and normalize (these
    rewrite the WAV; undo puts the old file back)."""

    W, H = 1000, 260

    def __init__(self, app, si):
        super().__init__(app)
        self.app, self.si = app, si
        self.configure(bg=PANEL_BG)
        self.geometry('+%d+%d' % (app.winfo_rootx() + 60,
                                  app.winfo_rooty() + 80))
        bar = tk.Frame(self, bg=PANEL_BG)
        bar.pack(fill='x', padx=8, pady=6)
        self.btns = []              # greyed out when there is no WAV
        for text, cmd in (('Zoom +', lambda: self.zoom(0.5)),
                          ('Zoom -', lambda: self.zoom(2.0)),
                          ('Fit', self.fit), ('Play', self.play),
                          ('Fade in...', lambda: self.fade('fade_in')),
                          ('Fade out...', lambda: self.fade('fade_out')),
                          ('Normalize', lambda: self.edit('normalize')),
                          ('Crop to S-E', self.crop)):
            b = FlatButton(bar, text, cmd, font=(FONT, 9, 'bold'))
            b.pack(side='left', padx=(0, 4))
            self.btns.append(b)
        self.info = tk.Label(bar, text='', bg=PANEL_BG, fg=LCD_FG,
                             font=F_LCD_S)
        self.info.pack(side='right')
        self.c = tk.Canvas(self, width=self.W, height=self.H, bg=LCD_BG,
                           highlightthickness=0)
        self.c.pack(padx=8)
        self.sx = tk.Scrollbar(self, orient='horizontal', command=self._pan)
        self.sx.pack(fill='x', padx=8)
        tk.Label(self, text='Drag S (start) and L (loop). Drag E to choose '
                 'where Crop cuts (the End of a sample is tied to its WAV, '
                 'so it only changes by cropping). Wheel: zoom, Shift+wheel: '
                 'scroll.', bg=PANEL_BG, fg='#6a7080',
                 font=(FONT, 8)).pack(fill='x', padx=8, pady=(2, 6))
        self.c.bind('<ButtonPress-1>', self._press)
        self.c.bind('<B1-Motion>', self._drag)
        self.c.bind('<ButtonRelease-1>', self._release)
        self.c.bind('<MouseWheel>', self._wheel)
        self.c.bind('<Button-4>', lambda e: self.zoom(0.8, e.x))
        self.c.bind('<Button-5>', lambda e: self.zoom(1.25, e.x))
        self._held = None
        self.load()

    # -- data
    def rec(self):
        return F.record_offset('sample', self.si)

    def get(self, off):
        return F.get_field(self.app.bank.buf['sample'], self.rec() + off,
                           'u32')

    def load(self):
        b = self.app.bank
        self.path = b.wav_path_for_sample(self.si)
        self.title('Sample %04d  %s' % (self.si, F.read_name(
            b.buf['sample'], 'sample', self.si)))
        self.samples = []
        self.n = 1
        if self.path and os.path.exists(self.path) and \
                not MI.wav_problem(self.path):
            w = wave.open(self.path)
            n, ch, sw = w.getnframes(), w.getnchannels(), w.getsampwidth()
            data = w.readframes(n)
            w.close()
            full = float(1 << (8 * sw - 1))
            frame = ch * sw
            if sw == 1:
                self.samples = [(data[o] - 128) / 128.0
                                for o in range(0, len(data), frame)]
            else:
                self.samples = [int.from_bytes(data[o:o + sw], 'little',
                                               signed=True) / full
                                for o in range(0, n * frame, frame)]
            self.n = max(1, n)
        for b in self.btns:
            b.set_enabled(bool(self.samples))
        self.cut = self.get(28)
        self.fit()

    def fit(self):
        self.v0, self.v1 = 0, self.n
        self.draw()

    def zoom(self, f, x=None):
        x = self.W / 2 if x is None else x
        at = self.v0 + (self.v1 - self.v0) * x / float(self.W)
        span = max(64, min(self.n, (self.v1 - self.v0) * f))
        self.v0 = max(0, min(self.n - span, at - span * x / float(self.W)))
        self.v1 = self.v0 + span
        self.draw()

    def _pan(self, *args):
        span = self.v1 - self.v0
        if args[0] == 'moveto':
            self.v0 = max(0, min(self.n - span, float(args[1]) * self.n))
        else:
            step = int(args[1]) * span * (0.9 if args[2] == 'pages' else 0.1)
            self.v0 = max(0, min(self.n - span, self.v0 + step))
        self.v1 = self.v0 + span
        self.draw()

    def _wheel(self, e):
        if e.state & 1:
            return self._pan('scroll', -1 if e.delta > 0 else 1, 'units')
        self.zoom(0.8 if e.delta > 0 else 1.25, e.x)

    def x_of(self, frame):
        return (frame - self.v0) * self.W / float(self.v1 - self.v0)

    def frame_of(self, x):
        return int(max(0, min(self.n - 1, self.v0 + x * (self.v1 - self.v0)
                              / float(self.W))))

    def draw(self):
        c, W, H = self.c, self.W, self.H
        c.delete('all')
        if not self.samples:
            c.create_text(W / 2, H / 2, text='(WAV not found)', fill=LCD_DIM)
            return
        mid = H / 2.0
        s0, s1 = int(self.v0), int(self.v1)
        per = max(1, (s1 - s0) // W)
        stride = max(1, per // 64)
        start, loop = self.get(24), self.get(32)
        for x in range(W):
            a = s0 + x * per
            seg = self.samples[a:min(s1, a + per):stride] or [0.0]
            lo, hi = min(seg), max(seg)
            fr = a
            col = '#9fb4c8' if start <= fr <= self.cut else '#3a4250'
            c.create_line(x, mid - hi * (mid - 6), x,
                          mid - lo * (mid - 6) + 1, fill=col)
        c.create_line(0, mid, W, mid, fill='#2a2d33')

        def mark(frame, col, txt):
            x = self.x_of(frame)
            if -2 <= x <= W + 2:
                c.create_line(x, 0, x, H, fill=col, width=2)
                c.create_rectangle(x, 0, x + 16, 14, fill=col, outline='')
                c.create_text(x + 8, 7, text=txt, fill='#000000',
                              font=(FONT, 8, 'bold'))
        mark(start, LCD_CURSOR, 'S')
        if self.app.bank.buf['sample'][self.rec() + 36]:
            mark(loop, LCD_CYAN, 'L')
        mark(self.cut, MAGENTA, 'E')
        self.sx.set(self.v0 / float(self.n), self.v1 / float(self.n))
        rate = 48000.0
        self.info.configure(text='S %d  L %d  E %d   %.3f s   view %.0f%%' % (
            start, loop, self.cut, (self.cut - start + 1) / rate,
            100.0 * (self.v1 - self.v0) / self.n))

    # -- markers
    def _press(self, e):
        best = None
        for key, frame in (('S', self.get(24)), ('L', self.get(32)),
                           ('E', self.cut)):
            d = abs(self.x_of(frame) - e.x)
            if d <= 8 and (best is None or d < best[0]):
                best = (d, key)
        self._held = best[1] if best else None

    def _drag(self, e):
        if not self._held:
            return
        fr = self.frame_of(e.x)
        end = self.get(28)
        buf = self.app.bank.buf['sample']
        o = self.rec()
        if self._held == 'S':
            F.set_field(buf, o + 24, 'u32', max(0, min(fr, end)))
        elif self._held == 'L':
            F.set_field(buf, o + 32, 'u32', max(self.get(24),
                                               min(fr, end)))
        else:
            self.cut = max(self.get(24) + 1, min(fr, self.n - 1))
        self.draw()

    def _release(self, e):
        held, self._held = self._held, None
        if held in ('S', 'L'):
            self.app.bank.mark_dirty('sample')
            self.app.commit('Move %s marker' % held)
            self.app.after_param_change(None, rebuild=True)

    # -- audio edits
    def play(self):
        self.app.play_sample(self.si)

    def fade(self, how):
        ms = simpledialog.askinteger(
            'Fade', 'Length in milliseconds:', parent=self, minvalue=1,
            maxvalue=60000, initialvalue=5 if how == 'fade_in' else 50)
        if ms:
            self.edit(how, ms)

    def edit(self, how, arg=None):
        self.app.wav_edit([self.si], how, arg)
        self.load()

    def crop(self):
        start = self.get(24)
        if self.cut >= self.n - 1 and start == 0:
            return self.app.flash('Drag S or E first: nothing to crop.')
        self.app.wav_edit([self.si], 'crop', (start, self.cut))
        self.load()
