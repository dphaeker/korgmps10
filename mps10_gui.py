"""
mps10_gui.py — front-panel style editor for a Korg MPS-10 "ALL DATA" bank.

The window is laid out like the MPS-10 itself (owner's manual p.6-7):

* the four thin CC pads (7-10) across the top, pads 3-6 in the middle row and
  pads 1 and 2 at the bottom corners, with the external trigger inputs A-D and
  the pedal next to them. Each pad shows the INST it plays, and its LED shows
  magenta for a one-shot INST, cyan for a repeat INST and green when unassigned;
* the control panel in the middle: an LCD that copies the device's screens
  (KIT, PAD EDIT, CC PAD, EQ, Insert/Main FX, INST, Velocity, Block Layout,
  Block Edit, SAMPLE ...), the MODE buttons (KIT / INST / SAMPLE / UTILITY),
  EDIT / WRITE / EXIT, the KIT +/- buttons, the VALUE knob and the
  METRONOME (page) knob.

How to drive it (mouse or keyboard):
  click a pad .............. select it (KIT mode: opens PAD EDIT for that pad)
  double-click a pad ....... edit the INST that pad plays
  click a parameter ........ move the cursor to it
  double-click / Enter ..... edit it (pick from a list, or type a value)
  VALUE knob, + / - keys,
  mouse wheel on the
  highlighted value ........ change the value (Shift = bigger steps)
  PAGE knob, Left / Right .. switch LCD pages (also: click the tabs at the bottom)
  Up / Down ................ move the cursor
  EXIT / Esc ............... back to the top page
  WRITE / Ctrl-S ........... save the bank (a backup is made first)

Only the Python standard library is used. Data handling lives in
utilities/ (mps10_bank.py, mps10_format.py, ...); this file is presentation
only.
"""
import math
import os
import sys
import wave
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

_UTIL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'utilities')
if _UTIL not in sys.path:
    sys.path.insert(0, _UTIL)

import mps10_format as F
import mps10_backup as MB
import mps10_settings as S
from mps10_bank import Bank
import mps10_import as MI
import mps10_audio as A
import mps10_usb as U
import mps10_preset as PR
import mps10_usage as UG
import mps10_delete as MD
import mps10_undo as UN
import mps10_layout as LY
import mps10_fields as F2
import mps10_wavtools as WT
import mps10_midi as MIDI
import random
import shutil
import time

try:
    import mps10_presets as P
except Exception:                                   # generated data is optional
    P = None

DEFAULT_BANK = S.default_bank()

# ---------------------------------------------------------------- theme ----
BODY = '#141416'          # unit body
BODY_EDGE = '#2b2b2f'
PAD_FACE = '#2a2a2e'
PAD_HATCH = '#323237'
PAD_SEL = '#5fd3ff'       # light-blue selection border (as on the LCD)
PANEL = '#1d1d20'
PANEL_EDGE = '#3a3a3f'
BTN = '#2f2f34'
BTN_TEXT = '#d8d8dc'
LED_OFF = '#4a2222'
LED_RED = '#ff3b30'
LED_WHITE = '#f2f2f2'
LCD_BG = '#000000'
LCD_FG = '#f4f6fa'
LCD_DIM = '#7d8594'
LCD_BOX = '#4c5260'
LCD_CURSOR = '#3ee07a'    # green cursor
LCD_CYAN = '#2fd6e8'
LCD_ORANGE = '#ff8c1a'
LCD_PURPLE = '#7b6cff'
LCD_TAB = '#2a2d33'
MAGENTA = '#ff3d9a'
CYAN = '#23d5ec'
GREEN = '#1f9e63'
WARN = '#ffb020'

FONT = 'Helvetica'
F_LCD = (FONT, 12)
F_LCD_B = (FONT, 12, 'bold')
F_LCD_S = (FONT, 10)
F_LCD_TITLE = (FONT, 15, 'bold')
F_LCD_BIG = (FONT, 34, 'bold')
F_LCD_NAME = (FONT, 18, 'bold')
F_PANEL = (FONT, 9, 'bold')
F_PAD_NUM = (FONT, 13, 'bold')
F_PAD_TXT = (FONT, 10)

# ------------------------------------------------------------ pad layout ---
# Pad index (0-14, the kit's pad order) -> label. Positions follow the pad map
# drawn on the device's PAD EDIT screen (owner's manual p.21):
#     [ 7 ][ 8 ][ 9 ][10]      <- CC pads
#     [ 3 ][ 4 ][ 5 ][ 6 ]
#     [ 1 ]  (panel)   [ 2 ]   pedal between them, triggers A-D below
PAD_NAMES = ['%d' % (i + 1) for i in range(10)] + ['A', 'B', 'C', 'D', 'Pedal']
PAD_LONG = ['PAD %d' % (i + 1) for i in range(10)] + \
           ['TRIG A', 'TRIG B', 'TRIG C', 'TRIG D', 'PEDAL']

WIN_W = 1280
SIDE_W = 170                       # width of pads 1 and 2 beside the screen
LCD_H = 400                        # the centre screen (its width fills in)
CC_Y, CC_H = 10, 38                # CC pads 7-10
MID_Y, MID_H = 56, 96              # pads 3-6
EXT_H, PED_H, GAP = 54, 44, 16     # triggers A-D, pedal / STOP ALL
PANEL_X = 12 + SIDE_W + 10
PANEL_W, PANEL_H = WIN_W - 2 * PANEL_X, LCD_H + 78
LCD_W = PANEL_W - 214
PANEL_Y = MID_Y + MID_H + 8
BOT_Y, BOT_H = PANEL_Y, PANEL_H - (GAP + EXT_H + GAP + PED_H)
UNIT_H = PANEL_Y + PANEL_H + 12
WIN_H = UNIT_H + 56
PAD_W = (WIN_W - 24 - 3 * 8) / 4.0


def pad_rects():
    """{pad index: (x0, y0, x1, y1)} on the unit canvas."""
    r = {}
    for k in range(4):                                   # CC pads 7-10
        x = 12 + k * (PAD_W + 8)
        r[6 + k] = (x, CC_Y, x + PAD_W, CC_Y + CC_H)
    for k in range(4):                                   # pads 3-6
        x = 12 + k * (PAD_W + 8)
        r[2 + k] = (x, MID_Y, x + PAD_W, MID_Y + MID_H)
    r[0] = (12, BOT_Y, PANEL_X - 10, BOT_Y + BOT_H)      # pad 1
    r[1] = (PANEL_X + PANEL_W + 10, BOT_Y, WIN_W - 12, BOT_Y + BOT_H)  # pad 2
    # external inputs: A B under pad 1, C D under pad 2, pedal under C/D
    ty = BOT_Y + BOT_H + GAP
    lw = (PANEL_X - 10 - 12 - 8) / 2.0
    r[10] = (12, ty, 12 + lw, ty + EXT_H)
    r[11] = (12 + lw + 8, ty, PANEL_X - 10, ty + EXT_H)
    rx = PANEL_X + PANEL_W + 10
    r[12] = (rx, ty, rx + lw, ty + EXT_H)
    r[13] = (rx + lw + 8, ty, WIN_W - 12, ty + EXT_H)
    py = ty + EXT_H + GAP
    r[14] = (12, py, PANEL_X - 10, py + PED_H)
    return r


# Compact layout: every pad in two rows across the top, a big screen below
# with plain buttons beside it.
C_ROW1_H, C_ROW2_H, C_GAP = 76, 44, 6
C_SIDE_W = 150                     # button column left of the screen
C_LCD_Y = 10 + C_ROW1_H + C_GAP + C_ROW2_H + 12
C_LCD_W = WIN_W - 24 - C_SIDE_W - 12
C_LCD_H = 470
C_UNIT_H = C_LCD_Y + C_LCD_H + 18


def pad_rects_compact():
    """{pad: rect} plus the STOP ALL rect for the compact layout: pads 1-10
    in the first row, A-D and the pedal (then STOP ALL) in the second."""
    r = {}
    w1 = (WIN_W - 24 - 9 * C_GAP) / 10.0
    y = 10
    for i in range(10):
        x = 12 + i * (w1 + C_GAP)
        r[i] = (x, y, x + w1, y + C_ROW1_H)
    w2 = (WIN_W - 24 - 5 * C_GAP) / 6.0
    y = 10 + C_ROW1_H + C_GAP
    for k, p in enumerate((10, 11, 12, 13, 14)):
        x = 12 + k * (w2 + C_GAP)
        r[p] = (x, y, x + w2, y + C_ROW2_H)
    x = 12 + 5 * (w2 + C_GAP)
    stop = (x, y, x + w2, y + C_ROW2_H)
    return r, stop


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


