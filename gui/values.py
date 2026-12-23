"""Values you change where you see them, for the Library view: drag sideways
to change a number, click to type it, click a choice to switch or pick it.
An edit is one undo step, made through the same App calls as everywhere else.

ValueLayer puts such values on any canvas; ValueGrid is a canvas full of
them, in titled sections. What they show are the editor's own Params.
"""


import tkinter as tk
import tkinter.font as tkfont

from .theme import FONT, RIGHT_CLICK
from .util import clamp
from .widgets import Chooser, Menu, Param

# ------------------------------------------------------------- look --------
BG, CARD, FIELD = '#15171c', '#1c1f26', '#262a33'
HOVER, PICK, LINK = '#242833', '#2c4468', '#232c3b'
LINE, TEXT, DIM, FAINT = '#2b303a', '#eceef3', '#9aa2b1', '#666e7e'
ACCENT, ALERT = '#7db0ff', '#ffb454'
# sizes in pixels, so rows fit their text on every screen
F_NAME, F_BOLD = (FONT, -13), (FONT, -13, 'bold')
F_SUB, F_HEAD = (FONT, -11), (FONT, -12, 'bold')
F_COL, F_BIG = (FONT, -15, 'bold'), (FONT, -18, 'bold')

MIXED = '–'                         # the picked items differ
LONG_LIST = 24                      # more choices than this: with a search


def mix(a, b, t):
    """Colour *a* faded towards *b* (t = 0 gives a, 1 gives b)."""
    pa, pb = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return '#%02x%02x%02x' % tuple(int(x + (y - x) * t)
                                   for x, y in zip(pa, pb))


_FONTS = {}


def fit(widget, text, font, width):
    """*text* cut to *width* pixels, with '…' when something is left out."""
    key = (str(widget.winfo_toplevel()), font)
    f = _FONTS.get(key)
    try:
        full = f.measure(text)
    except (AttributeError, tk.TclError):       # first use, or a new window
        f = _FONTS[key] = tkfont.Font(root=widget, font=font)
        full = f.measure(text)
    if full <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        m = (lo + hi + 1) // 2
        if f.measure(text[:m] + '…') <= width:
            lo = m
        else:
            hi = m - 1
    return text[:lo].rstrip() + '…' if lo else ''


def together(params):
    """One Param that edits the same value of several items. It shows '–'
    while they differ."""
    first = params[0]
    if len(params) == 1:
        return first

    def show():
        vals = {p.get() for p in params}
        return first.display() if len(vals) == 1 else MIXED
    out = Param(first.label, first.kind, get=first.get,
                set=lambda v: [p.set(v) for p in params], lo=first.lo,
                hi=first.hi, step=first.step, parse=first.parse,
                opts=first.opts, choices=first.choices)
    out.display = show
    out.item = getattr(first, 'item', '') and '%d items' % len(params)
    if hasattr(first, 'default'):
        out.default = first.default
    return out


def parse_value(prm, text):
    """Raw value for typed *text*, kept inside the Param's range. Words the
    Param itself shows ('Off', 'Center') are understood."""
    text = text.strip()
    if prm.fmt:
        for v in (0, prm.lo, prm.hi):
            if prm.lo <= v <= prm.hi and \
                    str(prm.fmt(v)).lower() == text.lower():
                return v
    v = prm.parse(text) if prm.parse else int(round(float(
        text.lstrip('+'))))
    return clamp(v, prm.lo, prm.hi)


