"""Reusable widgets: panel buttons, knobs, the LCD parameter list and lists,
the chooser.
"""


import math
import sys
import tkinter as tk
from tkinter import ttk

import mps10_log as L

from .theme import (
    BTN, BTN_TEXT, FONT, F_LCD, F_LCD_S, F_LCD_TITLE, F_PANEL, LCD_BG,
    LCD_BOX, LCD_CURSOR, LCD_CYAN, LCD_DIM, LCD_FG, LCD_TAB, LED_RED,
    PANEL, PANEL_BG, PANEL_X, RIGHT_CLICK)
from .util import clamp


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
                 width=12, tip=None, preview=None):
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
        self.preview = preview      # pick: preview(raw) while choosing

    @property
    def selectable(self):
        return self.kind not in ('info', 'header')

    def takes(self, kind, v):
        """Whether a copied value *v* of a *kind* parameter fits here."""
        if kind != self.kind:
            return False
        if kind == 'num':
            return self.lo <= v <= self.hi
        if kind == 'enum':
            return v in [o[0] for o in self.opts]
        if kind == 'pick':
            return v in [c[0] for c in self.choices()]
        return True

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

    def set_enabled(self, on):
        """A greyed-out button does nothing when clicked."""
        if bool(on) != self.enabled:
            self.enabled = bool(on)
            self.configure(cursor='hand2' if on else '')
            self.draw()

    def _press(self, _e):
        if not self.enabled:
            return
        self._down = True
        self.draw()

    def _release(self, e):
        if not self.enabled:
            return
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
        self._hover, self.enabled = False, True
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<ButtonPress-1>', lambda e: self.enabled and
                  self.configure(bg=self.DOWN))
        self.bind('<ButtonRelease-1>', self._release)

    def set_enabled(self, on):
        """A greyed-out button does nothing when clicked."""
        self.enabled = bool(on)
        # a disabled Label is drawn in disabledforeground, whatever its fg
        self.configure(state='normal' if on else 'disabled',
                       disabledforeground='#66666c',
                       cursor='hand2' if on else '', bg=self._colour())

    def _colour(self):
        if not self.enabled:
            return self.BG
        if self.lit:
            return self.lit_color
        return self.HOVER if self._hover else self.BG

    def _set_hover(self, on):
        self._hover = on
        self.configure(bg=self._colour())

    def _release(self, e):
        if not self.enabled:
            return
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

    def __init__(self, app, title, choices, current, on_pick, multi=False,
                 on_preview=None):
        super().__init__(app)
        self.app, self.on_pick, self.multi = app, on_pick, multi
        self.on_preview = on_preview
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
        tip = ('Shift / Cmd-click to pick several, then Enter.'
               '    Esc = cancel') if multi else \
            'Enter / double-click = select    Esc = cancel'
        if on_preview is not None:
            tip = 'Click / arrow keys = listen.  ' + tip
            self.lb.bind('<<ListboxSelect>>', lambda e: self._preview())
        tk.Label(self, text=tip, bg=LCD_TAB, fg=LCD_DIM,
                 font=F_LCD_S).pack(fill='x')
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
        self._preview()

    def _preview(self):
        sel = self.lb.curselection()
        if self.on_preview is None or len(sel) != 1 or \
                sel[0] >= len(self.items):
            return
        try:
            self.on_preview(self.items[sel[0]])
        except Exception:
            pass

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
        p = self.params[k]
        if not p.selectable:            # a heading or a line of text
            return 'break'
        self.select(k)
        app = self.app
        m = Menu(self, tearoff=0)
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
                              state='disabled' if p.get() == dv else 'normal',
                              command=lambda: (p.set(dv),
                                               app.after_param_change(p)))
        if p.kind not in ('action', 'info', 'header') and p.get:
            m.add_separator()
            m.add_command(label='Copy value',
                          command=lambda: (
                              setattr(app, 'value_clip', (p.kind, p.get())),
                              app.flash('Copied %s: %s' % (p.label,
                                                           p.display()))))
            vc = getattr(app, 'value_clip', None)
            m.add_command(label='Paste value', state='normal' if vc and
                          p.takes(*vc) else 'disabled',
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
                    lambda v, p=p: (p.set(v), self.app.after_param_change(p)),
                    on_preview=p.preview)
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
                except (ValueError, TypeError, OverflowError):
                    self.app.bell()
                    self.app.after_idle(
                        self.app.flash, '%s: "%s" is not a value it can '
                        'have, so it was left as it was.' % (p.label, s),
                        6000)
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


class Menu(tk.Menu):
    """tk.Menu whose command, check and radio entries write their label to
    the run's log (mps10_log) when picked. Use it for every menu."""

    @staticmethod
    def _logged(kw):
        label = kw.get('label', '?')
        fn, var = kw.get('command'), kw.get('variable')

        def run(*a):
            val = ''
            if var is not None and hasattr(var, 'get'):
                try:
                    val = ' = %s' % (var.get(),)
                except tk.TclError:
                    pass
            L.log('Menu: %s%s', label, val)
            return fn(*a) if fn is not None else None
        kw['command'] = run
        return kw

    def add_command(self, cnf=None, **kw):
        return super().add_command(cnf, **self._logged(kw))

    def add_checkbutton(self, cnf=None, **kw):
        return super().add_checkbutton(cnf, **self._logged(kw))

    def add_radiobutton(self, cnf=None, **kw):
        return super().add_radiobutton(cnf, **self._logged(kw))

    def insert_command(self, index, cnf=None, **kw):
        return super().insert_command(index, cnf, **self._logged(kw))