class AutoScrollbar(tk.Scrollbar):
    """A thin scroll bar that floats over the right (or bottom) edge of the
    widget it scrolls and stays hidden until it's used: it shows while the
    pointer is over that widget or the content scrolls, and only when there
    is something to scroll. It hides again shortly after."""

    HIDE_MS = 1200

    def __init__(self, master, target, orient='vertical', width=10, **kw):
        super().__init__(master, orient=orient, width=width, **kw)
        self.target = target
        self.orient = orient
        self._range = (0.0, 1.0)
        self._shown = False
        self._job = None
        self._inside = False
        for w in (target, self):
            w.bind('<Enter>', self._enter, add='+')
            w.bind('<Leave>', self._leave, add='+')
        self.bind('<ButtonPress-1>', lambda e: self._cancel(), add='+')
        self.bind('<Destroy>', lambda e: self._cancel(), add='+')

    def needed(self):
        lo, hi = self._range
        return lo > 0.0 or hi < 1.0

    def set(self, first, last):
        new = (float(first), float(last))
        moved = new != self._range
        self._range = new
        super().set(first, last)
        if not self.needed():
            self._hide()
        elif moved and self._shown is False and self._inside:
            self._show()
        elif moved and self._shown:
            self._later()

    def _enter(self, e=None):
        self._inside = True
        self._cancel()
        if self.needed():
            self._show()

    def _leave(self, e=None):
        self._inside = False
        self._later()

    def _show(self):
        if self._shown or not self.target.winfo_exists():
            return
        if self.orient == 'vertical':
            self.place(in_=self.target, relx=1.0, rely=0.0, relheight=1.0,
                       anchor='ne')
        else:
            self.place(in_=self.target, relx=0.0, rely=1.0, relwidth=1.0,
                       anchor='sw')
        self.lift()
        self._shown = True

    def _hide(self):
        self._cancel()
        if self._shown:
            self.place_forget()
            self._shown = False

    def _cancel(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _later(self):
        self._cancel()
        try:
            self._job = self.after(self.HIDE_MS, self._timeout)
        except tk.TclError:
            pass

    def _timeout(self):
        self._job = None
        try:
            px, py = self.winfo_pointerxy()
            over = self.winfo_containing(px, py)
        except (tk.TclError, KeyError):
            over = None
        if over is self or (self._inside and self.needed()):
            self._later()                       # still in use
        else:
            self._hide()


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


# ------------------------------------------------------------ Param --------
class Param:
    """One editable line on the LCD.

    kind: 'num' | 'enum' | 'name' | 'pick' | 'action' | 'info' | 'header'
      num    get()/set(raw), lo/hi/step, fmt(raw)->str, parse(str)->raw
      enum   opts [(raw, label)]
      name   text up to *size* characters
      pick   choices() -> [(raw, label)] shown in a searchable list
      action action() runs on Enter / double-click
    rebuild=True re-renders the page after a change (for params that change
    which other params are shown).
    """

    def __init__(self, label, kind='num', get=None, set=None, lo=0, hi=100,
                 step=1, big=10, fmt=None, parse=None, opts=None, size=24,
                 choices=None, action=None, rebuild=False, color=None,
                 width=12, tip=None):
        self.label, self.kind = label, kind
        self.get, self._set = get, set
        self.lo, self.hi, self.step, self.big = lo, hi, step, big
        self.fmt = fmt
        self.parse = parse
        self.opts = opts
        self.size = size
        self.choices = choices
        self.action = action
        self.rebuild = rebuild
        self.color = color
        self.width = width
        self.tip = tip

    @property
    def selectable(self):
        return self.kind not in ('info', 'header')

    def display(self):
        if self.kind in ('header',):
            return ''
        if self.kind == 'action':
            return self.fmt() if callable(self.fmt) else '▶'
        v = self.get() if self.get else ''
        if self.kind == 'enum':
            for raw, lab in self.opts:
                if raw == v:
                    return lab
            return '? (%r)' % (v,)
        if self.kind == 'pick':
            return self.fmt(v) if self.fmt else str(v)
        if self.fmt:
            return self.fmt(v)
        return str(v)

    def set(self, v):
        if self._set:
            self._set(v)

    def nudge(self, d):
        if self.kind == 'num':
            self.set(clamp(self.get() + d * self.step, self.lo, self.hi))
            return True
        if self.kind == 'enum':
            vals = [o[0] for o in self.opts]
            cur = self.get()
            i = vals.index(cur) if cur in vals else 0
            self.set(vals[clamp(i + d, 0, len(vals) - 1)])
            return True
        if self.kind == 'pick' and self.choices:
            vals = [c[0] for c in self.choices()]
            cur = self.get()
            if not vals:
                return False
            i = vals.index(cur) if cur in vals else 0
            self.set(vals[clamp(i + d, 0, len(vals) - 1)])
            return True
        return False


# ------------------------------------------------------------ widgets ------
class PanelButton(tk.Canvas):
    """A hardware-style button (drawn, so it also looks right on macOS where
    tk.Button ignores colours). Has an LED strip that can be lit."""

    def __init__(self, parent, text, command, w=78, h=30, led=True,
                 font=F_PANEL, sub=None):
        super().__init__(parent, width=w, height=h + (12 if sub else 0),
                         bg=PANEL, highlightthickness=0, cursor='hand2')
        self.text, self.command, self.w, self.h = text, command, w, h
        self.has_led, self.lit, self.led_color = led, False, LED_RED
        self.enabled = True
        self.font, self.sub = font, sub
        self._down = False
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<ButtonRelease-1>', self._release)
        self.draw()

    def draw(self):
        self.delete('all')
        off = 1 if self._down else 0
        self.create_rectangle(2, 2 + off, self.w - 2, self.h - 2 + off,
                              fill='#3a3a40' if self._down else BTN,
                              outline='#55555c', width=1)
        if self.has_led:
            col = self.led_color if self.lit else ('#3b3b40' if self.enabled
                                                   else '#2a2a2e')
            self.create_rectangle(8, 5 + off, self.w - 8, 8 + off, fill=col,
                                  outline='')
        self.create_text(self.w / 2, self.h / 2 + 3 + off, text=self.text,
                         fill=BTN_TEXT if self.enabled else '#66666c',
                         font=self.font)
        if self.sub:
            self.create_text(self.w / 2, self.h + 5, text=self.sub,
                             fill='#8a8a90', font=(FONT, 7, 'bold'))

    def set_lit(self, lit, color=LED_RED):
        self.lit, self.led_color = lit, color
        self.draw()

    def _press(self, _e):
        self._down = True
        self.draw()

    def _release(self, e):
        self._down = False
        self.draw()
        if 0 <= e.x <= self.w and 0 <= e.y <= self.h + 12 and self.command:
            self.command()


class FlatButton(tk.Label):
    """A plain, modern button for the compact layout (a Label, so colours
    work on macOS too). Same set_lit() as PanelButton: lit = highlighted."""

    BG, HOVER, DOWN, FG = '#2b2d33', '#373a42', '#1e1f23', '#e6e6ea'

    def __init__(self, parent, text, command, width=None, font=None,
                 lit_color='#2d6cb5'):
        super().__init__(parent, text=text, bg=self.BG, fg=self.FG,
                         font=font or (FONT, 10, 'bold'), padx=10, pady=5,
                         cursor='hand2', width=width or 0)
        self.command, self.lit, self.lit_color = command, False, lit_color
        self._hover = False
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<ButtonPress-1>', lambda e: self.configure(bg=self.DOWN))
        self.bind('<ButtonRelease-1>', self._release)

    def _colour(self):
        if self.lit:
            return self.lit_color
        return self.HOVER if self._hover else self.BG

    def _set_hover(self, on):
        self._hover = on
        self.configure(bg=self._colour())

    def _release(self, e):
        self.configure(bg=self._colour())
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.command()

    def set_lit(self, lit, color=None):
        self.lit = lit
        if color is not None and color != LED_RED:
            self.lit_color = color
        elif color == LED_RED:
            self.lit_color = '#b33a3a'
        self.configure(bg=self._colour())


class Knob(tk.Canvas):
    """Rotary knob: drag up/down or use the mouse wheel to turn; click to
    press (the VALUE knob's ENTER)."""

    def __init__(self, parent, size, label, on_turn, on_press=None, sub=None):
        self.cw = max(size + 16, 86)
        super().__init__(parent, width=self.cw, height=size + 30, bg=PANEL,
                         highlightthickness=0, cursor='hand2')
        self.size, self.label, self.sub = size, label, sub
        self.on_turn, self.on_press = on_turn, on_press
        self.angle = 0.0
        self._y = None
        self._moved = 0
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<B1-Motion>', self._drag)
        self.bind('<ButtonRelease-1>', self._release)
        self.bind('<MouseWheel>', lambda e: self.turn(1 if e.delta > 0 else -1,
                                                      e.state & 1))
        self.bind('<Button-4>', lambda e: self.turn(1, e.state & 1))
        self.bind('<Button-5>', lambda e: self.turn(-1, e.state & 1))
        self.draw()

    def draw(self):
        self.delete('all')
        s, c = self.size, self.cw / 2.0
        top = 16
        self.create_text(c, 7, text=self.label, fill='#c8c8cc',
                         font=(FONT, 8, 'bold'))
        self.create_oval(c - s / 2 - 3, top - 3, c + s / 2 + 3, top + s + 3,
                         fill='#0c0c0e', outline='#4a4a50')
        self.create_oval(c - s / 2, top, c + s / 2, top + s, fill='#26262b',
                         outline='#66666e', width=2)
        cy = top + s / 2.0
        a = math.radians(self.angle - 90)
        r = s / 2.0 - 5
        self.create_line(c + math.cos(a) * r * 0.35, cy + math.sin(a) * r * 0.35,
                         c + math.cos(a) * r, cy + math.sin(a) * r,
                         fill='#f0f0f0', width=3, capstyle='round')
        if self.sub:
            self.create_text(c, top + s + 9, text=self.sub, fill='#8a8a90',
                             font=(FONT, 7, 'bold'))

    def turn(self, d, shift=False):
        self.angle = (self.angle + d * 15) % 360
        self.draw()
        if self.on_turn:
            self.on_turn(d, bool(shift))

    def _press(self, e):
        self._y, self._moved = e.y, 0

    def _drag(self, e):
        if self._y is None:
            return
        dy = self._y - e.y
        if abs(dy) >= 8:
            steps = int(dy / 8)
            self._y -= steps * 8
            self._moved += abs(steps)
            for _ in range(abs(steps)):
                self.turn(1 if steps > 0 else -1, e.state & 1)

    def _release(self, _e):
        if self._moved == 0 and self.on_press:
            self.on_press()
        self._y = None


class Chooser(tk.Toplevel):
    """LCD-style selection list (like INST SELECT / SAMPLE SELECT) with a
    filter box. Calls on_pick(raw) and closes."""

    def __init__(self, app, title, choices, current, on_pick, multi=False):
        super().__init__(app)
        self.app, self.on_pick, self.multi = app, on_pick, multi
        self.choices = choices
        self.title(title)
        self.configure(bg=LCD_BG)
        self.transient(app)
        tk.Label(self, text=title, bg=LCD_BG, fg=LCD_FG, font=F_LCD_TITLE,
                 anchor='w').pack(fill='x', padx=10, pady=(8, 2))
        row = tk.Frame(self, bg=LCD_BG)
        row.pack(fill='x', padx=10)
        tk.Label(row, text='Search:', bg=LCD_BG, fg=LCD_DIM,
                 font=F_LCD_S).pack(side='left')
        self.q = tk.StringVar()
        ent = tk.Entry(row, textvariable=self.q, bg='#15171c', fg=LCD_FG,
                       insertbackground=LCD_FG, relief='flat', font=F_LCD)
        ent.pack(side='left', fill='x', expand=True, padx=6)
        self.q.trace_add('write', lambda *a: self._fill())
        body = tk.Frame(self, bg=LCD_BG)
        body.pack(fill='both', expand=True, padx=10, pady=6)
        self.lb = tk.Listbox(body, bg=LCD_BG, fg=LCD_FG, font=F_LCD,
                             selectbackground='#123d22',
                             selectforeground=LCD_CURSOR, activestyle='none',
                             highlightthickness=1, highlightcolor=LCD_BOX,
                             relief='flat', width=44, height=16,
                             selectmode='extended' if multi else 'browse')
        sb = AutoScrollbar(body, self.lb, command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side='left', fill='both', expand=True)
        tk.Label(self, text=('Shift / Cmd-click to pick several, then Enter.'
                             '    Esc = cancel') if multi else
                 'Enter / double-click = select    Esc = cancel',
                 bg=LCD_TAB, fg=LCD_DIM, font=F_LCD_S).pack(fill='x')
        self.lb.bind('<Double-Button-1>', lambda e: self.ok())
        for w in (self, ent, self.lb):
            w.bind('<Return>', lambda e: self.ok())
            w.bind('<Escape>', lambda e: self.destroy())
        ent.bind('<Down>', lambda e: (self.lb.focus_set(), self._move(1)))
        self._current = current
        self._fill()
        self.update_idletasks()
        x = app.winfo_rootx() + PANEL_X + 110
        y = app.winfo_rooty() + 120
        self.geometry('+%d+%d' % (x, y))
        ent.focus_set()
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _fill(self):
        q = self.q.get().strip().lower()
        self.lb.delete(0, 'end')
        self.items = []
        for raw, lab in self.choices:
            if q and q not in lab.lower():
                continue
            self.items.append(raw)
            self.lb.insert('end', lab)
        if self._current in self.items:
            i = self.items.index(self._current)
            self.lb.selection_set(i)
            self.lb.see(i)
        elif self.items:
            self.lb.selection_set(0)

    def _move(self, d):
        sel = self.lb.curselection()
        i = clamp((sel[0] if sel else -1) + d, 0, len(self.items) - 1)
        self.lb.selection_clear(0, 'end')
        self.lb.selection_set(i)
        self.lb.see(i)

    def ok(self):
        sel = self.lb.curselection()
        if not sel:
            return
        if self.multi:
            raws = [self.items[i] for i in sel]
            self.destroy()
            return self.on_pick(raws)
        raw = self.items[sel[0]]
        self.destroy()
        self.on_pick(raw)


# ------------------------------------------------------------ import -------
class _Dialog(tk.Toplevel):
    """Dark, LCD-coloured dialog with a button bar at the bottom."""

    def __init__(self, app, title, w=720, h=560):
        super().__init__(app)
        self.app = app
        self.title(title)
        self.configure(bg=LCD_BG)
        self.transient(app)
        self.geometry('%dx%d+%d+%d' % (w, h, app.winfo_rootx() + 160,
                                       app.winfo_rooty() + 40))
        tk.Label(self, text=title, bg=LCD_BG, fg=LCD_FG, font=F_LCD_TITLE,
                 anchor='w').pack(fill='x', padx=12, pady=(10, 4))
        self.bar = tk.Frame(self, bg=PANEL)
        self.bar.pack(side='bottom', fill='x')
        self.status = tk.Label(self.bar, text='', bg=PANEL, fg=LCD_DIM,
                               font=F_LCD_S, anchor='w', justify='left')
        self.status.pack(side='left', fill='x', expand=True, padx=10)
        self.bind('<Escape>', lambda e: self.destroy())

    def button(self, text, cmd, w=96):
        b = PanelButton(self.bar, text, cmd, w=w, h=30, led=False)
        b.pack(side='right', padx=6, pady=6)
        return b

    def row(self, parent=None):
        f = tk.Frame(parent or self, bg=LCD_BG)
        f.pack(fill='x', padx=12, pady=2)
        return f

    def label(self, parent, text, fg=LCD_DIM, w=None):
        lab = tk.Label(parent, text=text, bg=LCD_BG, fg=fg, font=F_LCD,
                       anchor='w')
        if w:
            lab.configure(width=w)
        lab.pack(side='left')
        return lab

    def entry(self, parent, var, w=26):
        e = tk.Entry(parent, textvariable=var, width=w, bg='#15171c',
                     fg=LCD_FG, insertbackground=LCD_FG, relief='flat',
                     font=F_LCD, highlightthickness=1,
                     highlightbackground=LCD_BOX, highlightcolor=LCD_CURSOR)
        e.pack(side='left', padx=4)
        return e

    def check(self, parent, text, var, cmd=None, fg=LCD_FG):
        c = tk.Checkbutton(parent, text=text, variable=var, command=cmd,
                           bg=LCD_BG, fg=fg, selectcolor='#15171c',
                           activebackground=LCD_BG, activeforeground=fg,
                           highlightthickness=0, font=F_LCD, anchor='w')
        c.pack(side='left', padx=(0, 10))
        return c

    def radio(self, parent, text, var, value, cmd=None):
        r = tk.Radiobutton(parent, text=text, variable=var, value=value,
                           command=cmd, bg=LCD_BG, fg=LCD_FG,
                           selectcolor='#15171c', activebackground=LCD_BG,
                           activeforeground=LCD_FG, highlightthickness=0,
                           font=F_LCD)
        r.pack(side='left', padx=(0, 8))
        return r

    def modal(self):
        try:
            self.grab_set()
        except tk.TclError:
            pass


def _default_inst_name(paths):
    """Shared start of the file names (minus velocity / round-robin tails),
    else the folder name."""
    stems = [os.path.splitext(os.path.basename(p))[0] for p in paths]
    pre = os.path.commonprefix(stems) if len(stems) > 1 else \
        MI.VEL_FILE.split(stems[0])[0] if stems else ''
    pre = pre.rstrip(' _-')
    pre = MI.VEL_FILE.sub('', pre).rstrip(' _-V')
    if len(pre) < 3 and paths:
        pre = os.path.basename(os.path.dirname(paths[0]))
    return MI.short_name(pre.replace('_', ' ').strip() or 'NEW INST')


class QuickInstDialog(_Dialog):
    """New INST from 1-16 WAVs: shows where each file lands (velocity layer,
    round robin, block) before anything is written."""

    MAX_FILES = 16

    def __init__(self, app, paths):
        super().__init__(app, 'New INST from WAV files', 760, 560)
        self.paths = sorted(paths, key=MI._natural)[:self.MAX_FILES]
        self.dropped = len(paths) - len(self.paths)
        self.name = tk.StringVar(value=_default_inst_name(self.paths))
        self.mode = tk.StringVar(value='auto')
        self.osc2 = tk.BooleanVar(value=True)
        self.cat = tk.StringVar(value='IMPORT')
        self.assign = tk.BooleanVar(value=True)
        r = self.row()
        self.label(r, 'Name', w=12)
        self.entry(r, self.name)
        r = self.row()
        self.label(r, 'Files are', w=12)
        for text, v in (('auto-detect', 'auto'),
                        ('velocity layers', 'velocity'),
                        ('round robins', 'roundrobin')):
            self.radio(r, text, self.mode, v, self.refresh)
        r = self.row()
        self.label(r, '', w=12)
        self.check(r, 'Use OSC2 for more than 8 files (experimental: '
                   'velocity split)', self.osc2, self.refresh, fg=WARN)
        r = self.row()
        self.label(r, 'Category', w=12)
        self.entry(r, self.cat, 16)
        self.label(r, '(created for the INST and its samples)')
        r = self.row()
        self.label(r, '', w=12)
        self.check(r, 'Assign to %s of the current KIT'
                   % PAD_LONG[app.pad_idx], self.assign)
        tk.Label(self, text='Layout (layer 1 = loudest, A-H = blocks)',
                 bg=LCD_BG, fg=LCD_CYAN, font=F_LCD_B, anchor='w').pack(
                     fill='x', padx=12, pady=(8, 0))
        self.text = tk.Text(self, bg='#0b0c0f', fg=LCD_FG, font=(FONT, 11),
                            relief='flat', height=12, wrap='none',
                            highlightthickness=0)
        self.text.pack(fill='both', expand=True, padx=12, pady=4)
        self.button('Cancel', self.destroy)
        self.ok_btn = self.button('Create', self.create)
        self.name.trace_add('write', lambda *a: None)
        self.bind('<Return>', lambda e: self.create())
        self.refresh()
        self.modal()

    def plan(self):
        return MI.InstPlan(self.name.get() or 'NEW INST', self.paths,
                           self.mode.get(), self.osc2.get())

    def refresh(self):
        p = self.plan()
        self.text.configure(state='normal')
        self.text.delete('1.0', 'end')
        self.text.insert('end', '\n'.join(MI.plan_lines(p)))
        self.text.configure(state='disabled')
        note = p.summary()
        if self.dropped:
            note += '  -  only the first %d files are used' % self.MAX_FILES
        self.status.configure(text=note)

    def create(self):
        app, bank = self.app, self.app.bank
        p = self.plan()
        if not p.used:
            return
        report = []
        try:
            icat = MI.ensure_category(bank, 'instcategory', self.cat.get())
            scat = MI.ensure_category(bank, 'samplecategory', self.cat.get())
            idx = MI.apply_plan(bank, p, icat, scat, {}, report)
        except (ValueError, OSError) as e:
            messagebox.showerror('New INST', str(e), parent=self)
            return
        self.destroy()
        app.set_inst(idx)
        if self.assign.get() and bank.is_loaded('kit'):
            o = F.record_offset('kit', app.kit_idx) + 640 + 16 * app.pad_idx
            F.set_field(bank.buf['kit'], o, 'u16', F.INST_USER_BASE + idx)
            bank.mark_dirty('kit')
        app.mode = 'inst'
        app.page_idx['inst'] = 0
        app.after_param_change(None, rebuild=True)
        app.flash('Created INST "%s" from %d WAVs (not written yet: WRITE '
                  'or Save copy)' % (p.name, len(p.used)), 8000)
        if report:
            messagebox.showwarning('New INST', '\n'.join(report[:12]),
                                   parent=app)


class BatchImportDialog(_Dialog):
    """Import a folder tree of WAVs: one INST per instrument folder, then
    kits with the drums laid out like the preset kits."""

    def __init__(self, app, root, preset=None):
        self.preset = preset
        if preset:
            self.pads = PR.read_adg(preset)
            title = 'Import a drum preset'
            base = os.path.splitext(os.path.basename(preset))[0]
        else:
            title = 'Import a folder of WAVs'
            base = os.path.basename(root.rstrip('/\\')) or 'IMPORT'
        super().__init__(app, title, 900, 640)
        self.root_dir = preset or root
        self.osc2 = tk.BooleanVar(value=True)
        self.cat = tk.StringVar(value=MI.short_name(base, 24))
        self.kits = tk.BooleanVar(value=True)
        self.kit_name = tk.StringVar(value=MI.short_name(base, 21))
        self.rows = []
        self.info = tk.Label(self, text='', bg=LCD_BG, fg=LCD_DIM,
                             font=F_LCD_S, anchor='w', justify='left')
        self.info.pack(fill='x', padx=12)
        r = self.row()
        self.check(r, 'Use OSC2 for instruments with more than 8 velocity '
                   'layers (experimental)', self.osc2, self.rescan, fg=WARN)
        r = self.row()
        self.label(r, 'Category', w=10)
        self.entry(r, self.cat, 24)
        self.check(r, 'Make kits named', self.kits, self.update_pads)
        self.entry(r, self.kit_name, 21)
        r = self.row()
        for text, cmd in (('All', lambda: self.tick(True)),
                          ('None', lambda: self.tick(False)),
                          ('No loops', self.no_loops)):
            PanelButton(r, text, cmd, w=78, h=24, led=False,
                        font=(FONT, 9)).pack(side='left', padx=(0, 6))
        tk.Label(r, text='Click a name to rename it. Loops start unticked.',
                 bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S).pack(side='left',
                                                          padx=8)
        hdr = tk.Frame(self, bg=LCD_TAB)
        hdr.pack(fill='x', padx=12, pady=(6, 0))
        for text, w in (('', 3), ('INST name', 29), ('Kit pad', 8),
                        ('Layout', 60)):
            tk.Label(hdr, text=text, width=w, bg=LCD_TAB, fg=LCD_DIM,
                     font=F_LCD_S, anchor='w').pack(side='left')
        wrap = tk.Frame(self, bg=LCD_BG)
        wrap.pack(fill='both', expand=True, padx=12, pady=(0, 6))
        self.canvas = tk.Canvas(wrap, bg=LCD_BG, highlightthickness=0)
        self.canvas.pack(side='left', fill='both', expand=True)
        sb = AutoScrollbar(wrap, self.canvas, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        self.inner = tk.Frame(self.canvas, bg=LCD_BG)
        self.canvas.create_window(0, 0, window=self.inner, anchor='nw')
        self.inner.bind('<Configure>', lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox('all')))
        for seq, d in (('<MouseWheel>', None), ('<Button-4>', -1),
                       ('<Button-5>', 1)):
            self.canvas.bind_all(seq, lambda e, d=d: self._wheel(e, d))
        self.bind('<Destroy>', self._unbind)
        self.button('Cancel', self.destroy)
        self.ok_btn = self.button('Import', self.run)
        self.rescan()
        self.modal()

    def _wheel(self, e, d):
        if d is None:
            d = -1 if e.delta > 0 else 1
        self.canvas.yview_scroll(d, 'units')

    def _unbind(self, e):
        if e.widget is self:
            for seq in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
                self.canvas.unbind_all(seq)

    # ---- list ----------------------------------------------------------
    def rescan(self):
        old = {tuple(r['plan'].paths): r for r in self.rows}
        if self.preset:
            self.plans = PR.plans(self.pads, self.osc2.get())
        else:
            self.plans = MI.scan_folder(self.root_dir, self.osc2.get())
        for w in self.inner.winfo_children():
            w.destroy()
        self.rows = []
        for p in self.plans:
            prev = old.get(tuple(p.paths))
            row = {'plan': p,
                   'on': tk.BooleanVar(value=prev['on'].get() if prev
                                       else p.include),
                   'name': tk.StringVar(value=prev['name'].get() if prev
                                        else p.name)}
            f = tk.Frame(self.inner, bg=LCD_BG)
            f.pack(fill='x')
            tk.Checkbutton(f, variable=row['on'], command=self.update_pads,
                           bg=LCD_BG, fg=LCD_FG, selectcolor='#15171c',
                           activeforeground=LCD_FG,
                           activebackground=LCD_BG, highlightthickness=0
                           ).pack(side='left')
            tk.Entry(f, textvariable=row['name'], width=27, bg=LCD_BG,
                     fg=LCD_FG, insertbackground=LCD_FG, relief='flat',
                     font=F_LCD, highlightthickness=0).pack(side='left',
                                                           padx=(2, 6))
            row['pad'] = tk.Label(f, text='', width=8, bg=LCD_BG, fg=LCD_CYAN,
                                  font=F_LCD_S, anchor='w')
            row['pad'].pack(side='left')
            pp = getattr(p, 'preset_pad', None)
            extra = ''
            if pp is not None and pp.choke:
                extra += 'choke %d, ' % pp.choke
            if pp is not None and pp.missing:
                extra += '%d WAVs missing, ' % pp.missing
            tk.Label(f, text=('loop, ' if p.loop else '') + extra +
                     p.summary(),
                     bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S, anchor='w'
                     ).pack(side='left')
            self.rows.append(row)
        nfiles = sum(len(p.paths) for p in self.plans)
        what = 'pads' if self.preset else 'instruments'
        self.info.configure(text='%s\nFound %d %s in %d WAV files.'
                            % (self.root_dir, len(self.plans), what, nfiles))
        self.update_pads()

    def tick(self, on):
        for r in self.rows:
            r['on'].set(on)
        self.update_pads()

    def no_loops(self):
        for r in self.rows:
            if r['plan'].loop:
                r['on'].set(False)
        self.update_pads()

    def chosen(self):
        return [r for r in self.rows if r['on'].get()]

    def update_pads(self):
        """Preview which kit and pad each ticked INST will land on."""
        for r in self.rows:
            r['pad'].configure(text='')
        chosen = self.chosen()
        if self.kits.get():
            todo = [(i, r['plan'].source) for i, r in enumerate(chosen)]
            k = 1
            while todo:
                pads, todo = MI.layout_kit(todo, self.app.kit_template())
                for pad, i in sorted(pads.items()):
                    lab = chosen[i]['pad']
                    if not lab.cget('text'):
                        lab.configure(text=('K%d ' % k if k > 1 else '') +
                                      PAD_NAMES[pad])
                k += 1
        nwav = len({p for r in chosen for p in r['plan'].used})
        self.status.configure(text='%d INSTs, %d samples will be imported'
                              % (len(chosen), nwav))

    # ---- import --------------------------------------------------------
    def run(self):
        app, bank = self.app, self.app.bank
        chosen = self.chosen()
        if not chosen:
            return
        self.ok_btn.enabled = False
        self.ok_btn.draw()
        report, made, cache, made_plans = [], [], {}, []
        err = None
        try:
            icat = MI.ensure_category(bank, 'instcategory', self.cat.get())
            scat = MI.ensure_category(bank, 'samplecategory', self.cat.get())
            for n, r in enumerate(chosen):
                p = r['plan']
                p.name = MI.short_name(r['name'].get() or p.name)
                self.status.configure(text='Importing %d of %d: %s'
                                      % (n + 1, len(chosen), p.name))
                self.update()
                ii = MI.apply_plan(bank, p, icat, scat, cache, report)
                made.append((ii, p.source))
                made_plans.append((ii, p))
            kits = []
            if self.kits.get() and made:
                modes = pv = None
                if self.preset:
                    modes = PR.kit_modes(made_plans)
                    pv = {ii: p.preset_pad.pad_values()
                          for ii, p in made_plans}
                kits = MI.make_kits(bank, made, self.kit_name.get() or
                                    self.cat.get() or 'IMPORT', modes=modes,
                                    pad_values=pv,
                                    template=self.app.kit_template())
        except (ValueError, OSError) as e:
            err = str(e)
            kits = []
        self.destroy()
        if made:
            app.set_inst(made[0][0])
        if kits:
            app.kit_idx = kits[0]
            app.mode = 'kit'
            app.page_idx['kit'] = 0
        app.after_param_change(None, rebuild=True)
        msg = ('Imported %d INSTs (%d samples)' % (len(made), len(cache)))
        if kits:
            msg += ' and made %d kit(s): %s' % (len(kits), ', '.join(
                'U%03d' % (k + 1) for k in kits))
        msg += ('.\n\nNothing is written to the bank yet: use WRITE, or Save '
                'copy to try it on the MPS-10 first. Revert undoes the '
                'import.')
        if err:
            msg = 'Stopped: %s\n\n%s' % (err, msg)
        if report:
            msg += '\n\n' + '\n'.join(report[:8])
            if len(report) > 8:
                msg += '\n... and %d more' % (len(report) - 8)
        (messagebox.showwarning if err else messagebox.showinfo)(
            'Import folder', msg, parent=app)


class UsbExportDialog(_Dialog):
    """Save the bank to a USB flash drive as MPS_10/ALL_DATA2/<Name>/, the
    layout the MPS-10 imports "All User Data" from."""

    def __init__(self, app, drive=None):
        super().__init__(app, 'Save to USB flash drive', 720, 380)
        self.drives = U.find_drives()
        first = drive or (self.drives[0][1] if self.drives else '')
        self.root = tk.StringVar(value=first)
        base = os.path.basename(app.bank.path.rstrip('/\\')) if app.bank \
            else 'User01'
        self.name = tk.StringVar(value=U.clean_bank_name(base) or 'User01')
        r = self.row()
        self.label(r, 'Drive', w=8)
        self.entry(r, self.root, 40)
        PanelButton(r, 'Browse...', self.browse, w=86, h=24, led=False,
                    font=(FONT, 9)).pack(side='left', padx=4)
        if self.drives:
            r = self.row()
            self.label(r, '', w=8)
            for lab, path in self.drives[:5]:
                PanelButton(r, lab[:14], lambda p=path: self.root.set(p),
                            w=110, h=24, led=False, font=(FONT, 9)).pack(
                                side='left', padx=(0, 4))
        r = self.row()
        self.label(r, 'Name', w=8)
        self.entry(r, self.name, 18)
        self.label(r, '(shown in the MPS-10\'s Import list)')
        self.info = tk.Label(self, text='', bg=LCD_BG, fg=LCD_FG,
                             font=F_LCD, justify='left', anchor='nw')
        self.info.pack(fill='x', padx=12, pady=(10, 2))
        self.warn = tk.Label(self, text='', bg=LCD_BG, fg=WARN, font=F_LCD_S,
                             justify='left', anchor='nw', wraplength=680)
        self.warn.pack(fill='x', padx=12)
        tk.Label(self, text=self.STEPS, bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S,
                 justify='left', anchor='nw').pack(fill='x', padx=12,
                                                   pady=(10, 0))
        self.busy = self.stop = False
        self.button('Cancel', self.cancel)
        self.ok_btn = self.button('Save', self.run)
        self.bind('<Escape>', lambda e: self.cancel())
        self.protocol('WM_DELETE_WINDOW', self.cancel)
        for v in (self.root, self.name):
            v.trace_add('write', lambda *a: self.refresh())
        self.refresh()
        self.modal()

    STEPS = ('On the MPS-10 afterwards: plug the drive in, then UTILITY > '
             'Import & Export > All User Data >\nImport > Folder: pick the '
             'name > Execute. Importing replaces ALL user data on the\n'
             'MPS-10, so export the device\'s own data first if you want to '
             'keep a copy.')

    def cancel(self):
        """While copying, stop the copy (export cleans up), else close."""
        if self.busy:
            self.stop = True
        else:
            self.destroy()

    def browse(self):
        d = filedialog.askdirectory(
            title='Choose the USB flash drive',
            initialdir='/Volumes' if os.path.isdir('/Volumes') else
            os.path.expanduser('~'), parent=self)
        if d:
            self.root.set(U.drive_root(d))

    def refresh(self):
        root = U.drive_root(self.root.get()) if self.root.get() else ''
        if not root:
            self.info.configure(text='Choose the flash drive.')
            self.warn.configure(text='')
            return None
        p = U.plan(self.app.bank, root, self.name.get())
        text = ('Will write:  %s\n%d files (%d WAVs), %s.  Free on the '
                'drive: %s' % (p['dest'] or '(name needed)', p['files'],
                               p['wavs'], U.human(p['bytes']),
                               U.human(p['free'])))
        if self.app.bank.dirty:
            text += '\nIncludes your unsaved edits.'
        banks = U.existing_banks(root)
        if banks:
            text += '\nAlready on the drive: %s' % ', '.join(banks[:8])
        self.info.configure(text=text)
        self.warn.configure(text='\n'.join(p['warnings']))
        self.status.configure(text='Folder layout: MPS_10 / ALL_DATA2 / '
                              '<Name> (as the MPS-10 writes it)')
        return p

    def run(self):
        p = self.refresh()
        if not p or not p['name'] or not os.path.isdir(
                U.drive_root(self.root.get())):
            return
        if p['free'] is not None and p['free'] < p['bytes']:
            messagebox.showerror('Save to USB', 'Not enough free space on '
                                 'the drive.', parent=self)
            return
        if p['exists'] and not messagebox.askyesno(
                'Save to USB', '"%s" is already on the drive.\nReplace it?'
                % p['name'], parent=self):
            return
        root = U.drive_root(self.root.get())
        if self.busy:
            return
        self.busy, self.stop = True, False
        self.ok_btn.enabled = False
        self.ok_btn.draw()

        def prog(done, total):
            try:
                self.status.configure(
                    text='Copying %d of %d files...  (Cancel / Esc stops '
                    'it; nothing is left half-written)' % (done, total))
                self.update()
            except tk.TclError:
                return False
            return not self.stop
        try:
            dest = U.export(self.app.bank, root, p['name'], prog)
        except U.Cancelled:
            self.busy = False
            self.app.flash('Save to USB stopped. Nothing was written.', 8000)
            if self.winfo_exists():
                self.destroy()
            return
        except (OSError, ValueError) as e:
            self.busy = False
            if not self.winfo_exists():
                return messagebox.showerror('Save to USB', str(e),
                                            parent=self.app)
            messagebox.showerror('Save to USB', str(e), parent=self)
            self.ok_btn.enabled = True
            self.ok_btn.draw()
            return
        self.busy = False
        self.destroy()
        self.app.flash('Saved to %s' % dest, 10000)
        messagebox.showinfo('Save to USB', 'Saved "%s" to\n%s\n\n%s\n\n'
                            'Eject the drive before you unplug it.'
                            % (p['name'], dest, self.STEPS.replace('\n', ' ')),
                            parent=self.app)


class ParamList(tk.Frame):
    """The LCD's parameter list: label on the left, value in a box on the
    right, a green cursor on the selected line. One or two columns, scrolls
    when the page holds more lines than fit."""

    ROW_H = 24

    def __init__(self, parent, app, params, cols=1, label_w=16, value_w=12,
                 height=None):
        super().__init__(parent, bg=LCD_BG)
        self.app, self.params, self.cols = app, params, cols
        self.rows = []                          # (param, frame, lab, val)
        self.sel = next((i for i, p in enumerate(params) if p.selectable), -1)
        self._edit = None
        canvas = tk.Canvas(self, bg=LCD_BG, highlightthickness=0,
                           height=height or 10)
        self.inner = tk.Frame(canvas, bg=LCD_BG)
        canvas.create_window((0, 0), window=self.inner, anchor='nw')
        self.canvas = canvas
        canvas.pack(side='left', fill='both', expand=True)
        per_col = int(math.ceil(len(params) / float(cols))) if params else 0
        for i, p in enumerate(params):
            c, r = (i // per_col, i % per_col) if cols > 1 else (0, i)
            self._row(p, i, r, c, label_w, value_w)
        self.inner.update_idletasks()
        need = self.inner.winfo_reqheight()
        canvas.configure(scrollregion=(0, 0, self.inner.winfo_reqwidth(), need),
                         width=self.inner.winfo_reqwidth())
        if height is None:
            canvas.configure(height=need)
        self._scrollable = height is not None and need > height
        if self._scrollable:
            sb = AutoScrollbar(self, canvas, command=canvas.yview, width=8)
            canvas.configure(yscrollcommand=sb.set)
        for w in (canvas, self.inner):
            self._bind_scroll(w)
        self.paint()

    def _bind_scroll(self, w):
        w.bind('<MouseWheel>', lambda e: self._scroll(-1 if e.delta > 0 else 1))
        w.bind('<Button-4>', lambda e: self._scroll(-1))
        w.bind('<Button-5>', lambda e: self._scroll(1))

    def _scroll(self, d):
        if self._scrollable:
            self.canvas.yview_scroll(d, 'units')

    def _row(self, p, i, r, c, label_w, value_w):
        fr = tk.Frame(self.inner, bg=LCD_BG)
        fr.grid(row=r, column=c, sticky='ew', padx=(4, 10), pady=1)
        if p.kind == 'header':
            lab = tk.Label(fr, text=p.label, bg=LCD_BG, fg=LCD_CYAN,
                           font=F_LCD_S + ('bold',), anchor='w')
            lab.pack(fill='x', pady=(4, 0))
            self.rows.append((p, fr, lab, None))
            self._bind_scroll(fr)
            self._bind_scroll(lab)
            return
        lab = tk.Label(fr, text=p.label, bg=LCD_BG, fg=p.color or LCD_FG,
                       font=F_LCD, anchor='w', width=label_w, padx=4)
        lab.pack(side='left')
        val = tk.Label(fr, text='', bg=LCD_BG, fg=LCD_FG, font=F_LCD,
                       width=p.width or value_w, anchor='center',
                       highlightthickness=1, highlightbackground=LCD_BOX)
        if p.kind == 'info':
            val.configure(highlightthickness=0, fg=LCD_DIM, anchor='w', width=0)
            try:
                empty = p.get() == ''
            except Exception:
                empty = False
            if empty:
                lab.configure(width=0)
        elif p.kind in ('pick', 'name'):
            val.configure(anchor='w', padx=4)
        val.pack(side='left', padx=(2, 0))
        self.rows.append((p, fr, lab, val))
        for w in (fr, lab, val):
            for seq in RIGHT_CLICK:
                w.bind(seq, lambda e, k=i: self._ctx(k, e))
            w.bind('<Button-1>', lambda e, k=i: self.select(k))
            w.bind('<Double-Button-1>', lambda e, k=i: (self.select(k),
                                                        self.enter()))
        if getattr(p, 'one_click', False):      # a switch: one click flips it
            val.configure(cursor='hand2')
            val.bind('<Button-1>', lambda e, k=i: (self.select(k),
                                                   self.enter()))
            val.bind('<Double-Button-1>', lambda e: 'break')
        for w in (fr, lab):
            self._bind_scroll(w)
        # wheel over the highlighted value changes it; elsewhere it scrolls
        val.bind('<MouseWheel>', lambda e, k=i: self._wheel_val(
            k, 1 if e.delta > 0 else -1, e.state & 1))
        val.bind('<Button-4>', lambda e, k=i: self._wheel_val(k, 1, e.state & 1))
        val.bind('<Button-5>', lambda e, k=i: self._wheel_val(k, -1, e.state & 1))

    def _ctx(self, k, e):
        """Right-click a parameter: edit, set to default, copy / paste."""
        self.select(k)
        p = self.params[k]
        app = self.app
        m = tk.Menu(self, tearoff=0)
        if p.kind == 'action':
            m.add_command(label=p.label, command=p.action)
        else:
            m.add_command(label='Edit %s...' % p.label, command=self.enter)
        dflt = getattr(p, 'default', None)
        if dflt is not None and p.kind not in ('action', 'info', 'header'):
            try:
                dv = dflt()
                if p.kind == 'name':
                    shown = dv
                elif p.opts:
                    shown = dict(p.opts).get(dv, dv)
                elif callable(p.fmt):
                    shown = p.fmt(dv)
                else:
                    shown = dv
            except Exception:
                dv, shown = None, None
            if dv is not None:
                m.add_command(label='Set to default (%s)' % shown,
                              command=lambda: (p.set(dv),
                                               app.after_param_change(p)))
        if p.kind not in ('action', 'info', 'header') and p.get:
            m.add_separator()
            m.add_command(label='Copy value',
                          command=lambda: setattr(app, 'value_clip',
                                                  (p.kind, p.get())))
            vc = getattr(app, 'value_clip', None)
            m.add_command(label='Paste value', state='normal' if vc and
                          vc[0] == p.kind else 'disabled',
                          command=lambda: (p.set(vc[1]),
                                           app.after_param_change(p)))
        self._ctxm = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def _wheel_val(self, k, d, shift):
        if k == self.sel:
            self.nudge(d, shift)
        else:
            self._scroll(-d)

    def paint(self):
        for i, (p, fr, lab, val) in enumerate(self.rows):
            if val is None:
                continue
            on = (i == self.sel)
            lab.configure(fg=LCD_CURSOR if on else (p.color or LCD_FG))
            try:
                txt = p.display()
            except Exception as e:                       # never crash the LCD
                txt = '?? %s' % e
            wmax = int(val.cget('width'))
            if p.kind != 'info' and len(txt) > wmax - 1:
                txt = txt[:wmax - 2] + '\u2026'
            val.configure(text=txt)
            if p.kind != 'info':
                val.configure(highlightbackground=LCD_CURSOR if on else LCD_BOX,
                              fg=LCD_CURSOR if on else LCD_FG)
            fr.configure(bg='#0b2414' if on else LCD_BG)
            lab.configure(bg='#0b2414' if on else LCD_BG)

    def selected(self):
        return self.params[self.sel] if 0 <= self.sel < len(self.params) else None

    def select(self, k):
        if 0 <= k < len(self.params) and self.params[k].selectable:
            self.sel = k
            self.paint()
            self._see(k)

    def _see(self, k):
        if not self._scrollable:
            return
        fr = self.rows[k][1]
        self.inner.update_idletasks()
        y0, y1 = fr.winfo_y(), fr.winfo_y() + fr.winfo_height()
        total = max(1, self.inner.winfo_reqheight())
        top, bot = [f * total for f in self.canvas.yview()]
        if y0 < top:
            self.canvas.yview_moveto(y0 / float(total))
        elif y1 > bot:
            self.canvas.yview_moveto((y1 - (bot - top)) / float(total))

    def move(self, d):
        k = self.sel
        for _ in range(len(self.params)):
            k += d
            if not 0 <= k < len(self.params):
                return
            if self.params[k].selectable:
                self.select(k)
                return

    def nudge(self, d, shift=False):
        p = self.selected()
        if p is None:
            return
        steps = d * (p.big if shift and p.kind == 'num' else 1)
        if p.nudge(steps):
            self.app.after_param_change(p)

    def enter(self):
        p = self.selected()
        if p is None:
            return
        if p.kind == 'action':
            p.action()
        elif p.kind == 'enum':
            if len(p.opts) == 2:
                p.nudge(1 if p.get() == p.opts[0][0] else -1)
                self.app.after_param_change(p)
            else:
                Chooser(self.app, p.label, p.opts, p.get(),
                        lambda v, p=p: (p.set(v), self.app.after_param_change(p)))
        elif p.kind == 'pick':
            Chooser(self.app, p.label, p.choices(), p.get(),
                    lambda v, p=p: (p.set(v), self.app.after_param_change(p)))
        elif p.kind in ('num', 'name'):
            self._inline_edit(p)

    def _inline_edit(self, p):
        _p, fr, lab, val = self.rows[self.sel]
        var = tk.StringVar(value=p.get() if p.kind == 'name' else
                           (p.fmt(p.get()) if p.fmt and p.parse else str(p.get())))
        ent = tk.Entry(fr, textvariable=var, bg='#15171c', fg=LCD_CURSOR,
                       insertbackground=LCD_CURSOR, font=F_LCD, relief='flat',
                       width=(p.size if p.kind == 'name' else val.cget('width')))
        val.pack_forget()
        ent.pack(side='left', padx=(2, 0))
        ent.focus_set()
        ent.select_range(0, 'end')
        done = {'x': False}

        def commit(save=True):
            if done['x']:
                return
            done['x'] = True
            if save:
                s = var.get()
                try:
                    if p.kind == 'name':
                        p.set(s[:p.size])
                    else:
                        raw = p.parse(s) if p.parse else int(float(s))
                        p.set(clamp(raw, p.lo, p.hi))
                except (ValueError, TypeError):
                    self.app.bell()
            ent.destroy()
            val.pack(side='left', padx=(2, 0))
            self.app.focus_set()
            self.app.after_param_change(p)

        ent.bind('<Return>', lambda e: commit(True))
        ent.bind('<KP_Enter>', lambda e: commit(True))
        ent.bind('<Escape>', lambda e: commit(False))
        ent.bind('<FocusOut>', lambda e: commit(True))
        self._edit = ent
        self._commit = commit


class LcdList(tk.Frame):
    """A selectable LCD record list (KIT list, SAMPLE list ...)."""

    def __init__(self, parent, items, current, on_select, height=8):
        super().__init__(parent, bg=LCD_BG)
        self.items = [raw for raw, _ in items]
        self.on_select = on_select
        self.lb = tk.Listbox(self, bg=LCD_BG, fg=LCD_FG, font=F_LCD,
                             selectbackground='#123d22',
                             selectforeground=LCD_CURSOR, activestyle='none',
                             highlightthickness=1, highlightbackground=LCD_BOX,
                             highlightcolor=LCD_BOX, relief='flat',
                             height=height, exportselection=False)
        sb = AutoScrollbar(self, self.lb, command=self.lb.yview, width=8)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side='left', fill='both', expand=True)
        for _raw, lab in items:
            self.lb.insert('end', lab)
        self.show(current)
        self.lb.bind('<<ListboxSelect>>', self._sel)

    def show(self, raw):
        if raw in self.items:
            i = self.items.index(raw)
            self.lb.selection_clear(0, 'end')
            self.lb.selection_set(i)
            self.lb.see(i)

    def _sel(self, _e):
        s = self.lb.curselection()
        if s:
            self.on_select(self.items[s[0]])


# ------------------------------------------------------------ pages --------
class Page:
    """One LCD screen. Subclasses build widgets in render(); the default
    knob / cursor handling drives self.plist."""
    tab = ''
    title = ''

    def __init__(self, app):
        self.app = app
        self.plist = None

    @property
    def bank(self):
        return self.app.bank

    def params(self):
        return []

    def render(self, body):
        ps = self.params()
        if ps:
            self.plist = ParamList(body, self.app, ps, height=self.app.LCD_BODY_H)
            self.plist.pack(fill='both', expand=True)

    def header_extra(self, hdr):
        pass

    def value(self, d, shift=False):
        if self.plist:
            self.plist.nudge(d, shift)

    def enter(self):
        if self.plist:
            self.plist.enter()

    def cursor(self, d):
        if self.plist:
            self.plist.move(d)

    def refresh(self):
        if self.plist:
            self.plist.paint()

    # -- field helpers -------------------------------------------------
    def fld(self, bk, idx, off, label, kind='u8', **kw):
        """Param bound to a byte field of record *idx* in buffer *bk*."""
        fk = Bank.FORM_KIND[bk]
        base = F.record_offset(fk, idx)
        app = self.app
        storage = 'u8' if kind == 'enum' else kind
        ptype = {'enum': 'enum', 'name': 'name'}.get(kind, 'num')
        if 'opts' in kw:
            ptype = 'enum'
            storage = 'u8' if kind in ('enum', 'u8') else kind
        rng = {'u8': (0, 255), 's8': (-128, 127), 'u16': (0, 65535),
               's16': (-32768, 32767), 'u32': (0, 0xFFFFFFFF)}.get(storage,
                                                                 (0, 0))
        kw.setdefault('lo', rng[0])
        kw.setdefault('hi', rng[1])

        def get():
            return F.get_field(app.bank.buf[bk], base + off, storage,
                               kw.get('size', 24))

        def put(v):
            F.set_field(app.bank.buf[bk], base + off, storage, v,
                        kw.get('size', 24))
            app.bank.mark_dirty(bk)

        prm = Param(label, ptype, get=get, set=put, **kw)
        if fk in ('kit', 'instrument', 'sample'):
            def default():
                return F.get_field(F2.default_record(fk, idx), off, storage,
                                   kw.get('size', 24))
            prm.default = default
        return prm


def _list_title(n):
    return n


# ---- KIT mode -------------------------------------------------------------
class KitTopPage(Page):
    tab = 'TOP'
    title = 'KIT'

    def render(self, body):
        app = self.app
        k = app.kit_idx
        top = tk.Frame(body, bg=LCD_BG)
        top.pack(fill='x', padx=6, pady=(4, 2))
        box = tk.Frame(top, bg='#1a1d24', highlightthickness=1,
                       highlightbackground=LCD_BOX)
        box.pack(side='left')
        tk.Label(box, text='U%03d' % (k + 1), bg='#1a1d24', fg=LCD_FG,
                 font=F_LCD_BIG, padx=8).pack()
        right = tk.Frame(top, bg=LCD_BG)
        right.pack(side='left', fill='both', expand=True, padx=10)
        name = F.read_name(self.bank.buf['kit'], 'kit', k) if \
            self.bank.is_loaded('kit') else '(no kit file)'
        tk.Label(right, text=name or '(no name)', bg=LCD_BG, fg=LCD_FG,
                 font=F_LCD_NAME, anchor='w').pack(fill='x')
        lvl = self.bank.buf['kit'][F.record_offset('kit', k) + 24] if \
            self.bank.is_loaded('kit') else 0
        tk.Label(right, text='User KIT %d of 100    KIT Level %d' % (k + 1, lvl),
                 bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S, anchor='w').pack(fill='x')
        tk.Label(right, text='Click a pad to edit it, or press EDIT.',
                 bg=LCD_BG, fg=LCD_CYAN, font=F_LCD_S, anchor='w').pack(fill='x')
        items = []
        if self.bank.is_loaded('kit'):
            for i in range(F.KIT_COUNT):
                nm = F.read_name(self.bank.buf['kit'], 'kit', i)
                ok = F.is_valid(self.bank.buf['kit'], 'kit', i)
                items.append((i, 'U%03d  %s%s' % (i + 1, nm,
                                                  '' if ok else '  [empty]')))
        self.list = LcdList(body, items, k, app.set_kit, height=9)
        self.list.pack(fill='both', expand=True, padx=6, pady=4)

    def value(self, d, shift=False):
        self.app.set_kit(clamp(self.app.kit_idx + d * (10 if shift else 1),
                               0, F.KIT_COUNT - 1))

    def cursor(self, d):
        self.value(d)

    def enter(self):
        self.app.goto_page(1)


class KitEditPage(Page):
    tab = 'KIT'
    title = 'KIT EDIT'

    def params(self):
        k = self.app.kit_idx
        return [
            self.fld('kit', k, 0, 'Name', 'name', size=24, width=24),
            self.fld('kit', k, 24, 'KIT Level', 'u8', lo=0, hi=100),
            self.fld('kit', k, 25, 'BPM Base Pad#', opts=[(0xFF, 'No Assign')] +
                     PAD_OPTS),
            Param('', 'header'),
            Param('More KIT settings are on the other pages:', 'header'),
            Param('CC PAD  FOOT SW  PEDAL  EQ  IFX  MFX', 'header'),
            Param('(turn the PAGE knob or click the tabs below)', 'header'),
        ]


class PadEditPage(Page):
    tab = 'PAD'
    title = 'PAD EDIT'

    def header_extra(self, hdr):
        n = len(self.app.sel_pads)
        if n > 1:
            tk.Label(hdr, text='%d pads picked: edits go to all' % n,
                     bg=LCD_BG, fg='#ffd27a', font=F_LCD_S + ('bold',)).pack(
                         side='right', padx=6)
        else:
            tk.Label(hdr, text='EDIT: copy / paste pad', bg=LCD_BG,
                     fg=LCD_DIM, font=F_LCD_S).pack(side='right', padx=6)

    def fld(self, bk, idx, off, label, kind='u8', **kw):
        """Like Page.fld; with several pads picked, a change to this pad's
        field is copied to the same field of the other picked pads."""
        prm = Page.fld(self, bk, idx, off, label, kind, **kw)
        app, p = self.app, self.app.pad_idx
        others = sorted(app.sel_pads - {p})
        if bk != 'kit' or not others or not 640 <= off < 640 + 16 * 15:
            return prm
        size = 2 if kind in ('u16', 's16') else 1
        orig = prm._set

        def put(v):
            orig(v)
            buf = app.bank.buf['kit']
            o = F.record_offset('kit', idx) + off
            src = bytes(buf[o:o + size])
            for q in others:
                o2 = o + 16 * (q - p)
                buf[o2:o2 + size] = src
        prm._set = put
        return prm

    def params(self):
        app, k, p = self.app, self.app.kit_idx, self.app.pad_idx
        base = 640 + 16 * p
        inst = self.fld('kit', k, base, 'INST', 'u16', lo=0, hi=F.INST_EXP_END)
        inst.kind = 'pick'
        inst.width = 26
        inst.choices = app.inst_choices
        inst.fmt = lambda v: '[%s]' % app.bank.inst_label(v)
        inst.rebuild = True
        kind_line = Param(app.pad_sound_type(p), 'info', get=lambda: '',
                          color=app.pad_led(p))
        padsel = Param('PAD#', 'enum', get=lambda: app.pad_idx,
                       set=app.select_pad_silent, opts=PAD_OPTS, rebuild=True)
        on = bool(app.pad_inst_number(p))
        onoff = Param('Pad On/Off (O key)', 'action',
                      action=lambda: app.toggle_pad(p),
                      fmt=lambda: 'ON' if on else 'OFF',
                      color=None if on else WARN)
        onoff.one_click = True
        return [
            padsel, inst, onoff, kind_line,
            self.fld('kit', k, base + 4, 'PAD Level', 'u8', lo=0, hi=100,
                     fmt=lambda v: '%03d' % v),
            self.fld('kit', k, base + 5, 'Pan', 's8', lo=-16, hi=16, fmt=fmt_pan),
            self.fld('kit', k, base + 9, 'PAD Mode', opts=F.PAD_MODE),
            self.fld('kit', k, base + 6, 'Pitch Offset', 's16', lo=-2400,
                     hi=1200, step=1, big=100, fmt=fmt_cents, parse=parse_cents),
            self.fld('kit', k, base + 8, 'IFX Assign', opts=F.EQ_DEST),
            Param('More (not on the device\'s PAD page)', 'header'),
            self.fld('kit', k, base + 10, 'Decay Offset', 's8', lo=-100, hi=0),
            self.fld('kit', k, base + 11, 'OSC1 Output', opts=F.OSC_ROUTE),
            self.fld('kit', k, base + 12, 'OSC2 Output', opts=F.OSC_ROUTE),
            self.fld('kit', k, base + 14, 'Fixed Velocity', 'u8', lo=0, hi=127,
                     fmt=lambda v: 'Off' if v == 0 else str(v)),
            self.fld('kit', k, base + 13, 'Trigger Reserve', opts=F.ONOFF),
        ]

    def enter_edit(self):
        """EDIT on this page: copy / paste the whole pad (16 bytes)."""
        app = self.app
        choice = messagebox.askyesnocancel(
            'PAD Copy / Paste',
            'Yes = copy %s to the clipboard\nNo = paste the clipboard onto %s'
            % (PAD_LONG[app.pad_idx], PAD_LONG[app.pad_idx]), parent=app)
        o = F.record_offset('kit', app.kit_idx) + 640 + 16 * app.pad_idx
        buf = app.bank.buf['kit']
        if choice is True:
            app.pad_clip = bytes(buf[o:o + 16])
            app.flash('Copied %s' % PAD_LONG[app.pad_idx])
        elif choice is False:
            if not app.pad_clip:
                app.flash('Clipboard is empty')
                return
            app.label_next('Paste pad')
            buf[o:o + 16] = app.pad_clip
            app.bank.mark_dirty('kit')
            app.after_param_change(None, rebuild=True)


class CcPadPage(Page):
    tab = 'CC'
    title = 'KIT EDIT / CC PAD'

    def render(self, body):
        k = self.app.kit_idx
        f = self.fld

        def tr(i):
            p = f('kit', k, 120 + i, 'Transpose CC%d' % (i + 1), 's8',
                  lo=CC_TRANSPOSE_OFF, hi=12,
                  fmt=lambda v: 'Off' if v == CC_TRANSPOSE_OFF else '%+d' % v)
            return p
        ps = [Param('TRANS (Transpose)', 'header'),
              f('kit', k, 42, 'Transpose', opts=F.ONOFF)] + \
            [tr(i) for i in range(4)] + \
            [Param('NOTE (Note Delay)', 'header'),
             f('kit', k, 124, 'Note Delay', opts=F.ONOFF)] + \
            [f('kit', k, 125 + i, 'Delay CC%d' % (i + 1), opts=F.NOTE_DELAY)
             for i in range(4)] + \
            [f('kit', k, 129, 'Length', 'u8', lo=1, hi=4)] + \
            [f('kit', k, 130 + i, 'Rhythm Pattern %d' % (i + 1), 'u8', lo=1, hi=9)
             for i in range(5)] + \
            [Param('MFX (CC effect)', 'header'),
             f('kit', k, 50, 'Effect', opts=F.ONOFF),
             f('kit', k, 51, 'Param1 Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 52, 'Param2 Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 53, 'Effect Assign', 'u8', lo=0, hi=8),
             f('kit', k, 56, 'Effect Transition', 'u8', lo=0, hi=100),
             Param('FILTER', 'header'),
             f('kit', k, 46, 'Filter', opts=F.ONOFF),
             f('kit', k, 47, 'Cutoff Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 48, 'Resonance Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 49, 'Filter Assign', 'u8', lo=0, hi=8),
             f('kit', k, 55, 'Filter Transition', 'u8', lo=0, hi=100),
             f('kit', k, 54, 'Transition', 'u8', lo=0, hi=100),
             Param('Pads controlled by the CC pads', 'header')] + \
            [f('kit', k, 60 + 4 * i, PAD_LONG[i], opts=F.ONOFF)
             for i in range(15)]
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)


class FootSwPage(Page):
    tab = 'F.SW'
    title = 'KIT EDIT / Foot SW'

    def params(self):
        k, f = self.app.kit_idx, self.fld
        ps = []
        for s in range(2):
            b = 180 + 8 * s
            ps += [Param('Foot SW %d' % (s + 1), 'header'),
                   f('kit', k, b, 'Function', opts=F.SWITCH_FUNC, width=18),
                   f('kit', k, b + 1, 'Polarity', opts=F.POLARITY),
                   f('kit', k, b + 2, 'Exchange PAD 1', opts=PAD_OPTS),
                   f('kit', k, b + 3, 'Exchange PAD 2', opts=PAD_OPTS)]
        return ps


class PedalPage(Page):
    tab = 'PEDAL'
    title = 'KIT EDIT / Exp Pedal'

    def params(self):
        k, f = self.app.kit_idx, self.fld
        return [
            f('kit', k, 196, 'Function', opts=F.PEDAL_FUNC, width=16),
            f('kit', k, 197, 'Min', 's8', lo=-100, hi=100),
            f('kit', k, 198, 'Max', 's8', lo=-100, hi=100),
            f('kit', k, 199, 'Curve', opts=F.CURVE7),
            f('kit', k, 202, 'Polarity', opts=F.POLARITY),
            f('kit', k, 200, 'Pedal PAD', opts=PAD_OPTS),
            Param('PAD Exchange', 'header'),
            f('kit', k, 201, 'PAD Exchange', opts=F.ONOFF),
            f('kit', k, 203, 'Position', 'u8', lo=1, hi=99),
            f('kit', k, 204, 'Exchange PAD 1', opts=PAD_OPTS),
            f('kit', k, 205, 'Exchange PAD 2', opts=PAD_OPTS),
        ]


class EqPage(Page):
    tab = 'EQ'
    title = 'KIT EDIT / EQ'

    def render(self, body):
        k, f = self.app.kit_idx, self.fld
        ps = []
        for base, tag in ((212, 'IFX1 EQ'), (228, 'IFX2 EQ'), (244, 'Main EQ')):
            ps += [Param(tag, 'header'),
                   f('kit', k, base, 'EQ', opts=F.ONOFF),
                   f('kit', k, base + 1, 'Input Trim', 'u8', lo=0, hi=100),
                   f('kit', k, base + 2, 'Output Level', 'u8', lo=0, hi=200),
                   f('kit', k, base + 3, 'Low Freq', 'u8', lo=0, hi=96),
                   f('kit', k, base + 4, 'Low Gain', 's8', lo=-36, hi=36,
                     fmt=lambda v: '%+.1fdB' % (v / 2.0)),
                   f('kit', k, base + 5, 'Mid Freq', 'u8', lo=0, hi=96),
                   f('kit', k, base + 6, 'Mid Gain', 's8', lo=-36, hi=36,
                     fmt=lambda v: '%+.1fdB' % (v / 2.0)),
                   f('kit', k, base + 7, 'Mid Q', 'u8', lo=0, hi=95),
                   f('kit', k, base + 8, 'High Freq', 'u8', lo=0, hi=96),
                   f('kit', k, base + 9, 'High Gain', 's8', lo=-36, hi=36,
                     fmt=lambda v: '%+.1fdB' % (v / 2.0))]
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)


def fx_block_params(page, k, eb, sb, tag, trim_hi=100):
    """Header + on/off, type, trim, level and the named parameters of the
    current effect type (names from MPS10_MIDIFXimp.txt)."""
    f = page.fld
    t = page.app.bank.buf['kit'][F.record_offset('kit', k) + eb + 3]
    ps = [Param(tag, 'header'),
          f('kit', k, eb, 'On/Off', opts=F.ONOFF),
          f('kit', k, eb + 3, 'Type', opts=FX_OPTS, width=22, rebuild=True),
          f('kit', k, eb + 1, 'Input Trim', 'u8', lo=0, hi=trim_hi),
          f('kit', k, eb + 2, 'Output Level', 'u8', lo=0, hi=100)]
    named = P.FX_TYPES.get(t, ('', '', {}))[2] if P else {}
    for idx in sorted(named, key=lambda i: (named[i][1] == 0, named[i][1], i)):
        pname, knob = named[idx]
        lab = ('★ ' if knob else '   ') + pname
        ps.append(f('kit', k, sb + 2 * (idx - 1), lab, 'u16', lo=0, hi=65535))
    return ps


class IfxPage(Page):
    tab = 'IFX'
    title = 'KIT EDIT / Insert FX'

    def render(self, body):
        k = self.app.kit_idx
        ps = fx_block_params(self, k, 260, 272, 'IFX1') + \
            fx_block_params(self, k, 336, 348, 'IFX2')
        ps.append(Param('★ = shown as a knob on the device; values are raw',
                        'header'))
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)


class MfxPage(Page):
    tab = 'MFX'
    title = 'KIT EDIT / Main FX'

    def render(self, body):
        k = self.app.kit_idx
        ps = fx_block_params(self, k, 412, 424, 'MFX (Master)') + \
            fx_block_params(self, k, 488, 500, 'REVERB') + \
            fx_block_params(self, k, 564, 576, 'FILTER')
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)


# ---- INST mode ------------------------------------------------------------
class InstBase(Page):
    def ok(self):
        return self.app.inst_idx is not None and \
            self.bank.is_loaded('instrument')

    def osc_base(self):
        return F.OSC1_BASE if self.app.osc == 0 else F.OSC2_BASE

    def header_extra(self, hdr):
        app = self.app
        osc2_on = self.ok() and bool(self.bank.buf['instrument'][
            F.record_offset('instrument', app.inst_idx) + 27])
        if self.ok():
            # one click turns OSC2 on / off (like a pad's ON / OFF)
            sw = tk.Label(hdr, text=' OSC2 %s ' % ('ON' if osc2_on else 'OFF'),
                          font=F_LCD_S + ('bold',),
                          bg='#123d22' if osc2_on else '#3a1616',
                          fg=LCD_CURSOR if osc2_on else WARN, cursor='hand2')
            sw.pack(side='right', padx=(2, 6))
            sw.bind('<Button-1>', lambda e: app.toggle_osc2())
            self.osc2_switch = sw
        for i, (name, col) in reversed(list(enumerate(
                (('OSC1', LCD_ORANGE), ('OSC2', LCD_PURPLE))))):
            on = (app.osc == i)
            text = ' %s ' % name if i == 0 or osc2_on or not self.ok() \
                else ' OSC2 (off) '
            lab = tk.Label(hdr, text=text, font=F_LCD_S + ('bold',),
                           bg=col if on else LCD_TAB,
                           fg='#000000' if on else LCD_DIM, cursor='hand2')
            lab.pack(side='right', padx=2)
            lab.bind('<Button-1>', lambda e, i=i: app.set_osc(i))
            if i == 1 and self.ok():
                for seq in RIGHT_CLICK:
                    lab.bind(seq, lambda e: app.osc2_menu(e))
        if self.ok():
            nm = F.read_name(self.bank.buf['instrument'], 'instrument',
                             self.app.inst_idx)
            tk.Label(hdr, text='[%s]' % nm, bg=LCD_BG, fg=LCD_CYAN,
                     font=F_LCD_S + ('bold',)).pack(side='left', padx=6)

    def no_inst(self, body):
        app = self.app
        num = app.pad_inst_number(app.pad_idx)
        kind = Bank.inst_kind(num)
        msg = {'off': '%s has no INST assigned.',
               'preset': '%s plays a preset INST (built into the MPS-10).\n'
                         'Presets cannot be edited from a bank export.',
               'expansion': '%s plays an expansion INST, which is not part '
                            'of this bank.'}.get(kind, '%s')
        tk.Label(body, text=msg % PAD_LONG[app.pad_idx], bg=LCD_BG, fg=WARN,
                 font=F_LCD, justify='left', anchor='w').pack(fill='x', padx=8,
                                                              pady=(10, 6))
        p = app.pad_idx
        put = []
        if kind == 'off':
            put = [Param('Put INST on %s' % PAD_LONG[p], 'pick',
                         get=lambda: None,
                         set=lambda v: app.set_pad_inst(
                             p, F.INST_USER_BASE + v),
                         choices=app.user_inst_choices,
                         fmt=lambda v: '(choose)', rebuild=True, width=24)]
            tgt = app.pad_on_target(p)
            if tgt:
                put.append(Param('Turn %s on' % PAD_LONG[p], 'action',
                                 action=lambda: app.toggle_pad(p),
                                 fmt=lambda: app.bank.inst_label(tgt)))
        ps = put + [Param('Edit user INST', 'pick', get=lambda: app.inst_idx,
                    set=app.set_inst, choices=app.user_inst_choices,
                    fmt=lambda v: '(choose)' if v is None else
                    F.read_name(app.bank.buf['instrument'], 'instrument', v),
                    rebuild=True, width=24),
              Param('New INST...', 'action', action=app.new_instrument,
                    fmt=lambda: 'create'),
              Param('New INST from WAVs...', 'action',
                    action=app.new_inst_from_wavs, fmt=lambda: '1-16 files'),
              Param('Import a folder...', 'action',
                    action=app.import_folder, fmt=lambda: 'INSTs + kits'),
              Param('PAD#', 'enum', get=lambda: app.pad_idx,
                    set=app.select_pad_silent, opts=PAD_OPTS, rebuild=True)]
        self.plist = ParamList(body, app, ps)
        self.plist.pack(fill='both', expand=True)