class ValueLayer(object):
    """The values on one canvas. The canvas' own drawing code calls begin()
    and then box() / bar() / action(); its mouse handlers ask press() etc.
    first, which say whether a value took the event."""

    def __init__(self, canvas, view, redraw):
        self.c, self.view, self.redraw = canvas, view, redraw
        self.cells = []
        self.held = None
        self.entry = None

    # ---- drawing -------------------------------------------------------
    def begin(self):
        self.cells = []

    def bar(self, prm, x0, y0, x1, y1, color, bg, text='%s', after=None):
        """A number as a filled bar; from the middle when it can be
        negative and positive (pan)."""
        c = self.c
        v = prm.get()
        c.create_rectangle(x0, y0, x1, y1, fill=mix(FIELD, '#000000', 0.25),
                           outline='')
        span = float(max(1, prm.hi - prm.lo))
        t = (clamp(v, prm.lo, prm.hi) - prm.lo) / span
        z = -prm.lo / span if prm.lo < 0 < prm.hi else 0
        a, b = sorted((x0 + (x1 - x0) * z, x0 + (x1 - x0) * t))
        if b > a or not z:              # a centred 0 needs no mark
            c.create_rectangle(a, y0, max(b, a + 2), y1, outline='',
                               fill=mix(color, bg, 0.45))
        c.create_text((x0 + x1) / 2, (y0 + y1) / 2, fill=TEXT, font=F_SUB,
                      text=fit(c, text % prm.display(), F_SUB, x1 - x0 - 4))
        self._add('bar', prm, x0, y0, x1, y1, after)

    def box(self, prm, x0, y0, x1, y1, text='%s', after=None, bg=FIELD):
        c = self.c
        many = prm.kind in ('enum', 'pick') and not self._switch(prm)
        pad = 7 if x1 - x0 > 60 else 3
        c.create_rectangle(x0, y0, x1, y1, fill=bg, outline='')
        c.create_text(x0 + pad, (y0 + y1) / 2, anchor='w', fill=TEXT,
                      font=F_SUB, text=fit(
                          c, text % prm.display(), F_SUB,
                          x1 - x0 - pad - (15 if many else 3)))
        if many:
            x, y = x1 - 11, (y0 + y1) / 2
            c.create_polygon(x - 3, y - 2, x + 3, y - 2, x, y + 2, fill=DIM)
        self._add('box', prm, x0, y0, x1, y1, after)

    def action(self, text, fn, x0, y0, x1, y1, bg=FIELD, fg=TEXT, tip=''):
        self.c.create_rectangle(x0, y0, x1, y1, fill=bg, outline='')
        self.c.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=fit(
            self.c, text, F_SUB, x1 - x0 - 4), fill=fg, font=F_SUB)
        self._add('action', fn, x0, y0, x1, y1, None)

    def _add(self, how, what, x0, y0, x1, y1, after):
        self.cells.append({'how': how, 'what': what, 'after': after,
                           'rect': (x0, y0, x1, y1)})

    @staticmethod
    def _switch(prm):
        return prm.kind == 'enum' and len(prm.opts) == 2

    # ---- mouse ---------------------------------------------------------
    def at(self, e):
        x, y = self.c.canvasx(e.x), self.c.canvasy(e.y)
        for cell in self.cells:
            x0, y0, x1, y1 = cell['rect']
            if x0 <= x <= x1 and y0 <= y <= y1:
                return cell
        return None

    def cursor(self, e):
        """Pointer shape over a value, None elsewhere."""
        cell = self.at(e)
        if cell is None:
            return None
        return 'sb_h_double_arrow' if cell['how'] != 'action' and \
            cell['what'].kind == 'num' else 'hand2'

    def press(self, e):
        cell = self.at(e)
        self.held = None
        if cell is None:
            return False
        self.view.save_typed()
        self.held = {'cell': cell, 'x': e.x, 'moved': False}
        if cell['how'] != 'action':
            self.held['start'] = cell['what'].get()
        return True

    def motion(self, e):
        h = self.held
        if h is None:
            return False
        cell = h['cell']
        prm = cell['what']
        if cell['how'] == 'action' or prm.kind != 'num':
            return True
        if not h['moved'] and abs(e.x - h['x']) < 4:
            return True
        h['moved'] = True
        if cell['how'] == 'bar':            # the bar's end follows the mouse
            x0, _y0, x1, _y1 = cell['rect']
            t = (self.c.canvasx(e.x) - x0) / float(x1 - x0)
            v = prm.lo + t * (prm.hi - prm.lo)
        else:
            step = max(1.0 / 3, min(prm.hi - prm.lo, 48000) / 400.0)
            v = h['start'] + (e.x - h['x']) * step
        v = clamp(int(round(v)), prm.lo, prm.hi)
        if v != prm.get():
            prm.set(v)
            self.view.redraw()
        return True

    def release(self, e):
        h, self.held = self.held, None
        if h is None:
            return False
        cell = h['cell']
        if h['moved']:
            if cell['what'].get() != h['start']:
                self._changed(cell)
        elif self.at(e) is not None and \
                self.at(e)['rect'] == cell['rect']:
            self.click(cell, e)
        return True

    def click(self, cell, e=None):
        prm = cell['what']
        if cell['how'] == 'action':
            prm()
        elif prm.kind == 'num':
            self.type_in(cell)
        elif self._switch(prm):
            a, b = (o[0] for o in prm.opts)
            self.put(cell, a if prm.get() == b else b)
        else:
            opts = prm.opts if prm.kind == 'enum' else prm.choices()
            if len(opts) > LONG_LIST:
                Chooser(self.view.app, prm.label, opts, prm.get(),
                        lambda v: self.put(cell, v))
                return
            m = Menu(self.c, tearoff=0)
            now = prm.get()
            for raw, lab in opts:
                m.add_command(label=('✓ ' if raw == now else '    ') + lab,
                              command=lambda v=raw: self.put(cell, v))
            x0, _y0, _x1, y1 = cell['rect']
            c = self.c
            self.view.popup(m, xy=(
                int(c.winfo_rootx() + x0 - c.canvasx(0)),
                int(c.winfo_rooty() + y1 - c.canvasy(0))))

    def menu(self, e):
        """Right-click on a value: back to its default."""
        cell = self.at(e)
        if cell is None or cell['how'] == 'action' or \
                not hasattr(cell['what'], 'default'):
            return False
        prm = cell['what']
        v = prm.default()
        if prm.kind == 'enum':
            lab = dict(prm.opts).get(v, v)
        else:
            lab = prm.fmt(v) if prm.fmt else v
        m = Menu(self.c, tearoff=0)
        m.add_command(label='Set %s to its default (%s)' % (prm.label, lab),
                      command=lambda: self.put(cell, v))
        self.view.popup(m, e)
        return True

    # ---- changing ------------------------------------------------------
    def put(self, cell, v):
        prm = cell['what']
        if v != prm.get() or prm.display() == MIXED:
            prm.set(v)
            self.view.redraw()
            self._changed(cell)

    def _changed(self, cell):
        app, prm = self.view.app, cell['what']
        item = getattr(prm, 'item', '')
        app.label_next('Change %s%s' % (prm.label, ' of %s' % item if item
                                        else ''))
        app.after_param_change(None)
        if cell['after']:
            cell['after']()

    def type_in(self, cell):
        """An edit box over the value. Return or leaving it saves, Esc does
        not, Up / Down step, Tab goes on to the next number."""
        prm, view, c = cell['what'], self.view, self.c
        x0, y0, x1, y1 = cell['rect']
        old = prm.display()
        v = tk.StringVar(value='' if old == MIXED else old)
        e = tk.Entry(c, textvariable=v, bg=BG, fg=TEXT, font=F_SUB,
                     insertbackground=TEXT, relief='flat', justify='center',
                     highlightthickness=1, highlightcolor=ACCENT,
                     highlightbackground=ACCENT)
        e.place(x=x0 - c.canvasx(0), y=y0 - c.canvasy(0), width=x1 - x0,
                height=y1 - y0)
        self.entry = e
        e.var = v
        state = {'open': True}

        def close():
            state['open'] = False
            self.entry = None
            if view._typing is not None and view._typing[1] is save:
                view._typing = None
            e.destroy()

        def save(_e=None):
            if not state['open']:
                return
            txt = v.get()
            close()
            if txt.strip() in ('', old):
                return
            try:
                val = parse_value(prm, txt)
            except ValueError:
                view.app.flash('%s: "%s" is not a value it can have.' % (
                    prm.label, txt))
                return
            self.put(cell, val)

        def done(_e=None):
            c.focus_set()
            save()
            return 'break'

        def cancel(_e=None):
            c.focus_set()
            close()
            return 'break'

        def step(d):
            try:
                v.set(_text(prm, clamp(parse_value(prm, v.get()) +
                                       d * prm.step, prm.lo, prm.hi)))
            except ValueError:
                pass
            return 'break'

        def next_(d):
            nums = [x for x in self.cells if x['how'] != 'action' and
                    x['what'].kind == 'num']
            i = [x['rect'] for x in nums].index(cell['rect'])
            save()
            self.type_in(nums[(i + d) % len(nums)])
            return 'break'
        for seq, fn in (('<Return>', done), ('<Escape>', cancel),
                        ('<FocusOut>', save),
                        ('<Up>', lambda _e: step(1)),
                        ('<Down>', lambda _e: step(-1)),
                        ('<Tab>', lambda _e: next_(1)),
                        ('<Shift-Tab>', lambda _e: next_(-1))):
            e.bind(seq, fn)
        try:
            e.bind('<ISO_Left_Tab>', lambda _e: next_(-1))    # X11
        except tk.TclError:
            pass
        view._typing = (view.focus, save, lambda: True)
        e.focus_set()
        e.selection_range(0, 'end')
        return e