class InstTopPage(InstBase):
    tab = 'INST'
    title = 'INST'

    def header_extra(self, hdr):
        if self.ok():
            Page.header_extra(self, hdr)

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app, i, f = self.app, self.app.inst_idx, self.fld
        num = F.INST_USER_BASE + i
        pad_num = app.pad_inst_number(app.pad_idx)
        if pad_num == num:
            where = '%s plays this INST' % PAD_LONG[app.pad_idx]
            assign = []
        else:
            where = '%s plays %s' % (PAD_LONG[app.pad_idx],
                                     app.bank.inst_label(pad_num))
            assign = [Param('Assign to %s' % PAD_LONG[app.pad_idx], 'action',
                            action=app.assign_inst_to_pad,
                            fmt=lambda: 'assign')]
        ps = [Param('PAD#', 'enum', get=lambda: app.pad_idx,
                    set=app.select_pad_follow, opts=PAD_OPTS, rebuild=True),
              Param('INST', 'pick', get=lambda: app.inst_idx, set=app.set_inst,
                    choices=app.user_inst_choices, rebuild=True, width=24,
                    fmt=lambda v: '[%s]' % F.read_name(
                        app.bank.buf['instrument'], 'instrument', v)),
              Param(where, 'info', get=lambda: '', color=LCD_CYAN)] + assign + [
              f('instrument', i, 0, 'Name', 'name', size=24, width=24),
              f('instrument', i, 24, 'Level', 'u8', lo=0, hi=100,
                fmt=lambda v: '%03d' % v),
              f('instrument', i, 25, 'Transpose', 's8', lo=-24, hi=12,
                fmt=fmt_signed),
              f('instrument', i, 26, 'BPM Refer to', opts=F.BPM_BASE_BLOCK,
                width=14),
              f('instrument', i, 27, 'OSC2', opts=F.ONOFF),
              Param('Category', 'pick', get=f('instrument', i, 28, '').get,
                    set=f('instrument', i, 28, '').set,
                    choices=lambda: app.category_choices('instcategory'),
                    fmt=lambda v: app.bank.category_name('instcategory', v))]
        for osc, ob, col in (('OSC1', F.OSC1_BASE, LCD_ORANGE),
                             ('OSC2', F.OSC2_BASE, LCD_PURPLE)):
            ps += [Param(osc, 'header'),
                   f('instrument', i, ob + 2, '%s Level' % osc, 'u8', lo=0,
                     hi=100, color=col),
                   f('instrument', i, ob + 3, '%s M.Tune' % osc,
                     opts=[(0, 'Disable'), (1, 'Enable')], color=col),
                   f('instrument', i, ob + 0, '%s Trigger' % osc,
                     opts=F.TRIGGER_TYPE, color=col),
                   f('instrument', i, ob + 1, '%s Mono/Poly' % osc,
                     opts=F.MONO_POLY, color=col)]
        ps += [Param('Create', 'header'),
               Param('New INST from WAVs...', 'action',
                     action=app.new_inst_from_wavs, fmt=lambda: '1-16 files'),
               Param('Import a folder...', 'action',
                     action=app.import_folder, fmt=lambda: 'INSTs + kits'),
               Param('Import a drum preset...', 'action',
                     action=app.import_preset, fmt=lambda: '.adg'),
               Param('New empty INST...', 'action', action=app.new_instrument,
                     fmt=lambda: 'create')]
        self.plist = ParamList(body, app, ps, height=app.LCD_BODY_H,
                               label_w=17)
        self.plist.pack(fill='both', expand=True)


class VelocityPage(InstBase):
    tab = 'VELOCITY'
    title = 'Velocity'

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        i, ob, f = self.app.inst_idx, self.osc_base(), self.fld
        ps = [f('instrument', i, ob + 4, 'V Response', opts=F.ONOFF),
              f('instrument', i, ob + 5, 'Velocity 1', 'u8', lo=1, hi=127),
              f('instrument', i, ob + 8, 'Level 1', 'u8', lo=0, hi=100),
              f('instrument', i, ob + 11, 'Curve A', opts=F.CURVE7),
              f('instrument', i, ob + 6, 'Velocity 2', 'u8', lo=1, hi=127),
              f('instrument', i, ob + 9, 'Level 2', 'u8', lo=0, hi=100),
              f('instrument', i, ob + 12, 'Curve B', opts=F.CURVE7),
              f('instrument', i, ob + 7, 'Velocity 3', 'u8', lo=1, hi=127),
              f('instrument', i, ob + 10, 'Level 3', 'u8', lo=0, hi=100),
              Param('Curve preset', 'action', fmt=lambda: 'choose',
                    action=lambda: Chooser(
                        self.app, 'Velocity curve preset',
                        [(n, p[0]) for n, p in enumerate(F2.VEL_PRESETS)],
                        None, lambda n: self.app.apply_vel_preset(
                            [self.app.inst_idx], F2.VEL_PRESETS[n],
                            osc_only=True)))]
        row = tk.Frame(body, bg=LCD_BG)
        row.pack(fill='both', expand=True)
        self.plist = ParamList(row, self.app, ps, label_w=11, value_w=7)
        self.plist.pack(side='left', fill='y', anchor='n')
        self.graph = tk.Canvas(row, width=200, height=200, bg=LCD_BG,
                               highlightthickness=0)
        self.graph.pack(side='left', padx=6, pady=6, anchor='n')
        self.graph.bind('<ButtonPress-1>', self._grab)
        self.graph.bind('<B1-Motion>', self._drag)
        self.graph.bind('<ButtonRelease-1>', self._drop)
        self._held = None
        self.draw_graph()

    GX0, GY0, GW, GH = 22, 8, 170, 170

    def _point_values(self):
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', self.app.inst_idx) + self.osc_base()
        return buf, o

    def _grab(self, e):
        """Pick the velocity point nearest the click (drag to move it)."""
        self.app.label_next('Drag velocity point')
        buf, o = self._point_values()
        if not buf[o + 4]:
            return
        best, dist = None, 1e9
        for n in range(3):
            x = self.GX0 + self.GW * (buf[o + 5 + n] - 1) / 126.0
            y = self.GY0 + self.GH * (1 - buf[o + 8 + n] / 100.0)
            d = (x - e.x) ** 2 + (y - e.y) ** 2
            if d < dist:
                best, dist = n, d
        if dist <= 18 ** 2:
            self._held = best
            self.graph.configure(cursor='fleur')

    def _drag(self, e):
        if self._held is None:
            return
        buf, o = self._point_values()
        n = self._held
        vel = int(round(1 + 126 * (e.x - self.GX0) / float(self.GW)))
        lvl = int(round(100 * (1 - (e.y - self.GY0) / float(self.GH))))
        lo = buf[o + 5 + n - 1] if n > 0 else 1
        hi = buf[o + 5 + n + 1] if n < 2 else 127
        buf[o + 5 + n] = clamp(vel, lo, hi)
        buf[o + 8 + n] = clamp(lvl, 0, 100)
        self.bank.mark_dirty('instrument')
        self.draw_graph()

    def _drop(self, e):
        if self._held is None:
            return
        self._held = None
        self.graph.configure(cursor='')
        self.app.after_param_change(None)

    def refresh(self):
        Page.refresh(self)
        if self.ok():
            self.draw_graph()

    def draw_graph(self):
        g = self.graph
        g.delete('all')
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', self.app.inst_idx) + self.osc_base()
        on = buf[o + 4]
        v = [buf[o + 5], buf[o + 6], buf[o + 7]]
        lv = [buf[o + 8], buf[o + 9], buf[o + 10]]
        ca, cb = buf[o + 11], buf[o + 12]
        x0, y0, w, h = self.GX0, self.GY0, self.GW, self.GH
        g.create_rectangle(x0, y0, x0 + w, y0 + h, outline=LCD_BOX)
        for q in (0.25, 0.5, 0.75):
            g.create_line(x0 + w * q, y0, x0 + w * q, y0 + h, fill='#1c1f26')
            g.create_line(x0, y0 + h * q, x0 + w, y0 + h * q, fill='#1c1f26')
        g.create_text(x0 + w, y0 + h + 10, text='Velocity', anchor='e',
                      fill=LCD_DIM, font=F_LCD_S)
        g.create_text(x0 - 4, y0, text='Lvl', anchor='ne', fill=LCD_DIM,
                      font=F_LCD_S)

        def xy(vel, lvl):
            return (x0 + w * (vel - 1) / 126.0, y0 + h * (1 - lvl / 100.0))
        col = LCD_ORANGE if self.app.osc == 0 else LCD_PURPLE
        if not on:
            g.create_line(x0, y0, x0 + w, y0, fill=col, width=2)
            g.create_text(x0 + w / 2, y0 + h / 2, text='V Response Off',
                          fill=LCD_DIM, font=F_LCD_S)
            return
        pts = [xy(1, lv[0]), xy(v[0], lv[0])]
        for (va, la, vb, lb, c) in ((v[0], lv[0], v[1], lv[1], ca),
                                    (v[1], lv[1], v[2], lv[2], cb)):
            for s in range(1, 21):
                t = s / 20.0
                pts.append(xy(va + (vb - va) * t, la + (lb - la) * curve_y(t, c)))
        pts.append(xy(127, lv[2]))
        g.create_line(*[c for p in pts for c in p], fill=col, width=2)
        for n in range(3):
            x, y = xy(v[n], lv[n])
            g.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill=LCD_ORANGE
                               if n == 1 else col, outline='')
            g.create_text(x + 6, y - 8, text=str(n + 1), fill=LCD_FG,
                          font=F_LCD_S)
        g.create_text(x0 + 4, y0 + h - 4, anchor='sw', text='drag the points',
                      fill='#4a505c', font=(FONT, 8))