def _text(prm, v):
    return str(prm.fmt(v) if prm.fmt else v)


class ValueGrid(tk.Canvas):
    """Sections of labelled values that flow into as many columns as fit.
    A section is (title, [Param | (text, function, color)], cell width) and
    optionally how many cells belong together."""

    ROW, HEAD = 37, 19

    def __init__(self, parent, view, sections):
        super().__init__(parent, bg=CARD, highlightthickness=0, height=40)
        self.sections = sections
        self.v = ValueLayer(self, view, self.draw)
        self.bind('<Configure>', lambda e: self.draw())
        self.bind('<ButtonPress-1>', self.v.press)
        self.bind('<B1-Motion>', self.v.motion)
        self.bind('<ButtonRelease-1>', self.v.release)
        self.bind('<Motion>', lambda e: self.configure(
            cursor=self.v.cursor(e) or ''))
        for seq in RIGHT_CLICK:
            self.bind(seq, self.v.menu)
        for seq, d in (('<Button-4>', -1), ('<Button-5>', 1)):
            self.bind(seq, lambda e, d=d: self._scroll(d))
        self.bind('<MouseWheel>',
                  lambda e: self._scroll(-1 if e.delta > 0 else 1))

    def _scroll(self, d):
        if self.total > self.winfo_height():
            self.view_typed_done()
            self.yview_scroll(d, 'units')

    def view_typed_done(self):
        self.v.view.save_typed()

    def draw(self):
        self.delete('all')
        self.v.begin()
        w, y = max(self.winfo_width(), 100), 0
        for title, cells, want, *by in self.sections:
            self.create_text(0, y + 9, anchor='w', text=fit(
                self, title, F_HEAD, w), fill=DIM, font=F_HEAD)
            y += self.HEAD
            n = max(1, min(int(w // want), 15))
            if by and n > by[0]:            # keep sets of these on one line
                n -= n % by[0]
            cw = w / float(n)
            tall = any(not isinstance(x, tuple) for x in cells)
            rh = self.ROW if tall else 24
            for i, x in enumerate(cells):
                r, c = divmod(i, n)
                x0, y0 = c * cw, y + r * rh
                x1 = x0 + cw - 5
                if isinstance(x, tuple):
                    self.v.action(x[0], x[1], x0, y0, x1, y0 + 19,
                                  fg=x[2])
                    continue
                self.create_text(x0 + 1, y0 + 6, anchor='w', fill=FAINT,
                                 font=(FONT, -10),
                                 text=fit(self, x.label, (FONT, -10), cw - 6))
                draw = self.v.bar if x.kind == 'num' and \
                    x.hi - x.lo <= 200 else self.v.box
                if draw == self.v.bar:
                    draw(x, x0, y0 + 13, x1, y0 + 31, ACCENT, CARD)
                else:
                    draw(x, x0, y0 + 13, x1, y0 + 31)
            y += rh * ((len(cells) + n - 1) // n) + 3
        self.total = y
        self.configure(scrollregion=(0, 0, w, max(y, self.winfo_height())))