class BlockLayoutPage(InstBase):
    tab = 'LAYOUT'
    title = 'Block Layout'

    def layout(self):
        rec = F.record_offset('instrument', self.app.inst_idx)
        return F.osc_block_layout(self.bank.buf['instrument'], rec,
                                  self.osc_base())

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app, i, ob, f = self.app, self.app.inst_idx, self.osc_base(), self.fld
        lay = app.layer
        rows = self.layout()
        cells = rows[lay]['cells']
        if cells and app.block not in [c[2] for c in cells]:
            app.block = cells[0][2]
        bb = ob + 84 + 16 * app.block
        blocks = [(c[2], 'Block %s' % c[1]) for c in cells] or \
            [(app.block, 'Block %s' % 'ABCDEFGH'[app.block])]
        sample = f('instrument', i, bb, 'SAMPLE', 'u16')
        ps = [Param('Layer #', 'num', get=lambda: app.layer + 1,
                    set=lambda v: app.set_layer(v - 1), lo=1, hi=8,
                    rebuild=True),
              f('instrument', i, ob + 20 + 8 * lay, 'Bottom Velocity',
                opts=VEL_BOTTOM, rebuild=True),
              f('instrument', i, ob + 21 + 8 * lay, 'Round Robin', 'u8', lo=0,
                hi=7, fmt=lambda v: '%dset' % (v + 1), rebuild=True),
              Param('Block #', 'enum', get=lambda: app.block,
                    set=app.set_block, opts=blocks, rebuild=True),
              f('instrument', i, bb + 4, 'Level', 'u8', lo=0, hi=100),
              Param('SAMPLE', 'pick', get=sample.get, set=sample.set,
                    choices=app.sample_choices, rebuild=True, width=14,
                    fmt=lambda v: app.bank.sample_label(v) or '---')]
        row = tk.Frame(body, bg=LCD_BG)
        row.pack(fill='both', expand=True)
        self.plist = ParamList(row, app, ps, label_w=12, value_w=8)
        self.plist.pack(side='left', fill='y', anchor='n')
        self.grid = tk.Canvas(row, width=200, height=292, bg=LCD_BG,
                              highlightthickness=0)
        self.grid.pack(side='left', padx=4, pady=4, anchor='n')
        self.app._block_grids.append((self.grid, self))
        self.grid.bind('<ButtonPress-1>', self._press)
        self.grid.bind('<B1-Motion>', self._motion)
        self.grid.bind('<ButtonRelease-1>', self._release)
        self.grid.bind('<Motion>', self._hover)
        self.grid.bind('<Leave>', lambda e: self.hilite(None))
        for seq in RIGHT_CLICK:
            self.grid.bind(seq, self._menu)
        self._from = None
        self.draw_grid()

    def refresh(self):
        Page.refresh(self)
        if self.ok():
            self.draw_grid()

    CW, CH, GX, GY = 20, 22, 38, 18

    def draw_grid(self):
        g, rows = self.grid, self.layout()
        g.delete('all')
        g.create_text(self.GX + 4 * self.CW, 6, text='Round Robin →',
                      fill=LCD_DIM, font=F_LCD_S)
        for r in range(8):
            row = rows[r]
            y = self.GY + r * self.CH
            vb = row['velocity_bottom']
            g.create_text(self.GX - 4, y + self.CH / 2,
                          text=str(vb) if vb else 'off', anchor='e',
                          fill=LCD_FG if vb else LCD_DIM, font=(FONT, 8))
            if r == self.app.layer:
                g.create_line(self.GX - 1, y + 2, self.GX - 1, y + self.CH - 2,
                              fill='#ffffff', width=3)
            for c in range(8):
                x = self.GX + c * self.CW
                cell = row['cells'][c] if c < len(row['cells']) else None
                if cell is None:
                    g.create_rectangle(x + 1, y + 1, x + self.CW - 1,
                                       y + self.CH - 1, fill='#15171c',
                                       outline='')
                    continue
                _col, letter, bidx, sn = cell
                sel = (r == self.app.layer and bidx == self.app.block)
                fill = PAD_SEL if sel else ('#1f6f8b' if sn else '#173540')
                if not vb:
                    fill = '#2a3036'
                g.create_rectangle(x + 1, y + 1, x + self.CW - 1,
                                   y + self.CH - 1, fill=fill, outline='')
                g.create_text(x + self.CW / 2, y + self.CH / 2, text=letter,
                              fill='#000000' if sel else LCD_FG, font=(FONT, 8,
                                                                      'bold'))
                if (r, c) in self.app.sel_blocks:
                    g.create_rectangle(x + 1, y + 1, x + self.CW - 1,
                                       y + self.CH - 1, outline='#ffd27a',
                                       width=2)
        g.create_text(7, self.GY + 4 * self.CH, text='Velocity',
                      angle=90, fill=LCD_DIM, font=F_LCD_S)
        g.create_text(self.GX - 34, self.GY + 8 * self.CH + 34, anchor='nw',
                      text='drag onto a block to swap, or onto an empty '
                      'square for a round robin. Shift-click picks several; '
                      'right-click or Delete removes.',
                      fill='#6a7080', font=(FONT, 8), width=196, tags='hint')
        self.hilite(None)

    # ---- hover / drag highlight ---------------------------------------
    def block_at(self, rc, rows=None):
        """(letter, block index, sample number) of the block at cell rc,
        or None for an empty square."""
        if rc is None:
            return None
        rows = rows or self.layout()
        cells = rows[rc[0]]['cells']
        if rc[1] < len(cells):
            _c, letter, bidx, sn = cells[rc[1]]
            return letter, bidx, sn
        return None

    def _sample_text(self, blk):
        letter, _b, sn = blk
        return 'Block %s: %s' % (letter, self.bank.sample_label(sn) or
                                 '(no sample)')

    def drop_plan(self, src, dst):
        """What dropping the block at *src* on cell *dst* does:
        (ok, cell that lights up, text)."""
        rows = self.layout()
        seq = [len(r['cells']) for r in rows]
        sr, sc = src
        dr, dc = dst
        if dst == src:
            return None
        here = self.block_at(dst, rows)
        if here is not None:
            return True, dst, 'Swap block %s with %s' % (
                self.block_at(src, rows)[0], here[0])
        if not rows[dr]['velocity_bottom']:
            return False, dst, 'Layer %d is off (set its Bottom Velocity)' % (
                dr + 1)
        n = seq[dr] + (0 if sr == dr else 1)
        text = 'Move to layer %d as round robin %d' % (dr + 1, n)
        if sr != dr and seq[sr] < 2:
            text += ' (layer %d goes away)' % (sr + 1)
        return True, (dr, n - 1), text

    def sample_drop_plan(self, dst, n=1):
        rows = self.layout()
        on = self.app.on_layers(rows)
        blk = self.block_at(dst, rows)
        free = LY.MAX_BLOCKS - sum(len(rows[r]['cells']) for r in range(on))
        what = 'the sample' if n == 1 else '%d samples' % n
        if dst[0] < on and blk is not None:
            if n == 1:
                return True, dst, 'Put the sample on block %s' % blk[0]
            return True, dst, 'Block %s gets the first, %d more as round ' \
                'robins' % (blk[0], n - 1)
        if free <= 0:
            return False, dst, 'All 8 blocks are used: remove one first'
        if dst[0] < on:
            return True, (dst[0], len(rows[dst[0]]['cells'])), \
                'Add %s to layer %d as round robins' % (what, dst[0] + 1)
        return True, (on, 0), 'Add %s as new velocity layers' % what

    def hilite(self, plan):
        """Light up one square: plan = (ok, (row, col), text), or None to
        show the selected block's sample."""
        g = self.grid
        try:
            g.delete('hot')
        except tk.TclError:
            return
        if plan is None:
            rows = self.layout()
            sel = next(((r, c) for r in range(8)
                        for c, cell in enumerate(rows[r]['cells'])
                        if r == self.app.layer and cell[2] == self.app.block),
                       None)
            blk = self.block_at(sel, rows)
            text = self._sample_text(blk) if blk else ''
            ok, rc = True, None
        else:
            ok, rc, text = plan
        col = LCD_CURSOR if ok else WARN
        if rc is not None:
            x = self.GX + rc[1] * self.CW
            y = self.GY + rc[0] * self.CH
            g.create_rectangle(x, y, x + self.CW, y + self.CH, outline=col,
                               width=3, tags='hot')
        g.create_text(self.GX - 34, self.GY + 8 * self.CH + 3, anchor='nw',
                      text=text, fill=col if plan else LCD_FG,
                      font=(FONT, 9, 'bold'), tags='hot', width=196)

    def _hover(self, e):
        if self._from is not None:
            return
        rc = self._cell(e)
        blk = self.block_at(rc)
        self.hilite((True, rc, self._sample_text(blk)) if blk else None)

    def _cell(self, e):
        r = int((e.y - self.GY) // self.CH)
        c = int((e.x - self.GX) // self.CW)
        if 0 <= r < 8 and 0 <= c < 8 and e.x >= self.GX and e.y >= self.GY:
            return r, c
        return None

    def _click(self, e):
        rc = self._cell(e)
        if rc is None:
            return
        r, c = rc
        cells = self.layout()[r]['cells']
        self.app.sel_blocks = set()
        self.app.layer = r
        if c < len(cells):
            self.app.block = cells[c][2]
        self.app.render_lcd()

    def _press(self, e):
        rc = self._cell(e)
        self._from = None
        self._toggled = False
        self.app.focus_area = 'blocks'
        if rc is None:
            return
        if e.state & MULTI_MASK:                # Shift / Cmd / Ctrl-click
            self._toggled = True
            self.toggle(rc)
            return 'break'
        cells = self.layout()[rc[0]]['cells']
        if rc[1] < len(cells):
            self._from = rc
            self._letter = cells[rc[1]][1]

    def _motion(self, e):
        if self._from is None:
            return
        g = self.grid
        g.delete('ghost')
        g.create_rectangle(e.x - self.CW / 2, e.y - self.CH / 2,
                           e.x + self.CW / 2, e.y + self.CH / 2,
                           outline=LCD_CURSOR, width=2, tags='ghost')
        g.create_text(e.x, e.y, text=self._letter, fill=LCD_CURSOR,
                      font=(FONT, 8, 'bold'), tags='ghost')
        g.configure(cursor='fleur')
        dst = self._cell(e)
        plan = self.drop_plan(self._from, dst) if dst else None
        if plan:
            self.hilite(plan)
        else:
            g.delete('hot')

    def toggle(self, rc):
        """Add or take a block out of the multi-selection."""
        app = self.app
        rows = self.layout()
        if self.block_at(rc, rows) is None or \
                not rows[rc[0]]['velocity_bottom']:
            return
        if not app.sel_blocks:
            cur = app.current_cell()
            if cur and cur != rc:
                app.sel_blocks.add(cur)
        app.sel_blocks ^= {rc}
        self.draw_grid()

    def _menu(self, e):
        self.app.focus_area = 'blocks'
        rc = self._cell(e)
        rows = self.layout()
        if rc is None or self.block_at(rc, rows) is None or \
                not rows[rc[0]]['velocity_bottom']:
            return 'break'
        if rc not in self.app.sel_blocks:
            self.app.sel_blocks = set()
            self.app.layer, self.app.block = rc[0], self.block_at(rc, rows)[1]
            self.draw_grid()
        return self.app.block_menu(e)

    def _release(self, e):
        if getattr(self, '_toggled', False):
            self._toggled = False
            return
        src, self._from = self._from, None
        self.grid.delete('ghost')
        self.hilite(None)
        self.grid.configure(cursor='')
        dst = self._cell(e)
        if src is None or dst is None or dst == src:
            return self._click(e)
        msg = self.move_block(src, dst)
        if msg:
            self.app.flash(msg)
        self.app.after_param_change(None, rebuild=True)

    def move_block(self, src, dst):
        """Drag and drop on the grid. Onto another block: the two swap
        (sample, level, tune, envelope ...). Onto an empty cell of a layer
        that is on: the block moves there, so that layer gains a round robin
        and the other loses one. Returns a message for the status bar."""
        self.app.label_next('Move block')
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.app.inst_idx) + \
            self.osc_base()
        rows = self.layout()
        seq = [[c[2] for c in row['cells']] for row in rows]
        sr, sc = src
        dr, dc = dst
        sb = seq[sr][sc]
        data = [bytes(buf[b + 84 + 16 * k:b + 100 + 16 * k]) for k in range(8)]
        if dc < len(seq[dr]):                       # swap two blocks
            db = seq[dr][dc]
            buf[b + 84 + 16 * sb:b + 100 + 16 * sb] = data[db]
            buf[b + 84 + 16 * db:b + 100 + 16 * db] = data[sb]
            self.app.layer, self.app.block = dr, db
            self.bank.mark_dirty('instrument')
            return 'Swapped blocks %s and %s' % ('ABCDEFGH'[sb],
                                                 'ABCDEFGH'[db])
        if not rows[dr]['velocity_bottom']:
            return 'Layer %d is off: set its Bottom Velocity first.' % (dr + 1)
        seq[sr].pop(sc)
        seq[dr].append(sb)
        gone = ''
        if not seq[sr]:
            # its only block left: the layer goes away and the layers below
            # move up (the device keeps the layers that are on first, and
            # the last one starts at velocity 1)
            on = [li for li in range(8) if rows[li]['velocity_bottom']]
            recs = [bytes(buf[b + 20 + 8 * li:b + 28 + 8 * li])
                    for li in range(8)]
            last = sr == on[-1]
            del recs[sr]
            recs.append(bytes(8))
            for li in range(8):
                buf[b + 20 + 8 * li:b + 28 + 8 * li] = recs[li]
            del seq[sr]
            seq.append([])
            if dr > sr:
                dr -= 1
            if last:
                buf[b + 20 + 8 * (len(on) - 2)] = 1
            gone = ', layer %d removed' % (sr + 1)
            sr = None
        order = [k for row in seq for k in row]
        order += [k for k in range(8) if k not in order]
        for new, old in enumerate(order):
            buf[b + 84 + 16 * new:b + 100 + 16 * new] = data[old]
        for li in (sr, dr):
            if li is not None:
                buf[b + 21 + 8 * li] = max(0, len(seq[li]) - 1)
        self.app.layer = dr
        self.app.block = order.index(sb)
        self.bank.mark_dirty('instrument')
        return 'Moved block to layer %d (now %d round robins%s)' % (
            dr + 1, len(seq[dr]), gone)


class BlockEditPage(InstBase):
    tab = 'BLOCK'
    title = 'Block Edit'

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app, i, ob, f = self.app, self.app.inst_idx, self.osc_base(), self.fld
        rec = F.record_offset('instrument', i)
        rows = F.osc_block_layout(self.bank.buf['instrument'], rec, ob)
        used, layer_of = set(), {}
        for row in rows:
            for c in row['cells']:
                layer_of[c[2]] = row['layer']
                if row['velocity_bottom']:
                    used.add(c[2])
        tabs = tk.Canvas(body, width=420, height=30, bg=LCD_BG,
                         highlightthickness=0)
        tabs.pack(anchor='w', padx=6, pady=(4, 2))
        cur_layer = layer_of.get(app.block)
        for b in range(8):
            x = 4 + b * 50
            sel = b == app.block
            fill = PAD_SEL if sel else ('#1f6f8b' if b in used else '#2a2d33')
            tabs.create_rectangle(x, 2, x + 44, 22, fill=fill, outline='',
                                  tags=('b%d' % b,))
            tabs.create_text(x + 22, 12, text='ABCDEFGH'[b], tags=('b%d' % b,),
                             fill='#000000' if sel else (LCD_FG if b in used
                                                         else LCD_DIM),
                             font=F_LCD_B)
            if cur_layer is not None and layer_of.get(b) == cur_layer:
                tabs.create_line(x + 4, 26, x + 40, 26, fill='#ffffff', width=2)
            tabs.tag_bind('b%d' % b, '<Button-1>',
                          lambda e, b=b: (app.set_block(b), app.render_lcd()))
        bb = ob + 84 + 16 * app.block
        sample = f('instrument', i, bb, 'SAMPLE', 'u16')
        sn = sample.get()
        wav = ''
        if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
            wav = self.bank.wav_for_sample(sn - F.SAMPLE_USER_BASE)
        ps = [Param('Block', 'enum', get=lambda: app.block, set=app.set_block,
                    opts=[(b, 'ABCDEFGH'[b]) for b in range(8)], rebuild=True),
              Param('Sample', 'pick', get=sample.get, set=sample.set,
                    choices=app.sample_choices, rebuild=True, width=24,
                    fmt=lambda v: '[%s]' % (app.bank.sample_label(v) or '---')),
              Param('WAV file', 'info', get=lambda: wav or '-'),
              f('instrument', i, bb + 4, 'Level', 'u8', lo=0, hi=100,
                fmt=lambda v: '%03d' % v),
              f('instrument', i, bb + 5, 'Transpose', 's8', lo=-24, hi=12,
                fmt=fmt_signed),
              f('instrument', i, bb + 6, 'Tune', 'u8', lo=0, hi=100,
                fmt=lambda v: '%03d' % v),
              f('instrument', i, bb + 7, 'Envelope', opts=F.ONOFF),
              f('instrument', i, bb + 8, 'Attack Time', 'u8', lo=0, hi=100),
              f('instrument', i, bb + 9, 'Decay Time', 'u8', lo=0, hi=100),
              f('instrument', i, bb + 10, 'Decay Curve', opts=F.CURVE7)]
        self.plist = ParamList(body, app, ps, label_w=13,
                               height=app.LCD_BODY_H - 40)
        self.plist.pack(fill='both', expand=True)


class LayerListPage(InstBase):
    """Every block of the OSC as one row: layer, velocity range, round
    robin, sample, level, transpose. Select several rows (Shift / Cmd-click)
    and remove them, set their level or sample in one go, or add WAVs."""
    tab = 'LIST'
    title = 'Layer List'
    COLS = (('layer', 'Layer', 46), ('vel', 'Velocity', 72),
            ('rr', 'RR', 34), ('block', 'Blk', 34),
            ('sample', 'Sample', 230), ('level', 'Level', 48),
            ('tr', 'Transp.', 58))

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app = self.app
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', app.inst_idx) + self.osc_base()
        rows = app.layout_rows()
        st = ttk.Style(app)
        st.configure('Lcd.Treeview', background=LCD_BG, foreground=LCD_FG,
                     fieldbackground=LCD_BG, rowheight=21, font=F_LCD_S,
                     borderwidth=0)
        st.configure('Lcd.Treeview.Heading', background='#1d2026',
                     foreground=LCD_CYAN, font=F_LCD_S + ('bold',))
        st.map('Lcd.Treeview', background=[('selected', '#123d22')],
               foreground=[('selected', LCD_CURSOR)])
        top = tk.Frame(body, bg=LCD_BG)
        top.pack(fill='both', expand=True, padx=4, pady=(4, 0))
        h = max(4, (app.LCD_BODY_H - 110) // 21)
        tv = ttk.Treeview(top, columns=[c[0] for c in self.COLS],
                          show='headings', selectmode='extended',
                          style='Lcd.Treeview', height=h)
        for key, name, w in self.COLS:
            tv.heading(key, text=name)
            tv.column(key, width=w, stretch=(key == 'sample'),
                      anchor='w' if key == 'sample' else 'center')
        tv.tag_configure('first', background='#12161c')
        hi = 127
        for r in range(app.on_layers(rows)):
            vb = rows[r]['velocity_bottom']
            for c, (_cc, letter, bi, sn) in enumerate(rows[r]['cells']):
                o = b + 84 + 16 * bi
                tr = buf[o + 5] - 256 if buf[o + 5] > 127 else buf[o + 5]
                tv.insert('', 'end', iid='%d,%d' % (r, c), values=(
                    r + 1 if c == 0 else '',
                    '%d-%d' % (vb, hi) if c == 0 else '', c + 1, letter,
                    self.bank.sample_label(sn) or '---', buf[o + 4],
                    fmt_signed(tr)), tags=('first',) if c == 0 else ())
            hi = vb - 1
        tv.pack(side='left', fill='both', expand=True)
        sb = AutoScrollbar(top, tv, command=tv.yview, width=8)
        tv.configure(yscrollcommand=sb.set)
        sel = app.sel_blocks or ({app.current_cell()} - {None})
        ids = ['%d,%d' % rc for rc in sorted(sel) if tv.exists('%d,%d' % rc)]
        self._quiet = True
        if ids:
            tv.selection_set(ids)
            tv.see(ids[0])
        self._quiet = False
        tv.bind('<<TreeviewSelect>>', self._sel)
        tv.bind('<Double-Button-1>', self._double)
        tv.bind('<Return>', self._open_key)
        tv.bind('<Button-1>', lambda e: tv.focus_set(), add='+')
        for seq in RIGHT_CLICK:
            tv.bind(seq, self._menu)
        self.tree = tv
        app._layer_lists.append((tv, self))
        if app.focus_area == 'blocks':
            tv.after_idle(lambda: tv.winfo_exists() and tv.focus_set())
            if ids:
                tv.focus(ids[0])
        btns = tk.Frame(body, bg=LCD_BG)
        btns.pack(fill='x', padx=4, pady=4)
        for text, cmd in (('Remove', app.remove_blocks),
                          ('Level...', app.ask_blocks_level),
                          ('Sample...', app.choose_blocks_sample),
                          ('Play', app.play_block),
                          ('+ Round robins...',
                           lambda: app.add_wavs(as_layers=False)),
                          ('+ Layers...', lambda: app.add_wavs(as_layers=True)),
                          ('From folder...', app.layers_from_folder),
                          ('Spread velocity', app.spread_velocities)):
            FlatButton(btns, text, cmd, font=(FONT, 9, 'bold')).pack(
                side='left', padx=(0, 4))

    def cells(self):
        return [tuple(int(x) for x in i.split(','))
                for i in self.tree.selection()]

    def _sel(self, e=None):
        if getattr(self, '_quiet', False):
            return
        app = self.app
        app.focus_area = 'blocks'
        cells = self.cells()
        app.sel_blocks = set(cells) if len(cells) > 1 else set()
        if cells:
            r, c = cells[-1] if len(cells) == 1 else cells[0]
            cell = app.layout_rows()[r]['cells'][c]
            app.layer, app.block = r, cell[2]
            if len(cells) == 1 and app.prefs.get('audio_on', True):
                app.play_block()

    def _open_key(self, e):
        iid = self.tree.focus()
        if iid:
            self._open(None, iid)
        return 'break'

    def _double(self, e):
        """Double click: edit Level / Transp. in place, else open the
        block on the BLOCK page."""
        iid = self.tree.identify_row(e.y)
        col = self.tree.identify_column(e.x)
        if iid and col in ('#6', '#7'):
            return self.edit_cell(iid, 'level' if col == '#6' else 'tr')
        return self._open(e)

    def edit_cell(self, iid, key):
        tv, app = self.tree, self.app
        col = '#6' if key == 'level' else '#7'
        x, y, w, h = tv.bbox(iid, col)
        var = tk.StringVar(value=str(tv.set(iid, key)).lstrip('+'))
        ent = tk.Entry(tv, textvariable=var, bg='#15171c', fg=LCD_CURSOR,
                       insertbackground=LCD_CURSOR, font=F_LCD_S,
                       relief='flat', justify='center')
        ent.place(x=x, y=y, width=w, height=h)
        ent.focus_set()
        ent.select_range(0, 'end')
        cell = tuple(int(v) for v in iid.split(','))
        self._edit = ent

        def done(save):
            if not ent.winfo_exists():
                return
            txt = var.get().strip()
            ent.destroy()
            if not save:
                return
            try:
                v = int(float(txt))
            except ValueError:
                return app.flash('Not a number: %s' % txt)
            cells = self.cells() if cell in self.cells() else [cell]
            if key == 'level':
                app.set_blocks_level(v, cells)
            else:
                v = clamp(v, -24, 12)
                app._set_blocks(cells, 'Set transpose',
                                lambda buf, o: buf.__setitem__(o + 5,
                                                               v & 0xFF))
        ent.bind('<Return>', lambda e: (done(True), 'break')[1])
        ent.bind('<KP_Enter>', lambda e: (done(True), 'break')[1])
        ent.bind('<Escape>', lambda e: (done(False), 'break')[1])
        ent.bind('<FocusOut>', lambda e: done(True))
        return ent

    def _open(self, e, iid=None):
        iid = iid or self.tree.identify_row(e.y)
        if not iid:
            return
        r, c = (int(x) for x in iid.split(','))
        app = self.app
        app.sel_blocks = set()
        app.layer, app.block = r, app.layout_rows()[r]['cells'][c][2]
        app.goto_page(3)                                  # BLOCK edit

    def _menu(self, e):
        iid = self.tree.identify_row(e.y)
        if not iid:
            return 'break'
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
            self._sel()
        return self.app.block_menu(e)


# ---- SAMPLE mode ------------------------------------------------------------
class SampleTopPage(Page):
    tab = 'SAMPLE'
    title = 'SAMPLE'

    def render(self, body):
        app = self.app
        items = []
        if self.bank.is_loaded('sample'):
            for si in self.bank.valid_indices('sample'):
                items.append((si, '%04d  %s' % (si, F.read_name(
                    self.bank.buf['sample'], 'sample', si))))
        bar = tk.Frame(body, bg=LCD_BG)
        bar.pack(fill='x', padx=6, pady=(4, 2))
        tk.Label(bar, text='%d user samples' % len(items), bg=LCD_BG,
                 fg=LCD_DIM, font=F_LCD_S).pack(side='left')
        ps = [Param('Import WAV...', 'action', action=app.import_wav,
                    fmt=lambda: 'import'),
              Param('New INST from WAVs...', 'action',
                    action=app.new_inst_from_wavs, fmt=lambda: '1-16 files')]
        self.plist = ParamList(body, app, ps)
        self.plist.pack(fill='x')
        if app.sample_idx is None and items:
            app.sample_idx = items[0][0]
        self.list = LcdList(body, items, app.sample_idx, self._pick, height=10)
        self.list.pack(fill='both', expand=True, padx=6, pady=4)

    def _pick(self, si):
        self.app.sample_idx = si
        self.app.flash('Sample %04d selected. Press EDIT to edit it.' % si)

    def value(self, d, shift=False):
        self.app.step_record(d)

    def cursor(self, d):
        self.value(d)

    def enter(self):
        if self.plist and self.plist.selected():
            self.plist.enter()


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


class SampleEditPage(Page):
    tab = 'EDIT'
    title = 'SAMPLE EDIT'

    def render(self, body):
        app = self.app
        si = app.sample_idx
        if si is None or not self.bank.is_loaded('sample'):
            tk.Label(body, text='No sample selected.\nPick one on the SAMPLE '
                     'page first.', bg=LCD_BG, fg=WARN, font=F_LCD,
                     justify='left').pack(padx=8, pady=10, anchor='w')
            return
        f = self.fld
        self.wave = tk.Canvas(body, width=424, height=96, bg='#0a0c10',
                              highlightthickness=1, highlightbackground=LCD_BOX)
        self.wave.pack(padx=6, pady=(4, 2))
        ps = [f('sample', si, 0, 'Name', 'name', size=24, width=24),
              f('sample', si, 24, 'Start', 'u32', step=1, big=1000),
              f('sample', si, 32, 'Loop Point', 'u32', step=1, big=1000),
              f('sample', si, 28, 'End', 'u32', step=1, big=1000, color=WARN),
              f('sample', si, 36, 'Loop', opts=[(0, 'OneShot'), (1, 'Loop')]),
              f('sample', si, 40, 'BPM', 'u16', lo=0, hi=30000, step=1,
                big=100, fmt=lambda v: 'Off' if v == 0 else '%.2f' % (v / 100.0),
                parse=lambda s: int(round(float(s) * 100))),
              f('sample', si, 37, 'Beat', opts=F.beat_opts()),
              f('sample', si, 38, 'Measure', 'u16', lo=0, hi=0xFFFF,
                fmt=lambda v: 'Off' if v == 0xFFFF else str(v)),
              Param('Category', 'pick', get=f('sample', si, 42, '').get,
                    set=f('sample', si, 42, '').set,
                    choices=lambda: app.category_choices('samplecategory'),
                    fmt=lambda v: app.bank.category_name('samplecategory', v)),
              Param('WAV file', 'info',
                    get=lambda: self.bank.wav_for_sample(si) or '(no match)')]
        self.plist = ParamList(body, app, ps, cols=1, label_w=10,
                               height=app.LCD_BODY_H - 136)
        self.plist.pack(fill='both', expand=True)
        tk.Label(body, text='End also decides which WAV the sample points at '
                 '(End + 1 = WAV length).', bg=LCD_BG, fg=WARN,
                 font=(FONT, 9)).pack(anchor='w', padx=6)
        self.draw_wave()

    def refresh(self):
        Page.refresh(self)
        if self.app.sample_idx is not None and self.plist:
            self.draw_wave()

    def draw_wave(self):
        g = self.wave
        g.delete('all')
        si = self.app.sample_idx
        buf = self.bank.buf['sample']
        o = F.record_offset('sample', si)
        start, end, loop = (F.get_field(buf, o + 24, 'u32'),
                            F.get_field(buf, o + 28, 'u32'),
                            F.get_field(buf, o + 32, 'u32'))
        path = self.bank.wav_path_for_sample(si)
        W, H = 424, 96
        res = wav_peaks(path, W) if path else None
        if not res:
            g.create_text(W / 2, H / 2, text='(WAV not found)', fill=LCD_DIM,
                          font=F_LCD_S)
            return
        peaks, n = res
        top = max([max(-lo, hi) for lo, hi in peaks] + [1e-6])
        peaks = [(lo / top, hi / top) for lo, hi in peaks]
        mid = H / 2.0
        for x, (lo, hi) in enumerate(peaks):
            inside = start <= x * n / W <= end
            g.create_line(x, mid - hi * (mid - 4), x, mid - lo * (mid - 4) + 1,
                          fill='#9fb4c8' if inside else '#3a4250')

        def mark(frame, col, txt):
            x = min(W - 1, frame * W / float(n))
            g.create_line(x, 0, x, H, fill=col, width=2)
            g.create_text(x + 3, 2, text=txt, anchor='nw', fill=col,
                          font=(FONT, 8, 'bold'))
        mark(start, LCD_CURSOR, 'S')
        if buf[o + 36]:
            mark(loop, LCD_CYAN, 'L')
        mark(end, MAGENTA, 'E')
        g.create_text(W - 4, H - 3, anchor='se', fill=LCD_DIM, font=(FONT, 8),
                      text='%s  %d frames' % (os.path.basename(path), n))


# ---- UTILITY mode -------------------------------------------------------------
class DataPage(Page):
    tab = 'DATA'
    title = 'UTILITY / Data Management'

    def render(self, body):
        app = self.app
        b = app.bank
        dirty = ', '.join(sorted(b.dirty)) if b and b.dirty else 'none'
        rp = os.path.basename(b.backup_path) if b and b.backup_path else '-'
        ps = [Param('Bank folder', 'info',
                    get=lambda: os.path.basename(b.path) if b else '-'),
              Param('Unsaved changes', 'info', get=lambda: dirty),
              Param('Restore point', 'info', get=lambda: rp),
              Param('Files', 'header'),
              Param('Open bank folder...', 'action', action=app.browse,
                    fmt=lambda: 'open'),
              Param('Write to bank (WRITE)', 'action', action=app.save,
                    fmt=lambda: 'write'),
              Param('Save to USB drive...', 'action', action=app.save_to_usb,
                    fmt=lambda: 'save'),
              Param('Save copy to folder...', 'action', action=app.save_copy,
                    fmt=lambda: 'save'),
              Param('Import WAV folder...', 'action',
                    action=app.import_folder, fmt=lambda: 'import'),
              Param('Revert unsaved edits', 'action', action=app.revert,
                    fmt=lambda: 'revert'),
              Param('Backup now', 'action', action=app.backup_now,
                    fmt=lambda: 'backup')]
        self.plist = ParamList(body, app, ps, label_w=20, value_w=16,
                               height=app.LCD_BODY_H - 84)
        self.plist.pack(fill='x')
        tk.Label(body, text='WRITE and "Save copy" recompute each .dat '
                 'checksum. "Save to USB drive"\nputs the bank in MPS_10/ALL_DATA2/'
                 '<Name> on a flash drive,\nready for Import All User Data '
                 'on the MPS-10.', bg=LCD_BG, fg=WARN,
                 font=(FONT, 9), justify='left').pack(anchor='w', padx=8,
                                                      pady=4)


class CategoryPage(Page):
    bk = 'instcategory'
    tab = 'INST CAT'
    title = 'UTILITY / INST Categories'

    def params(self):
        b = self.app.bank
        if not b.is_loaded(self.bk):
            return [Param('(category file not loaded)', 'header')]
        ps = [Param('Valid user categories (U000-U127)', 'header')]
        for ci in b.valid_indices(self.bk):
            ps.append(self.fld(self.bk, ci, 0, 'U%03d' % ci, 'name', size=24,
                               width=24))
        ps.append(Param('Add a category', 'action', action=self.add,
                        fmt=lambda: 'add'))
        return ps

    def add(self):
        b = self.app.bank
        idx = F.find_free_slot(b.buf[self.bk], 'category')
        if idx is None:
            return self.app.flash('No free category slots')
        o = F.record_offset('category', idx)
        F.set_field(b.buf[self.bk], o, 'name', 'NEW CATEGORY', 24)
        b.buf[self.bk][o + 24] = 0
        b.mark_dirty(self.bk)
        self.app.after_param_change(None, rebuild=True)


class SampleCategoryPage(CategoryPage):
    bk = 'samplecategory'
    tab = 'SAMPLE CAT'
    title = 'UTILITY / SAMPLE Categories'


MODES = {
    'kit': [KitTopPage, KitEditPage, PadEditPage, CcPadPage, FootSwPage,
            PedalPage, EqPage, IfxPage, MfxPage],
    'inst': [InstTopPage, VelocityPage, BlockLayoutPage, BlockEditPage,
             LayerListPage],
    'sample': [SampleTopPage, SampleEditPage],
    'utility': [DataPage, CategoryPage, SampleCategoryPage],
}
LAYOUTS = ('panel', 'compact')
MODE_LABELS = [('kit', 'KIT'), ('inst', 'INST'), ('sample', 'SAMPLE'),
               ('utility', 'UTILITY')]


# ------------------------------------------------------------ side panels --
LIB_W = 310          # left library panel
INSP_W = 492         # width of one inspector section
INSP_H = 300         # default height of the bottom inspector
PANEL_BG = '#101114'
# Right click is Button-2 in Tk on macOS, Button-3 elsewhere; Control-click
# is the one-button Mac habit.
# Shift, Control, or Command (Mod1 on macOS) + click adds to a selection
MULTI_MASK = 0x0001 | 0x0004 | 0x0008
# Alt / Option (Mod1 on X11, Mod2 = 0x10 on macOS) while dropping a pad copies
COPY_MASK = 0x0008 | 0x0010
RIGHT_CLICK = (('<Button-2>', '<Control-Button-1>') if sys.platform ==
               'darwin' else ('<Button-3>',))


def _wheel_scroll(canvas):
    """Mouse wheel scrolls *canvas* up/down, Shift+wheel sideways."""
    def go(e, horiz):
        d = e.delta
        if d == 0:
            return
        step = -1 if d > 0 else 1
        if sys.platform != 'darwin' and abs(d) >= 120:
            step = int(-d / 120)
        (canvas.xview_scroll if horiz else canvas.yview_scroll)(step, 'units')
    canvas.bind('<MouseWheel>', lambda e: go(e, False))
    canvas.bind('<Shift-MouseWheel>', lambda e: go(e, True))
    canvas.bind('<Button-4>', lambda e: canvas.yview_scroll(-1, 'units'))
    canvas.bind('<Button-5>', lambda e: canvas.yview_scroll(1, 'units'))
    canvas.bind('<Shift-Button-4>', lambda e: canvas.xview_scroll(-1,
                                                                  'units'))
    canvas.bind('<Shift-Button-5>', lambda e: canvas.xview_scroll(1,
                                                                  'units'))


class _Tabs(tk.Frame):
    """A row of LCD-style tabs."""

    def __init__(self, parent, names, on_pick, current=0):
        super().__init__(parent, bg=PANEL_BG)
        self.labels = []
        self.on_pick = on_pick
        for i, n in enumerate(names):
            lab = tk.Label(self, text=n, font=F_LCD_S + ('bold',), padx=8,
                           pady=4, cursor='hand2')
            lab.pack(side='left', padx=(0, 2))
            lab.bind('<Button-1>', lambda e, i=i: self.pick(i))
            self.labels.append(lab)
        self.show(current)

    def show(self, i):
        for k, lab in enumerate(self.labels):
            lab.configure(bg=LCD_CYAN if k == i else LCD_TAB,
                          fg='#000000' if k == i else LCD_DIM)

    def pick(self, i):
        self.show(i)
        self.on_pick(i)


class _List(tk.Frame):
    """Titled listbox used by the library panel."""

    def __init__(self, parent, title, height):
        super().__init__(parent, bg=PANEL_BG)
        self.title = tk.Label(self, text=title, bg=PANEL_BG, fg=LCD_CYAN,
                              font=F_LCD_S + ('bold',), anchor='w')
        self.title.pack(fill='x')
        box = tk.Frame(self, bg=PANEL_BG)
        box.pack(fill='both', expand=True)
        self.lb = tk.Listbox(box, bg=LCD_BG, fg=LCD_FG, font=(FONT, 11),
                             selectbackground='#123d22',
                             selectforeground=LCD_CURSOR, activestyle='none',
                             highlightthickness=1, highlightbackground=LCD_BOX,
                             relief='flat', exportselection=False,
                             height=height)
        sb = AutoScrollbar(box, self.lb, command=self.lb.yview, width=8)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side='left', fill='both', expand=True)
        self.items = []

    def set_items(self, items, hot=()):
        keep = set(self.selected_all()) if getattr(self, 'keep_multi',
                                                   False) else set()
        self.items = items
        self.lb.delete(0, 'end')
        for n, (raw, lab) in enumerate(items):
            self.lb.insert('end', ('● ' if raw in hot else '   ') + lab)
            if raw in hot:
                self.lb.itemconfigure(n, foreground='#ffd27a')
        if len(keep) > 1:               # a picked group survives refreshes
            for n, (raw, _lab) in enumerate(items):
                if raw in keep:
                    self.lb.selection_set(n)

    def selected(self):
        s = self.lb.curselection()
        return self.items[s[0]][0] if s and s[0] < len(self.items) else None

    def selected_all(self):
        return [self.items[i][0] for i in self.lb.curselection()
                if i < len(self.items)]

    def show(self, raw):
        if getattr(self, 'keep_multi', False) and \
                len(self.lb.curselection()) > 1:
            return                      # keep a picked group of samples
        raws = [r for r, _l in self.items]
        self.lb.selection_clear(0, 'end')
        if raw in raws:
            i = raws.index(raw)
            self.lb.selection_set(i)
            self.lb.see(i)


class LibraryPanel(tk.Frame):
    """Left panel. BROWSE: kits, INSTs and samples each in their own list.
    Clicking one goes to it in the editor; whatever the editor shows is
    selected here. The current kit's INSTs and samples are listed first
    (marked ●). Details show where an item is used. FILES: WAVs in a folder.
    Anything can be dragged onto a pad or a LAYOUT block."""

    TABS = ('BROWSE', 'FILES')

    def __init__(self, app):
        super().__init__(app.main, bg=PANEL_BG, width=LIB_W)
        self.app = app
        self.pack_propagate(False)
        self.tab = 0
        self.last = None              # (kind, raw) shown in the details
        self.files_dir = ''
        self.files = []
        self._drag = None
        _Tabs(self, self.TABS, self.set_tab).pack(fill='x', padx=6,
                                                  pady=(6, 2))
        row = tk.Frame(self, bg=PANEL_BG)
        row.pack(fill='x', padx=6, pady=2)
        self.q = tk.StringVar()
        tk.Entry(row, textvariable=self.q, bg='#15171c', fg=LCD_FG,
                 insertbackground=LCD_FG, relief='flat', font=F_LCD,
                 highlightthickness=1, highlightbackground=LCD_BOX).pack(
                     side='left', fill='x', expand=True)
        self.q.trace_add('write', lambda *a: self.fill())
        self.unused = tk.BooleanVar(value=False)
        tk.Checkbutton(row, text='unused', variable=self.unused,
                       command=self.fill, bg=PANEL_BG, fg=LCD_DIM,
                       selectcolor='#15171c', activebackground=PANEL_BG,
                       highlightthickness=0, font=F_LCD_S).pack(
                           side='left', padx=(4, 0))
        self.stack = tk.Frame(self, bg=PANEL_BG)
        self.stack.pack(fill='both', expand=True, padx=6)
        self.browse = tk.Frame(self.stack, bg=PANEL_BG)
        self.kits = _List(self.browse, 'KITS', 5)
        self.insts = _List(self.browse, 'INSTS', 6)
        self.samples = _List(self.browse, 'SAMPLES', 6)
        for l in (self.kits, self.insts, self.samples):
            l.pack(fill='both', expand=True, pady=(2, 0))
        self.filebox = tk.Frame(self.stack, bg=PANEL_BG)
        frow = tk.Frame(self.filebox, bg=PANEL_BG)
        frow.pack(fill='x')
        self.folder_lab = tk.Label(frow, text='(no folder)', bg=PANEL_BG,
                                   fg=LCD_DIM, font=F_LCD_S, anchor='w')
        self.folder_lab.pack(side='left', fill='x', expand=True)
        PanelButton(frow, 'Folder...', self.pick_folder, w=74, h=22,
                    led=False, font=(FONT, 9)).pack(side='right')
        self.filelist = _List(self.filebox, 'WAV FILES', 20)
        self.filelist.pack(fill='both', expand=True)
        self.lists = {'kit': self.kits, 'inst': self.insts,
                      'sample': self.samples, 'file': self.filelist}
        for l in self.lists.values():
            l.keep_multi = l in (self.samples, self.filelist)
        for kind, l in self.lists.items():
            if kind in ('sample', 'file'):           # Shift / Cmd-click: several
                l.lb.configure(selectmode='extended')
            l.lb.bind('<<ListboxSelect>>', lambda e, k=kind: self.picked(k))
            if kind == 'sample':
                # one click selects; double click opens the SAMPLE screen
                l.lb.bind('<Double-Button-1>',
                          lambda e: self.picked('sample', open_it=True))
            else:
                l.lb.bind('<Double-Button-1>',
                          lambda e, k=kind: self.play(k))
            l.lb.bind('<ButtonPress-1>', self._press, add='+')
            l.lb.bind('<B1-Motion>', lambda e, k=kind: self._motion(e, k))
            l.lb.bind('<ButtonRelease-1>', self._release, add='+')
            if kind != 'file':
                for seq in RIGHT_CLICK:
                    l.lb.bind(seq, lambda e, k=kind: self._menu(e, k))
        self.browse.pack(fill='both', expand=True)
        btns = tk.Frame(self, bg=PANEL_BG)
        btns.pack(side='bottom', fill='x', padx=6, pady=(0, 6))
        self.details = tk.Text(self, height=9, bg='#0b0c0f', fg=LCD_FG,
                               font=(FONT, 10), relief='flat', wrap='word',
                               highlightthickness=0)
        self.details.pack(side='bottom', fill='x', padx=6, pady=4)
        self.wave = tk.Canvas(self, height=40, bg=LCD_BG, highlightthickness=0)
        self.wave.pack(side='bottom', fill='x', padx=6, pady=(4, 0))
        self.stack.pack_forget()
        self.stack.pack(fill='both', expand=True, padx=6)
        self.details.tag_configure('h', foreground=LCD_CYAN,
                                   font=(FONT, 10, 'bold'))
        self.details.tag_configure('dim', foreground=LCD_DIM)
        self.details.tag_configure('warn', foreground=WARN)
        PanelButton(btns, 'Play', lambda: self.play(), w=70, h=24, led=False,
                    font=(FONT, 9, 'bold')).pack(side='left')
        tk.Label(btns, text='click: go to it (samples play)\n'
                      'double click: open · drag: pad/block', justify='left',
                 bg=PANEL_BG, fg='#4a505c', font=(FONT, 8)).pack(side='left',
                                                                padx=6)
        self.fill()

    # ---- content -------------------------------------------------------
    def set_tab(self, i):
        self.tab = i
        self.browse.pack_forget()
        self.filebox.pack_forget()
        (self.filebox if i == 1 else self.browse).pack(fill='both',
                                                       expand=True)

    def usage(self):
        return self.app.usage()

    def hot(self):
        """INSTs and samples of the current kit (listed first)."""
        b, app = self.app.bank, self.app
        insts, samples = set(), set()
        if b is None or not b.is_loaded('kit'):
            return insts, samples
        kb = b.buf['kit']
        o = F.record_offset('kit', app.kit_idx) + 640
        for p in range(15):
            num = F.get_field(kb, o + 16 * p, 'u16')
            if F.INST_USER_BASE <= num <= F.INST_USER_END:
                insts.add(num - F.INST_USER_BASE)
        u = self.usage()
        for si, users in u.sample_users.items():
            if any(x[0] in insts for x in users):
                samples.add(si)
        return insts, samples

    def fill(self):
        b = self.app.bank
        q = self.q.get().strip().lower()

        def match(items):
            return [(r, l) for r, l in items if not q or q in l.lower()]
        if b is None:
            for l in self.lists.values():
                l.set_items([])
            return
        hot_i, hot_s = self.hot()
        if b.is_loaded('kit'):
            kits = [(k, 'U%03d  %s' % (k + 1, F.read_name(b.buf['kit'], 'kit',
                                                          k)))
                    for k in b.valid_indices('kit')]
            self.kits.set_items(match(kits))
        if b.is_loaded('instrument'):
            ids = b.valid_indices('instrument')
            if self.unused.get():
                ids = self.usage().unused_insts(b)
            ids = sorted(ids, key=lambda i: (i not in hot_i, i))
            self.insts.set_items(match([(i, 'U%04d  %s' % (
                i, F.read_name(b.buf['instrument'], 'instrument', i)))
                for i in ids]), hot_i)
        if b.is_loaded('sample'):
            ids = b.valid_indices('sample')
            if self.unused.get():
                ids = self.usage().unused_samples()
            ids = sorted(ids, key=lambda i: (i not in hot_s, i))
            self.samples.set_items(match([(si, '%04d  %s' % (
                si, F.read_name(b.buf['sample'], 'sample', si)))
                for si in ids]), hot_s)
        self.filelist.set_items(match([(p, os.path.relpath(p, self.files_dir))
                                       for p in self.files]))
        n_i = len(self.insts.items)
        self.kits.title.configure(text='KITS  (%d)' % len(self.kits.items))
        self.insts.title.configure(text='INSTS  (%d%s)' % (
            n_i, ', ● = in this kit' if hot_i else ''))
        self.samples.title.configure(text='SAMPLES  (%d)'
                                     % len(self.samples.items))
        self.sync()

    def refresh(self):
        self.fill()

    def sync(self):
        """Select what the editor is showing."""
        app = self.app
        self.kits.show(app.kit_idx)
        self.insts.show(app.inst_idx)
        si = app.sample_idx
        if app.mode != 'sample' and app.inst_idx is not None and \
                app.bank is not None and app.bank.is_loaded('instrument') \
                and app.bank.is_loaded('sample'):
            o = F.record_offset('instrument', app.inst_idx)
            base = F.OSC1_BASE if app.osc == 0 else F.OSC2_BASE
            sn = F.get_field(app.bank.buf['instrument'],
                             o + base + 84 + 16 * app.block, 'u16')
            if sn >= F.SAMPLE_USER_BASE:
                si = sn - F.SAMPLE_USER_BASE
        self.samples.show(si)
        if self.last is None and app.bank is not None:
            num = app.pad_inst_number(app.pad_idx)
            if Bank.inst_kind(num) == 'user':
                self.show_details('inst', num - F.INST_USER_BASE)
            else:
                self.show_details('inst', None)
        elif self.last is not None:
            self.show_details(*self.last)

    def selected(self, kind=None):
        kind = kind or (self.last[0] if self.last else 'inst')
        return self.lists[kind].selected()

    def pick_folder(self):
        d = filedialog.askdirectory(title='Folder of WAVs to browse',
                                    parent=self.app)
        if d:
            self.set_folder(d)

    def set_folder(self, d):
        self.files_dir = d
        out = []
        for root, dirs, files in os.walk(d):
            dirs[:] = sorted(x for x in dirs if not x.startswith('.'))
            for f in sorted(files, key=MI._natural):
                if MI.is_wav(f) and not f.startswith('._'):
                    out.append(os.path.join(root, f))
            if len(out) > 5000:
                break
        self.files = out
        self.folder_lab.configure(text='%s  (%d WAVs)' % (
            os.path.basename(d.rstrip('/\\')), len(out)))
        self.fill()

    # ---- clicking goes to the item -----------------------------------
    def picked(self, kind, open_it=False):
        raw = self.lists[kind].selected()
        if raw is None:
            return
        app = self.app
        if kind in ('kit', 'inst', 'sample'):
            app.focus_area = 'lib:' + kind
        self.last = (kind, raw)
        if kind == 'kit':
            app.mode = 'kit'
            app.page_idx['kit'] = 0
            app.set_kit(raw)                  # re-renders, re-sorts lists
        elif kind == 'inst':
            app.set_inst(raw)
            app.mode = 'inst'
            app.page_idx['inst'] = 0
            app.render_lcd()
        elif kind == 'sample' and not open_it:
            app.sample_idx = raw                  # select and play
            self.show_details('sample', raw)
            self.play('sample')
        elif kind == 'sample':
            app.sample_idx = raw
            app.mode = 'sample'
            app.page_idx['sample'] = 1
            app.render_lcd()
        else:
            self.show_details(kind, raw)

    # ---- right-click menu ---------------------------------------------
    def _menu(self, e, kind):
        """Right-click on a kit, INST or sample: select it, then offer
        Go to / Play / Delete."""
        lb = self.lists[kind].lb
        i = lb.nearest(e.y)
        if i < 0 or i >= lb.size():
            return 'break'
        if not (kind == 'sample' and i in lb.curselection()):
            lb.selection_clear(0, 'end')
            lb.selection_set(i)
        lb.activate(i)
        raw = self.lists[kind].items[i][0]
        if kind == 'sample' and len(lb.curselection()) > 1:
            return self._multi_sample_menu(e)
        m = tk.Menu(self, tearoff=0)
        word = {'kit': 'kit', 'inst': 'INST', 'sample': 'sample'}[kind]
        m.add_command(label='Go to this %s' % word,
                      command=lambda: self.picked(kind, open_it=True))
        if kind != 'kit':
            m.add_command(label='Play', command=lambda: (
                setattr(self, 'last', (kind, raw)), self.play(kind)))
        app = self.app
        app.focus_area = 'lib:' + kind
        m.add_separator()
        m.add_command(label='Copy %s' % word, command=app.copy)
        can = app.paste_label()
        m.add_command(label=can or 'Paste', command=app.paste,
                      state='normal' if can else 'disabled')
        m.add_separator()
        m.add_command(label={'kit': 'Delete kit (reset to Init Kit)...',
                             'inst': 'Delete INST...',
                             'sample': 'Delete sample...'}[kind],
                      command=lambda: self.app.delete_item(kind, raw))
        self._ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def _multi_sample_menu(self, e):
        """Right-click on a group of picked samples."""
        app = self.app
        app.focus_area = 'lib:sample'
        raws = self.lists['sample'].selected_all()
        n = len(raws)
        nums = [F.SAMPLE_USER_BASE + r for r in raws]
        ok = 'normal' if app.inst_idx is not None else 'disabled'
        m = tk.Menu(self, tearoff=0)
        m.add_command(label='%d samples picked' % n, state='disabled')
        m.add_separator()
        m.add_command(label='Put on the picked blocks (in order)', state=ok,
                      command=lambda: app.set_blocks_samples(nums))
        m.add_command(label='Add to the layer list as round robins',
                      state=ok, command=lambda: app.add_samples(nums))
        m.add_command(label='Add to the layer list as velocity layers',
                      state=ok,
                      command=lambda: app.add_samples(nums, as_layers=True))
        m.add_command(label='New INST from these samples',
                      command=lambda: app.new_inst_from_samples(raws))
        m.add_separator()
        m.add_command(label='Copy %d samples' % n, command=app.copy)
        m.add_separator()
        m.add_command(label='Delete %d samples...' % n,
                      command=lambda: app.delete_samples(raws))
        self._ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    # ---- details -------------------------------------------------------
    def _text(self, parts):
        t = self.details
        t.configure(state='normal')
        t.delete('1.0', 'end')
        for text, tag in parts:
            t.insert('end', text, tag)
        t.configure(state='disabled')

    def _wave(self, path):
        g = self.wave
        g.delete('all')
        w = max(10, g.winfo_width() if g.winfo_width() > 10 else LIB_W - 12)
        res = wav_peaks(path, w) if path and os.path.exists(path) else None
        if not res or not res[0]:
            return
        pk = res[0]
        top = max(max(abs(lo), abs(hi)) for lo, hi in pk) or 1.0
        mid = 20
        for x, (lo, hi) in enumerate(pk):
            g.create_line(x, mid - 18 * hi / top, x, mid - 18 * lo / top + 1,
                          fill=LCD_CYAN)

    def show_details(self, kind, raw):
        b = self.app.bank
        self.wave.delete('all')
        if raw is None or b is None:
            self._text([('Pick an item to see its details and where it is '
                         'used.', 'dim')])
            return
        try:
            out = getattr(self, '_details_' + kind)(raw)
        except Exception as e:                    # stale index after edits
            out = [('%s' % e, 'dim')]
        self._text(out)

    def _details_sample(self, si):
        b, u = self.app.bank, self.usage()
        buf = b.buf['sample']
        o = F.record_offset('sample', si)
        path = b.wav_path_for_sample(si)
        self._wave(path)
        bpm = F.get_field(buf, o + 40, 'u16')
        out = [('%s\n' % F.read_name(buf, 'sample', si), 'h'),
               ('Sample %04d   WAV %s\n' % (si, os.path.basename(path) or
                                            '(missing)'), None)]
        info = MI.wav_info(path) if path else None
        if info:
            frames, rate, ch, width = info
            out.append(('%.2f s   %d Hz  %d ch  %d-bit\n' % (
                frames / float(rate or 1), rate, ch, 8 * width), 'dim'))
        out.append(('Category %s   BPM %s\n' % (
            b.category_name('samplecategory', buf[o + 42]),
            '%.2f' % (bpm / 100.0) if bpm and bpm != 0xFFFF else '-'), 'dim'))
        users = u.sample_users.get(si, [])
        out.append(('\nUsed by %d INST block(s)\n' % len(users), 'h'))
        if not users:
            out.append(('Not used by any INST: it only takes up memory.\n',
                        'warn'))
        ib = b.buf['instrument']
        for ii, osc, layer, letter in users[:12]:
            out.append(('  U%04d %s  OSC%d layer %d block %s\n' % (
                ii, F.read_name(ib, 'instrument', ii), osc, layer, letter),
                None))
        if len(users) > 12:
            out.append(('  ... %d more\n' % (len(users) - 12), 'dim'))
        kits = u.kits_for_sample(si)
        if kits:
            out.append(('On pads: ', 'h'))
            out.append((', '.join('U%03d %s' % (k + 1, PAD_NAMES[p])
                                  for k, p, _i in kits[:14]) + '\n', None))
        return out

    def _details_inst(self, ii):
        b, u = self.app.bank, self.usage()
        ib = b.buf['instrument']
        o = F.record_offset('instrument', ii)
        out = [('%s\n' % F.read_name(ib, 'instrument', ii), 'h'),
               ('U%04d   Level %d   Category %s\n' % (
                   ii, ib[o + 24], b.category_name('instcategory', ib[o + 28])),
                'dim')]
        oscs = [(1, F.OSC1_BASE)] + ([(2, F.OSC2_BASE)] if ib[o + 27] else [])
        first = None
        for osc, base in oscs:
            rows = [r for r in F.osc_block_layout(ib, o, base)
                    if r['velocity_bottom']]
            out.append(('OSC%d: %d layer(s)%s\n' % (
                osc, len(rows), ', Repeat' if ib[o + base + 1] == 2 else ''),
                None))
            for r in rows[:8]:
                names = []
                for _c, letter, _bi, sn in r['cells']:
                    names.append('%s %s' % (letter, b.sample_label(sn) or '-'))
                    if first is None and sn >= F.SAMPLE_USER_BASE:
                        first = sn - F.SAMPLE_USER_BASE
                out.append(('  vel %3d+  %s\n' % (r['velocity_bottom'],
                                                  ', '.join(names)), 'dim'))
        if first is not None:
            self._wave(b.wav_path_for_sample(first))
        users = u.inst_users.get(F.INST_USER_BASE + ii, [])
        out.append(('\nOn %d pad(s)\n' % len(users), 'h'))
        if not users:
            out.append(('Not on any kit pad.\n', 'warn'))
        kb = b.buf['kit']
        for k, p in users[:14]:
            out.append(('  U%03d %s  %s\n' % (k + 1, F.read_name(kb, 'kit', k),
                                              PAD_LONG[p]), None))
        return out

    def _details_kit(self, k):
        b = self.app.bank
        kb = b.buf['kit']
        o = F.record_offset('kit', k) + 640
        out = [('%s\n' % F.read_name(kb, 'kit', k), 'h'),
               ('User KIT %d\n\n' % (k + 1), 'dim')]
        for p in range(15):
            num = F.get_field(kb, o + 16 * p, 'u16')
            mode = kb[o + 16 * p + 9]
            out.append(('%-6s %s%s\n' % (PAD_NAMES[p], b.inst_label(num),
                                         '  (Excl%d)' % mode
                                         if mode in (1, 2) else ''),
                        'dim' if num == 0 else None))
        return out

    def _details_file(self, path):
        self._wave(path)
        info = MI.wav_info(path)
        out = [('%s\n' % os.path.basename(path), 'h'),
               ('%s\n' % os.path.dirname(path), 'dim')]
        if info:
            frames, rate, ch, width = info
            out.append(('%.2f s   %d Hz  %d ch  %d-bit\n' % (
                frames / float(rate or 1), rate, ch, 8 * width), None))
            if (rate, ch, width) != (48000, 2, 3):
                out.append(('The MPS-10\'s own samples are 48 kHz / stereo '
                            '/ 24-bit.\n', 'warn'))
        out.append(('\nDrag onto a pad to make an INST of it, or onto a '
                    'block on the LAYOUT page to use it there.\n', 'dim'))
        return out

    # ---- actions -------------------------------------------------------
    def play(self, kind=None):
        app = self.app
        if kind is None:
            kind = self.last[0] if self.last else None
        if kind is None or app.bank is None:
            return
        raw = self.lists[kind].selected()
        path = None
        if kind == 'sample' and raw is not None:
            path = app.bank.wav_path_for_sample(raw)
        elif kind == 'file':
            path = raw
        elif kind == 'inst' and raw is not None:
            vs = A.voices(app.bank, F.INST_USER_BASE + raw, 100)
            path = vs[0][0] if vs else None
        if not app.player.available:
            app.flash('No audio player found.')
        elif path:
            app.player.play(path, app.prefs['volume'] / 100.0, pad='lib')
            app._update_stop_led()
            app._schedule_poll()

    # ---- drag and drop -------------------------------------------------
    def _press(self, e):
        lb = e.widget
        kind = next((k for k, l in self.lists.items() if l.lb is lb), None)
        raw = lab = None
        n = -1
        if kind is not None:
            n = lb.nearest(e.y)
            items = self.lists[kind].items
            if 0 <= n < len(items):
                raw, lab = items[n]
        sel = lb.curselection() if kind in ('sample', 'file') else ()
        multi = raw is not None and n in sel and len(sel) > 1 and \
            not e.state & MULTI_MASK
        if multi:                       # drag the whole selection
            items = self.lists[kind].items
            raw = [items[i][0] for i in sel if i < len(items)]
            lab = '%d %ss' % (len(raw), 'sample' if kind == 'sample'
                              else 'WAV file')
        self._drag = {'x': e.x_root, 'y': e.y_root, 'win': None,
                      'kind': kind, 'raw': raw, 'lab': lab, 'multi': multi,
                      'lb': lb, 'n': n}
        if multi:
            return 'break'              # keep the selection while dragging

    def _motion(self, e, kind=None):
        d = self._drag
        if d is None or d['raw'] is None:
            return
        if d['win'] is None:
            if abs(e.x_root - d['x']) + abs(e.y_root - d['y']) < 8:
                return
            w = tk.Toplevel(self)
            w.overrideredirect(True)
            try:
                w.attributes('-topmost', True)
            except tk.TclError:
                pass
            tk.Label(w, text=(d['lab'] or '')[:40], bg='#123d22',
                     fg=LCD_CURSOR, font=F_LCD_S, padx=6, pady=2).pack()
            d['win'] = w
        d['win'].geometry('+%d+%d' % (e.x_root + 12, e.y_root + 8))
        self.app.hilite_blocks(d['kind'], e.x_root, e.y_root,
                               len(d['raw']) if d['multi'] else 1)

    def _release(self, e):
        d, self._drag = self._drag, None
        if d and d.get('multi') and d['win'] is None:
            lb = d['lb']                # a plain click inside a selection
            lb.selection_clear(0, 'end')
            lb.selection_set(d['n'])
            lb.activate(d['n'])
            self.picked(d['kind'])
            return
        if not d or d['win'] is None:
            return
        d['win'].destroy()
        self.app.hilite_blocks(None, 0, 0)
        self.app.drop_item(d['kind'], d['raw'], e.x_root, e.y_root)


class InspectorPanel(tk.Frame):
    """Bottom panel: the selected pad, its INST's velocity curve and block
    layout, and the kit's effects side by side, all at once (no EDIT/EXIT
    paging). The sections are the LCD pages themselves, so editing works the
    same. Scrolls sideways (and down) when the window is small."""

    SECTIONS = (('PAD', 'PadEditPage'), ('VELOCITY', 'VelocityPage'),
                ('LAYOUT', 'BlockLayoutPage'))

    def __init__(self, app):
        super().__init__(app.right, bg=PANEL_BG, height=INSP_H)
        self.app = app
        self.pages = []
        self.head = tk.Label(self, text='', bg=PANEL_BG, fg=LCD_FG,
                             font=F_LCD_B, anchor='w', justify='left')
        self.head.pack(fill='x', padx=8, pady=(4, 0))
        wrap = tk.Frame(self, bg=PANEL_BG)
        wrap.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(wrap, bg=PANEL_BG, highlightthickness=0,
                                height=40)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        sy = AutoScrollbar(wrap, self.canvas, command=self.canvas.yview,
                           width=10)
        sx = AutoScrollbar(wrap, self.canvas, command=self.canvas.xview,
                           width=10, orient='horizontal')
        self.canvas.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)
        _wheel_scroll(self.canvas)
        self.inner = tk.Frame(self.canvas, bg=PANEL_BG)
        self.canvas.create_window(0, 0, window=self.inner, anchor='nw')
        self.inner.bind('<Configure>', lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox('all')))

    def rebuild(self):
        app = self.app
        for w in self.inner.winfo_children():
            w.destroy()
        self.pages = []
        if app.bank is None or not app.bank.is_loaded('kit'):
            self.head.configure(text='')
            return
        num = app.pad_inst_number(app.pad_idx)
        self.head.configure(text='U%03d %s  ·  %s  ·  %s' % (
            app.kit_idx + 1, F.read_name(app.bank.buf['kit'], 'kit',
                                         app.kit_idx),
            PAD_LONG[app.pad_idx], app.bank.inst_label(num)))
        user = Bank.inst_kind(num) == 'user' and \
            app.inst_idx == num - F.INST_USER_BASE
        for title, cls_name in self.SECTIONS:
            cls = globals()[cls_name]
            if cls_name != 'PadEditPage' and not user:
                continue
            page = cls(app)
            box = tk.Frame(self.inner, bg=LCD_BG, highlightthickness=1,
                           highlightbackground='#2a2d33', width=INSP_W)
            box.pack(side='left', anchor='n', padx=4, pady=4)
            hdr = tk.Frame(box, bg=LCD_BG, height=24, width=INSP_W - 8)
            hdr.pack(fill='x')
            hdr.pack_propagate(False)
            tk.Label(hdr, text=title, bg=LCD_BG, fg=LCD_CYAN,
                     font=F_LCD_B).pack(side='left', padx=6)
            if cls_name != 'PadEditPage':
                page.header_extra(hdr)
            body = tk.Frame(box, bg=LCD_BG)
            body.pack(fill='x')
            page.render(body)
            if page.plist is not None and cls_name == 'PadEditPage':
                page.plist.configure(height=8 * ParamList.ROW_H)
            self.pages.append(page)
        if not user:
            msg = {'off': 'This pad has no INST. Drag one here from the '
                          'library.',
                   'preset': 'Preset INSTs live inside the MPS-10 and '
                             'cannot be edited.',
                   'expansion': 'Expansion INSTs are not part of the bank.'}\
                .get(Bank.inst_kind(num), '')
            tk.Label(self.inner, text=msg, bg=PANEL_BG, fg=LCD_DIM,
                     font=F_LCD_S, wraplength=260,
                     justify='left').pack(side='left', anchor='n', padx=10,
                                          pady=10)
        self._fx_summary()

    def _fx_summary(self):
        app = self.app
        kb = app.bank.buf['kit']
        o = F.record_offset('kit', app.kit_idx)
        box = tk.Frame(self.inner, bg=LCD_BG, highlightthickness=1,
                       highlightbackground='#2a2d33')
        box.pack(side='left', anchor='n', padx=4, pady=4)
        tk.Label(box, text='EFFECTS', bg=LCD_BG, fg=LCD_CYAN,
                 font=F_LCD_B).pack(anchor='w', padx=6)
        assign = dict(F.EQ_DEST).get(kb[o + 640 + 16 * app.pad_idx + 8], '?')
        lines = ['This pad goes to: %s' % assign]
        for tag, eb in (('IFX1', 260), ('IFX2', 336), ('MFX', 412)):
            on = kb[o + eb]
            lines.append('%-5s %s%s' % (tag, fx_name(kb[o + eb + 3]),
                                        '' if on else '  (off)'))
        tk.Label(box, text='\n'.join(lines), bg=LCD_BG, fg=LCD_FG,
                 font=F_LCD_S, justify='left').pack(anchor='w', padx=8)
        link = tk.Label(box, text='Edit effects on the LCD (IFX / MFX pages)',
                        bg=LCD_BG, fg=LCD_CYAN, font=F_LCD_S, cursor='hand2')
        link.pack(anchor='w', padx=8, pady=(2, 6))
        link.bind('<Button-1>', lambda e: (setattr(app, 'mode', 'kit'),
                                           app.goto_page(7)))

    def refresh(self):
        for p in self.pages:
            try:
                p.refresh()
            except tk.TclError:
                pass


# ------------------------------------------------------------ App ----------
# ---- table views, waveform editor, compare, rename ----------------------------
def _style_tables(root):
    st = ttk.Style(root)
    st.configure('Lcd.Treeview', background=LCD_BG, foreground=LCD_FG,
                 fieldbackground=LCD_BG, rowheight=21, font=F_LCD_S,
                 borderwidth=0)
    st.configure('Lcd.Treeview.Heading', background='#1d2026',
                 foreground=LCD_CYAN, font=F_LCD_S + ('bold',))
    st.map('Lcd.Treeview', background=[('selected', '#123d22')],
           foreground=[('selected', LCD_CURSOR)])


def _num(text):
    try:
        return 0, float(str(text).lstrip('+').split()[0])
    except (ValueError, IndexError):
        return 1, str(text).lower()


class DataTable(tk.Frame):
    """One sortable, filterable table with multi-select, inline edit and a
    right-click menu. *spec* (a TableSpec) supplies rows and actions."""

    def __init__(self, parent, app, spec):
        super().__init__(parent, bg=PANEL_BG)
        self.app, self.spec = app, spec
        spec.table = self
        bar = tk.Frame(self, bg=PANEL_BG)
        bar.pack(fill='x', padx=6, pady=(6, 2))
        tk.Label(bar, text='Filter', bg=PANEL_BG, fg=LCD_FG,
                 font=F_LCD_S).pack(side='left')
        self.filter = tk.StringVar()
        ent = tk.Entry(bar, textvariable=self.filter, bg=LCD_BG, fg=LCD_FG,
                       insertbackground=LCD_FG, relief='flat', width=34,
                       font=F_LCD_S)
        ent.pack(side='left', padx=4)
        self.filter.trace_add('write', lambda *a: self.refresh())
        self.flags = {}
        for key, text in spec.toggles:
            v = tk.BooleanVar(value=False)
            tk.Checkbutton(bar, text=text, variable=v, bg=PANEL_BG,
                           fg=LCD_FG, selectcolor=LCD_BG,
                           activebackground=PANEL_BG, font=F_LCD_S,
                           command=self.refresh).pack(side='left', padx=4)
            self.flags[key] = v
        self.count = tk.Label(bar, text='', bg=PANEL_BG, fg=LCD_DIM,
                              font=F_LCD_S)
        self.count.pack(side='right')
        tk.Label(self, text=spec.hint, bg=PANEL_BG, fg='#6a7080',
                 font=(FONT, 8), anchor='w').pack(fill='x', padx=8)
        box = tk.Frame(self, bg=PANEL_BG)
        box.pack(fill='both', expand=True, padx=6, pady=4)
        cols = [c[0] for c in spec.columns]
        self.tree = tv = ttk.Treeview(box, columns=cols, show='headings',
                                      selectmode='extended',
                                      style='Lcd.Treeview')
        for key, label, w in spec.columns:
            tv.heading(key, text=label,
                       command=lambda k=key: self.sort_by(k))
            tv.column(key, width=w, stretch=key == spec.stretch,
                      anchor='w' if key in spec.left else 'center')
        tv.tag_configure('diff', foreground='#ffd27a')
        tv.tag_configure('dim', foreground=LCD_DIM)
        tv.pack(side='left', fill='both', expand=True)
        sy = AutoScrollbar(box, tv, command=tv.yview, width=10)
        tv.configure(yscrollcommand=sy.set)
        tv.bind('<Double-Button-1>', self._double)
        tv.bind('<Return>', lambda e: (self.spec.open(self.selected()),
                                       'break')[1])
        for seq in RIGHT_CLICK:
            tv.bind(seq, self._menu)
        self._sort = (None, False)
        self.rows = {}
        self.refresh()

    # -- data
    def refresh(self):
        tv = self.tree
        if not tv.winfo_exists():
            return
        keep = set(tv.selection())
        top = tv.yview()[0]
        tv.delete(*tv.get_children())
        flags = {k: v.get() for k, v in self.flags.items()}
        rows = [r for r in self.spec.rows(flags)
                if F2.match(dict(zip([c[1] for c in self.spec.columns],
                                     r['values'])), self.filter.get())]
        key, rev = self._sort
        if key is not None:
            i = [c[0] for c in self.spec.columns].index(key)
            rows.sort(key=lambda r: _num(r['values'][i]), reverse=rev)
        self.rows = {}
        for r in rows:
            iid = str(r['id'])
            self.rows[iid] = r
            tv.insert('', 'end', iid=iid, values=r['values'],
                      tags=r.get('tags', ()))
        sel = [i for i in keep if tv.exists(i)]
        if sel:
            tv.selection_set(sel)
        tv.yview_moveto(top)
        total = self.spec.total()
        self.count.configure(text='%d shown%s' % (
            len(rows), '' if total is None else ' of %d' % total))

    def sort_by(self, key):
        k, rev = self._sort
        self._sort = (key, not rev if k == key else False)
        self.refresh()

    def selected(self):
        return [self.rows[i]['id'] for i in self.tree.selection()
                if i in self.rows]

    # -- editing
    def _double(self, e):
        tv = self.tree
        iid = tv.identify_row(e.y)
        col = tv.identify_column(e.x)
        if not iid:
            return
        key = self.spec.columns[int(col[1:]) - 1][0]
        ids = self.selected() if iid in tv.selection() else \
            [self.rows[iid]['id']]
        if key in self.spec.editable:
            self.edit(key, ids, iid)
        else:
            self.spec.open(ids)
        return 'break'

    def edit(self, key, ids, iid=None):
        """Ask for a new value of column *key* and set it on every id."""
        spec = self.spec
        choices = spec.choices(key)
        if choices is not None:
            cur = spec.raw(ids[0], key)
            return Chooser(self.app, '%s for %d item%s' % (
                spec.label(key), len(ids), '' if len(ids) == 1 else 's'),
                choices, cur, lambda v: self.apply(key, ids, v))
        tv = self.tree
        if iid is None and ids:
            iid = str(ids[0])
        if iid and tv.exists(iid):
            ci = [c[0] for c in spec.columns].index(key) + 1
            tv.see(iid)
            tv.update_idletasks()
            bb = tv.bbox(iid, '#%d' % ci)
            if bb:
                x, y, w, h = bb
                var = tk.StringVar(value=str(spec.text(ids[0], key)))
                ent = tk.Entry(tv, textvariable=var, bg='#15171c',
                               fg=LCD_CURSOR, insertbackground=LCD_CURSOR,
                               font=F_LCD_S, relief='flat')
                ent.place(x=x, y=y, width=max(w, 80), height=h)
                ent.focus_set()
                ent.select_range(0, 'end')
                self._ent = ent

                def done(save):
                    if not ent.winfo_exists():
                        return
                    txt = var.get()
                    ent.destroy()
                    if save:
                        try:
                            self.apply_text(key, ids, txt)
                        except ValueError as err:
                            self.app.flash(str(err))
                ent.bind('<Return>', lambda e: (done(True), 'break')[1])
                ent.bind('<Escape>', lambda e: (done(False), 'break')[1])
                ent.bind('<FocusOut>', lambda e: done(True))
                return ent
        v = simpledialog.askstring(spec.label(key), 'New value:',
                                   parent=self)
        if v is not None:
            self.apply_text(key, ids, v)

    def apply_text(self, key, ids, txt):
        self.apply(key, ids, self.spec.parse(key, txt))

    def apply(self, key, ids, raw):
        app = self.app
        app.label_next('Set %s of %d item%s' % (
            self.spec.label(key), len(ids), '' if len(ids) == 1 else 's'))
        for i in ids:
            self.spec.put(i, key, raw)
        app.after_param_change(None, rebuild=True)
        self.refresh()

    def defaults(self, key, ids):
        app = self.app
        app.label_next('Default %s' % self.spec.label(key))
        for i in ids:
            self.spec.put(i, key, self.spec.default(i, key))
        app.after_param_change(None, rebuild=True)
        self.refresh()

    def _menu(self, e):
        tv = self.tree
        iid = tv.identify_row(e.y)
        if iid and iid not in tv.selection():
            tv.selection_set(iid)
        ids = self.selected()
        if not ids:
            return 'break'
        spec = self.spec
        m = tk.Menu(self, tearoff=0)
        n = len(ids)
        word = '%d %s' % (n, spec.noun if n == 1 else spec.noun + 's')
        m.add_command(label='Open in the editor',
                      command=lambda: spec.open(ids))
        if spec.editable:
            em = tk.Menu(m, tearoff=0)
            dm = tk.Menu(m, tearoff=0)
            for key in spec.editable:
                em.add_command(label=spec.label(key) + '...',
                               command=lambda k=key: self.edit(k, ids))
                if spec.has_default(key):
                    dm.add_command(label='%s (%s)' % (
                        spec.label(key), spec.fmt_default(ids[0], key)),
                        command=lambda k=key: self.defaults(k, ids))
            m.add_cascade(label='Edit %s' % word, menu=em)
            m.add_cascade(label='Set to default', menu=dm)
        for item in spec.actions(ids):
            if item is None:
                m.add_separator()
            elif isinstance(item[1], list):
                sm = tk.Menu(m, tearoff=0)
                for lab, fn in item[1]:
                    sm.add_command(label=lab, command=fn)
                m.add_cascade(label=item[0], menu=sm)
            else:
                m.add_command(label=item[0], command=item[1])
        self._ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'


class TableSpec(object):
    """Rows, columns and actions for one DataTable. Subclasses bind columns
    to record fields (mps10_fields.Field)."""
    kind = None           # bank buffer
    noun = 'item'
    columns = []
    left = ('name',)
    stretch = 'name'
    toggles = []
    hint = ''

    def __init__(self, app):
        self.app = app
        self.fields = {}
        self.table = None

    @property
    def bank(self):
        return self.app.bank

    @property
    def editable(self):
        return list(self.fields)

    def label(self, key):
        return dict((c[0], c[1]) for c in self.columns).get(key, key)

    def rec(self, i):
        return F.record_offset(self.kind, i)

    def raw(self, i, key):
        return self.fields[key].get(self.bank.buf[self.kind], self.rec(i))

    def text(self, i, key):
        return self.fields[key].fmt(self.raw(i, key))

    def parse(self, key, txt):
        return self.fields[key].parse(txt)

    def put(self, i, key, raw):
        self.fields[key].set(self.bank.buf[self.kind], self.rec(i), raw)
        self.bank.mark_dirty(self.kind)

    def choices(self, key):
        f = self.fields.get(key)
        return list(f.opts) if f is not None and f.opts else None

    def has_default(self, key):
        return key in self.fields

    def default(self, i, key):
        f = self.fields[key]
        return f.get(F2.default_record(self.kind, i), 0)

    def fmt_default(self, i, key):
        return self.fields[key].fmt(self.default(i, key))

    def total(self):
        return None

    def actions(self, ids):
        return []

    def open(self, ids):
        pass


class KitSpec(TableSpec):
    kind, noun = 'kit', 'kit'
    columns = [('num', '#', 46), ('name', 'Name', 160), ('level', 'Level', 50),
               ('bpmpad', 'BPM Pad', 76), ('used', 'Pads', 44),
               ('insts', 'INSTs on the pads', 420)]
    left = ('name', 'insts')
    stretch = 'insts'
    toggles = [('used', 'Hide Init Kits')]
    hint = ('Double-click Name / Level / BPM Pad to edit (all picked rows). '
            'Filter: words, level<80, name:tom. Right-click for more.')

    def __init__(self, app):
        TableSpec.__init__(self, app)
        self.fields = {f.key: f for f in F2.KIT}

    def total(self):
        return F.KIT_COUNT

    def rows(self, flags):
        b = self.bank
        buf = b.buf['kit']
        out = []
        for k in range(F.KIT_COUNT):
            if not F.is_valid(buf, 'kit', k):
                continue
            o = self.rec(k)
            nums = [F.get_field(buf, o + 640 + 16 * p, 'u16')
                    for p in range(15)]
            used = [n for n in nums if n]
            name = F.read_name(buf, 'kit', k)
            if flags.get('used') and not used and \
                    name.strip().lower() == 'init kit':
                continue
            out.append({'id': k, 'values': (
                'U%03d' % (k + 1), name, buf[o + 24],
                self.fields['bpmpad'].fmt(buf[o + 25]), len(used),
                ', '.join(b.inst_label(n) for n in used))})
        return out

    def open(self, ids):
        app = self.app
        app.mode = 'kit'
        app.page_idx['kit'] = 0
        app.set_kit(ids[0])

    def actions(self, ids):
        app = self.app
        acts = [None,
                ('Rename %d...' % len(ids), lambda: RenameDialog(
                    app, 'kit', ids, self.table.refresh)),
                ('Copy kit', lambda: (app.library.lists['kit'].show(ids[0]),
                                      setattr(app, 'focus_area', 'lib:kit'),
                                      app.copy())),
                ('Paste kit over these', lambda: [app.paste_kit(
                    app.clip, k) for k in ids] if app.clip and
                    app.clip['kind'] == 'kit' else app.flash(
                        'Copy a kit first.'))]
        if len(ids) == 2:
            acts.append(('Compare these two kits', lambda: CompareWindow(
                app, 'kit', ids[0], ids[1])))
        else:
            acts.append(('Compare with...', lambda: CompareWindow(
                app, 'kit', ids[0], None)))
        acts += [None,
                 ('Save layout as a kit template...',
                  lambda: app.save_kit_template(ids[0])),
                 ('Arrange by kit template', [
                     (n, lambda n=n: [app.arrange_kit(k, n) for k in ids])
                     for n in sorted(app.templates)] or
                  [('(no templates yet)', lambda: None)]),
                 None,
                 ('Delete (reset to Init Kit)...',
                  lambda: [app.delete_item('kit', k) for k in ids])]
        return acts


class InstSpec(TableSpec):
    kind, noun = 'instrument', 'INST'
    columns = [('num', '#', 54), ('name', 'Name', 180),
               ('level', 'Level', 48), ('transpose', 'Transp.', 56),
               ('osc2', 'OSC2', 44), ('category', 'Category', 90),
               ('layers', 'Layers', 50), ('blocks', 'Blocks', 50),
               ('pads', 'On pads', 56), ('samples', 'Samples', 300)]
    left = ('name', 'samples', 'category')
    stretch = 'samples'
    toggles = [('unused', 'Unused only'), ('kit', 'In this kit')]
    hint = ('Double-click Name / Level / Transp. / OSC2 / Category to edit '
            '(all picked rows). Filter: words, pads=0, level<90, '
            'name:snare. Right-click for more.')

    def __init__(self, app):
        TableSpec.__init__(self, app)
        self.fields = {f.key: f for f in F2.INST}
        self.fields['category'] = F2.Field('category', 'Category', 28)

    def choices(self, key):
        if key == 'category':
            return self.app.category_choices('instcategory')
        return TableSpec.choices(self, key)

    def text(self, i, key):
        if key == 'category':
            return self.bank.category_name('instcategory', self.raw(i, key))
        return TableSpec.text(self, i, key)

    def total(self):
        return len(self.bank.valid_indices('instrument'))

    def rows(self, flags):
        b, app = self.bank, self.app
        buf = b.buf['instrument']
        u = app.usage()
        here = set()
        if flags.get('kit'):
            o = F.record_offset('kit', app.kit_idx) + 640
            here = {F.get_field(b.buf['kit'], o + 16 * p, 'u16')
                    for p in range(15)}
        out = []
        for i in b.valid_indices('instrument'):
            num = F.INST_USER_BASE + i
            users = u.inst_users.get(num, []) if u else []
            if flags.get('unused') and users:
                continue
            if flags.get('kit') and num not in here:
                continue
            o = self.rec(i)
            rows = app.layout_rows(i, F.OSC1_BASE)
            on = app.on_layers(rows)
            sams = []
            for r in rows[:on]:
                for c in r['cells']:
                    lab = b.sample_label(c[3]) if c[3] else ''
                    if lab and lab not in sams:
                        sams.append(lab)
            out.append({'id': i, 'values': (
                'U%04d' % i, F.read_name(buf, 'instrument', i), buf[o + 24],
                fmt_signed(F.get_field(buf, o + 25, 's8')),
                'On' if buf[o + 27] else 'Off',
                b.category_name('instcategory', buf[o + 28]), on,
                sum(len(r['cells']) for r in rows[:on]), len(users),
                ', '.join(sams)), 'tags': () if users else ('dim',)})
        return out

    def open(self, ids):
        app = self.app
        app.set_inst(ids[0])
        app.mode = 'inst'
        app.page_idx['inst'] = 0
        app.render_lcd()

    def actions(self, ids):
        app = self.app
        acts = [('Play', lambda: app.play_inst(ids[0])), None,
                ('Rename %d...' % len(ids), lambda: RenameDialog(
                    app, 'instrument', ids, self.table.refresh)),
                ('Duplicate', lambda: [app.duplicate_inst(
                    {'kind': 'inst', 'idx': i}) for i in ids])]
        if len(ids) == 2:
            acts.append(('Compare these two INSTs', lambda: CompareWindow(
                app, 'instrument', ids[0], ids[1])))
        else:
            acts.append(('Compare with...', lambda: CompareWindow(
                app, 'instrument', ids[0], None)))
        acts += [None,
                 ('Level-match layers and round robins',
                  lambda: [app.match_levels(i) for i in ids]),
                 ('Humanize round robins...',
                  lambda: app.ask_humanize(ids)),
                 ('Velocity curve', [
                     (p[0], lambda p=p: app.apply_vel_preset(ids, p))
                     for p in F2.VEL_PRESETS]),
                 None,
                 ('Delete...', lambda: [app.delete_item('inst', i)
                                        for i in sorted(ids, reverse=True)])]
        return acts


class SampleSpec(TableSpec):
    kind, noun = 'sample', 'sample'
    columns = [('num', '#', 50), ('name', 'Name', 210), ('secs', 'Seconds', 60),
               ('start', 'Start', 70), ('end', 'End', 70), ('loop', 'Loop Pt', 70),
               ('looped', 'Loop', 64), ('bpm', 'BPM', 56),
               ('users', 'Used by', 56), ('wav', 'WAV file', 110)]
    left = ('name', 'wav')
    toggles = [('unused', 'Unused only'), ('kit', 'In this kit')]
    hint = ('Double-click Name / Start / Loop Pt / Loop / BPM to edit (all '
            'picked rows). Filter: words, users=0, secs>2. Right-click: '
            'waveform editor, normalize, fades, rename...')

    def __init__(self, app):
        TableSpec.__init__(self, app)
        self.fields = {f.key: f for f in F2.SAMPLE if f.key not in
                       ('end', 'measure')}

    def total(self):
        return len(self.bank.valid_indices('sample'))

    def rows(self, flags):
        b, app = self.bank, self.app
        buf = b.buf['sample']
        u = app.usage()
        here = None
        if flags.get('kit') and u is not None:
            o = F.record_offset('kit', app.kit_idx) + 640
            nums = {F.get_field(b.buf['kit'], o + 16 * p, 'u16')
                    for p in range(15)}
            here = {s for s, us in u.sample_users.items()
                    if any(F.INST_USER_BASE + x[0] in nums for x in us)}
        out = []
        for si in b.valid_indices('sample'):
            users = u.sample_users.get(si, []) if u else []
            if flags.get('unused') and users:
                continue
            if here is not None and si not in here:
                continue
            o = self.rec(si)
            end = F.get_field(buf, o + 28, 'u32')
            out.append({'id': si, 'values': (
                '%04d' % si, F.read_name(buf, 'sample', si),
                '%.2f' % ((end + 1) / 48000.0),
                F.get_field(buf, o + 24, 'u32'), end,
                F.get_field(buf, o + 32, 'u32'),
                'Loop' if buf[o + 36] else 'OneShot',
                '%.2f' % (F.get_field(buf, o + 40, 'u16') / 100.0),
                len({x[0] for x in users}), b.wav_for_sample(si) or '-'),
                'tags': () if users else ('dim',)})
        return out

    def open(self, ids):
        app = self.app
        app.sample_idx = ids[0]
        app.mode = 'sample'
        app.page_idx['sample'] = 1
        app.render_lcd()

    def actions(self, ids):
        app = self.app
        return [('Play', lambda: app.play_sample(ids[0])),
                ('Waveform editor...', lambda: WaveEditor(app, ids[0])),
                None,
                ('Normalize %d' % len(ids),
                 lambda: app.wav_edit(ids, 'normalize')),
                ('Fade in (5 ms)', lambda: app.wav_edit(ids, 'fade_in', 5)),
                ('Fade out (30 ms)', lambda: app.wav_edit(ids, 'fade_out',
                                                          30)),
                None,
                ('Rename %d...' % len(ids), lambda: RenameDialog(
                    app, 'sample', ids, self.table.refresh)),
                ('Delete...', lambda: app.delete_samples(ids))]


class PadSpec(TableSpec):
    """Kit overview: the 15 pads of the current kit, one row each."""
    kind, noun = 'kit', 'pad'
    columns = [('pad', 'Pad', 60)] + [(f.key, f.label, f.width)
                                      for f in F2.PAD]
    left = ('inst',)
    stretch = 'inst'
    hint = ('The current kit. Double-click any cell to edit it (all picked '
            'pads). Right-click: on/off, copy / paste pads, defaults.')

    def __init__(self, app):
        TableSpec.__init__(self, app)
        self.fields = {f.key: f for f in F2.PAD}

    def rec(self, p):
        return F2.pad_offset(self.app.kit_idx, p)

    def text(self, p, key):
        if key == 'inst':
            return self.bank.inst_label(self.raw(p, key))
        if key == 'pan':
            return fmt_pan(self.raw(p, key))
        return TableSpec.text(self, p, key)

    def choices(self, key):
        if key == 'inst':
            return self.app.inst_choices()
        return TableSpec.choices(self, key)

    def default(self, p, key):
        f = self.fields[key]
        return f.get(F2.default_record('kit', 0), 640 + 16 * p)

    def rows(self, flags):
        return [{'id': p, 'values': [PAD_LONG[p]] + [
            self.text(p, f.key) for f in F2.PAD],
            'tags': () if self.raw(p, 'inst') else ('dim',)}
            for p in range(15)]

    def open(self, ids):
        self.app.edit_pad(ids[0])

    def actions(self, ids):
        app = self.app

        def pads(fn):
            def run():
                app.sel_pads = set(ids) if len(ids) > 1 else set()
                app.pad_idx = ids[0]
                app.focus_area = 'pad'
                fn()
                self.table.refresh()
            return run
        return [None,
                ('Turn OFF', lambda: ([app.set_pad_inst(p, 0) for p in ids],
                                      self.table.refresh())),
                ('Turn ON', lambda: ([app.toggle_pad(p) for p in ids
                                      if not app.pad_inst_number(p)],
                                     self.table.refresh())),
                ('Copy', pads(app.copy)), ('Paste', pads(app.paste))]


class TablesWindow(tk.Toplevel):
    """Kits, INSTs, samples and the current kit's pads as tables."""

    TABS = (('Kits', KitSpec), ('INSTs', InstSpec), ('Samples', SampleSpec),
            ('Pads (this kit)', PadSpec))

    def __init__(self, app, tab=0):
        super().__init__(app)
        self.app = app
        self.title('Tables: kits, INSTs, samples, pads')
        self.configure(bg=PANEL_BG)
        self.geometry('1180x640+%d+%d' % (app.winfo_rootx() + 40,
                                          app.winfo_rooty() + 40))
        _style_tables(self)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill='both', expand=True)
        self.tables = []
        for name, cls in self.TABS:
            t = DataTable(self.nb, app, cls(app))
            self.nb.add(t, text=name)
            self.tables.append(t)
        self.nb.select(tab)
        self.nb.bind('<<NotebookTabChanged>>', lambda e: self.refresh())
        self.bind('<Escape>', lambda e: self.destroy())

    def current(self):
        return self.tables[self.nb.index(self.nb.select())]

    def refresh(self):
        if self.winfo_exists():
            self.current().refresh()


class RenameDialog(_Dialog):
    """Rename several kits, INSTs or samples at once, with a preview."""

    def __init__(self, app, kind, ids, done=None):
        super().__init__(app, 'Rename %d' % len(ids), w=620, h=480)
        self.kind, self.ids, self.done = kind, list(ids), done
        buf = app.bank.buf[kind]
        self.names = [F.read_name(buf, kind, i) for i in self.ids]
        form = tk.Frame(self, bg=PANEL_BG)
        form.pack(fill='x', padx=10, pady=8)
        self.v = {}
        for r, (key, lab) in enumerate((('find', 'Find'),
                                        ('replace', 'Replace with'),
                                        ('prefix', 'Add before'),
                                        ('suffix', 'Add after'))):
            tk.Label(form, text=lab, bg=PANEL_BG, fg=LCD_FG,
                     font=F_LCD_S).grid(row=r, column=0, sticky='w')
            v = tk.StringVar()
            tk.Entry(form, textvariable=v, width=30, font=F_LCD_S).grid(
                row=r, column=1, sticky='w', padx=6, pady=2)
            v.trace_add('write', lambda *a: self.preview())
            self.v[key] = v
        self.regex = tk.BooleanVar(value=False)
        tk.Checkbutton(form, text='Find is a regular expression',
                       variable=self.regex, bg=PANEL_BG, fg=LCD_FG,
                       selectcolor=LCD_BG, command=self.preview).grid(
                           row=0, column=2, sticky='w')
        self.case = tk.StringVar(value='')
        cf = tk.Frame(form, bg=PANEL_BG)
        cf.grid(row=1, column=2, rowspan=3, sticky='nw')
        for val, lab in (('', 'Keep case'), ('upper', 'UPPER'),
                         ('title', 'Title Case'), ('lower', 'lower')):
            tk.Radiobutton(cf, text=lab, value=val, variable=self.case,
                           bg=PANEL_BG, fg=LCD_FG, selectcolor=LCD_BG,
                           command=self.preview).pack(anchor='w')
        self.list = tk.Text(self, height=14, bg=LCD_BG, fg=LCD_FG,
                            font=(FONT, 10), relief='flat')
        self.list.pack(fill='both', expand=True, padx=10)
        self.list.tag_configure('new', foreground=LCD_CURSOR)
        btns = tk.Frame(self, bg=PANEL_BG)
        btns.pack(fill='x', padx=10, pady=8)
        tk.Button(btns, text='Rename', command=self.run).pack(side='right')
        tk.Button(btns, text='Cancel', command=self.destroy).pack(
            side='right', padx=6)
        self.preview()

    def new_names(self):
        g = {k: v.get() for k, v in self.v.items()}
        out = []
        for n in self.names:
            try:
                out.append(F2.rename(n, g['find'], g['replace'],
                                     self.regex.get(), g['prefix'],
                                     g['suffix'], self.case.get()))
            except Exception:
                out.append(n)
        return out

    def preview(self):
        t = self.list
        t.configure(state='normal')
        t.delete('1.0', 'end')
        for old, new in zip(self.names, self.new_names()):
            t.insert('end', '%-24s  ->  ' % old)
            t.insert('end', new + '\n', 'new' if new != old else '')
        t.configure(state='disabled')

    def run(self):
        app = self.app
        buf = app.bank.buf[self.kind]
        app.label_next('Rename %d' % len(self.ids))
        for i, new in zip(self.ids, self.new_names()):
            if new:
                F.set_field(buf, F.record_offset(self.kind, i), 'name', new,
                            24)
        app.bank.mark_dirty(self.kind)
        self.destroy()
        app.after_param_change(None, rebuild=True)
        if self.done:
            self.done()


class CompareWindow(tk.Toplevel):
    """A/B compare of two kits or two INSTs, field by field."""

    def __init__(self, app, kind, a, b):
        super().__init__(app)
        self.app, self.kind = app, kind
        self.title('Compare %ss' % ('kit' if kind == 'kit' else 'INST'))
        self.configure(bg=PANEL_BG)
        self.geometry('760x620+%d+%d' % (app.winfo_rootx() + 80,
                                         app.winfo_rooty() + 60))
        _style_tables(self)
        bar = tk.Frame(self, bg=PANEL_BG)
        bar.pack(fill='x', padx=8, pady=6)
        self.items = self._items()
        self.sel = {}
        for side, val in (('A', a), ('B', b)):
            tk.Label(bar, text=side, bg=PANEL_BG, fg=LCD_CYAN,
                     font=F_LCD_B).pack(side='left', padx=(8, 2))
            cb = ttk.Combobox(bar, values=[l for _r, l in self.items],
                              width=28, state='readonly')
            raws = [r for r, _l in self.items]
            if val in raws:
                cb.current(raws.index(val))
            elif side == 'B' and len(raws) > 1:
                cb.current(1 if raws[0] == a else 0)
            cb.bind('<<ComboboxSelected>>', lambda e: self.fill())
            cb.pack(side='left')
            self.sel[side] = cb
        self.only = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text='Only differences', variable=self.only,
                       bg=PANEL_BG, fg=LCD_FG, selectcolor=LCD_BG,
                       command=self.fill).pack(side='left', padx=10)
        self.count = tk.Label(bar, text='', bg=PANEL_BG, fg='#ffd27a',
                              font=F_LCD_S)
        self.count.pack(side='right')
        box = tk.Frame(self, bg=PANEL_BG)
        box.pack(fill='both', expand=True, padx=8)
        tv = ttk.Treeview(box, columns=('f', 'a', 'b'), show='headings',
                          style='Lcd.Treeview', selectmode='extended')
        for k, lab, w in (('f', 'Field', 260), ('a', 'A', 220),
                          ('b', 'B', 220)):
            tv.heading(k, text=lab)
            tv.column(k, width=w, anchor='w')
        tv.tag_configure('diff', foreground='#ffd27a')
        tv.pack(side='left', fill='both', expand=True)
        sy = AutoScrollbar(box, tv, command=tv.yview, width=10)
        tv.configure(yscrollcommand=sy.set)
        self.tree = tv
        btns = tk.Frame(self, bg=PANEL_BG)
        btns.pack(fill='x', padx=8, pady=6)
        FlatButton(btns, 'Copy picked rows A → B',
                   lambda: self.copy_rows('A', 'B')).pack(side='left')
        FlatButton(btns, 'Copy picked rows B → A',
                   lambda: self.copy_rows('B', 'A')).pack(side='left', padx=6)
        self.fill()

    def _items(self):
        b = self.app.bank
        buf = b.buf[self.kind]
        if self.kind == 'kit':
            return [(k, 'U%03d %s' % (k + 1, F.read_name(buf, 'kit', k)))
                    for k in range(F.KIT_COUNT) if F.is_valid(buf, 'kit', k)]
        return [(i, 'U%04d %s' % (i, F.read_name(buf, 'instrument', i)))
                for i in b.valid_indices('instrument')]

    def pick(self, side):
        i = self.sel[side].current()
        return self.items[i][0] if i >= 0 else None

    def _fmt(self, f, v):
        b = self.app.bank
        if f.key.endswith('_inst') or f.key == 'inst':
            return b.inst_label(v)
        if '_s' in f.key and f.kind == 'u16':
            return b.sample_label(v) or '---'
        return f.fmt(v)

    def fill(self):
        a, bb = self.pick('A'), self.pick('B')
        tv = self.tree
        tv.delete(*tv.get_children())
        if a is None or bb is None:
            return
        buf = self.app.bank.buf[self.kind]
        rows = F2.compare(buf, F.record_offset(self.kind, a), buf,
                          F.record_offset(self.kind, bb),
                          F2.ALL_FIELDS[self.kind])
        n = 0
        self.fields = {}
        for f, va, vb, diff in rows:
            n += diff
            if self.only.get() and not diff:
                continue
            tv.insert('', 'end', iid=f.key, values=(
                f.label, self._fmt(f, va), self._fmt(f, vb)),
                tags=('diff',) if diff else ())
            self.fields[f.key] = f
        self.count.configure(text='%d field%s differ' % (
            n, '' if n == 1 else 's'))

    def copy_rows(self, src, dst):
        keys = self.tree.selection()
        s, d = self.pick(src), self.pick(dst)
        if not keys or s is None or d is None or s == d:
            return
        app = self.app
        buf = app.bank.buf[self.kind]
        app.label_next('Copy %d field%s %s → %s' % (
            len(keys), '' if len(keys) == 1 else 's', src, dst))
        for k in keys:
            f = self.fields[k]
            f.set(buf, F.record_offset(self.kind, d),
                  f.get(buf, F.record_offset(self.kind, s)))
        app.bank.mark_dirty(self.kind)
        app.after_param_change(None, rebuild=True)
        self.fill()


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
        for text, cmd in (('Zoom +', lambda: self.zoom(0.5)),
                          ('Zoom -', lambda: self.zoom(2.0)),
                          ('Fit', self.fit), ('Play', self.play),
                          ('Fade in...', lambda: self.fade('fade_in')),
                          ('Fade out...', lambda: self.fade('fade_out')),
                          ('Normalize', lambda: self.edit('normalize')),
                          ('Crop to S-E', self.crop)):
            FlatButton(bar, text, cmd, font=(FONT, 9, 'bold')).pack(
                side='left', padx=(0, 4))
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
        if self.path and os.path.exists(self.path):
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
        FlatButton(row, 'Refresh', self.scan, font=(FONT, 9, 'bold')).grid(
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
        for text, cmd in (('Send kit + INSTs now',
                           lambda: app.midi_push(force=True)),
                          ('Write INST to MPS-10...', app.midi_write_inst),
                          ('Write kit to MPS-10...', app.midi_write_kit),
                          ("Get MPS-10's kit", app.midi_get_kit)):
            FlatButton(row, text, cmd, font=(FONT, 9, 'bold')).pack(
                side='left', padx=(0, 6))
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


class App(tk.Tk):
    LCD_W, LCD_H = LCD_W, LCD_H
    LCD_BODY_H = LCD_H - 30 - 24 - 6

    def __init__(self, bank_path=None):
        super().__init__()
        self.title('MPS-10 Editor')
        self.configure(bg=BODY)
        self.minsize(640, 420)
        self._sized = False
        self.bank = None
        self.mode = 'kit'
        self.page_idx = {m: 0 for m in MODES}
        self.kit_idx, self.pad_idx, self.inst_idx = 0, 0, None
        self.osc, self.layer, self.block = 0, 0, 0
        self.sample_idx = None
        self.pad_clip = None
        self._pad_last = {}         # (kit, pad) -> INST it had before OFF
        self.sel_blocks = set()     # (layer, col) picked on LAYOUT / LIST
        self._layer_lists = []
        self.sel_pads = set()       # pads picked together (Shift-click)
        self.clip = None            # {'kind': ..., 'label': ..., ...}
        self.focus_area = 'pad'     # where Copy / Paste act: pad, blocks,
                                    # lib:kit, lib:inst, lib:sample
        self._pad_press = None
        self.tables_win = None
        self.conn_win = None
        self.midi = None            # MIDI.Connection when connected
        self.midi_info = {}
        self.midi_opts = {'follow_kit': True, 'live': True,
                          'follow_device': True, 'channel': 10}
        self.midi_opts.update(S.get('midi') or {})
        self._midi_job = self._midi_poll_job = None
        self._midi_sent = {}        # what the device has now: kit / pads
        self._midi_want_kit = False
        self._midi_bank_lsb = None
        self._midi_lost = None
        self.value_clip = None
        self.templates = dict(S.get('kit_templates') or {})
        self.template_name = S.get('kit_template') or ''
        self.page = None
        self._flash_job = None
        self.status_var = tk.StringVar(value='')
        self.prefs = dict(A.DEFAULTS)
        for k in A.DEFAULTS:
            v = S.get(k)
            if v is not None:
                self.prefs[k] = v
        self.player = A.Player()
        self.rr_counter = {}
        self._poll_job = None
        self._usage = None
        self._block_grids = []
        self.library = self.inspector = None
        self.layout = S.get('layout') if S.get('layout') in LAYOUTS else \
            'panel'
        self._set_layout_sizes()
        self.history = None
        self._next_label = None
        self._build_menu()
        self._build_toolbar()
        # status bar first, so it keeps its place when the window shrinks
        tk.Label(self, textvariable=self.status_var, anchor='w', bg='#0c0c0d',
                 fg='#b8b8be', font=(FONT, 10), padx=8).pack(fill='x',
                                                            side='bottom')
        # library | (unit over inspector); drag the dividers to resize
        self.main = tk.PanedWindow(self, orient='horizontal', bg='#000000',
                                   sashwidth=6, bd=0, sashrelief='flat')
        self.main.pack(fill='both', expand=True)
        self.right = tk.PanedWindow(self.main, orient='vertical',
                                    bg='#000000', sashwidth=6, bd=0,
                                    sashrelief='flat')
        self._build_unit()
        self._build_side_panels()
        self._bind_keys()
        path = bank_path or DEFAULT_BANK
        if path and os.path.isdir(path):
            self.load_bank(path)
        else:
            self.render_lcd()
            self.after(200, self._ask_for_bank)
        self.protocol('WM_DELETE_WINDOW', self._on_close)

    # ---- construction ------------------------------------------------
    def _build_toolbar(self):
        tb = tk.Frame(self, bg='#0c0c0d')
        tb.pack(fill='x', side='top')
        tk.Label(tb, text='KORG MPS-10  bank editor', bg='#0c0c0d',
                 fg='#e8e8ec', font=(FONT, 11, 'bold'), padx=10).pack(side='left')
        self.path_var = tk.StringVar(value='')
        tk.Label(tb, textvariable=self.path_var, bg='#0c0c0d', fg='#8a8a92',
                 font=(FONT, 10)).pack(side='left', padx=6)
        self.redo_btn = tk.Button(tb, text='Redo ↷', command=lambda:
                                  self.redo(), bg='#1b1c20', fg='#c8c8cc',
                                  activebackground='#2a2c32', relief='flat',
                                  font=(FONT, 9), padx=6, pady=0,
                                  highlightthickness=0, bd=0)
        self.undo_btn = tk.Button(tb, text='↶ Undo', command=lambda:
                                  self.undo(), bg='#1b1c20', fg='#c8c8cc',
                                  activebackground='#2a2c32', relief='flat',
                                  font=(FONT, 9), padx=6, pady=0,
                                  highlightthickness=0, bd=0)
        self.redo_btn.pack(side='right', padx=(2, 8), pady=4)
        self.undo_btn.pack(side='right', padx=2, pady=4)
        self.conn_btn = tk.Button(
            tb, text='○ MPS-10 not connected', command=lambda:
            self.open_connected(), bg='#1b1c20', fg='#8a8a92',
            activebackground='#2a2c32', relief='flat', font=(FONT, 9),
            padx=6, pady=0, highlightthickness=0, bd=0)
        self.conn_btn.pack(side='right', padx=(2, 8), pady=4)
        self.sound_var = tk.StringVar(value='')
        tk.Label(tb, textvariable=self.sound_var, bg='#0c0c0d', fg='#8a8a92',
                 font=(FONT, 10), padx=10).pack(side='right', pady=4)
        self._update_sound_label()

    def _build_menu(self):
        mod = 'Command' if sys.platform == 'darwin' else 'Control'
        acc = 'Cmd' if sys.platform == 'darwin' else 'Ctrl'
        mb = tk.Menu(self)
        fm = tk.Menu(mb, tearoff=0)
        fm.add_command(label='Open bank...', command=self.browse,
                       accelerator='%s+O' % acc)
        fm.add_command(label='Write (save to bank)', command=self.save,
                       accelerator='%s+S' % acc)
        fm.add_command(label='Save to USB flash drive...',
                       command=self.save_to_usb)
        fm.add_command(label='Save copy to folder...', command=self.save_copy)
        fm.add_command(label='Revert unsaved edits', command=self.revert)
        fm.add_command(label='Backup now', command=self.backup_now)
        fm.add_separator()
        fm.add_command(label='Import WAV...', command=self.import_wav)
        fm.add_command(label='New INST from WAVs...',
                       command=self.new_inst_from_wavs)
        fm.add_command(label='Import WAV folder (INSTs + kits)...',
                       command=self.import_folder)
        fm.add_command(label='Import drum preset (Ableton .adg)...',
                       command=self.import_preset)
        fm.add_separator()
        fm.add_command(label='Quit', command=self._on_close,
                       accelerator='%s+Q' % acc)
        mb.add_cascade(label='File', menu=fm)
        em = tk.Menu(mb, tearoff=0)
        em.add_command(label='Undo', command=self.undo,
                       accelerator='%s+Z' % acc)
        em.add_command(label='Redo', command=self.redo,
                       accelerator='%s+Shift+Z' % acc)
        em.add_separator()
        em.add_command(label='Copy', command=self.copy,
                       accelerator='%s+C' % acc)
        em.add_command(label='Paste', command=self.paste,
                       accelerator='%s+V' % acc)
        mb.add_cascade(label='Edit', menu=em)
        self.edit_menu = em

        sm = tk.Menu(mb, tearoff=0)
        self.v_audio = tk.BooleanVar(value=bool(self.prefs['audio_on']))
        sm.add_checkbutton(label='Play pads when clicked',
                           variable=self.v_audio,
                           command=lambda: self.set_pref(
                               'audio_on', self.v_audio.get()))
        vm = tk.Menu(sm, tearoff=0)
        self.v_vel = tk.StringVar(value=self._vel_key())
        vm.add_radiobutton(label='From where you click (bottom soft, top '
                           'loud)', variable=self.v_vel, value='position',
                           command=lambda: self.set_click_velocity('position'))
        vm.add_separator()
        for v in (127, 100, 80, 64, 40, 20):
            vm.add_radiobutton(label='Fixed %d' % v, variable=self.v_vel,
                               value=str(v),
                               command=lambda v=v: self.set_click_velocity(v))
        vm.add_command(label='Fixed, other value...',
                       command=self.ask_click_velocity)
        sm.add_cascade(label='Click velocity', menu=vm)
        self.v_padfix = tk.BooleanVar(
            value=bool(self.prefs['use_pad_fixed_velocity']))
        sm.add_checkbutton(label="Use the pad's Fixed Velocity when it is set",
                           variable=self.v_padfix,
                           command=lambda: self.set_pref(
                               'use_pad_fixed_velocity', self.v_padfix.get()))
        self.v_rr = tk.BooleanVar(value=bool(self.prefs['round_robin']))
        sm.add_checkbutton(label='Cycle round robins', variable=self.v_rr,
                           command=lambda: self.set_pref(
                               'round_robin', self.v_rr.get()))
        om = tk.Menu(sm, tearoff=0)
        self.v_vol = tk.IntVar(value=int(self.prefs['volume']))
        for v in (100, 80, 60, 40, 20):
            om.add_radiobutton(label='%d%%' % v, variable=self.v_vol, value=v,
                               command=lambda v=v: self.set_pref('volume', v))
        sm.add_cascade(label='Volume', menu=om)
        sm.add_separator()
        sm.add_command(label='Stop all sounds', command=self.stop_all,
                       accelerator='Space')
        sm.add_command(label='Audio player: %s' % self.player.describe(),
                       state='disabled')
        tm = tk.Menu(sm, tearoff=0)
        self.template_menu = tm
        self.v_template = tk.StringVar(value=self.template_name)
        self._fill_template_menu()
        sm.add_cascade(label='Kit template for imports', menu=tm)
        mb.add_cascade(label='Settings', menu=sm)
        vw = tk.Menu(mb, tearoff=0)
        self.v_lib = tk.BooleanVar(value=True)
        self.v_insp = tk.BooleanVar(value=True)
        vw.add_checkbutton(label='Library panel (samples, INSTs, kits, files)',
                           variable=self.v_lib,
                           command=lambda: self.toggle_panel('library'))
        vw.add_checkbutton(label='Inspector panel (pad, velocity, layout, FX)',
                           variable=self.v_insp,
                           command=lambda: self.toggle_panel('inspector'))
        vw.add_command(label='Tables: kits, INSTs, samples, pads...',
                       command=self.open_tables, accelerator='%s+T' % acc)
        vw.add_separator()
        self.v_layout = tk.StringVar(value=self.layout)
        vw.add_radiobutton(label='Layout: MPS-10 panel', value='panel',
                           variable=self.v_layout,
                           command=lambda: self.set_layout('panel'))
        vw.add_radiobutton(label='Layout: compact (pads on top, big screen)',
                           value='compact', variable=self.v_layout,
                           command=lambda: self.set_layout('compact'))
        mb.add_cascade(label='View', menu=vw)
        dm = tk.Menu(mb, tearoff=0)
        dm.add_command(label='Connected mode (MPS-10 over USB)...',
                       command=self.open_connected,
                       accelerator='%s+K' % acc)
        dm.add_separator()
        dm.add_command(label='Send this kit and its INSTs now',
                       command=lambda: self.midi_push(force=True))
        dm.add_command(label="Write this INST to the MPS-10's memory...",
                       command=self.midi_write_inst)
        dm.add_command(label="Write this kit to the MPS-10's memory...",
                       command=self.midi_write_kit)
        dm.add_command(label="Get the MPS-10's current kit",
                       command=self.midi_get_kit)
        dm.add_separator()
        dm.add_command(label='Disconnect', command=self.midi_disconnect)
        mb.add_cascade(label='Device', menu=dm)
        self.config(menu=mb)
        self.menubar = mb
        self.bind('<%s-o>' % mod, lambda e: self.browse())
        self.bind('<%s-q>' % mod, lambda e: self._on_close())
        if mod == 'Command':
            self.bind('<Command-s>', lambda e: self.save())
        for mod in ('Control', 'Command'):
            self.bind('<%s-t>' % mod, lambda e: self.open_tables())
            self.bind('<%s-k>' % mod, lambda e: self.open_connected())
            self.bind('<%s-c>' % mod, self._key_copy)
            self.bind('<%s-v>' % mod, self._key_paste)
            self.bind('<%s-z>' % mod, lambda e: self.undo())
            self.bind('<%s-Z>' % mod, lambda e: self.redo())
            self.bind('<%s-Shift-z>' % mod, lambda e: self.redo())
        self.bind('<Control-y>', lambda e: self.redo())

    def _build_side_panels(self):
        self.library = LibraryPanel(self)
        self.inspector = InspectorPanel(self)
        sw = self.winfo_screenwidth()
        lib = self.prefs.get('show_library')
        ins = self.prefs.get('show_inspector')
        if lib is None:
            lib = sw >= WIN_W + LIB_W
        if ins is None:
            ins = True
        self.v_lib.set(bool(lib))
        self.v_insp.set(bool(ins))
        self.layout_panels()

    def layout_panels(self):
        """Library on the left, the unit with the inspector below it. The
        dividers can be dragged; the window can be any size (the unit
        scrolls when it does not fit)."""
        for pw in (self.main, self.right):
            for w in pw.panes():
                pw.forget(w)
        if self.v_lib.get():
            self.main.add(self.library, width=LIB_W, minsize=200,
                          stretch='never')
        self.main.add(self.right, minsize=320, stretch='always')
        self.right.add(self.unit_box, height=self.unit_h, minsize=160,
                       stretch='always')
        if self.v_insp.get():
            self.right.add(self.inspector, height=INSP_H, minsize=120,
                           stretch='always')
        if not self._sized:
            self._sized = True
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w = WIN_W + 16 + (LIB_W + 6 if self.v_lib.get() else 0)
            h = 64 + self.unit_h + (INSP_H + 6 if self.v_insp.get() else 0)
            self.geometry('%dx%d' % (min(w, sw - 20), min(h, sh - 80)))

    def toggle_panel(self, which):
        var = self.v_lib if which == 'library' else self.v_insp
        self.set_pref('show_' + which, bool(var.get()))
        self.layout_panels()
        if which == 'inspector' and var.get():
            self.inspector.rebuild()

    # ---- undo / redo -------------------------------------------------------
    def label_next(self, label):
        """Name the step the next recorded change belongs to."""
        self._next_label = label

    def _view(self):
        return {'mode': self.mode, 'page_idx': dict(self.page_idx),
                'kit_idx': self.kit_idx, 'pad_idx': self.pad_idx,
                'inst_idx': self.inst_idx, 'sample_idx': self.sample_idx,
                'osc': self.osc}

    def commit(self, label=None, key=None, **kw):
        """Record whatever changed in the bank since the last step (no-op
        when nothing did). Every edit path ends up here."""
        self.midi_schedule()
        h = self.history
        if h is None or self.bank is None or h.applying:
            return None
        # an explicit label wins, then the one the action announced
        label = label or self._next_label or 'Edit'
        step = h.commit(label, key=key or label, view=self._view(), **kw)
        if step is not None:
            self._next_label = None
            self._usage = None
            self._update_undo_ui()
        return step

    def _update_undo_ui(self):
        h = self.history
        u = h.undo_label() if h else ''
        r = h.redo_label() if h else ''
        em = getattr(self, 'edit_menu', None)
        if em is not None:
            em.entryconfigure(0, label='Undo %s' % u if u else 'Undo',
                              state='normal' if u else 'disabled')
            em.entryconfigure(1, label='Redo %s' % r if r else 'Redo',
                              state='normal' if r else 'disabled')
        for btn, on in ((getattr(self, 'undo_btn', None), u),
                        (getattr(self, 'redo_btn', None), r)):
            if btn is not None:
                btn.configure(state='normal' if on else 'disabled')

    def _restore_view(self, v):
        if not v or self.bank is None:
            return
        self.mode = v['mode']
        self.page_idx.update(v['page_idx'])
        self.kit_idx, self.pad_idx = v['kit_idx'], v['pad_idx']
        self.osc = v['osc']
        insts = self.bank.valid_indices('instrument')
        ii = v['inst_idx']
        self.inst_idx = ii if ii in insts else (insts[0] if insts else None)
        si = v['sample_idx']
        sams = self.bank.valid_indices('sample')
        self.sample_idx = si if si in sams else (sams[0] if sams else None)
        self.layer = self.block = 0

    def _apply_history(self, forward):
        h = self.history
        if h is None:
            return None
        if forward:
            step = h.redo()
        else:
            self.commit()
            step = h.undo()
        if step is None:
            self.flash('Nothing to %s.' % ('redo' if forward else 'undo'))
            return None
        self._usage = None
        self._restore_view(step.view)
        if self.library is not None:
            self.library.last = None
        self.update_status()
        self.redraw_pads()
        self.render_lcd()
        self._update_undo_ui()
        self.flash('%s: %s%s' % ('Redo' if forward else 'Undo', step.label,
                                 ' (bank saved)' if step.saved else ''))
        return step

    def undo(self):
        return self._apply_history(False)

    def redo(self):
        return self._apply_history(True)

    # ---- deleting ----------------------------------------------------------
    def delete_item(self, kind, raw, ask=True):
        """Delete a kit (reset to Init Kit), user INST or user sample after
        saying what else changes. Returns True if something was deleted."""
        b = self.bank
        if b is None:
            return False
        self.commit()                    # earlier edits stay their own step
        if kind == 'kit':
            name = F.read_name(b.buf['kit'], 'kit', raw)
            msg = ('Reset kit U%03d "%s" to an empty Init Kit?\n\n'
                   'All its pads, effects and settings are cleared. The kit '
                   'slot itself stays (the MPS-10 always has 100 user '
                   'kits). Nothing is written until you press WRITE.'
                   % (raw + 1, name))
            if ask and not messagebox.askyesno('Delete kit', msg,
                                               parent=self):
                return False
            MD.delete_kit(b, raw)
            self.commit('Delete kit U%03d' % (raw + 1), merge=False)
            note = ('Kit U%03d reset to Init Kit (unsaved).' % (raw + 1))
        elif kind == 'inst':
            name = F.read_name(b.buf['instrument'], 'instrument', raw)
            pads = MD.pads_using_inst(b, F.INST_USER_BASE + raw)
            kits = sorted({k for k, _p in pads})
            msg = 'Delete INST U%04d "%s"?\n\n' % (raw, name)
            if pads:
                msg += ('%d pad(s) in %d kit(s) play it and will be switched '
                        'OFF: %s.\n\n' % (
                            len(pads), len(kits),
                            ', '.join('U%03d' % (k + 1) for k in kits[:12]) +
                            (' ...' if len(kits) > 12 else '')))
            msg += ('Its samples stay in the bank. Nothing is written until '
                    'you press WRITE.')
            if ask and not messagebox.askyesno('Delete INST', msg,
                                               parent=self):
                return False
            MD.delete_inst(b, raw)
            self.commit('Delete INST U%04d' % raw, merge=False)
            if self.inst_idx == raw:
                left = b.valid_indices('instrument')
                self.set_inst(min(left, key=lambda i: abs(i - raw))
                              if left else 0)
            note = ('INST U%04d deleted, %d pad(s) switched off '
                       '(unsaved).' % (raw, len(pads)))
        elif kind == 'sample':
            name = b.sample_label(F.SAMPLE_USER_BASE + raw)
            moves, wav, problems = MD.sample_delete_plan(b, raw)
            if problems:
                messagebox.showwarning('Delete sample', '\n'.join(problems),
                                       parent=self)
                return False
            users = self.usage().sample_users.get(raw, [])
            blocks = MD.blocks_using_sample(b, raw)
            insts = sorted({u[0] for u in users})
            msg = 'Delete sample %04d "%s"?\n\n' % (raw, name)
            if blocks:
                msg += ('%d block(s) point at it and will be left empty%s.'
                        '\n\n' % (blocks, (' (INST %s)' % ', '.join(
                            'U%04d' % i for i in insts[:10])) if insts
                            else ''))
            if moves:
                msg += ('The %d sample(s) after it move down one number so '
                        'the numbering has no gap, the way the MPS-10 writes '
                        'it. INSTs that use them are updated to match.\n\n'
                        % len(moves))
            msg += ('Because WAV files are renamed, the bank is saved right '
                    'away (including any other unsaved edits). A backup of '
                    'every .dat file is made first and the WAV is kept in '
                    'the backup folder.')
            if ask and not messagebox.askyesno('Delete sample', msg,
                                               icon='warning', parent=self):
                return False
            try:
                res = MD.delete_sample(b, raw)
            except Exception as e:
                messagebox.showerror('Delete sample', str(e), parent=self)
                return False
            self.commit('Delete sample %04d' % raw, merge=False, saved=True,
                        moves=[UN.FileMove(a, z) for a, z in res['moves']])
            if self.sample_idx > raw:
                self.sample_idx -= 1
            left = b.valid_indices('sample')
            if left and self.sample_idx not in left:
                self.sample_idx = min(left, key=lambda i: abs(i - raw))
            note = ('Sample %04d deleted and saved: %d moved down, '
                       '%d block(s) renumbered, %d cleared.'
                       % (raw, res['moved'], res['renumbered'],
                          res['cleared']))
        else:
            return False
        if self.library is not None:
            self.library.last = None
        self._usage = None
        self.update_status()
        self.redraw_pads()
        self.render_lcd()
        self.flash(note, ms=8000)
        return True

    def usage(self):
        if self._usage is None and self.bank is not None:
            self._usage = UG.Usage(self.bank)
        return self._usage

    def hilite_blocks(self, kind, x, y, n=1):
        """While a sample is dragged from the library, light up the LAYOUT
        square under the pointer (kind None = drag ended)."""
        w = self.winfo_containing(x, y) if kind else None
        for grid, page in self._block_grids:
            try:
                if w is grid and kind in ('sample', 'file'):
                    ev = type('E', (), {'x': x - grid.winfo_rootx(),
                                        'y': y - grid.winfo_rooty()})
                    rc = page._cell(ev)
                    page.hilite(page.sample_drop_plan(rc, n) if rc else None)
                else:
                    page.hilite(None)
            except tk.TclError:
                continue

    def drop_item(self, kind, raw, x, y):
        """Something dragged from the library was dropped at screen x, y:
        onto a pad (assign / make an INST) or a LAYOUT block (use the
        sample there)."""
        if self.bank is None:
            return
        w = self.winfo_containing(x, y)
        raws = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        for grid, page in self._block_grids:
            try:
                if w is grid and kind in ('sample', 'file'):
                    ev = type('E', (), {'x': x - grid.winfo_rootx(),
                                        'y': y - grid.winfo_rooty()})
                    rc = page._cell(ev)
                    if rc is not None:
                        return self._drop_on_block(page, rc, kind, raws)
            except tk.TclError:
                continue
        for tv, page in self._layer_lists:
            try:
                if w is tv and kind in ('sample', 'file'):
                    return self._drop_on_list(page, kind, raws)
            except tk.TclError:
                continue
        raw = raws[0]
        if w is self.unit and len(raws) > 1 and kind in ('sample', 'file'):
            cx = self.unit.canvasx(x - self.unit.winfo_rootx())
            cy = self.unit.canvasy(y - self.unit.winfo_rooty())
            for p, (x0, y0, x1, y1) in self.rects.items():
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    ii = self._drop_on_pad(p, kind, raw)
                    if ii is not None:
                        try:
                            nums = [self._sample_number(kind, r)
                                    for r in raws[1:]]
                        except (ValueError, OSError) as e:
                            messagebox.showerror('Drop', str(e), parent=self)
                            return ii
                        self.add_samples(nums, layer=0, inst=ii,
                                         osc_base=F.OSC1_BASE)
                    return ii
        if w is self.unit:
            cx = self.unit.canvasx(x - self.unit.winfo_rootx())
            cy = self.unit.canvasy(y - self.unit.winfo_rooty())
            for p, (x0, y0, x1, y1) in self.rects.items():
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    return self._drop_on_pad(p, kind, raw)
        self.flash('Drop it on a pad, or on a block on the LAYOUT page.')

    def _sample_number(self, kind, raw):
        if kind == 'sample':
            return F.SAMPLE_USER_BASE + raw
        return MI.add_sample(self.bank, raw, 0x80, None, [])

    def _drop_on_pad(self, p, kind, raw):
        b = self.bank
        self.label_next('Drop %s on %s' % (kind, PAD_LONG[p]))
        if kind == 'kit':
            self.set_kit(raw)
            return None
        try:
            if kind == 'inst':
                ii = raw
            else:
                num = self._sample_number(kind, raw)
                name = F.read_name(b.buf['sample'], 'sample',
                                   num - F.SAMPLE_USER_BASE)
                ii = self._inst_from_sample(name, num)
        except (ValueError, OSError) as e:
            messagebox.showerror('Drop', str(e), parent=self)
            return None
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        F.set_field(b.buf['kit'], o, 'u16', F.INST_USER_BASE + ii)
        b.mark_dirty('kit')
        self.pad_idx = p
        self.set_inst(ii)
        self.flash('%s now plays %s' % (PAD_LONG[p], F.read_name(
            b.buf['instrument'], 'instrument', ii)))
        self.after_param_change(None, rebuild=True)
        return ii

    def _inst_from_sample(self, name, num):
        buf = self.bank.buf['instrument']
        idx = F.find_free_slot(buf, 'instrument')
        if idx is None:
            raise ValueError('No free INST slots left.')
        F.create_instrument_record(buf, idx, MI.short_name(name))
        o = F.record_offset('instrument', idx)
        F.set_field(buf, o + F.OSC1_BASE + 84, 'u16', num)
        self.bank.mark_dirty('instrument')
        return idx

    # ---- block layout: several blocks at once ---------------------------
    def _osc_base(self):
        return F.OSC1_BASE if self.osc == 0 else F.OSC2_BASE

    def layout_rows(self, inst=None, osc_base=None):
        inst = self.inst_idx if inst is None else inst
        return F.osc_block_layout(
            self.bank.buf['instrument'], F.record_offset('instrument', inst),
            self._osc_base() if osc_base is None else osc_base)

    @staticmethod
    def on_layers(rows):
        n = 0
        while n < 8 and rows[n]['velocity_bottom']:
            n += 1
        return n

    def current_cell(self):
        if self.inst_idx is None:
            return None
        rows = self.layout_rows()
        if self.layer < self.on_layers(rows):
            for c, cell in enumerate(rows[self.layer]['cells']):
                if cell[2] == self.block:
                    return self.layer, c
        return None

    def target_cells(self):
        """The picked blocks, else the current one: [(layer, col)]."""
        rows = self.layout_rows()
        on = self.on_layers(rows)
        sel = {(r, c) for r, c in self.sel_blocks
               if r < on and c < len(rows[r]['cells'])}
        if not sel:
            sel = {self.current_cell()} - {None}
        return sorted(sel)

    def edit_layout(self, label, fn, inst=None, osc_base=None):
        """Run fn(layers, spares) -> message on the OSC's layout and write
        it back as one undo step."""
        inst = self.inst_idx if inst is None else inst
        if inst is None or not self.bank.is_loaded('instrument'):
            return None
        ob = self._osc_base() if osc_base is None else osc_base
        buf = self.bank.buf['instrument']
        layers, spares = LY.load(buf, inst, ob)
        try:
            msg = fn(layers, spares)
            layers = LY.store(buf, inst, ob, layers, spares)
        except ValueError as e:
            self.flash(str(e))
            return None
        self.label_next(label)
        self.bank.mark_dirty('instrument')
        self.sel_blocks = set()
        if inst == self.inst_idx:
            self.layer = clamp(self.layer, 0, len(layers) - 1)
            cells = self.layout_rows()[self.layer]['cells']
            if self.block not in [c[2] for c in cells]:
                self.block = cells[0][2]
        if msg:
            self.flash(msg)
        self.after_param_change(None, rebuild=True)
        return msg

    def remove_blocks(self, cells=None):
        if self.inst_idx is None:
            return
        cells = cells or self.target_cells()
        if not cells:
            return

        def fn(layers, spares):
            n = len(layers)
            gone = LY.remove(layers, cells)
            spares[:0] = gone
            lost = n - len(layers)
            return 'Removed %d block%s%s' % (
                len(gone), '' if len(gone) == 1 else 's',
                ' and %d layer%s' % (lost, '' if lost == 1 else 's')
                if lost else '')
        self.edit_layout('Remove blocks', fn)

    def remove_layers(self, layers):
        rows = self.layout_rows()
        self.remove_blocks([(r, c) for r in layers
                            for c in range(len(rows[r]['cells']))])

    def _set_blocks(self, cells, label, write):
        rows = self.layout_rows()
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + self._osc_base()
        self.label_next(label)
        for r, c in cells:
            write(buf, b + 84 + 16 * rows[r]['cells'][c][2])
        self.bank.mark_dirty('instrument')
        self.after_param_change(None, rebuild=True)

    def set_blocks_level(self, v, cells=None):
        cells = cells or self.target_cells()
        v = clamp(int(v), 0, 100)
        self._set_blocks(cells, 'Set level of %d blocks' % len(cells),
                         lambda buf, o: buf.__setitem__(o + 4, v))
        self.flash('Level %d on %d block%s' % (v, len(cells),
                                              '' if len(cells) == 1 else 's'))

    def ask_blocks_level(self):
        cells = self.target_cells()
        if not cells:
            return
        rows = self.layout_rows()
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + self._osc_base()
        r, c = cells[0]
        cur = buf[b + 84 + 16 * rows[r]['cells'][c][2] + 4]
        v = simpledialog.askinteger(
            'Level', 'Level for %d block%s (0-100):' % (
                len(cells), '' if len(cells) == 1 else 's'),
            minvalue=0, maxvalue=100, initialvalue=cur, parent=self)
        if v is not None:
            self.set_blocks_level(v, cells)

    def set_blocks_sample(self, num, cells=None):
        cells = cells or self.target_cells()
        self._set_blocks(cells, 'Set sample of %d blocks' % len(cells),
                         lambda buf, o: F.set_field(buf, o, 'u16', num))

    def choose_blocks_sample(self):
        cells = self.target_cells()
        if not cells:
            return
        one = len(cells) == 1
        Chooser(self, 'Sample%s for %d block%s' % (
            '' if one else 's', len(cells), '' if one else 's'),
            self.sample_choices(), None,
            lambda v: self.set_blocks_samples(v, cells), multi=True)

    def set_blocks_samples(self, nums, cells=None):
        """One sample: onto every picked block. Several: the first onto the
        first picked block, the second onto the second, and so on; samples
        left over are added as round robins of the last picked layer."""
        nums = list(nums)
        cells = cells or self.target_cells()
        if not nums or not cells or self.inst_idx is None:
            return
        if len(nums) == 1:
            return self.set_blocks_sample(nums[0], cells)
        rows = self.layout_rows()
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + self._osc_base()
        pairs = list(zip(cells, nums))
        self.label_next('Set samples of %d blocks' % len(pairs))
        for (r, c), num in pairs:
            F.set_field(buf, b + 84 + 16 * rows[r]['cells'][c][2], 'u16', num)
        self.bank.mark_dirty('instrument')
        rest = nums[len(pairs):]
        if rest:
            self.commit()
            self.add_samples(rest, layer=cells[-1][0])
            self.flash('%d samples on the picked blocks, %d added as round '
                       'robins' % (len(pairs), len(rest)))
        else:
            self.after_param_change(None, rebuild=True)
            self.flash('%d samples put on %d blocks%s' % (
                len(pairs), len(pairs), '' if len(cells) == len(pairs) else
                ' (%d picked blocks left as they were)'
                % (len(cells) - len(pairs))))

    def new_inst_from_samples(self, raws):
        """A new INST with these samples as velocity layers (first =
        loudest)."""
        name = F.read_name(self.bank.buf['sample'], 'sample', raws[0])
        self.label_next('New INST from %d samples' % len(raws))
        try:
            ii = self._inst_from_sample(name, F.SAMPLE_USER_BASE + raws[0])
        except ValueError as e:
            return self.flash(str(e))
        if len(raws) > 1:
            self.commit()
            self.add_samples([F.SAMPLE_USER_BASE + r for r in raws[1:]],
                             layer=0, inst=ii, osc_base=F.OSC1_BASE,
                             as_layers=True)
        self.set_inst(ii)
        self.mode = 'inst'
        self.render_lcd()
        return ii

    def delete_samples(self, raws, ask=True):
        """Delete several samples with one question and one undo step.
        Highest number first, so the numbers still to go do not shift."""
        raws = sorted(set(raws), reverse=True)
        if len(raws) == 1:
            return self.delete_item('sample', raws[0], ask)
        b = self.bank
        if b is None or not raws:
            return False
        self.commit()
        blocks = sum(MD.blocks_using_sample(b, r) for r in raws)
        msg = ('Delete %d samples (%s)?\n\n' % (len(raws), ', '.join(
            '%04d' % r for r in sorted(raws)[:12]) +
            (' ...' if len(raws) > 12 else '')))
        if blocks:
            msg += '%d block(s) point at them and will be left empty.\n\n' \
                % blocks
        msg += ('Later samples move down so the numbering has no gap, and '
                'INSTs that use them are updated. Because WAV files are '
                'renamed, the bank is saved right away. A backup of every '
                '.dat file is made first.')
        if ask and not messagebox.askyesno('Delete samples', msg,
                                           icon='warning', parent=self):
            return False
        moves, cleared = [], 0
        for r in raws:
            try:
                res = MD.delete_sample(b, r)
            except Exception as e:
                messagebox.showerror('Delete samples', str(e), parent=self)
                break
            moves += [UN.FileMove(a, z) for a, z in res['moves']]
            cleared += res['cleared']
            if self.sample_idx is not None and self.sample_idx > r:
                self.sample_idx -= 1
        self.commit('Delete %d samples' % len(raws), merge=False, saved=True,
                    moves=moves)
        left = b.valid_indices('sample')
        if left and self.sample_idx not in left:
            self.sample_idx = min(left, key=lambda i: abs(i - raws[-1]))
        if self.library is not None:
            self.library.last = None
            self.library.samples.lb.selection_clear(0, 'end')
        self._usage = None
        self.update_status()
        self.redraw_pads()
        self.render_lcd()
        self.flash('%d samples deleted and saved, %d block(s) cleared.'
                   % (len(raws), cleared), ms=8000)
        return True

    def spread_velocities(self):
        def fn(layers, spares):
            LY.spread(layers)
            return 'Velocity spread evenly over %d layer%s' % (
                len(layers), '' if len(layers) == 1 else 's')
        self.edit_layout('Spread velocities', fn)

    def play_block(self):
        cells = self.target_cells()
        if not cells:
            return
        r, c = cells[0]
        sn = self.layout_rows()[r]['cells'][c][3]
        if not F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
            return self.flash('That block plays no user sample.')
        path = self.bank.wav_path_for_sample(sn - F.SAMPLE_USER_BASE)
        if not self.player.available:
            self.flash('No audio player found.')
        elif path:
            self.player.play(path, self.prefs['volume'] / 100.0, pad='lib')
            self._update_stop_led()
            self._schedule_poll()

    def add_samples(self, nums, layer=None, as_layers=False, replace=None,
                    inst=None, osc_base=None):
        """Put sample numbers *nums* into the layout: onto block *replace*
        (layer, col) first, then as round robins of *layer* (default: the
        current one) or, with as_layers, as new velocity layers."""
        nums = list(nums)
        if not nums:
            return None
        layer = self.layer if layer is None else layer

        def fn(layers, spares):
            tmpl = spares[0] if spares else bytes(16)
            done, skipped = 0, 0
            rest = nums
            if replace is not None:
                r, c = replace
                blk = layers[r]['blocks'][c]
                layers[r]['blocks'][c] = LY.with_sample(blk, rest[0])
                tmpl, rest, done = blk, rest[1:], 1
            elif layers:
                li = min(layer, len(layers) - 1)
                tmpl = layers[li]['blocks'][0]
            if as_layers or not layers:
                k = LY.add_layers(layers, len(layers), rest, tmpl)
                where = 'as new velocity layers'
            else:
                li = min(layer, len(layers) - 1)
                k = LY.add_round_robins(layers, li, rest, tmpl)
                where = 'as round robins of layer %d' % (li + 1)
            done += k
            skipped = len(rest) - k
            if not done:
                raise ValueError('All 8 blocks are used: remove one first.')
            msg = 'Added %d sample%s %s' % (done, '' if done == 1 else 's',
                                             where)
            if skipped:
                msg += ' (%d did not fit: 8 blocks per OSC)' % skipped
            return msg
        return self.edit_layout('Add %d samples' % len(nums), fn, inst,
                                osc_base)

    def add_wavs(self, as_layers=False):
        if self.inst_idx is None:
            return
        paths = filedialog.askopenfilenames(
            parent=self, title='WAV files to add',
            filetypes=[('WAV files', '*.wav *.WAV')])
        if not paths:
            return
        try:
            nums = [self._sample_number('file', p) for p in sorted(paths)]
        except (ValueError, OSError) as e:
            messagebox.showerror('Add WAVs', str(e), parent=self)
            return
        self.add_samples(nums, as_layers=as_layers)

    # ---- tables, sounds, WAV edits, templates, levels ----------------------
    def open_tables(self, tab=0):
        if self.bank is None:
            return None
        w = self.tables_win
        if w is not None and w.winfo_exists():
            w.lift()
            w.nb.select(tab)
            return w
        self.tables_win = TablesWindow(self, tab)
        return self.tables_win

    def _play_path(self, path):
        if not path:
            return self.flash('Nothing to play there.')
        if not self.player.available:
            return self.flash('No audio player found.')
        self.player.play(path, self.prefs['volume'] / 100.0, pad='lib')
        self._update_stop_led()
        self._schedule_poll()

    def play_sample(self, si):
        self._play_path(self.bank.wav_path_for_sample(si))

    def play_inst(self, ii):
        vs = A.voices(self.bank, F.INST_USER_BASE + ii, 100)
        self._play_path(vs[0][0] if vs else None)

    def wav_edit(self, ids, how, arg=None):
        """Rewrite sample WAVs (normalize, fade_in / fade_out ms, crop
        (first, last)). Each old file is kept so undo can swap it back."""
        trash = self.history._trash_dir() if self.history else None
        moves, done, err = [], 0, None
        buf = self.bank.buf['sample']
        crop_saved = False
        for si in ids:
            path = self.bank.wav_path_for_sample(si)
            if not path or not os.path.exists(path) or trash is None:
                continue
            os.makedirs(trash, exist_ok=True)
            self._wav_serial = getattr(self, '_wav_serial', 0) + 1
            keep = os.path.join(trash, '%s_%d_%s' % (
                time.strftime('%Y%m%d_%H%M%S'), self._wav_serial,
                os.path.basename(path)))
            shutil.copy2(path, keep)
            try:
                _n, rate = WT.frames_and_rate(path)
                if how == 'normalize':
                    WT.normalize(path)
                elif how == 'fade_in':
                    WT.fade_in(path, arg * rate / 1000.0)
                elif how == 'fade_out':
                    WT.fade_out(path, arg * rate / 1000.0)
                elif how == 'crop':
                    first, last = arg
                    o = F.record_offset('sample', si)
                    loop = F.get_field(buf, o + 32, 'u32')
                    n = WT.crop(path, first, last)
                    F.set_field(buf, o + 24, 'u32', 0)
                    F.set_field(buf, o + 28, 'u32', n - 1)
                    F.set_field(buf, o + 32, 'u32',
                                max(0, min(n - 1, loop - first)))
                    self.bank.mark_dirty('sample')
                    crop_saved = True
            except Exception as e:          # put the old file back
                shutil.copy2(keep, path)
                os.remove(keep)
                err = str(e)
                continue
            moves.append(UN.FileSwap(path, keep))
            done += 1
        if not moves:
            return self.flash(err or 'No WAV file found for that sample.')
        if crop_saved:
            # the WAV's length and the record's End must stay in step on
            # disk, so a crop writes the sample file at once
            self.bank.save_kind('sample')
        if hasattr(self.bank, 'build_wav_map'):
            self.bank.build_wav_map()
        word = {'normalize': 'Normalize', 'fade_in': 'Fade in',
                'fade_out': 'Fade out', 'crop': 'Crop'}[how]
        self.commit('%s %d sample%s' % (word, done, '' if done == 1 else 's'),
                    moves=moves, saved=crop_saved)
        self.flash('%s: %d sample%s%s' % (word, done, '' if done == 1 else
                                          's', ' (%s)' % err if err else ''))
        self.after_param_change(None, rebuild=True)
        return done

    def _osc_bases(self, ii):
        o = F.record_offset('instrument', ii)
        return [F.OSC1_BASE] + ([F.OSC2_BASE]
                                if self.bank.buf['instrument'][o + 27] else [])

    def match_levels(self, ii):
        """Even out the loudness of an INST's layers and round robins by
        setting the block levels from the WAVs' RMS."""
        if ii is None:
            return None
        buf = self.bank.buf['instrument']
        rec = F.record_offset('instrument', ii)
        cache = {}

        def measure(path):
            if path not in cache:
                cache[path] = WT.loudness(path)[1]
            return cache[path]
        changed = 0
        try:
            for ob in self._osc_bases(ii):
                rows = self.layout_rows(ii, ob)
                layers = []
                for r in rows[:self.on_layers(rows)]:
                    row = []
                    for _c, _l, bi, sn in r['cells']:
                        path = ''
                        if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
                            path = self.bank.wav_path_for_sample(
                                sn - F.SAMPLE_USER_BASE)
                        row.append(((ob, bi), buf[rec + ob + 88 + 16 * bi],
                                    path if path and os.path.exists(path)
                                    else ''))
                    layers.append(row)
                for (ob2, bi), lvl in WT.match_levels(layers,
                                                      measure).items():
                    if buf[rec + ob2 + 88 + 16 * bi] != lvl:
                        buf[rec + ob2 + 88 + 16 * bi] = lvl
                        changed += 1
        except (OSError, ValueError, EOFError) as e:
            return self.flash('Level-match: %s' % e)
        if changed:
            self.label_next('Level-match %s' % F.read_name(
                buf, 'instrument', ii))
            self.bank.mark_dirty('instrument')
        self.flash('Level-matched %s: %d block level%s changed' % (
            F.read_name(buf, 'instrument', ii), changed,
            '' if changed == 1 else 's'))
        self.after_param_change(None, rebuild=True)
        return changed

    def ask_humanize(self, ids):
        amt = simpledialog.askinteger(
            'Humanize round robins', 'Lower each round robin by a random '
            'amount up to (level steps, 1-30):', minvalue=1, maxvalue=30,
            initialvalue=6, parent=self)
        if amt:
            self.humanize(ids, amt)

    def humanize(self, ids, amount, seed=None):
        """Small random level differences between round robins, so
        repeated hits don't sound identical: each block gets the layer's
        top level minus 0..amount."""
        buf = self.bank.buf['instrument']
        rnd = random.Random(seed)
        n = 0
        for ii in ids:
            rec = F.record_offset('instrument', ii)
            for ob in self._osc_bases(ii):
                rows = self.layout_rows(ii, ob)
                for r in rows[:self.on_layers(rows)]:
                    bis = [c[2] for c in r['cells']]
                    if len(bis) < 2:
                        continue
                    top = max(buf[rec + ob + 88 + 16 * b] for b in bis)
                    for b in bis:
                        buf[rec + ob + 88 + 16 * b] = max(
                            1, top - rnd.randint(0, amount))
                        n += 1
        if not n:
            return self.flash('No layer has round robins to humanize.')
        self.label_next('Humanize round robins')
        self.bank.mark_dirty('instrument')
        self.flash('Humanized %d round robin block%s' % (n, '' if n == 1
                                                          else 's'))
        self.after_param_change(None, rebuild=True)
        return n

    def apply_vel_preset(self, ids, preset, osc_only=False):
        buf = self.bank.buf['instrument']
        for ii in ids:
            if ii is None:
                continue
            rec = F.record_offset('instrument', ii)
            bases = [self._osc_base()] if osc_only else self._osc_bases(ii)
            for ob in bases:
                F2.apply_vel_preset(buf, rec, ob, preset)
        self.label_next('Velocity curve: %s' % preset[0])
        self.bank.mark_dirty('instrument')
        self.flash('Velocity curve "%s" on %d INST%s' % (
            preset[0], len(ids), '' if len(ids) == 1 else 's'))
        self.after_param_change(None, rebuild=True)

    def pad_roles(self, k):
        o = F.record_offset('kit', k) + 640
        out = {}
        for p in range(15):
            num = F.get_field(self.bank.buf['kit'], o + 16 * p, 'u16')
            name = self.bank.inst_label(num) if num else ''
            out[p] = MI.drum_role(name.rstrip(' ?')) if name else None
        return out

    def kit_template(self):
        t = self.templates.get(self.template_name)
        return {r: [int(x) for x in p] for r, p in t.items()} if t else None

    def _fill_template_menu(self):
        tm = self.template_menu
        tm.delete(0, 'end')
        tm.add_radiobutton(label='None (built-in layout)', value='',
                           variable=self.v_template,
                           command=lambda: self.set_template(''))
        for n in sorted(self.templates):
            tm.add_radiobutton(label=n, value=n, variable=self.v_template,
                               command=lambda n=n: self.set_template(n))

    def set_template(self, name):
        self.template_name = name
        self.v_template.set(name)
        self.save_prefs({'kit_template': name})
        self.flash('Folder imports use %s' % (
            'kit template "%s"' % name if name else 'the built-in layout'))

    def save_kit_template(self, k, name=None):
        t = F2.template_from_kit(self.pad_roles(k))
        if not t:
            return self.flash("No drum types found on that kit's pads.")
        name = name or simpledialog.askstring(
            'Kit template', 'Template name:', parent=self,
            initialvalue=F.read_name(self.bank.buf['kit'], 'kit', k))
        if not name:
            return None
        self.templates[name] = t
        self.save_prefs({'kit_templates': self.templates})
        self._fill_template_menu()
        self.set_template(name)
        return t

    def arrange_kit(self, k, name):
        t = self.templates.get(name)
        if not t:
            return None
        dest = F2.arrange(self.pad_roles(k), {r: list(p)
                                              for r, p in t.items()})
        buf = self.bank.buf['kit']
        o = F.record_offset('kit', k) + 640
        old = [bytes(buf[o + 16 * p:o + 16 * p + 16]) for p in range(15)]
        self.label_next('Arrange kit by "%s"' % name)
        for p, q in dest.items():
            buf[o + 16 * q:o + 16 * q + 16] = old[p]
        self.bank.mark_dirty('kit')
        self.flash('Arranged U%03d by template "%s"' % (k + 1, name))
        self.after_param_change(None, rebuild=True)
        return dest

    # ---- copy / paste ------------------------------------------------------
    def _key_copy(self, e):
        if isinstance(self.focus_get(), tk.Entry):
            return
        self.copy()
        return 'break'

    def _key_paste(self, e):
        if isinstance(self.focus_get(), tk.Entry):
            return
        self.paste()
        return 'break'

    def _kit_rec(self, k):
        o = F.record_offset('kit', k)
        return o, o + F.RECORD_SIZE['kit']

    def copy(self):
        """Copy what is picked where you last clicked: pads, blocks, or a
        kit / INST / sample in the library."""
        if self.bank is None or not self.bank.is_loaded('kit'):
            return
        area = self.focus_area
        clip = None
        if area == 'blocks' and self.inst_idx is not None and \
                isinstance(self.page, (BlockLayoutPage, LayerListPage)):
            cells = self.target_cells()
            if cells:
                buf = self.bank.buf['instrument']
                layers, _sp = LY.load(buf, self.inst_idx, self._osc_base())
                groups = {}
                for r, c in cells:
                    groups.setdefault(r, []).append(layers[r]['blocks'][c])
                clip = {'kind': 'blocks',
                        'layers': [(layers[r]['rec'], groups[r])
                                   for r in sorted(groups)],
                        'label': '%d block%s' % (len(cells), '' if
                                                 len(cells) == 1 else 's')}
        elif area.startswith('lib:'):
            kind = area[4:]
            raw = self.library.lists[kind].selected() if self.library else None
            if raw is not None:
                if kind == 'kit':
                    a, z = self._kit_rec(raw)
                    clip = {'kind': 'kit', 'data': bytes(
                        self.bank.buf['kit'][a:z]), 'src': raw,
                        'label': 'kit %s' % F.read_name(
                            self.bank.buf['kit'], 'kit', raw)}
                elif kind == 'inst':
                    clip = {'kind': 'inst', 'idx': raw, 'label': 'INST %s' %
                            F.read_name(self.bank.buf['instrument'],
                                        'instrument', raw)}
                else:
                    many = self.library.lists['sample'].selected_all()
                    clip = {'kind': 'sample', 'idx': raw, 'label':
                            'sample %s' % F.read_name(
                                self.bank.buf['sample'], 'sample', raw)}
                    if len(many) > 1:
                        clip = {'kind': 'samples', 'idx': many[0],
                                'many': many,
                                'label': '%d samples' % len(many)}
        else:
            pads = sorted(self.sel_pads) or [self.pad_idx]
            o = F.record_offset('kit', self.kit_idx) + 640
            buf = self.bank.buf['kit']
            clip = {'kind': 'pads', 'pads': [
                (p, bytes(buf[o + 16 * p:o + 16 * p + 16])) for p in pads],
                'label': PAD_LONG[pads[0]] if len(pads) == 1 else
                '%d pads' % len(pads)}
        if clip:
            self.clip = clip
            self.pad_clip = clip['pads'][0][1] if clip['kind'] == 'pads' \
                else self.pad_clip
            self.flash('Copied %s' % clip['label'])

    def paste_label(self):
        """Menu text for Paste here, or None when nothing fits."""
        c, area = self.clip, self.focus_area
        if not c:
            return None
        k = c['kind']
        if area == 'pad':
            if k == 'pads':
                return 'Paste %s' % c['label']
            if k in ('inst', 'sample'):
                return 'Paste %s onto the pad' % c['label']
        if area == 'blocks':
            if k == 'blocks':
                return 'Paste %s' % c['label']
            if k == 'samples':
                return 'Paste %s onto the blocks' % c['label']
            if k == 'sample':
                return 'Paste %s onto the blocks' % c['label']
            if k == 'inst':
                return 'Paste the layers of %s' % c['label']
        if area == 'lib:kit' and k == 'kit':
            return 'Paste %s over this kit' % c['label']
        if area == 'lib:inst' and k in ('inst', 'blocks'):
            return 'Paste %s as a new INST' % c['label']
        if k == 'kit':
            return 'Paste %s over this kit' % c['label']
        return None

    def paste(self):
        c, area = self.clip, self.focus_area
        if self.bank is None or not c:
            return self.flash('Nothing copied yet.')
        if not self.paste_label():
            return self.flash("Can't paste %s here." % c['label'])
        k = c['kind']
        if area == 'pad':
            if k == 'pads':
                return self.paste_pads(c)
            if k == 'inst':
                for p in sorted(self.sel_pads) or [self.pad_idx]:
                    self.set_pad_inst(p, F.INST_USER_BASE + c['idx'],
                                      'Paste INST on %s' % PAD_LONG[p])
                return None
            return self._drop_on_pad(self.pad_idx, 'sample', c['idx'])
        if area == 'blocks':
            if k == 'blocks':
                return self.paste_blocks(c['layers'])
            if k == 'samples':
                return self.set_blocks_samples(
                    [F.SAMPLE_USER_BASE + r for r in c['many']])
            if k == 'sample':
                return self.set_blocks_sample(
                    F.SAMPLE_USER_BASE + c['idx'])
            layers, _sp = LY.load(self.bank.buf['instrument'], c['idx'],
                                  F.OSC1_BASE)
            return self.paste_blocks([(l['rec'], l['blocks'])
                                      for l in layers])
        if area == 'lib:inst':
            return self.duplicate_inst(c)
        if k == 'kit':
            k_to = self.kit_idx
            if area == 'lib:kit' and self.library:
                sel = self.library.lists['kit'].selected()
                k_to = self.kit_idx if sel is None else sel
            return self.paste_kit(c, k_to)

    def paste_pads(self, c):
        buf = self.bank.buf['kit']
        o = F.record_offset('kit', self.kit_idx) + 640
        pads = c['pads']
        if len(pads) == 1:
            targets = [(p, pads[0][1]) for p in
                       (sorted(self.sel_pads) or [self.pad_idx])]
        else:                                   # same places as copied
            targets = pads
        self.label_next('Paste %s' % c['label'])
        for p, data in targets:
            buf[o + 16 * p:o + 16 * p + 16] = data
        self.bank.mark_dirty('kit')
        self._follow_pad()
        self.flash('Pasted %s onto %s' % (c['label'], PAD_LONG[targets[0][0]]
                                          if len(targets) == 1 else
                                          '%d pads' % len(targets)))
        self.after_param_change(None, rebuild=True)

    def paste_kit(self, c, k):
        a, z = self._kit_rec(k)
        self.label_next('Paste kit')
        self.bank.buf['kit'][a:z] = c['data']
        self.bank.mark_dirty('kit')
        self.kit_idx = k
        self.flash('Pasted %s over U%03d' % (c['label'], k + 1))
        self.after_param_change(None, rebuild=True)

    def duplicate_inst(self, c):
        buf = self.bank.buf['instrument']
        if c['kind'] == 'blocks':
            src = self.inst_idx
        else:
            src = c['idx']
        idx = F.find_free_slot(buf, 'instrument')
        if idx is None or src is None:
            return self.flash('No free INST slots left.')
        a = F.record_offset('instrument', src)
        z = a + F.RECORD_SIZE['instrument']
        b = F.record_offset('instrument', idx)
        self.label_next('Paste INST')
        buf[b:b + (z - a)] = buf[a:z]
        name = F.read_name(buf, 'instrument', src)
        F.set_field(buf, b, 'name', (name[:21] + ' 2')[:24], 24)
        self.bank.mark_dirty('instrument')
        self.set_inst(idx)
        if c['kind'] == 'blocks':
            def fn(layers, spares):
                spares[:0] = [blk for l in layers for blk in l['blocks']]
                layers[:] = [{'rec': r, 'blocks': list(bl)}
                             for r, bl in c['layers']]
                LY.spread(layers)
                return 'New INST from %s' % c['label']
            return self.edit_layout('Paste blocks as INST', fn, inst=idx)
        self.flash('New INST U%04d: copy of %s' % (idx, name))
        self.after_param_change(None, rebuild=True)
        return idx

    def paste_blocks(self, groups):
        """One layer copied: its blocks become round robins of the current
        layer. Several layers: they are added as new layers after the
        current one and the velocity is spread evenly."""
        groups = [(r, list(b)) for r, b in groups if b]
        if not groups:
            return None

        def fn(layers, spares):
            room = LY.MAX_BLOCKS - LY.block_count(layers)
            if room <= 0:
                raise ValueError('All 8 blocks are used: remove one first.')
            li = clamp(self.layer, 0, max(0, len(layers) - 1))
            if len(groups) == 1 and layers:
                take = groups[0][1][:room]
                layers[li]['blocks'].extend(take)
                n = len(take)
                msg = 'Pasted %d block%s as round robins of layer %d' % (
                    n, '' if n == 1 else 's', li + 1)
            else:
                new, n = [], 0
                for rec, blocks in groups:
                    take = blocks[:room - n]
                    if take:
                        new.append({'rec': rec, 'blocks': take})
                        n += len(take)
                layers[li + 1:li + 1] = new
                LY.spread(layers)
                msg = 'Pasted %d layer%s' % (len(new), '' if len(new) == 1
                                              else 's')
            total = sum(len(b) for _r, b in groups)
            if n < total:
                msg += ' (%d did not fit: 8 blocks per OSC)' % (total - n)
            return msg
        return self.edit_layout('Paste blocks', fn)

    # ---- pads: drag one onto another ---------------------------------------
    def _pad_at(self, cx, cy):
        for p, (x0, y0, x1, y1) in self.rects.items():
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                return p
        return None

    def _pad_motion(self, e):
        st = self._pad_press
        if st is None:
            return
        c = self.unit
        cx, cy = c.canvasx(e.x), c.canvasy(e.y)
        if not getattr(self, '_pad_dragging', False):
            if abs(cx - st[1]) + abs(cy - st[2]) < 8:
                return
            self._pad_dragging = True
        c.delete('padghost')
        src = st[0]
        dst = self._pad_at(cx, cy)
        copy = bool(e.state & COPY_MASK)
        if dst is not None and dst != src:
            x0, y0, x1, y1 = self.rects[dst]
            c.create_rectangle(x0 + 2, y0 + 2, x1 - 2, y1 - 2,
                               outline=LCD_CURSOR, width=4, tags='padghost')
        c.create_rectangle(cx - 60, cy - 14, cx + 60, cy + 14,
                           fill='#123d22', outline=LCD_CURSOR,
                           tags='padghost')
        c.create_text(cx, cy, text='%s %s' % ('Copy' if copy else 'Move',
                                              PAD_LONG[src]),
                      fill=LCD_CURSOR, font=F_LCD_S + ('bold',),
                      tags='padghost')
        c.configure(cursor='fleur')

    def _pad_release(self, e):
        st, self._pad_press = self._pad_press, None
        dragging = getattr(self, '_pad_dragging', False)
        self._pad_dragging = False
        c = self.unit
        c.delete('padghost')
        c.configure(cursor='')
        if st is None or not dragging:
            return
        dst = self._pad_at(c.canvasx(e.x), c.canvasy(e.y))
        if dst is not None and dst != st[0]:
            self.move_pad(st[0], dst, copy=bool(e.state & COPY_MASK))

    def move_pad(self, src, dst, copy=False):
        """Swap two pads (INST, level, pan, mode ...), or copy src onto
        dst."""
        buf = self.bank.buf['kit']
        o = F.record_offset('kit', self.kit_idx) + 640
        a = bytes(buf[o + 16 * src:o + 16 * src + 16])
        b = bytes(buf[o + 16 * dst:o + 16 * dst + 16])
        self.label_next('%s %s to %s' % ('Copy' if copy else 'Swap',
                                         PAD_LONG[src], PAD_LONG[dst]))
        buf[o + 16 * dst:o + 16 * dst + 16] = a
        if not copy:
            buf[o + 16 * src:o + 16 * src + 16] = b
        self.bank.mark_dirty('kit')
        self.pad_idx = dst
        self.sel_pads = set()
        self._follow_pad()
        self.flash('%s %s %s %s' % ('Copied' if copy else 'Swapped',
                                    PAD_LONG[src], 'onto' if copy else 'and',
                                    PAD_LONG[dst]))
        self.after_param_change(None, rebuild=True)

    # ---- layers from a folder of velocity WAVs ----------------------------
    def layers_from_folder(self, folder=None):
        """Replace the open OSC's layout with a folder of WAVs: velocity
        groups (V1..V11 folders or names) become layers, loudest first,
        and _a/_b tails round robins, fitted into the 8 blocks."""
        if self.inst_idx is None:
            return None
        folder = folder or filedialog.askdirectory(
            parent=self, title='Folder of velocity WAVs')
        if not folder:
            return None
        paths = []
        for root, _dirs, files in os.walk(folder):
            paths += [os.path.join(root, f) for f in files
                      if MI.is_wav(f) and not f.startswith('._')]
        if not paths:
            return self.flash('No WAV files in that folder.')
        fit = MI.fit_osc(MI.group_files(paths))          # soft -> loud
        used = [p for layer in fit for p in layer]
        try:
            nums = {p: MI.add_sample(self.bank, p) for p in used}
        except (ValueError, OSError) as e:
            messagebox.showerror('Fill layers', str(e), parent=self)
            return None
        bottoms = MI.velocity_bottoms(len(fit))

        def fn(layers, spares):
            tmpl = layers[0]['blocks'][0] if layers else \
                (spares[0] if spares else bytes(16))
            spares[:0] = [blk for l in layers for blk in l['blocks']]
            layers[:] = [{'rec': bytes([bt]) + bytes(7),
                          'blocks': [LY.with_sample(tmpl, nums[p])
                                     for p in layer]}
                         for layer, bt in zip(fit[::-1], bottoms[::-1])]
            return '%d layer%s, %d block%s from %s' % (
                len(fit), '' if len(fit) == 1 else 's', len(used),
                '' if len(used) == 1 else 's', os.path.basename(folder))
        return self.edit_layout('Fill layers from folder', fn)

    def block_menu(self, e):
        """Right-click menu for the picked blocks (LAYOUT grid or LIST)."""
        cells = self.target_cells()
        if not cells:
            return 'break'
        n = len(cells)
        layers = sorted({r for r, _c in cells})
        m = tk.Menu(self, tearoff=0)
        m.add_command(label='Remove %s' % ('this block' if n == 1 else
                                           '%d blocks' % n),
                      command=lambda: self.remove_blocks(cells))
        m.add_command(label='Remove layer%s %s' % (
            '' if len(layers) == 1 else 's',
            ', '.join(str(r + 1) for r in layers)),
            command=lambda: self.remove_layers(layers))
        m.add_separator()
        self.focus_area = 'blocks'
        m.add_command(label='Copy %s' % ('block' if n == 1 else
                                         '%d blocks' % n), command=self.copy)
        can = self.paste_label()
        m.add_command(label=can or 'Paste', command=self.paste,
                      state='normal' if can else 'disabled')
        m.add_separator()
        m.add_command(label='Set level...', command=self.ask_blocks_level)
        m.add_command(label='Choose sample...',
                      command=self.choose_blocks_sample)
        m.add_command(label='Play', command=self.play_block)
        m.add_separator()
        m.add_command(label='Add WAVs as round robins...',
                      command=lambda: self.add_wavs(False))
        m.add_command(label='Add WAVs as new layers...',
                      command=lambda: self.add_wavs(True))
        m.add_command(label='Spread velocity evenly',
                      command=self.spread_velocities)
        m.add_command(label='Fill layers from a folder...',
                      command=self.layers_from_folder)
        m.add_separator()
        m.add_command(label='Level-match layers and round robins',
                      command=lambda: self.match_levels(self.inst_idx))
        m.add_command(label='Humanize round robins...',
                      command=lambda: self.ask_humanize([self.inst_idx]))
        self._block_ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def _drop_on_list(self, page, kind, raws):
        try:
            nums = [self._sample_number(kind, x) for x in raws]
        except (ValueError, OSError) as e:
            messagebox.showerror('Drop', str(e), parent=self)
            return None
        cells = page.cells()
        layer = cells[0][0] if cells else self.layer
        return self.add_samples(nums, layer=layer)

    def _drop_on_block(self, page, rc, kind, raw):
        r, c = rc
        raws = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        rows = page.layout()
        on = self.on_layers(rows)
        if len(raws) > 1 or r >= on or c >= len(rows[r]['cells']):
            try:
                nums = [self._sample_number(kind, x) for x in raws]
            except (ValueError, OSError) as e:
                messagebox.showerror('Drop', str(e), parent=self)
                return None
            on_block = r < on and c < len(rows[r]['cells'])
            return self.add_samples(
                nums, layer=min(r, max(0, on - 1)), as_layers=r >= on,
                replace=(r, c) if on_block else None)
        raw = raws[0]
        self.label_next('Drop %s on a block' % kind)
        cells = rows[r]['cells']
        try:
            num = self._sample_number(kind, raw)
        except (ValueError, OSError) as e:
            messagebox.showerror('Drop', str(e), parent=self)
            return None
        blk = cells[c][2]
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + page.osc_base()
        F.set_field(buf, b + 84 + 16 * blk, 'u16', num)
        self.bank.mark_dirty('instrument')
        self.layer, self.block = r, blk
        self.flash('Block %s now plays %s' % ('ABCDEFGH'[blk],
                                              self.bank.sample_label(num)))
        self.after_param_change(None, rebuild=True)
        return blk

    def _build_unit(self):
        box = tk.Frame(self.right, bg=BODY)
        self.unit_box = box
        uh = self.unit_h
        c = tk.Canvas(box, width=WIN_W, height=uh, bg=BODY,
                      highlightthickness=0, scrollregion=(0, 0, WIN_W, uh))
        c.grid(row=0, column=0, sticky='nsew')
        sy = AutoScrollbar(box, c, command=c.yview, width=12)
        sx = AutoScrollbar(box, c, command=c.xview, width=12,
                           orient='horizontal')
        c.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        _wheel_scroll(c)
        self.unit = c
        compact = self.layout == 'compact'
        if compact:
            self.rects, self.stop_rect = pad_rects_compact()
        else:
            self.rects = pad_rects()
            self.stop_rect = (self.rects[12][0], self.rects[14][1],
                              self.rects[13][2], self.rects[14][3])
        # body outline
        c.create_rectangle(4, 4, WIN_W - 4, uh - 4, outline=BODY_EDGE,
                           width=2)
        for p, (x0, y0, x1, y1) in self.rects.items():
            tag = 'pad%d' % p
            c.tag_bind(tag, '<Button-1>',
                       lambda e, p=p: self.click_pad(p, e))
            # a quick second click plays again (open the INST from the
            # right-click menu or with EDIT)
            c.tag_bind(tag, '<Double-Button-1>',
                       lambda e, p=p: self.click_pad(p, e))
            for seq in RIGHT_CLICK:
                c.tag_bind(tag, seq, lambda e, p=p: self.pad_menu(p, e))
            c.tag_bind(tag, '<B1-Motion>', self._pad_motion)
            c.tag_bind(tag, '<ButtonRelease-1>', self._pad_release)
        if not compact:
            c.create_text(18, self.rects[10][1] - 8, anchor='w',
                          text='EXTERNAL INPUTS', fill='#6a6a72',
                          font=(FONT, 8, 'bold'))
            rx = self.rects[12][0]
            c.create_text(rx + 6, self.rects[12][1] - 8, anchor='w',
                          text='EXTERNAL INPUTS', fill='#6a6a72',
                          font=(FONT, 8, 'bold'))
        self._build_stop_button()
        if compact:
            self._build_panel_compact()
        else:
            self._build_panel()

    def _build_stop_button(self):
        """STOP ALL at the lower right, mirroring the pedal pad."""
        c = self.unit
        x0, y0, x1, y1 = self.stop_rect
        tag = 'stopall'
        c.create_rectangle(x0, y0, x1, y1, fill='#2b1a1c', outline='#0b0b0c',
                           width=2, tags=tag)
        cx = (x0 + x1) / 2.0
        c.create_text(cx, (y0 + y1) / 2.0 - 4, text='■  STOP ALL',
                      fill='#f0f0f3', font=(FONT, 12, 'bold'), tags=tag)
        self.stop_led = c.create_rectangle(cx - 36, y1 - 9, cx + 36, y1 - 4,
                                           fill=LED_OFF, outline='',
                                           tags=tag)
        c.create_text(x1 - 6, y1 - 3, anchor='se', text='Space',
                      fill='#8a6a6e', font=(FONT, 7, 'bold'), tags=tag)
        c.tag_bind(tag, '<Button-1>', lambda e: self.stop_all())
        c.tag_bind(tag, '<Enter>', lambda e: c.configure(cursor='hand2'))
        c.tag_bind(tag, '<Leave>', lambda e: c.configure(cursor=''))

    def _set_layout_sizes(self):
        if self.layout == 'compact':
            self.LCD_W, self.LCD_H = C_LCD_W, C_LCD_H
            self.unit_h = C_UNIT_H
        else:
            self.LCD_W, self.LCD_H = LCD_W, LCD_H
            self.unit_h = UNIT_H
        self.LCD_BODY_H = self.LCD_H - 30 - 24 - 6

    def set_layout(self, name):
        """Switch between the MPS-10 panel and the compact layout."""
        if name not in LAYOUTS or name == self.layout:
            return
        self.layout = name
        if hasattr(self, 'v_layout'):
            self.v_layout.set(name)
        self.save_prefs({'layout': name})
        self._set_layout_sizes()
        self._block_grids = []
        self._layer_lists = []
        self.page = None
        old = self.unit_box
        self._build_unit()
        self.layout_panels()
        old.destroy()
        if self.v_insp.get():
            self.update_idletasks()
            try:
                self.right.sash_place(0, 0, self.unit_h)
            except tk.TclError:
                pass
        self.redraw_pads()
        self.render_lcd()
        self.update_status()
        self._update_stop_led()

    def _build_panel_compact(self):
        """Compact layout: the screen fills the width under the pads, with a
        column of plain buttons on its left."""
        y = C_LCD_Y
        col = tk.Frame(self.unit, bg=BODY)
        self.unit.create_window(12, y, window=col, anchor='nw',
                                width=C_SIDE_W, height=C_LCD_H + 8)

        def head(text):
            tk.Label(col, text=text, bg=BODY, fg='#8a8a92',
                     font=(FONT, 8, 'bold'), anchor='w').pack(
                         fill='x', pady=(6, 1))

        def row():
            f = tk.Frame(col, bg=BODY)
            f.pack(fill='x', pady=1)
            return f
        head('MODE')
        self.mode_btns = {}
        for m, lab in MODE_LABELS:
            b = FlatButton(col, lab, lambda m=m: self.set_mode(m))
            b.pack(fill='x', pady=1)
            self.mode_btns[m] = b
        head('PAGE')
        r = row()
        FlatButton(r, '◀', lambda: self.turn_page(-1)).pack(
            side='left', fill='x', expand=True, padx=(0, 1))
        FlatButton(r, '▶', lambda: self.turn_page(1)).pack(
            side='left', fill='x', expand=True, padx=(1, 0))
        head('VALUE')
        r = row()
        FlatButton(r, '−', lambda: self.turn_value(-1)).pack(
            side='left', fill='x', expand=True, padx=(0, 1))
        FlatButton(r, '+', lambda: self.turn_value(1)).pack(
            side='left', fill='x', expand=True, padx=(1, 0))
        FlatButton(col, 'Enter', self.press_enter).pack(fill='x', pady=1)
        r = row()
        self.btn_edit = FlatButton(r, 'Edit', self.press_edit)
        self.btn_exit = FlatButton(r, 'Exit', self.press_exit)
        self.btn_edit.pack(side='left', fill='x', expand=True, padx=(0, 1))
        self.btn_exit.pack(side='left', fill='x', expand=True, padx=(1, 0))
        head('RECORD')
        r = row()
        self.btn_minus = FlatButton(r, '− Prev', lambda: self.step_record(-1))
        self.btn_plus = FlatButton(r, 'Next +', lambda: self.step_record(1))
        self.btn_minus.pack(side='left', fill='x', expand=True, padx=(0, 1))
        self.btn_plus.pack(side='left', fill='x', expand=True, padx=(1, 0))
        self.btn_write = FlatButton(col, 'Write (save)', self.save)
        self.btn_write.pack(fill='x', pady=(10, 1))
        # the screen
        x = 12 + C_SIDE_W + 12
        bez = tk.Frame(self.unit, bg='#050506', highlightthickness=1,
                       highlightbackground='#55555c')
        self.unit.create_window(x, y, window=bez, anchor='nw',
                                width=self.LCD_W + 8, height=self.LCD_H + 8)
        self.lcd = tk.Frame(bez, bg=LCD_BG, width=self.LCD_W,
                            height=self.LCD_H)
        self.lcd.pack_propagate(False)
        self.lcd.place(x=3, y=3)

    def _build_panel(self):
        pf = tk.Frame(self.unit, bg=PANEL, width=PANEL_W, height=PANEL_H,
                      highlightthickness=2, highlightbackground=PANEL_EDGE)
        pf.pack_propagate(False)
        pf.grid_propagate(False)
        self.unit.create_window(PANEL_X, PANEL_Y, window=pf, anchor='nw')
        # left column: page (METRONOME) knob, KIT + / -
        left = tk.Frame(pf, bg=PANEL)
        left.place(x=6, y=8, width=96, height=PANEL_H - 16)
        self.page_knob = Knob(left, 44, 'METRONOME', self.turn_page,
                              sub='◀ PAGE ▶')
        self.page_knob.pack(pady=(0, 10))
        tk.Label(left, text='KIT', bg=PANEL, fg='#c8c8cc',
                 font=F_PANEL).pack()
        self.btn_plus = PanelButton(left, '+', lambda: self.step_record(1),
                                    w=72, h=52, font=(FONT, 18, 'bold'),
                                    sub='INS')
        self.btn_plus.pack(pady=2)
        self.btn_minus = PanelButton(left, '−', lambda: self.step_record(-1),
                                     w=72, h=52, font=(FONT, 18, 'bold'),
                                     sub='DEL')
        self.btn_minus.pack(pady=2)
        # LCD
        bez = tk.Frame(pf, bg='#050506', highlightthickness=1,
                       highlightbackground='#55555c')
        bez.place(x=106, y=8, width=self.LCD_W + 8, height=self.LCD_H + 8)
        self.lcd = tk.Frame(bez, bg=LCD_BG, width=self.LCD_W,
                            height=self.LCD_H)
        self.lcd.pack_propagate(False)
        self.lcd.place(x=3, y=3)
        # right column: VALUE knob, EDIT / WRITE / EXIT
        right = tk.Frame(pf, bg=PANEL)
        right.place(x=106 + self.LCD_W + 14, y=8, width=PANEL_W - self.LCD_W
                    - 130, height=PANEL_H - 16)
        self.value_knob = Knob(right, 62, 'VALUE', self.turn_value,
                               on_press=self.press_enter, sub='● ENTER')
        self.value_knob.pack(pady=(0, 8))
        self.btn_edit = PanelButton(right, 'EDIT', self.press_edit, w=70)
        self.btn_write = PanelButton(right, 'WRITE', self.save, w=70)
        self.btn_exit = PanelButton(right, 'EXIT', self.press_exit, w=70)
        for b in (self.btn_edit, self.btn_write, self.btn_exit):
            b.pack(pady=3)
        # mode buttons under the LCD
        modes = tk.Frame(pf, bg=PANEL)
        modes.place(x=106, y=self.LCD_H + 20, width=self.LCD_W + 8, height=50)
        tk.Label(modes, text='MODE', bg=PANEL, fg='#c8c8cc',
                 font=F_PANEL).pack()
        row = tk.Frame(modes, bg=PANEL)
        row.pack()
        self.mode_btns = {}
        for m, lab in MODE_LABELS:
            b = PanelButton(row, lab, lambda m=m: self.set_mode(m), w=104)
            b.pack(side='left', padx=3)
            self.mode_btns[m] = b
        logo = tk.Frame(pf, bg=PANEL)
        logo.place(x=106 + self.LCD_W + 12, y=self.LCD_H + 20,
                   width=PANEL_W - self.LCD_W - 124, height=50)
        tk.Label(logo, text='MPS-10', bg=PANEL, fg='#e8e8ec',
                 font=(FONT, 13, 'bold')).pack(anchor='w')
        tk.Label(logo, text='EDITOR', bg=PANEL, fg='#8a8a92',
                 font=(FONT, 7, 'bold')).pack(anchor='w')

    def _bind_keys(self):
        def guard(fn):
            def h(e):
                if isinstance(self.focus_get(), tk.Entry):
                    return
                fn(e)
            return h

        def guard_tree(fn):
            def h(e):
                if isinstance(self.focus_get(), (tk.Entry, ttk.Treeview)):
                    return
                fn(e)
            return h
        self.bind('<Up>', guard_tree(
            lambda e: self.page and self.page.cursor(-1)))
        self.bind('<Down>', guard_tree(
            lambda e: self.page and self.page.cursor(1)))
        self.bind('<Left>', guard(lambda e: self.turn_page(-1)))
        self.bind('<Right>', guard(lambda e: self.turn_page(1)))
        self.bind('<Return>', guard_tree(lambda e: self.press_enter()))
        self.bind('<Escape>', guard(lambda e: self.press_exit()))
        for k, d in (('plus', 1), ('equal', 1), ('minus', -1),
                     ('KP_Add', 1), ('KP_Subtract', -1)):
            self.bind('<%s>' % k, guard(lambda e, d=d: self.turn_value(d)))
        self.bind('<Prior>', guard(lambda e: self.step_record(-1)))
        self.bind('<Next>', guard(lambda e: self.step_record(1)))
        self.bind('<Control-s>', lambda e: self.save())
        self.bind('<space>', guard(lambda e: self.stop_all()))
        self.bind('<o>', guard(lambda e: self.toggle_pad()))
        for k in ('Delete', 'BackSpace'):
            self.bind('<%s>' % k, guard(lambda e: isinstance(
                self.page, (BlockLayoutPage, LayerListPage)) and
                self.remove_blocks()))
        self.bind('<O>', guard(lambda e: self.toggle_pad()))
        self.bind('<Command-s>', lambda e: self.save())

    # ---- bank ------------------------------------------------------------
    def _ask_for_bank(self):
        self.flash('Open a bank folder: MPS_10/ALL_DATA2/<name> on the USB '
                   'stick (File > Open bank...).', ms=0)

    def load_bank(self, path):
        if not os.path.isdir(path):
            messagebox.showerror('Open bank', 'Not a folder: %s' % path)
            return
        self.bank = Bank(path)
        self.history = UN.History(self.bank)
        self._next_label = None
        self.path_var.set(path)
        self.kit_idx = 0
        self.pad_idx = 0
        self.sample_idx = None
        self.inst_idx = None
        self.select_pad_silent(0)
        self.redraw_pads()
        self.render_lcd()
        self.update_status()

    def browse(self):
        d = filedialog.askdirectory(
            title='Choose an MPS-10 bank folder (contains user_kit.dat)',
            initialdir=self.bank.path if self.bank else os.path.expanduser('~'))
        if d:
            if self.bank and self.bank.dirty and not messagebox.askyesno(
                    'Unsaved changes', 'Discard unsaved changes and open '
                    'another bank?'):
                return
            self.load_bank(d)

    def save(self):
        if self.bank is None:
            return
        if not self.bank.needs_save():
            self.flash('WRITE: nothing to save, no changes.')
            return
        msg = ('Write the edited .dat files back to the bank?\n\n'
               'A timestamped backup of each file is made first, and each '
               'file\'s checksum is recomputed so the MPS-10 accepts it.')
        if not messagebox.askokcancel('WRITE', msg, parent=self):
            return
        results = self.bank.save_all()
        lines = ['%s -> %s' % (kind, note) for kind, _b, note in results]
        messagebox.showinfo('Saved', '\n'.join(lines), parent=self)
        self.after_param_change(None, rebuild=True)

    def save_copy(self):
        if self.bank is None:
            return
        d = filedialog.askdirectory(title='Save a copy of the edited files to',
                                    initialdir=os.path.expanduser('~'))
        if d:
            written = self.bank.save_copy(d)
            messagebox.showinfo('Save copy', 'Wrote %d file(s) to:\n%s'
                                % (len(written), d), parent=self)

    def revert(self):
        if self.bank is None or not self.bank.dirty:
            self.flash('Nothing to revert.')
            return
        if messagebox.askyesno('Revert', 'Discard all unsaved changes?',
                               parent=self):
            self.bank.discard_new_wavs()
            self.bank.load()
            if self.history is not None:
                self.history.reset()
            self.after_param_change(None, rebuild=True)

    def backup_now(self):
        if self.bank is None:
            return
        try:
            p = MB.create_backup(self.bank.path, 'manual')
        except Exception as e:
            messagebox.showerror('Backup', str(e), parent=self)
            return
        self.flash('Backup: %s' % (os.path.basename(p) if p else
                                   'unchanged since the last one'))

    def update_status(self):
        b = self.bank
        if b is None:
            self.status_var.set('No bank loaded.')
            return
        rp = os.path.basename(b.backup_path) if b.backup_path else None
        rp_txt = ('   |   restore point: %s' % rp) if rp else ''
        if not b.dirty:
            bad = b.bad_checksums()
            cs_txt = ('   |   WRONG CHECKSUM on disk: %s (WRITE fixes it)'
                      % ', '.join(bad)) if bad else ''
            self.status_var.set('No unsaved changes.%s%s' % (rp_txt, cs_txt))
        else:
            parts = ['%s (%d bytes)' % (k, b.changed_bytes(k))
                     for k in sorted(b.dirty)]
            self.status_var.set('UNSAVED: %s   press WRITE to save%s'
                                % (', '.join(parts), rp_txt))
        self.btn_write.set_lit(b.needs_save(), LED_RED)
        self._update_undo_ui()

    def flash(self, text, ms=4000):
        self.status_var.set(text)
        if self._flash_job:
            self.after_cancel(self._flash_job)
            self._flash_job = None
        if ms:
            self._flash_job = self.after(ms, self.update_status)

    # ---- pads ------------------------------------------------------------
    def pad_inst_number(self, p):
        if self.bank is None or not self.bank.is_loaded('kit'):
            return 0
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        return F.get_field(self.bank.buf['kit'], o, 'u16')

    def _user_inst_repeat(self, ii):
        buf = self.bank.buf.get('instrument')
        if buf is None or not F.is_valid(buf, 'instrument', ii):
            return False
        o = F.record_offset('instrument', ii)
        return buf[o + F.OSC1_BASE + 1] == 2 or \
            (buf[o + 27] and buf[o + F.OSC2_BASE + 1] == 2)

    def pad_led(self, p):
        num = self.pad_inst_number(p)
        kind = Bank.inst_kind(num)
        if kind == 'off':
            return GREEN
        if kind == 'user' and self._user_inst_repeat(num - F.INST_USER_BASE):
            return CYAN
        return MAGENTA

    def pad_sound_type(self, p):
        num = self.pad_inst_number(p)
        kind = Bank.inst_kind(num)
        if kind == 'off':
            return '● No assignment'
        if kind == 'user':
            return ('● Repeat' if self._user_inst_repeat(
                num - F.INST_USER_BASE) else '■ One Shot') + '  (user INST)'
        return '■ %s INST' % kind.capitalize()

    def redraw_pads(self):
        self.midi_schedule()
        self._redraw_pads()

    def _redraw_pads(self):
        c = self.unit
        c.delete('pads')
        for p, (x0, y0, x1, y1) in self.rects.items():
            tag = ('pads', 'pad%d' % p)
            sel = (p == self.pad_idx)
            small = p >= 10 or p >= 6 and p <= 9
            picked = p in self.sel_pads
            c.create_rectangle(x0, y0, x1, y1, fill=PAD_FACE,
                               outline='#ffd27a' if picked else
                               (PAD_SEL if sel else '#0b0b0c'),
                               width=3 if sel or picked else 2, tags=tag)
            if p < 10:                                    # rubber hatch
                step = 14
                for k in range(int(x0) + step, int(x1 + (y1 - y0)), step):
                    xa, ya = k, y0 + 3
                    xb, yb = k - (y1 - y0 - 14), y1 - 11
                    if xb < x0 + 3:
                        yb = ya + (xa - x0 - 3)
                        xb = x0 + 3
                    if xa > x1 - 3:
                        ya = ya + (xa - (x1 - 3))
                        xa = x1 - 3
                    if ya < yb:
                        c.create_line(xa, ya, xb, yb, fill=PAD_HATCH, tags=tag)
            led = self.pad_led(p) if self.bank else GREEN
            lw = min(120, (x1 - x0) * 0.5)
            cx = (x0 + x1) / 2.0
            c.create_rectangle(cx - lw / 2, y1 - 9, cx + lw / 2, y1 - 4,
                               fill=led, outline='', tags=tag)
            label = PAD_NAMES[p]
            if 6 <= p <= 9:
                label = '%s  CC%d' % (label, p - 5)
            c.create_text(x0 + 10, y0 + 8, anchor='nw', text=label,
                          fill='#ffffff' if sel else '#bdbdc3',
                          font=F_PAD_NUM, tags=tag)
            if self.bank:
                num = self.pad_inst_number(p)
                name = self.bank.inst_label(num)
                tx, tw = cx, (x1 - x0) - 20
                ty = (y0 + y1) / 2.0 - (2 if small else 0)
                fnt = F_PAD_TXT if small else (FONT, 12, 'bold')
                if self.layout == 'compact' and p < 10:
                    ty = (y0 + 24 + y1 - 10) / 2.0   # under the number
                    tw = (x1 - x0) - 12
                    fnt = F_PAD_TXT
                elif p >= 10:            # A-D, pedal: name beside the label
                    if num == 0:
                        name = 'OFF'
                    lab_w = self._label_w(label) + 16
                    tx = (x0 + lab_w + x1) / 2.0
                    tw = x1 - x0 - lab_w - 8
                c.create_text(tx, ty,
                              text=name, width=tw,
                              fill='#7d7d84' if num == 0 else '#f0f0f3',
                              font=fnt, justify='center', tags=tag)
        c.tag_raise('pads')

    def _label_w(self, text):
        import tkinter.font as tkfont
        if not hasattr(self, '_pad_font'):
            self._pad_font = tkfont.Font(font=F_PAD_NUM)
        return self._pad_font.measure(text)

    def click_pad(self, p, event=None):
        if self.bank is None:
            return
        self.focus_area = 'pad'
        if event is not None and getattr(event, 'state', 0) & MULTI_MASK:
            if not self.sel_pads:
                self.sel_pads = {self.pad_idx}
            self.sel_pads ^= {p}
            if self.sel_pads:
                self.pad_idx = p if p in self.sel_pads else \
                    min(self.sel_pads)
            self._follow_pad()
            self._pad_press = None
            self.redraw_pads()
            self.render_lcd()
            return
        self.sel_pads = set()
        if event is not None:
            self._pad_press = (p, self.unit.canvasx(event.x),
                               self.unit.canvasy(event.y))
        vel = self.click_velocity(p, event)
        num = self.pad_inst_number(p)
        same = p == self.pad_idx and self.inst_idx is not None and \
            num == F.INST_USER_BASE + self.inst_idx
        self.pad_idx = p
        if not same:                    # keep the picked block on replays
            self._follow_pad()
        self.redraw_pads()
        self.render_lcd()
        self.play_pad(p, vel)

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
            self.flash('%s plays a %s INST: those sounds live inside the '
                       'MPS-10, so the editor cannot play them.'
                       % (PAD_LONG[p], kind))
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
        self._update_stop_led()

    def _update_stop_led(self):
        if hasattr(self, 'stop_led'):
            self.unit.itemconfigure(
                self.stop_led, fill=LED_RED if self.player.playing else LED_OFF)

    def destroy(self):
        try:
            self.midi_disconnect(quiet=True)
        except Exception:
            pass
        if getattr(self, '_flash_job', None):
            try:
                self.after_cancel(self._flash_job)
            except tk.TclError:
                pass
            self._flash_job = None
        if getattr(self, '_poll_job', None):
            try:
                self.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        super().destroy()

    def _schedule_poll(self):
        if self._poll_job is None:
            self._poll_job = self.after(150, self._poll)

    def _poll(self):
        self._poll_job = None
        busy = self.player.poll()
        self._update_stop_led()
        if busy:
            self._schedule_poll()

    def pad_to_inst(self, p):
        if self.bank is None:
            return
        self.pad_idx = p
        self._follow_pad()
        self.mode = 'inst'
        self.page_idx['inst'] = 0
        self.redraw_pads()
        self.render_lcd()

    def _follow_pad(self):
        num = self.pad_inst_number(self.pad_idx)
        if Bank.inst_kind(num) == 'user':
            self.inst_idx = num - F.INST_USER_BASE
            self.layer = self.block = 0

    def select_pad_silent(self, p):
        self.pad_idx = p
        self.redraw_pads()

    def select_pad_follow(self, p):
        self.pad_idx = p
        self._follow_pad()
        self.redraw_pads()

    def assign_inst_to_pad(self):
        if self.inst_idx is None:
            return
        self.label_next('Put INST on %s' % PAD_LONG[self.pad_idx])
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * self.pad_idx
        F.set_field(self.bank.buf['kit'], o, 'u16',
                    F.INST_USER_BASE + self.inst_idx)
        self.bank.mark_dirty('kit')
        self.after_param_change(None, rebuild=True)

    # ---- pad on / off ----------------------------------------------------
    def set_pad_inst(self, p, num, label=None):
        """Point pad *p* of the current kit at INST number *num* (0 = OFF)."""
        if self.bank is None or not self.bank.is_loaded('kit'):
            return
        cur = self.pad_inst_number(p)
        self.pad_idx = p
        if num == cur:
            self.select_pad_follow(p)
            self.render_lcd()
            return
        if num == 0 and cur:
            self._pad_last[(self.kit_idx, p)] = cur
        self.label_next(label or ('Turn %s off' % PAD_LONG[p] if num == 0
                                  else 'Set INST on %s' % PAD_LONG[p]))
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        F.set_field(self.bank.buf['kit'], o, 'u16', num)
        self.bank.mark_dirty('kit')
        self._follow_pad()
        self.flash('%s is OFF' % PAD_LONG[p] if num == 0 else '%s now plays %s'
                   % (PAD_LONG[p], self.bank.inst_label(num)))
        self.after_param_change(None, rebuild=True)

    def _inst_ok(self, num):
        kind = Bank.inst_kind(num)
        if kind == 'user':
            return F.is_valid(self.bank.buf['instrument'], 'instrument',
                              num - F.INST_USER_BASE)
        return kind != 'off'

    def pad_on_target(self, p):
        """INST an OFF pad gets when turned on: what it had before it was
        turned off, else the INST being edited; None = ask."""
        num = self._pad_last.get((self.kit_idx, p))
        if num and self._inst_ok(num):
            return num
        if self.inst_idx is not None and self.bank.is_loaded('instrument') \
                and self._inst_ok(F.INST_USER_BASE + self.inst_idx):
            return F.INST_USER_BASE + self.inst_idx
        return None

    def toggle_pad(self, p=None):
        """Turn a pad OFF, or back on with the INST it had (or the INST
        being edited). With nothing to turn on to, ask for an INST."""
        if self.bank is None or not self.bank.is_loaded('kit'):
            return
        p = self.pad_idx if p is None else p
        if self.pad_inst_number(p):
            return self.set_pad_inst(p, 0)
        num = self.pad_on_target(p)
        if num is None:
            return self.choose_pad_inst(p)
        self.set_pad_inst(p, num, 'Turn %s on' % PAD_LONG[p])

    def choose_pad_inst(self, p=None):
        if self.bank is None or not self.bank.is_loaded('kit'):
            return
        p = self.pad_idx if p is None else p
        Chooser(self, 'INST for %s' % PAD_LONG[p], self.inst_choices(),
                self.pad_inst_number(p), lambda v: self.set_pad_inst(p, v))

    def pad_menu(self, p, e):
        if self.bank is None or not self.bank.is_loaded('kit'):
            return 'break'
        self.select_pad_follow(p)
        self.render_lcd()
        num = self.pad_inst_number(p)
        m = tk.Menu(self, tearoff=0)
        if p not in self.sel_pads:
            self.sel_pads = set()
        if num:
            m.add_command(label='Turn %s OFF' % PAD_LONG[p],
                          command=lambda: self.set_pad_inst(p, 0))
        else:
            on = self.pad_on_target(p)
            m.add_command(label='Turn %s ON (%s)' % (
                PAD_LONG[p], self.bank.inst_label(on)) if on else
                'Turn %s ON...' % PAD_LONG[p],
                command=lambda: self.toggle_pad(p))
        m.add_command(label='Choose INST for %s...' % PAD_LONG[p],
                      command=lambda: self.choose_pad_inst(p))
        m.add_separator()
        self.focus_area = 'pad'
        m.add_command(label='Copy %s' % (PAD_LONG[p] if len(self.sel_pads) < 2
                                         else '%d pads' % len(self.sel_pads)),
                      command=self.copy)
        can = self.paste_label()
        m.add_command(label=can or 'Paste', command=self.paste,
                      state='normal' if can else 'disabled')
        m.add_separator()
        m.add_command(label='Edit pad', command=lambda: self.edit_pad(p))
        if Bank.inst_kind(num) == 'user':
            m.add_command(label='Edit its INST',
                          command=lambda: self.pad_to_inst(p))
            ii = num - F.INST_USER_BASE
            on2 = bool(self.bank.buf['instrument'][
                F.record_offset('instrument', ii) + 27])
            m.add_command(label='Turn its OSC2 %s' % ('off' if on2 else 'on'),
                          command=lambda: self.toggle_osc2(ii, not on2))
        self._pad_ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def edit_pad(self, p):
        self.pad_idx = p
        self._follow_pad()
        self.mode = 'kit'
        self.page_idx['kit'] = 2                          # PAD EDIT
        self.redraw_pads()
        self.render_lcd()

    # ---- choices -----------------------------------------------------------
    def user_inst_choices(self):
        buf = self.bank.buf.get('instrument')
        return [(i, 'U%04d  %s' % (i, F.read_name(buf, 'instrument', i)))
                for i in self.bank.valid_indices('instrument')]

    def inst_choices(self):
        out = [(0, '-- OFF --')]
        buf = self.bank.buf.get('instrument')
        for i in self.bank.valid_indices('instrument'):
            out.append((F.INST_USER_BASE + i, 'USER  %s'
                        % F.read_name(buf, 'instrument', i)))
        names = getattr(P, 'PRESET_INST_NAMES', []) if P else []
        mark = '' if getattr(P, 'PRESET_INST_NAMES_VERIFIED', False) else ' ?'
        for n, nm in enumerate(names):
            if n == 0:
                continue
            out.append((n, 'P%04d %s%s' % (n, nm, mark)))
        return out

    def sample_choices(self):
        out = [(0, '--- (no sample)')]
        buf = self.bank.buf.get('sample')
        for si in self.bank.valid_indices('sample'):
            out.append((F.SAMPLE_USER_BASE + si, '%04d  %s'
                        % (si, F.read_name(buf, 'sample', si))))
        return out

    def category_choices(self, bk):
        out = [(0x80 + ci, 'U%03d  %s' % (ci, self.bank.category_name(
            bk, 0x80 + ci))) for ci in self.bank.valid_indices(bk)]
        out += [(v, 'P%03d  (preset category)' % v) for v in range(0x80)]
        return out

    # ---- state setters -------------------------------------------------
    # ---- connected mode (MPS-10 over USB MIDI) ---------------------------
    def open_connected(self):
        w = self.conn_win
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            return w
        self.conn_win = ConnectedWindow(self)
        return self.conn_win

    def midi_set_opt(self, key, value):
        self.midi_opts[key] = value
        self.save_prefs({'midi': dict(self.midi_opts)})
        if key in ('follow_kit', 'live') and value:
            self._midi_sent = {}
            self.midi_schedule()

    def midi_connect(self, out_name, in_name=None, conn=None):
        """Open the ports (or use *conn*, for tests) and say hello."""
        self.midi_disconnect(quiet=True)
        try:
            c = conn or MIDI.Connection.open(out_name, in_name)
        except Exception as e:
            messagebox.showerror('Connected mode', str(e), parent=self)
            return None
        c.ch = clamp(int(self.midi_opts.get('channel', 10)), 1, 16) - 1
        c.g = c.ch
        self.midi = c
        # nothing is sent to the port until the MPS-10 answers the inquiry
        self.midi_info = {'port': out_name, 'inp': in_name,
                          'state': 'waiting'}
        self._midi_lost = None
        self._midi_sent = {}
        self._midi_t = 0
        self.save_prefs({'midi': dict(self.midi_opts, out=out_name,
                                      inp=in_name or '')})
        try:
            c.hello()
        except Exception as e:
            self.flash('MIDI: %s' % e)
        self._midi_poll()
        self._update_conn_ui()
        self._midi_ask_job = self.after(
            2500, lambda: self._midi_check_answer(c))
        self.flash('Asking %s for the MPS-10...' % out_name)
        return c

    def _cancel_job(self, name):
        j = getattr(self, name, None)
        setattr(self, name, None)
        if j:
            try:
                self.after_cancel(j)
            except (tk.TclError, ValueError):
                pass

    def midi_ready(self):
        return self.midi is not None and \
            self.midi_info.get('state') == 'ok'

    def _midi_check_answer(self, c):
        self._midi_ask_job = None
        if self.midi is c and self.midi_info.get('state') == 'waiting':
            self.midi_info['state'] = 'noanswer'
            self._update_conn_ui()
            self.flash('No answer from %s: is it the MPS-10, and is the '
                       'MPS-10 switched on?' % self.midi_info.get('port'),
                       10000)

    def midi_disconnect(self, quiet=False):
        c, self.midi = self.midi, None
        if not quiet:
            self._midi_lost = None
        for job in ('_midi_job', '_midi_poll_job', '_midi_ask_job'):
            self._cancel_job(job)
        if c is not None:
            try:
                c.send(MIDI.editor_command(1, c.g))
            except Exception:
                pass
            c.close()
            if not quiet:
                self.flash('Disconnected from the MPS-10.')
        if not quiet or c is not None:
            self._update_conn_ui()

    def _update_conn_ui(self):
        try:
            state = self.midi_info.get('state') if self.midi else None
            if self._midi_lost:
                self.conn_btn.configure(text='○ MPS-10 unplugged, waiting...',
                                        fg=WARN)
            elif state == 'ok':
                txt = '● MPS-10 connected'
                if self.midi_info.get('system'):
                    txt += ' (system %s)' % self.midi_info['system']
                self.conn_btn.configure(text=txt, fg=LCD_CURSOR)
            elif state == 'waiting':
                self.conn_btn.configure(text='◌ Waiting for the MPS-10...',
                                        fg=LCD_DIM)
            elif state == 'noanswer':
                self.conn_btn.configure(text='○ No answer from that port',
                                        fg=WARN)
            else:
                self.conn_btn.configure(text='○ MPS-10 not connected',
                                        fg='#8a8a92')
        except (tk.TclError, AttributeError):
            pass
        w = self.conn_win
        if w is not None:
            try:
                if w.winfo_exists():
                    w.refresh()
            except tk.TclError:
                pass

    def midi_schedule(self, ms=120):
        if getattr(self, 'midi', None) is None or \
                getattr(self, '_midi_job', None):
            return
        try:
            self._midi_job = self.after(ms, self.midi_push)
        except (tk.TclError, RuntimeError):
            self._midi_job = None

    def _kit_record(self, k=None):
        k = self.kit_idx if k is None else k
        a = F.record_offset('kit', k)
        return bytes(self.bank.buf['kit'][a:a + F.RECORD_SIZE['kit']])

    def _inst_record(self, ii):
        a = F.record_offset('instrument', ii)
        return bytes(self.bank.buf['instrument'][
            a:a + F.RECORD_SIZE['instrument']])

    def midi_push(self, force=False):
        """Make the device match the editor: switch to the editor's kit,
        then (live mode) send the kit and the user INSTs on its pads, but
        only what changed since the last send."""
        self._cancel_job('_midi_job')
        c = self.midi
        if not self.midi_ready() or self.bank is None or \
                not self.bank.is_loaded('kit'):
            return 0
        opts, sent, n = self.midi_opts, self._midi_sent, 0
        if force:
            sent.clear()
        try:
            k = self.kit_idx
            if (opts.get('follow_kit') or force) and sent.get('kit') != k:
                c.select_kit(k)
                n += 3
                sent.clear()
                sent['kit'] = k
                if opts.get('live') or force:   # let it load, then send
                    self._midi_job = self.after(150, self.midi_push)
                    return n
            if not (opts.get('live') or force):
                return n
            rec = self._kit_record()
            if sent.get('kitrec') != rec:
                c.send_current_kit(rec)
                n += 1
                sent['kitrec'] = rec
                for key in [x for x in sent if isinstance(x, int)]:
                    del sent[key]               # pads reloaded from memory
            if self.bank.is_loaded('instrument'):
                for p in range(15):
                    num = self.pad_inst_number(p)
                    if Bank.inst_kind(num) != 'user':
                        continue
                    ir = self._inst_record(num - F.INST_USER_BASE)
                    if sent.get(p) != ir:
                        c.send_current_inst(p, ir)
                        n += 1
                        sent[p] = ir
        except Exception as e:
            self.flash('MIDI send failed: %s' % e, 8000)
            return n
        if n and force:
            self.flash('Sent kit U%03d and %d INST(s) to the MPS-10.'
                       % (self.kit_idx + 1, max(0, n - 1)))
        return n

    def _midi_poll(self):
        self._cancel_job('_midi_poll_job')
        c = self.midi
        lost = getattr(self, '_midi_lost', None)
        if c is None and not lost:
            return
        self._midi_t = getattr(self, '_midi_t', 0) + 1
        if c is not None:
            for data in c.poll():
                self.midi_receive(data)
        real = c.mido is not None if c is not None else bool(lost)
        if real and self._midi_t % 50 == 0:          # every 2 s
            ins, outs = MIDI.list_ports(c.mido if c else None)
            if c is not None and self.midi_info.get('port') not in outs:
                port = (self.midi_info.get('port'),
                        self.midi_info.get('inp'))
                self.midi_disconnect(quiet=True)
                self._midi_lost = port
                self._update_conn_ui()
                self.flash('The MPS-10 was unplugged or switched off. It '
                           'reconnects when it comes back.', 10000)
            elif c is None and lost and lost[0] in outs:
                self._midi_lost = None
                self.midi_connect(lost[0], lost[1] if lost[1] in ins
                                  else None)
                return
        try:
            self._midi_poll_job = self.after(40, self._midi_poll)
        except tk.TclError:
            pass

    def midi_receive(self, data):
        m = MIDI.parse(data)
        c = self.midi
        if m is None or c is None:
            return
        k = m['kind']
        if k == 'identity':
            self.midi_info.update(m)
            self.midi_info['state'] = 'ok'
            c.g = m['channel']
            self._update_conn_ui()
            self.flash('Connected to the MPS-10 (system %s).' % m['system'])
            self.midi_schedule()
        elif k == 'result':
            if m['code'] not in (0, 0x10):
                self.flash('MPS-10 says: %s' % m['text'], 8000)
        elif k == 'cc' and m['cc'] == 0x20:
            self._midi_bank_lsb = m['value']
        elif k == 'program' and self.midi_opts.get('follow_device'):
            if self._midi_bank_lsb in (None, 1) and \
                    0 <= m['program'] < 100 and m['program'] != self.kit_idx:
                self._midi_sent = {'kit': m['program']}   # no echo back
                self.set_kit(m['program'])
                self.flash('MPS-10 switched to kit U%03d'
                           % (m['program'] + 1))
        elif k == 'dump' and m['object'] == MIDI.O_CUR_KIT and \
                self._midi_want_kit:
            self._midi_want_kit = False
            rec = m['data']
            if len(rec) != F.RECORD_SIZE['kit']:
                return self.flash('MPS-10 sent a kit of %d bytes, expected '
                                  '%d.' % (len(rec), F.RECORD_SIZE['kit']))
            a = F.record_offset('kit', self.kit_idx)
            self.label_next('Get kit from the MPS-10')
            self.bank.buf['kit'][a:a + len(rec)] = rec
            self.bank.mark_dirty('kit')
            self._midi_sent['kitrec'] = bytes(rec)
            self.after_param_change(None, rebuild=True)
            self.flash("Loaded the MPS-10's current kit into U%03d "
                       '(unsaved, Undo to go back).' % (self.kit_idx + 1))

    def _need_midi(self):
        if not self.midi_ready():
            self.open_connected()
            self.flash('Connect to the MPS-10 first (Device > Connected '
                       'mode).')
            return False
        return self.bank is not None

    def midi_get_kit(self):
        if self._need_midi():
            self._midi_want_kit = True
            self.midi.request_current_kit()

    def midi_write_inst(self, ask=True):
        if not self._need_midi():
            return False
        ii = self.inst_idx
        if ii is None:
            return self.flash('Pick a user INST first.')
        name = F.read_name(self.bank.buf['instrument'], 'instrument', ii)
        if ask and not messagebox.askyesno(
                'Write INST', 'Write INST U%04d "%s" into the MPS-10\'s '
                'memory?\n\nThis replaces user INST U%04d on the device. '
                'Its samples must already be on the device (samples cannot '
                'go over MIDI).' % (ii, name, ii), parent=self):
            return False
        self.midi.write_inst(ii, self._inst_record(ii))
        self.flash('Wrote INST U%04d to the MPS-10.' % ii)
        return True

    def midi_write_kit(self, ask=True):
        if not self._need_midi():
            return False
        k = self.kit_idx
        name = F.read_name(self.bank.buf['kit'], 'kit', k)
        if ask and not messagebox.askyesno(
                'Write kit', 'Write kit U%03d "%s" into the MPS-10\'s '
                'memory?\n\nThis replaces user kit U%03d on the device. '
                'The INSTs it uses are not written: use "Write this INST" '
                'for those.' % (k + 1, name, k + 1), parent=self):
            return False
        self.midi.write_kit(k, self._kit_record(k))
        self.flash('Wrote kit U%03d to the MPS-10.' % (k + 1))
        return True

    def set_kit(self, k):
        self.kit_idx = k
        self.redraw_pads()
        if self.page and isinstance(self.page, KitTopPage):
            self.page.list.show(k)
            self.render_lcd()
        else:
            self.render_lcd()

    def set_inst(self, i):
        if i != self.inst_idx:
            self.sel_blocks = set()
        self.inst_idx = i
        self.layer = self.block = 0

    def toggle_osc2(self, ii=None, on=None):
        """Turn the INST's OSC2 on or off (its blocks are kept, so turning
        it back on brings them back)."""
        ii = self.inst_idx if ii is None else ii
        if ii is None or self.bank is None or \
                not self.bank.is_loaded('instrument'):
            return None
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', ii) + 27
        on = (not buf[o]) if on is None else bool(on)
        if bool(buf[o]) == on:
            return on
        self.label_next('OSC2 %s' % ('on' if on else 'off'))
        buf[o] = 1 if on else 0
        self.bank.mark_dirty('instrument')
        if not on and self.osc == 1 and ii == self.inst_idx:
            self.osc = 0
            self.sel_blocks = set()
            self.layer = self.block = 0
        self.after_param_change(None, rebuild=True)
        self.flash('OSC2 of %s is %s.' % (F.read_name(
            buf, 'instrument', ii), 'ON' if on else 'OFF (its blocks are '
            'kept; turn it on to get them back)'))
        return on

    def osc2_menu(self, e):
        if self.inst_idx is None:
            return 'break'
        on = bool(self.bank.buf['instrument'][
            F.record_offset('instrument', self.inst_idx) + 27])
        m = tk.Menu(self, tearoff=0)
        m.add_command(label='Turn OSC2 %s' % ('off' if on else 'on'),
                      command=lambda: self.toggle_osc2(on=not on))
        self._osc2_menu = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def set_osc(self, o):
        self.osc = o
        self.sel_blocks = set()
        self.layer = self.block = 0
        self.render_lcd()

    def set_layer(self, l):
        self.layer = clamp(l, 0, 7)

    def set_block(self, b):
        self.block = clamp(b, 0, 7)

    def step_record(self, d):
        """KIT +/- : next/previous KIT, INST or SAMPLE depending on mode."""
        if self.bank is None:
            return
        if self.mode == 'inst':
            ids = self.bank.valid_indices('instrument')
            if ids:
                cur = self.inst_idx if self.inst_idx in ids else ids[0]
                self.set_inst(ids[clamp(ids.index(cur) + d, 0, len(ids) - 1)])
            self.render_lcd()
        elif self.mode == 'sample':
            ids = self.bank.valid_indices('sample')
            if ids:
                cur = self.sample_idx if self.sample_idx in ids else ids[0]
                self.sample_idx = ids[clamp(ids.index(cur) + d, 0, len(ids) - 1)]
            self.render_lcd()
        else:
            self.set_kit(clamp(self.kit_idx + d, 0, F.KIT_COUNT - 1))

    def new_instrument(self):
        name = simpledialog.askstring('New INST', 'Name for the new INST:',
                                      initialvalue='NEW INST', parent=self)
        if not name or not name.strip():
            return
        self.label_next('New INST')
        try:
            idx = self.bank.new_instrument(name)
        except ValueError as e:
            messagebox.showerror('New INST', str(e), parent=self)
            return
        self.set_inst(idx)
        self.mode = 'inst'
        self.page_idx['inst'] = 0
        self.after_param_change(None, rebuild=True)

    def import_preset(self, path=None):
        """A drum preset (Ableton Drum Rack .adg) -> INSTs + kit."""
        self.label_next('Import drum preset')
        if self.bank is None or not self.bank.is_loaded('instrument'):
            return None
        if path is None:
            path = filedialog.askopenfilename(
                title='Choose a drum preset (Ableton Drum Rack .adg)',
                filetypes=[('Ableton Drum Rack', '*.adg'),
                           ('All files', '*.*')])
        if not path:
            return None
        try:
            pads = PR.read_adg(path)
        except Exception as e:                 # bad XML / not gzip
            messagebox.showerror('Import preset', 'Could not read %s:\n%s'
                                 % (os.path.basename(path), e), parent=self)
            return None
        if not any(p.zones for p in pads):
            missing = sum(p.missing for p in pads)
            messagebox.showinfo('Import preset', 'No usable pads in this '
                                'preset%s.' % (' (%d WAVs not found next to '
                                               'it)' % missing if missing
                                               else ''), parent=self)
            return None
        return BatchImportDialog(self, os.path.dirname(path), preset=path)

    def save_to_usb(self, drive=None):
        if self.bank is None:
            return None
        return UsbExportDialog(self, drive)

    def new_inst_from_wavs(self, paths=None):
        self.label_next('New INST from WAVs')
        """Quick INST: pick 1-16 WAVs, preview the layout, create."""
        if self.bank is None or not self.bank.is_loaded('instrument'):
            return
        if paths is None:
            paths = filedialog.askopenfilenames(
                title='Choose 1-16 WAV files for the new INST',
                filetypes=[('WAV audio', '*.WAV *.wav'), ('All files', '*.*')])
        paths = [p for p in (paths or ()) if MI.is_wav(p)]
        if paths:
            return QuickInstDialog(self, paths)

    def import_folder(self, root=None):
        """Batch: one INST per instrument folder, then kits."""
        self.label_next('Import WAV folder')
        if self.bank is None or not self.bank.is_loaded('instrument'):
            return
        if root is None:
            root = filedialog.askdirectory(
                title='Choose a folder of WAVs (sub-folders are searched)')
        if not root:
            return
        if not MI._has_wavs(root):
            messagebox.showinfo('Import folder', 'No WAV files in:\n%s'
                                % root, parent=self)
            return
        return BatchImportDialog(self, root)

    def import_wav(self):
        src = filedialog.askopenfilename(
            title='Import WAV', filetypes=[('WAV audio', '*.WAV *.wav'),
                                           ('All files', '*.*')])
        if not src:
            return
        try:
            idx, dest, fmt = self.bank.import_wav(src)
        except ValueError as e:
            messagebox.showerror('Import WAV', str(e), parent=self)
            return
        self.sample_idx = idx
        self.mode = 'sample'
        self.page_idx['sample'] = 1
        self.after_param_change(None, rebuild=True)
        if fmt != (48000, 2, 3):
            messagebox.showwarning(
                'Import WAV', 'Imported "%s" as sample %d.\n\nThis WAV is %d Hz'
                ' / %d ch / %d-byte; the MPS-10\'s own samples are 48000 Hz / '
                '2 ch / 24-bit, so it may play back differently.'
                % (os.path.basename(dest), idx, fmt[0], fmt[1], fmt[2]),
                parent=self)

    # ---- controls ------------------------------------------------------
    def set_mode(self, m):
        if self.bank is None:
            return
        if m == 'inst' and self.inst_idx is None:
            self._follow_pad()
        self.mode = m
        self.page_idx[m] = 0
        self.render_lcd()

    def goto_page(self, i):
        self.page_idx[self.mode] = clamp(i, 0, len(MODES[self.mode]) - 1)
        self.render_lcd()

    def turn_page(self, d, shift=False):
        if self.bank is None:
            return
        n = len(MODES[self.mode])
        self.page_idx[self.mode] = (self.page_idx[self.mode] + d) % n
        self.render_lcd()

    def turn_value(self, d, shift=False):
        if self.page:
            self.page.value(d, shift)

    def press_enter(self):
        if self.page:
            self.page.enter()

    def press_edit(self):
        if self.bank is None:
            return
        if self.page_idx[self.mode] == 0:
            self.goto_page(1)
        elif hasattr(self.page, 'enter_edit'):
            self.page.enter_edit()

    def press_exit(self):
        if self.page_idx[self.mode] > 0:
            self.goto_page(0)
        elif self.mode != 'kit':
            self.set_mode('kit')

    def _refresh_tables(self):
        w = self.tables_win
        if w is not None:
            try:
                if w.winfo_exists():
                    w.refresh()
            except tk.TclError:
                self.tables_win = None

    def after_param_change(self, p, rebuild=False):
        if p is not None and getattr(p, 'label', None) and \
                p.kind not in ('action', 'info', 'header'):
            self.commit('Change %s' % p.label)
        else:
            self.commit()
        if self.bank:
            self.update_status()
            self.redraw_pads()
        if self.tables_win is not None:
            self.after_idle(self._refresh_tables)
        if rebuild or (p is not None and p.rebuild):
            self.render_lcd()
        else:
            if self.page:
                self.page.refresh()
            if self.inspector is not None and self.v_insp.get():
                self.inspector.refresh()
            self._usage = None

    # ---- LCD -----------------------------------------------------------
    def render_lcd(self):
        self.commit()                    # record any edit not yet recorded
        for w in self.lcd.winfo_children():
            w.destroy()
        for m, b in self.mode_btns.items():
            b.set_lit(m == self.mode)
        if self.bank is None:
            tk.Label(self.lcd, text='MPS-10', bg=LCD_BG, fg=LCD_FG,
                     font=F_LCD_BIG).pack(pady=(90, 4))
            tk.Label(self.lcd, text='No bank loaded.\nUse File > "Open bank..." and '
                     'pick a folder like\nMPS_10/ALL_DATA2/User01',
                     bg=LCD_BG, fg=LCD_DIM, font=F_LCD).pack()
            self.page = None
            return
        pages = MODES[self.mode]
        idx = self.page_idx[self.mode]
        self.page = pages[idx](self)
        hdr = tk.Frame(self.lcd, bg=LCD_BG, height=30)
        hdr.pack(fill='x')
        hdr.pack_propagate(False)
        tk.Label(hdr, text=self.page.title, bg=LCD_BG, fg=LCD_FG,
                 font=F_LCD_TITLE).pack(side='left', padx=6)
        self.page.header_extra(hdr)
        foot = tk.Canvas(self.lcd, height=24, bg=LCD_TAB, highlightthickness=0)
        foot.pack(side='bottom', fill='x')
        body = tk.Frame(self.lcd, bg=LCD_BG)
        body.pack(fill='both', expand=True)
        self._block_grids = [g for g in self._block_grids
                             if g[0].winfo_exists()]
        self._layer_lists = [g for g in self._layer_lists
                             if g[0].winfo_exists()]
        self.page.render(body)
        self._draw_tabs(foot, pages, idx)
        self._side_rebuild()

    def _side_rebuild(self):
        self._usage = None
        if self.inspector is not None and self.v_insp.get():
            self.inspector.rebuild()
        if self.library is not None and self.v_lib.get():
            self.library.refresh()

    def _draw_tabs(self, foot, pages, idx):
        foot.create_text(10, 12, text='↻', fill=LCD_CURSOR,
                         font=(FONT, 12, 'bold'))
        n = len(pages)
        x0, w = 22, (self.LCD_W - 26) / float(n)
        small = n > 5
        for i, pg in enumerate(pages):
            x = x0 + i * w
            on = i == idx
            tag = 'tab%d' % i
            foot.create_rectangle(x, 0, x + w, 24, fill=LCD_TAB, outline='',
                                  tags=(tag,))
            foot.create_text(x + w / 2, 11, text=pg.tab, tags=(tag,),
                             fill=LCD_CYAN if on else '#9aa0ab',
                             font=(FONT, 8 if small else 10,
                                   'bold' if on else 'normal'))
            if on:
                foot.create_line(x + 3, 22, x + w - 3, 22, fill=LCD_CYAN,
                                 width=2)
            foot.tag_bind(tag, '<Button-1>', lambda e, i=i: self.goto_page(i))

    def _on_close(self):
        if self.bank and self.bank.dirty:
            if not messagebox.askyesno('Unsaved changes',
                                       'You have unsaved changes. Quit anyway?',
                                       parent=self):
                return
        try:
            self.player.stop_all()
        except Exception:
            pass
        self.midi_disconnect(quiet=True)
        self.destroy()


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    app = App(path)
    app.mainloop()


if __name__ == '__main__':
    main()
