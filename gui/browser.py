"""The Library view (View > Library view): kits, instruments and samples as
three linked lists, with one search. It owes nothing to the MPS-10's own
screen: picking something narrows the lists to its right and lights up what
uses it on the left. Edits go through the same App actions as the other
views, so undo, saving and Connected mode work the same.

What the lists contain is worked out in utilities/mps10_browse.py.
"""


import tkinter as tk
import tkinter.font as tkfont

import mps10_audio as A
import mps10_browse as BR
import mps10_fields as F2
import mps10_format as F
from mps10_bank import Bank

from .tables import InstSpec, KitSpec, SampleSpec
from .theme import COPY_MASK, FONT, PAD_LONG, PAD_NAMES, RIGHT_CLICK
from .util import clamp, wav_peaks
from .wave_editor import WaveEditor
from .widgets import AutoScrollbar, Menu, _wheel_scroll

# ------------------------------------------------------------- look --------
BG, CARD, FIELD = '#15171c', '#1c1f26', '#262a33'
HOVER, PICK, LINK = '#242833', '#2c4468', '#232c3b'
LINE, TEXT, DIM, FAINT = '#2b303a', '#eceef3', '#9aa2b1', '#666e7e'
ACCENT, ALERT = '#7db0ff', '#ffb454'
TYPE_COLOR = {'kick': '#ef7d57', 'snare': '#f2c14e', 'tom': '#5fb3e6',
              'hat': '#8bd17c', 'cymbal': '#b79bf5', 'perc': '#f28cb1',
              'loop': '#4fd0c0', 'other': '#8b93a3'}
TYPE_NAME = dict(BR.TYPES)
# sizes in pixels, so rows fit their text on every screen
F_NAME, F_BOLD = (FONT, -13), (FONT, -13, 'bold')
F_SUB, F_HEAD = (FONT, -11), (FONT, -12, 'bold')
F_COL, F_BIG = (FONT, -15, 'bold'), (FONT, -18, 'bold')

KINDS = ('kit', 'inst', 'sample')
LIST_OF = {'kit': 'kit', 'inst': 'inst', 'finst': 'inst', 'sample': 'sample',
           'fsample': 'sample'}
STATUS = (('all', 'All'), ('used', 'In use'), ('unused', 'Not used'),
          ('problem', 'Needs attention'))
SHIFT = 0x0001


def mix(a, b, t):
    """Colour *a* faded towards *b* (t = 0 gives a, 1 gives b)."""
    pa, pb = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return '#%02x%02x%02x' % tuple(int(x + (y - x) * t)
                                   for x, y in zip(pa, pb))


def plural(n, word):
    return '%d %s%s' % (n, word, '' if n == 1 else 's')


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


class Chip(tk.Label):
    """A small flat button; on = highlighted."""

    def __init__(self, parent, text, command, color=ACCENT, **kw):
        kw.setdefault('padx', 9)
        super().__init__(parent, text=text, bg=FIELD, fg=TEXT, font=F_SUB,
                         pady=4, cursor='hand2', **kw)
        self.command, self.color, self.on = command, color, False
        self.enabled = True
        self.bind('<ButtonRelease-1>', self._go)

    def _go(self, e):
        if self.enabled and 0 <= e.x <= self.winfo_width() and \
                0 <= e.y <= self.winfo_height():
            self.command()

    def show(self, on=None, enabled=None):
        if on is not None:
            self.on = on
        if enabled is not None:
            self.enabled = enabled
        self.configure(bg=self.color if self.on else FIELD,
                       fg='#10131a' if self.on else
                       (TEXT if self.enabled else FAINT),
                       cursor='hand2' if self.enabled else 'arrow')


class RowList(tk.Frame):
    """A scrolling list of drawn rows; only the visible ones are drawn, so
    thousands of samples stay fast. A row is a dict: key (hashable), h
    (height), kind 'item' | 'head' | 'note', and draw(canvas, x0, y0, x1,
    y1) for items."""

    def __init__(self, parent, view, kind):
        super().__init__(parent, bg=BG)
        self.view, self.kind = view, kind
        self.rows, self.tops, self.total = [], [], 0
        self.sel, self.cursor, self.anchor = set(), None, None
        self.marks = None               # None, or the keys to light up
        self.hover = None
        self._drag = None
        self._job = None
        c = self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0,
                                    width=200, height=120, takefocus=1,
                                    yscrollincrement=16)
        c.pack(fill='both', expand=True)
        self.bar = AutoScrollbar(self, c, command=c.yview, width=9, bg='#3a404c',
                                 troughcolor=BG, activebackground='#566072',
                                 bd=0, relief='flat', highlightthickness=0)
        c.configure(yscrollcommand=self._scrolled)
        _wheel_scroll(c)
        c.bind('<Configure>', lambda e: self._region())
        c.bind('<<Peaks>>', lambda e: self.redraw())
        c.bind('<ButtonPress-1>', self._press)
        c.bind('<B1-Motion>', self._motion)
        c.bind('<ButtonRelease-1>', self._release)
        c.bind('<Double-Button-1>', self._double)
        c.bind('<Motion>', self._hover)
        c.bind('<Leave>', lambda e: self._set_hover(None))
        for seq in RIGHT_CLICK:
            c.bind(seq, self._menu)
        for key, d in (('Up', -1), ('Down', 1), ('Prior', -10), ('Next', 10)):
            c.bind('<%s>' % key, lambda e, d=d: self._key(d))
        for key, d in (('Left', -1), ('Right', 1)):
            c.bind('<%s>' % key, lambda e, d=d: view.focus_list(kind, d))
        c.bind('<space>', lambda e: view.play_or_stop())
        c.bind('<Return>', lambda e: view.focus_name())
        for key in ('Delete', 'BackSpace'):
            c.bind('<%s>' % key, lambda e: view.delete_picked())

    def destroy(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        super().destroy()

    # ---- content -------------------------------------------------------
    def set_rows(self, rows):
        self.rows = rows
        self.tops, y = [], 0
        for r in rows:
            self.tops.append(y)
            y += r['h']
        self.total = y
        self._region()

    def items(self):
        """Keys in list order, each once (a sample can be in two layers)."""
        return list(dict.fromkeys(r['key'] for r in self.rows
                                  if r['kind'] == 'item'))

    def index(self, key):
        return next((i for i, r in enumerate(self.rows)
                     if r['kind'] == 'item' and r['key'] == key), None)

    def picked(self):
        """Selected keys, in list order."""
        return [k for k in self.items() if k in self.sel]

    def see(self, key):
        i = self.index(key)
        if i is None or not self.total:
            return
        c = self.canvas
        h = max(c.winfo_height(), 40)
        top, bot = self.tops[i], self.tops[i] + self.rows[i]['h']
        y = c.canvasy(0)
        if top < y or bot > y + h:
            # a little context above it
            c.yview_moveto(max(0, top - h // 4) / float(self.total))

    def _region(self):
        c = self.canvas
        c.configure(scrollregion=(0, 0, c.winfo_width(),
                                  max(self.total, c.winfo_height())))
        self.redraw()

    def _scrolled(self, a, b):
        self.bar.set(a, b)
        self.redraw()

    def redraw(self):
        if self._job is None:
            self._job = self.after_idle(self._draw)

    def _draw(self):
        self._job = None
        c = self.canvas
        c.delete('all')
        y0 = c.canvasy(0)
        y1 = y0 + c.winfo_height()
        w = c.winfo_width()
        for r, y in zip(self.rows, self.tops):
            if y + r['h'] < y0 or y > y1:
                continue
            if r['kind'] == 'head':
                self._draw_head(r, y, w)
            elif r['kind'] == 'note':
                c.create_text(14, y + 12, anchor='nw', text=r['text'],
                              fill=FAINT, font=F_SUB, width=w - 28)
            else:
                key = r['key']
                bg = PICK if key in self.sel else (
                    LINK if self.marks and key in self.marks else
                    HOVER if key == self.hover else BG)
                if bg != BG:
                    c.create_rectangle(0, y, w, y + r['h'], fill=bg,
                                       outline='')
                faint = self.marks is not None and key not in self.marks \
                    and key not in self.sel
                r['draw'](c, y, w, r['h'], bg, faint)

    def _draw_head(self, r, y, w):
        c, h = self.canvas, r['h']
        if r['key'] == self.hover:
            c.create_rectangle(0, y, w, y + h, fill=HOVER, outline='')
        x, my = 8 + r.get('indent', 0), y + h / 2
        if r['open']:
            c.create_polygon(x, my - 3, x + 8, my - 3, x + 4, my + 3,
                             fill=DIM)
        else:
            c.create_polygon(x + 1, my - 4, x + 7, my, x + 1, my + 4,
                             fill=DIM)
        x += 14
        if r.get('color'):
            c.create_rectangle(x, my - 5, x + 4, my + 5, fill=r['color'],
                               outline='')
            x += 10
        note = r.get('note', '')
        nw = 0
        if note:
            item = c.create_text(w - 14, my, anchor='e', text=note, fill=FAINT,
                                 font=F_SUB)
            a = c.bbox(item)
            nw = a[2] - a[0] + 8
        c.create_text(x, my, anchor='w', fill=TEXT if r.get('strong') else DIM,
                      font=F_HEAD, text=fit(c, r['text'], F_HEAD,
                                            w - x - nw - 14))

    # ---- mouse and keys ------------------------------------------------
    def _at(self, e):
        y = self.canvas.canvasy(e.y)
        for r, t in zip(self.rows, self.tops):
            if t <= y < t + r['h']:
                return r
        return None

    def _hover(self, e):
        r = self._at(e)
        self._set_hover(r['key'] if r and r['kind'] != 'note' else None)

    def _set_hover(self, key):
        if key != self.hover:
            self.hover = key
            self.canvas.configure(cursor='hand2' if key else '')
            self.redraw()

    def _press(self, e):
        self.canvas.focus_set()
        r = self._at(e)
        self._drag = None
        if r is None or r['kind'] == 'note':
            return
        if r['kind'] == 'head':
            self.view.toggle_group(r)
            return
        key = r['key']
        if e.state & SHIFT and self.anchor in self.items():
            keys = self.items()
            a, b = sorted((keys.index(self.anchor), keys.index(key)))
            self.sel = set(keys[a:b + 1])
        elif e.state & 0x000C:                  # Control or Command
            self.sel ^= {key}
            self.anchor = key
        elif key in self.sel and len(self.sel) > 1:
            # may be the start of dragging the whole selection
            self._drag = {'x': e.x_root, 'y': e.y_root, 'win': None,
                          'keys': self.picked(), 'single': key}
            return
        else:
            self.sel, self.anchor = {key}, key
        self.cursor = key
        self._drag = {'x': e.x_root, 'y': e.y_root, 'win': None,
                      'keys': self.picked(), 'single': None}
        self.view.picked(self.kind, key)

    def _motion(self, e):
        d = self._drag
        if not d or not d['keys'] or self.kind == 'kit':
            return
        if d['win'] is None:
            if abs(e.x_root - d['x']) + abs(e.y_root - d['y']) < 8:
                return
            d['win'] = self.view.ghost(self.view.label(d['keys']))
        d['win'].geometry('+%d+%d' % (e.x_root + 12, e.y_root + 8))
        self.view.map.hilite(e.x_root, e.y_root)

    def _release(self, e):
        d, self._drag = self._drag, None
        if not d:
            return
        if d['win'] is not None:
            d['win'].destroy()
            self.view.map.hilite(None, None)
            self.view.drop(d['keys'], e.x_root, e.y_root)
        elif d['single'] is not None:           # a plain click after all
            self.sel, self.anchor = {d['single']}, d['single']
            self.cursor = d['single']
            self.view.picked(self.kind, d['single'])

    def _double(self, e):
        r = self._at(e)
        if r is not None and r['kind'] == 'head':
            self.view.toggle_group(r)
        elif r is not None and r['kind'] == 'item':
            self._drag = None
            self.view.open_full(r['key'])

    def _menu(self, e):
        r = self._at(e)
        if r is None or r['kind'] != 'item':
            return 'break'
        self.canvas.focus_set()
        if r['key'] not in self.sel:
            self.sel, self.anchor = {r['key']}, r['key']
            self.cursor = r['key']
            self.view.picked(self.kind, r['key'], quiet=True)
        self.view.menu(self.picked(), e)
        return 'break'

    def _key(self, d):
        keys = self.items()
        if keys:
            i = keys.index(self.cursor) + d if self.cursor in keys else 0
            self.cursor = self.anchor = keys[clamp(i, 0, len(keys) - 1)]
            self.sel = {self.cursor}
            self.see(self.cursor)
            self.view.picked(self.kind, self.cursor)
        return 'break'


class KitMap(tk.Canvas):
    """Where the open kit's instruments sit: one cell per place you can hit.
    Click plays it, drag a cell onto another to swap them, drop instruments
    or samples from the lists to put them there."""

    COLS = 5

    def __init__(self, parent, view):
        super().__init__(parent, bg=CARD, highlightthickness=0, width=440,
                         height=170)
        self.view, self.app = view, view.app
        self.over = None
        self._drag = None
        self.bind('<Configure>', lambda e: self.draw())
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<B1-Motion>', self._motion)
        self.bind('<ButtonRelease-1>', self._release)
        for seq in RIGHT_CLICK:
            self.bind(seq, self._menu)

    def rect(self, p):
        w, h = max(self.winfo_width(), 200), max(self.winfo_height(), 90)
        cw, ch = w / float(self.COLS), h / 3.0
        r, c = divmod(p, self.COLS)
        return c * cw + 2, r * ch + 2, (c + 1) * cw - 2, (r + 1) * ch - 2

    def pad_at(self, x, y):
        for p in range(15):
            x0, y0, x1, y1 = self.rect(p)
            if x0 <= x <= x1 and y0 <= y <= y1:
                return p
        return None

    def draw(self):
        self.delete('all')
        br = self.view.br
        if br is None or not br.has('kit', self.app.kit_idx):
            return
        pads = {p: (n, t) for p, n, t in br.kit(self.app.kit_idx).pads}
        lit = self.view.lit_numbers()
        for p in range(15):
            x0, y0, x1, y1 = self.rect(p)
            num, typ = pads.get(p, (0, None))
            on = num and num in lit
            self.create_rectangle(
                x0, y0, x1, y1, fill=PICK if on else FIELD if num else BG,
                outline=ACCENT if p == self.over else LINE if num else FIELD,
                width=2 if p == self.over else 1)
            if num:
                self.create_rectangle(x0, y0, x0 + 4, y1,
                                      fill=TYPE_COLOR[typ], outline='')
            self.create_text(x0 + 11, y0 + 5, anchor='nw', text=PAD_NAMES[p],
                             fill=DIM if num else FAINT, font=F_SUB)
            if num:
                self.create_text(
                    x0 + 11, y1 - 6, anchor='sw', fill=TEXT, font=F_NAME,
                    text=fit(self, br.bank.inst_label(num), F_NAME,
                             x1 - x0 - 16))

    def hilite(self, xr, yr):
        p = None if xr is None else self.pad_at(xr - self.winfo_rootx(),
                                                yr - self.winfo_rooty())
        if p != self.over:
            self.over = p
            self.draw()

    def velocity(self, p, y):
        """As on the other views: by height when that setting is on."""
        app = self.app
        if app.prefs['click_velocity_mode'] == 'position':
            _x0, y0, _x1, y1 = self.rect(p)
            return clamp(int(round(127 * (y1 - y) / (y1 - y0))), 1, 127)
        return app.click_velocity(p)

    def _press(self, e):
        p = self.pad_at(e.x, e.y)
        if p is None or self.app.bank is None:
            return
        self.view.save_typed()
        self._drag = {'p': p, 'x': e.x, 'y': e.y, 'win': None}
        app = self.app
        app.pad_idx, app.sel_pads, app.focus_area = p, set(), 'pad'
        num = app.pad_inst_number(p)
        app._redraw_pads()
        if num:
            self.view.show_inst(num)
            app.play_pad(p, self.velocity(p, e.y))

    def _motion(self, e):
        d = self._drag
        if not d or not self.app.pad_inst_number(d['p']):
            return
        if d['win'] is None:
            if abs(e.x - d['x']) + abs(e.y - d['y']) < 8:
                return
            d['win'] = self.view.ghost(self.app.bank.inst_label(
                self.app.pad_inst_number(d['p'])))
        d['win'].geometry('+%d+%d' % (e.x_root + 12, e.y_root + 8))
        self.hilite(e.x_root, e.y_root)

    def _release(self, e):
        d, self._drag = self._drag, None
        if not d or d['win'] is None:
            return
        d['win'].destroy()
        self.hilite(None, None)
        q = self.pad_at(e.x, e.y)
        if q is not None and q != d['p']:
            self.app.move_pad(d['p'], q, copy=bool(e.state & COPY_MASK))

    def _menu(self, e):
        p, app = self.pad_at(e.x, e.y), self.app
        if p is None or app.bank is None or not app.bank.is_loaded('kit'):
            return 'break'
        app.pad_idx, app.sel_pads, app.focus_area = p, set(), 'pad'
        num, name = app.pad_inst_number(p), PAD_LONG[p].capitalize()
        m = Menu(self, tearoff=0)
        m.add_command(label='Choose an instrument for %s...' % name,
                      command=lambda: app.choose_pad_inst(p))
        if num:
            m.add_command(label='Take it off %s' % name,
                          command=lambda: app.set_pad_inst(p, 0))
        m.add_separator()
        m.add_command(label='Copy %s' % name, command=app.copy)
        can = app.paste_label()
        m.add_command(label=can or 'Paste', command=app.paste,
                      state='normal' if can else 'disabled')
        m.add_separator()
        m.add_command(label='Level, pan and more in the full editor',
                      command=lambda: self.view.leave(
                          lambda: app.edit_pad(p)))
        self.view.popup(m, e)
        return 'break'


class BrowserView(tk.Frame):
    """The whole view: search bar, three lists, and a card at the bottom
    with the open kit's places and the picked item."""

    HINT = 'Search kits, instruments and samples'

    def __init__(self, app):
        super().__init__(app.main, bg=BG)
        self.app = app
        self.br = None
        self.focus = None               # (kind, id) last picked
        self.scope_inst = None          # kit the instruments are narrowed to
        self.scope_sample = None        # ('kit' | 'inst', id) for samples
        self.status, self.types = 'all', set()
        self.sort = {'inst': 'type', 'sample': 'type'}
        self.open_groups, self.shut_groups = set(), set()
        self._seen = (None, None, None)
        self._refresh_job = self._search_job = None
        self._saving = False
        self._typing = None             # save() of the edit box in use
        self._peaks, self._wanted, self._peak_job = {}, [], None
        self._build_bar()
        self._build_card()
        self._build_lists()
        for w in (self, self.map):
            w.bind('<Escape>', lambda e: self.show_all())

    def destroy(self):
        for job in (self._refresh_job, self._search_job, self._peak_job):
            if job is not None:
                self.after_cancel(job)
        self._refresh_job = self._search_job = self._peak_job = None
        super().destroy()

    # ---- construction --------------------------------------------------
    def _build_bar(self):
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill='x', padx=12, pady=(10, 4))
        self.q = tk.StringVar()
        box = tk.Frame(bar, bg=FIELD, highlightthickness=1,
                       highlightbackground=LINE)
        box.pack(side='left')
        e = self.entry = tk.Entry(box, textvariable=self.q, width=34, bg=FIELD,
                                  fg=TEXT, insertbackground=TEXT,
                                  relief='flat', font=F_NAME,
                                  highlightthickness=0)
        e.pack(side='left', padx=(8, 4), pady=5)
        self.hint = tk.Label(e, text=self.HINT, bg=FIELD, fg=FAINT,
                             font=F_NAME, cursor='xterm')
        self.hint.place(x=0, rely=0.5, anchor='w')
        self.hint.bind('<Button-1>', lambda ev: e.focus_set())
        self.q.trace_add('write', lambda *a: self._typed())
        e.bind('<Escape>', lambda ev: self._clear_search())
        e.bind('<Down>', lambda ev: self._into_lists())
        e.bind('<Return>', lambda ev: self._into_lists())
        self.chips = {}
        row = tk.Frame(bar, bg=BG)
        row.pack(side='left', padx=(14, 0))
        for key, lab in STATUS:
            c = Chip(row, lab, lambda k=key: self.set_status(k),
                     ALERT if key == 'problem' else ACCENT)
            c.pack(side='left', padx=1)
            self.chips[key] = c
        self.save_chip = Chip(bar, 'Save', lambda: self.app.save(), '#ff8f6b')
        self.save_chip.pack(side='right')
        Chip(bar, 'Stop', self.app.stop_all).pack(side='right', padx=6)
        row = tk.Frame(self, bg=BG)
        row.pack(fill='x', padx=12, pady=(0, 6))
        self.type_chips = {}
        for key, lab in BR.TYPES:
            c = Chip(row, lab, lambda k=key: self.toggle_type(k),
                     TYPE_COLOR[key], padx=7)
            c.pack(side='left', padx=(0, 3))
            self.type_chips[key] = c
        self.trail = tk.Label(row, bg=BG, fg=DIM, font=F_SUB, anchor='e')
        self.trail.pack(side='right', fill='x', expand=True)
        self.all_chip = Chip(row, '✕ Show everything', self.show_all)

    def _build_lists(self):
        pw = tk.PanedWindow(self, orient='horizontal', bg=LINE, sashwidth=3,
                            bd=0, sashrelief='flat')
        pw.pack(fill='both', expand=True)
        self.panes = pw
        self.lists, self.titles, self.subs, self.sort_chips = {}, {}, {}, {}
        for kind, title, w in (('kit', 'Kits', 300),
                               ('inst', 'Instruments', 460),
                               ('sample', 'Samples', 460)):
            f = tk.Frame(pw, bg=BG)
            top = tk.Frame(f, bg=BG)
            top.pack(fill='x', padx=(12, 8), pady=(6, 4))
            lab = tk.Label(top, text=title, bg=BG, fg=TEXT, font=F_COL)
            lab.pack(side='left')
            self.titles[kind] = (lab, title)
            if kind in self.sort:
                c = Chip(top, '', lambda k=kind: self._sort_menu(k), padx=6)
                c.pack(side='right')
                self.sort_chips[kind] = c
            self.subs[kind] = tk.Label(top, bg=BG, fg=DIM, font=F_SUB,
                                       anchor='w')
            self.subs[kind].pack(side='left', padx=6, fill='x', expand=True)
            l = RowList(f, self, kind)
            l.pack(fill='both', expand=True)
            l.canvas.bind('<Escape>', lambda e: self.show_all())
            self.lists[kind] = l
            pw.add(f, width=w, minsize=180,
                   stretch='never' if kind == 'kit' else 'always')

    def _build_card(self):
        card = tk.Frame(self, bg=CARD, height=228)
        card.pack(side='bottom', fill='x')
        card.pack_propagate(False)
        tk.Frame(self, bg=LINE, height=1).pack(side='bottom', fill='x')
        left = tk.Frame(card, bg=CARD)
        left.place(relx=0, y=8, relwidth=0.5, relheight=1, height=-16)
        self.map_title = tk.Label(left, bg=CARD, fg=TEXT, font=F_HEAD,
                                  anchor='w')
        self.map_title.pack(fill='x', padx=12)
        self.map = KitMap(left, self)
        self.map.pack(fill='both', expand=True, padx=(10, 6), pady=(4, 0))
        self.detail = tk.Frame(card, bg=CARD)
        self.detail.place(relx=0.5, y=8, relwidth=0.5, relheight=1, height=-16)

    # ---- the bank changed ----------------------------------------------
    def refresh(self):
        """Read the bank again when Tk is idle (many edits redraw more than
        once)."""
        if self._refresh_job is None:
            self._refresh_job = self.after_idle(self.reload)

    def reload(self):
        self._refresh_job = None
        app, b = self.app, self.app.bank
        ok = b is not None and all(b.is_loaded(k) for k in (
            'kit', 'instrument', 'sample'))
        new = ok and (self.br is None or self.br.bank is not b)
        self.br = BR.Browse(b, app.usage()) if ok else None
        now = (app.kit_idx, app.inst_idx, app.sample_idx)
        was, self._seen = self._seen, now
        if not ok or new:
            self._forget()
        else:
            self._prune()
        if new:
            if not self.br.kit(app.kit_idx).empty:
                return self.picked('kit', ('kit', app.kit_idx), quiet=True)
        elif ok and was != now:
            # another part of the editor went somewhere (an import, undo,
            # the Tables window, the MPS-10 itself): follow it
            for i, kind in ((0, 'kit'), (2, 'sample'), (1, 'inst')):
                if was[i] != now[i] and now[i] is not None and \
                        self.br.has(kind, now[i]):
                    return self.picked(kind, (kind, now[i]), quiet=True,
                                       reveal=True)
        self.fill()

    def _forget(self):
        self.focus = self.scope_inst = self.scope_sample = None
        for l in self.lists.values():
            l.sel, l.cursor, l.anchor = set(), None, None

    def _prune(self):
        """Drop what an edit deleted from the selection and scopes."""
        has = self._has
        for l in self.lists.values():
            l.sel = {k for k in l.sel if has(k)}
        if self.focus and not has(self.focus):
            self.focus = None
        if self.scope_sample and not has(self.scope_sample):
            self.scope_sample = None

    def _has(self, key):
        return key[0] == 'fsample' or self.br.has(*key)

    # ---- picking -------------------------------------------------------
    def picked(self, kind, key, quiet=False, reveal=False):
        """*key* was clicked in the *kind* list. Lists to its right narrow
        to it, lists to its left light up what uses it; its own list never
        moves under the pointer."""
        self.save_typed()
        app, br = self.app, self.br
        l = self.lists[kind]
        if quiet and key not in l.sel:
            l.sel, l.cursor, l.anchor = {key}, key, key
        if key not in l.sel:                    # Cmd-click took it away
            key = next(iter(l.picked()), None)
        self.focus = key
        app.focus_area = 'lib:' + kind
        if key is None:
            return self.fill()
        typ, raw = key
        if len(l.sel) == 1:
            if kind == 'kit':
                self.scope_inst, self.scope_sample = raw, key
                self.lists['inst'].sel = set()
                self.lists['sample'].sel = set()
            elif kind == 'inst':
                self.scope_sample = key
                self.lists['sample'].sel = set()
            elif typ == 'sample':
                users = br.sample(raw).users
                self.lists['inst'].sel = {
                    k for k in self.lists['inst'].sel
                    if k[0] == 'inst' and k[1] in users}
        # tell the rest of the editor (Connected mode, Tables, full editor)
        if kind == 'kit' and raw != app.kit_idx:
            app.set_kit(raw)
        elif typ == 'inst':
            app.set_inst(raw)
        elif typ == 'sample':
            app.sample_idx = raw
        self._seen = (app.kit_idx, app.inst_idx, app.sample_idx)
        self.fill()
        self._light(kind)
        if reveal:
            self._reveal(kind, key)
        if not quiet and kind != 'kit' and len(l.sel) == 1 and \
                app.prefs['audio_on']:
            self.play(key)

    def _light(self, kind):
        """Scroll the lists on the left to the first item that uses it."""
        for other in KINDS[:KINDS.index(kind)]:
            l = self.lists[other]
            if l.marks and not (l.sel & l.marks):
                shown = [k for k in l.items() if k in l.marks]
                if shown:
                    l.see(shown[0])
        for other in KINDS[KINDS.index(kind) + 1:]:
            self.lists[other].canvas.yview_moveto(0)

    def _reveal(self, kind, key):
        """Make sure *key* can be seen: open its group, else drop filters."""
        l = self.lists[kind]
        if l.index(key) is None:
            g = self._group_of(kind, key)
            self.open_groups |= g
            self.shut_groups -= g
            self.fill()
        if l.index(key) is None:
            self.status, self.types = 'all', set()
            self.q.set('')
            self.fill()
        l.see(key)

    def _group_of(self, kind, key):
        if kind == 'kit':
            return {('kit', 'empty')}
        out = {(kind, 'rest')}
        if key[0] == 'sample':
            s = self.br.sample(key[1])
            out.add(('sample', 'fam', s.type, s.base.lower()))
        elif key[0] == 'inst':
            out.add(('inst', self.br.inst(key[1]).type))
        return out

    def show_inst(self, num):
        """Pick an instrument by its number (a cell of the kit map)."""
        user = Bank.inst_kind(num) == 'user'
        key = ('inst', num - F.INST_USER_BASE) if user else ('finst', num)
        if self.br is None or not self.br.has(*key):
            return
        if self.scope_inst != self.app.kit_idx:
            self.scope_inst = self.app.kit_idx
            self.lists['kit'].sel = {('kit', self.app.kit_idx)}
        self.lists['inst'].sel = {key}
        self.lists['inst'].cursor = self.lists['inst'].anchor = key
        self.picked('inst', key, quiet=True, reveal=True)
        self.app.focus_area = 'pad'

    def show_all(self):
        self.save_typed()
        self._forget()
        self.status, self.types = 'all', set()
        if self.q.get():
            self.q.set('')
        self.fill()
        return 'break'

    def focus_list(self, kind, d):
        """Left / Right: go to the next list, on what is picked there."""
        i = KINDS.index(kind) + d
        if 0 <= i < 3:
            l = self.lists[KINDS[i]]
            l.canvas.focus_set()
            if not l.sel:
                keys = [k for k in l.items() if not l.marks or k in l.marks]
                if keys:
                    l.sel, l.cursor, l.anchor = {keys[0]}, keys[0], keys[0]
                    l.see(keys[0])
                    self.picked(KINDS[i], keys[0])
        return 'break'

    # ---- searching and filters -----------------------------------------
    def _typed(self):
        if self.q.get():
            self.hint.place_forget()
        else:
            self.hint.place(x=0, rely=0.5, anchor='w')
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(120, self._search)

    def _search(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = None
        self.fill()

    def _clear_search(self):
        if self.q.get():
            self.q.set('')
        else:
            self.lists['inst'].canvas.focus_set()
        return 'break'

    def _into_lists(self):
        """From the search box to the first hit: an instrument if there is
        one, else a sample, else a kit."""
        if self._search_job:
            self._search()
        for kind in ('inst', 'sample', 'kit'):
            keys = self.lists[kind].items()
            if keys:
                l = self.lists[kind]
                l.canvas.focus_set()
                l.sel, l.cursor, l.anchor = {keys[0]}, keys[0], keys[0]
                self.picked(kind, keys[0])
                break
        return 'break'

    def focus_search(self):
        self.entry.focus_set()
        self.entry.selection_range(0, 'end')

    def set_status(self, key):
        self.status = 'all' if key == self.status else key
        self.fill()

    def toggle_type(self, key):
        self.types ^= {key}
        self.fill()

    def filtering(self):
        return bool(self.q.get().strip() or self.types or
                    self.status != 'all')

    def toggle_group(self, row):
        a, b = self.open_groups, self.shut_groups
        if row['open']:
            a, b = b, a
        a.add(row['key'])
        b.discard(row['key'])
        self.fill()

    def _is_open(self, key, default):
        if key in self.shut_groups:
            return False
        return default or key in self.open_groups

    SORTS = {'inst': (('type', 'By drum'), ('name', 'By name'),
                      ('id', 'By number')),
             'sample': (('type', 'By drum'), ('name', 'By name'),
                        ('id', 'By number'), ('size', 'Largest first'))}

    def _sort_menu(self, kind):
        m = Menu(self, tearoff=0)
        for key, lab in self.SORTS[kind]:
            m.add_command(label=('✓ ' if key == self.sort[kind] else '    ') +
                          lab, command=lambda k=key: self.set_sort(kind, k))
        c = self.sort_chips[kind]
        self._ctx = m
        try:
            m.tk_popup(c.winfo_rootx(), c.winfo_rooty() + c.winfo_height())
        finally:
            m.grab_release()

    def set_sort(self, kind, key):
        self.sort[kind] = key
        self.fill()

    # ---- filling the lists ---------------------------------------------
    def fill(self):
        br = self.br
        for key, c in self.chips.items():
            c.show(on=key == self.status)
        for key, c in self.type_chips.items():
            c.show(on=key in self.types)
        for kind, c in self.sort_chips.items():
            c.configure(text=dict(self.SORTS[kind])[self.sort[kind]] + ' ▾')
        self.show_dirty()
        if br is None:
            note = 'No bank is open. Use File > Open bank... and pick a ' \
                'folder like MPS_10/ALL_DATA2/User01.' \
                if self.app.bank is None else \
                'This folder has no kit, instrument or sample file.'
            for kind, l in self.lists.items():
                l.marks = None
                l.set_rows([self._note(note)] if kind == 'inst' else [])
                self.subs[kind].configure(text='')
            self.trail.configure(text='')
            self.all_chip.pack_forget()
            self.map_title.configure(text='')
            self.map.draw()
            self._fill_detail()
            return
        n = len(br.problems())
        self.chips['problem'].configure(
            text='Needs attention%s' % (' (%d)' % n if n else ''))
        self._set_marks()
        for kind in KINDS:
            rows = getattr(self, '_rows_' + kind)()
            self.lists[kind].set_rows(rows or [self._note(
                'Nothing here matches.' if self.filtering() else
                'Nothing here yet.')])
        self._fill_heads()
        self.map.draw()
        self._fill_detail()

    def _set_marks(self):
        """Which kits / instruments use the picked item."""
        br, f = self.br, self.focus
        kits = insts = None
        if f and f[0] in ('inst', 'finst'):
            num = F.INST_USER_BASE + f[1] if f[0] == 'inst' else f[1]
            kits = {('kit', k) for k in br.kits_of_inst(num)}
        elif f and f[0] == 'sample':
            kits = {('kit', k) for k in br.kits_of_sample(f[1])}
            insts = {('inst', i) for i in br.sample(f[1]).users}
        self.lists['kit'].marks = kits
        self.lists['inst'].marks = insts

    def _fill_heads(self):
        br = self.br
        full = [k for k in br.kit_ids if not br.kit(k).empty]
        for kind, ids in (('kit', full), ('inst', br.inst_ids),
                          ('sample', br.sample_ids)):
            lab, title = self.titles[kind]
            n = str(len(ids))
            if self.filtering():
                n = '%d of %s' % (sum(self._ok(kind, i) for i in ids), n)
            lab.configure(text='%s  %s' % (title, n))
        f = self.focus
        sub = {k: '' for k in KINDS}
        for kind in ('kit', 'inst'):
            m = self.lists[kind].marks
            if m is not None:
                sub[kind] = '1 uses it' if len(m) == 1 else \
                    '%s use it' % (len(m) or 'none')
        for kind, lab in self.subs.items():
            lab.configure(text=sub[kind])
        # kit > instrument > sample, as far as each holds the next
        trail = [self.name(f)] if f and f[0] != 'fsample' else []
        k, sc = self.scope_inst, self.scope_sample
        if f and f[0] == 'sample' and sc and sc[0] == 'inst' and \
                sc[1] in br.sample(f[1]).users:
            trail.insert(0, self.name(sc))
        if k is not None and trail and f[0] != 'kit' and \
                ('kit', k) in (self.lists['kit'].marks or ()):
            trail.insert(0, br.kit(k).name)
        if trail:
            self.trail.configure(text='  ›  '.join(trail), fg=TEXT)
        else:
            free = br.unused_samples()
            txt = '%s of samples' % BR.size_text(br.size(br.sample_ids))
            if free:
                txt += ', %s in %s no kit uses' % (
                    BR.size_text(br.size(free)), plural(len(free), 'sample'))
            self.trail.configure(text=txt, fg=DIM)
        self.all_chip.pack_forget()
        if trail or self.scope_inst is not None or self.scope_sample or \
                self.filtering():
            self.all_chip.pack(side='right', padx=(8, 0), before=self.trail)

    def show_dirty(self):
        b = self.app.bank
        on = bool(b is not None and b.needs_save())
        self.save_chip.show(on=on, enabled=b is not None)

    # rows
    def _note(self, text):
        return {'kind': 'note', 'key': None, 'h': 60, 'text': text}

    def _head(self, key, text, opened, note='', color=None, strong=False,
              h=30, indent=0):
        return {'kind': 'head', 'key': key, 'h': h, 'text': text,
                'open': opened, 'note': note, 'color': color,
                'strong': strong, 'indent': indent}

    def _ok(self, kind, raw):
        return self.br.match(kind, raw, self.q.get().strip(), self.status,
                             self.types)

    def _rows_kit(self):
        br = self.br
        full = [k for k in br.kit_ids if not br.kit(k).empty and
                self._ok('kit', k)]
        free = [k for k in br.kit_ids if br.kit(k).empty and
                self._ok('kit', k)]
        rows = [self._kit_row(k) for k in full]
        if free:
            key = ('kit', 'empty')
            on = self._is_open(key, self.status == 'unused')
            rows.append(self._head(key, 'Empty kits', on, str(len(free))))
            if on:
                rows += [self._kit_row(k) for k in free]
        return rows

    def _kit_row(self, k):
        kit = self.br.kit(k)
        h = 30 if kit.empty else 54

        def draw(c, y, w, h, bg, faint):
            ink = mix(TEXT, bg, 0.55) if faint else TEXT
            x = 14
            self._warn(c, kit, w, y + 15)
            c.create_text(w - 12 - 18 * bool(kit.problems), y + 15,
                          anchor='e', text='%d' % (k + 1), fill=FAINT,
                          font=F_SUB)
            if kit.empty:
                c.create_text(x, y + h / 2, anchor='w', text=fit(
                    c, kit.name, F_NAME, w - 70), fill=mix(ink, bg, 0.4),
                    font=F_NAME)
                return
            c.create_text(x, y + 15, anchor='w', text=fit(
                c, kit.name, F_BOLD, w - 76), fill=ink, font=F_BOLD)
            # one block per place on the kit, coloured by drum
            cw = min(16, (w - 2 * x) / 15.0)
            have = {p: t for p, _n, t in kit.pads}
            for p in range(15):
                x0 = x + p * cw
                col = TYPE_COLOR[have[p]] if p in have else FIELD
                c.create_rectangle(x0, y + 30, x0 + cw - 3, y + 42,
                                   fill=mix(col, bg, 0.6) if faint else col,
                                   outline='')
        return {'kind': 'item', 'key': ('kit', k), 'h': h, 'draw': draw}

    def _sorted_insts(self, ids):
        br, how = self.br, self.sort['inst']
        if how == 'id':
            return sorted(ids)
        if how == 'name':
            return sorted(ids, key=lambda i: br.inst(i).name.lower())
        return sorted(ids, key=lambda i: (BR.TYPE_ORDER[br.inst(i).type],
                                          br.inst(i).name.lower()))

    def _rows_inst(self):
        br, rows = self.br, []
        ids = [i for i in br.inst_ids if self._ok('inst', i)]
        k = self.scope_inst
        if k is not None:
            here = set(br.insts_of_kit(k))
            keys = [('inst', i) for i in self._sorted_insts(
                [i for i in ids if i in here])]
            keys += [('finst', n) for n in br.factory_of_kit(k)
                     if self._ok('finst', n)]
            if self.sort['inst'] == 'type':     # built-in ones by drum too
                keys.sort(key=lambda key: BR.TYPE_ORDER[self._type(key)])
            key = ('inst', 'scope')
            on = self._is_open(key, True)
            rows.append(self._head(key, 'In %s' % br.kit(k).name, on,
                                   str(len(keys)), strong=True))
            if on:
                rows += [self._inst_row(x) for x in keys]
            ids = [i for i in ids if i not in here]
            if ids:
                key = ('inst', 'rest')
                on = self._is_open(key, self.filtering() or any(
                    ('inst', i) in (self.lists['inst'].marks or ())
                    for i in ids))
                rows.append(self._head(key, 'Other instruments', on,
                                       str(len(ids))))
                if on:
                    rows += [self._inst_row(('inst', i))
                             for i in self._sorted_insts(ids)]
            return rows
        if self.sort['inst'] != 'type':
            return [self._inst_row(('inst', i))
                    for i in self._sorted_insts(ids)]
        for typ, title in BR.TYPES:
            group = [i for i in ids if br.inst(i).type == typ]
            if group:
                on = self._is_open(('inst', typ), True)
                rows.append(self._head(('inst', typ), title, on,
                                       str(len(group)), TYPE_COLOR[typ]))
                if on:
                    rows += [self._inst_row(('inst', i))
                             for i in self._sorted_insts(group)]
        return rows

    def _type(self, key):
        kind, raw = key
        return self.br.inst_type(raw) if kind == 'finst' else \
            self.br.item(kind, raw).type

    def _where(self, num, k):
        """'on 1, 3-5' in the open kit, or 'in 2 kits'."""
        pads = self.br.pads_of(k, num) if k is not None else []
        if pads:
            nums = [p + 1 for p in pads if p < 10]
            return 'on ' + ', '.join(([BR.runs(nums)] if nums else []) + [
                PAD_NAMES[p] for p in pads if p >= 10])
        n = len(self.br.kits_of_inst(num))
        return 'in %s' % plural(n, 'kit') if n else 'not in any kit'

    def _inst_row(self, key):
        br, k = self.br, self.scope_inst
        kind, raw = key

        def draw(c, y, w, h, bg, faint):
            typ = self._type(key)
            col = TYPE_COLOR[typ]
            ink = mix(TEXT, bg, 0.55) if faint else TEXT
            dim = mix(DIM, bg, 0.5) if faint else DIM
            if faint:
                col = mix(col, bg, 0.6)
            c.create_rectangle(8, y + 7, 12, y + h - 7, fill=col, outline='')
            strip = min(150, int(w * 0.34)) if w > 280 else 0
            it = br.inst(raw) if kind == 'inst' else None
            if it is not None:
                name = it.name
                sub = plural(it.layers, 'layer')
                if it.rr > 1:
                    sub += ', up to %d takes' % it.rr
                sub += '  ·  ' + self._where(it.num, k)
                self._warn(c, it, w, y + h / 2)
            else:
                name = br.bank.inst_label(raw)
                sub = 'built into the MPS-10  ·  ' + self._where(raw, k)
            tw = w - 22 - strip - 34
            c.create_text(20, y + 15, anchor='w', fill=ink, font=F_BOLD,
                          text=fit(c, name, F_BOLD, tw))
            c.create_text(20, y + 32, anchor='w', fill=dim, font=F_SUB,
                          text=fit(c, sub, F_SUB, tw))
            if strip and it is not None and it.zones:
                draw_zones(c, it.zones, w - 28 - strip, y + 12, w - 28,
                           y + h - 12, col, bg)
        return {'kind': 'item', 'key': key, 'h': 46, 'draw': draw}

    def _warn(self, c, item, w, y):
        if item.problems:
            c.create_oval(w - 22, y - 7, w - 8, y + 7, fill=ALERT, outline='')
            c.create_text(w - 15, y, text='!', fill='#1a1206', font=F_HEAD)

    def _rows_sample(self):
        br, rows, sc = self.br, [], self.scope_sample
        ids = [i for i in br.sample_ids if self._ok('sample', i)]
        if sc is not None and sc[0] == 'finst':
            rows.append(self._note('This instrument is built into the '
                                   'MPS-10, so its samples are not in the '
                                   'bank.'))
            here = set()
        elif sc is not None and sc[0] == 'inst':
            it = br.inst(sc[1])
            here = {i for i in it.samples if br.has_sample(i)}
            good = set(ids)
            body = []
            for z in it.zones:
                for j, n in enumerate(z.samples):
                    si = n - F.SAMPLE_USER_BASE
                    if n < F.SAMPLE_USER_BASE or si not in here:
                        if n and not self.filtering():
                            body.append(self._fsample_row(n, z))
                    elif si in good:
                        body.append(self._sample_row(si, z, j))
            key = ('sample', 'scope')
            on = self._is_open(key, True)
            rows.append(self._head(
                key, '%s, hard to soft hits' % it.name, on, str(len(body)),
                strong=True))
            rows += body if on else []
        elif sc is not None:
            here = br.samples_of_kit(sc[1])
            key = ('sample', 'scope')
            on = self._is_open(key, True)
            group = [i for i in ids if i in here]
            rows.append(self._head(key, 'In %s' % br.kit(sc[1]).name, on,
                                   str(len(group)), strong=True))
            if on:
                rows += self._sample_rows(group)
        else:
            return self._sample_rows(ids)
        rest = [i for i in ids if i not in here]
        if rest:
            key = ('sample', 'rest')
            on = self._is_open(key, self.filtering())
            rows.append(self._head(key, 'Other samples', on, str(len(rest))))
            if on:
                rows += self._sample_rows(rest)
        return rows

    def _sample_rows(self, ids):
        """Takes of one drum fold into one line (sorted by drum), else a
        flat list."""
        br, how = self.br, self.sort['sample']
        if how != 'type':
            ids = sorted(ids, key={
                'id': lambda i: i,
                'name': lambda i: br.sample(i).name.lower(),
                'size': lambda i: (-br.sample(i).bytes, i)}[how])
            return [self._sample_row(i) for i in ids]
        rows = []
        few = len(ids) <= 12 and self.filtering()
        for base, typ, group in br.families(ids):
            if len(group) == 1:
                rows.append(self._sample_row(group[0]))
                continue
            key = ('sample', 'fam', typ, base.lower())
            on = self._is_open(key, few)
            rows.append(self._head(
                key, base, on, '%s  ·  %s' % (
                    plural(len(group), 'sample'),
                    BR.size_text(br.size(group))),
                TYPE_COLOR[typ], strong=True, h=32))
            if on:
                rows += [self._sample_row(i, indent=14) for i in group]
        return rows

    def _sample_row(self, si, zone=None, nth=0, indent=0):
        br = self.br

        def draw(c, y, w, h, bg, faint):
            s = br.sample(si)
            col = TYPE_COLOR[s.type]
            x = 8 + indent
            c.create_rectangle(x, y + 6, x + 4, y + h - 6, fill=col,
                               outline='')
            self._wave(c, s, x + 12, y + 6, x + 72, y + h - 6, mix(
                col, bg, 0.25))
            x += 82
            sub = '%.2f s  ·  %s' % (s.secs, BR.size_text(s.bytes))
            if zone is not None:
                sub = 'velocity %d-%d' % (zone.lo, zone.hi)
                if len(zone.samples) > 1:
                    sub += '  ·  take %d of %d' % (nth + 1, len(zone.samples))
                sub += '  ·  %.2f s' % s.secs
            elif not s.users:
                sub += '  ·  not used'
            self._warn(c, s, w, y + h / 2)
            c.create_text(x, y + 13, anchor='w', fill=TEXT, font=F_NAME,
                          text=fit(c, s.name, F_NAME, w - x - 26))
            c.create_text(x, y + 29, anchor='w', fill=DIM, font=F_SUB,
                          text=fit(c, sub, F_SUB, w - x - 26))
        # the same sample can sit in several layers: one key, several rows
        return {'kind': 'item', 'key': ('sample', si), 'h': 42, 'draw': draw}

    def _fsample_row(self, num, zone):
        name = 'Built-in sample %d' % num if num < F.SAMPLE_USER_BASE else \
            'Deleted sample %d' % (num - F.SAMPLE_USER_BASE)

        def draw(c, y, w, h, bg, faint):
            c.create_rectangle(8, y + 6, 12, y + h - 6, fill=FAINT,
                               outline='')
            c.create_text(90, y + 13, anchor='w', fill=DIM, font=F_NAME,
                          text=fit(c, name, F_NAME, w - 100))
            c.create_text(90, y + 29, anchor='w', fill=FAINT, font=F_SUB,
                          text='velocity %d-%d' % (zone.lo, zone.hi))
        return {'kind': 'item', 'key': ('fsample', num), 'h': 42,
                'draw': draw}

    def _wave(self, c, s, x0, y0, x1, y1, color):
        """A small waveform, read from the WAV the first time it shows."""
        mid = (y0 + y1) / 2.0
        n = int(x1 - x0)
        key = (s.path, s.bytes, n)
        if s.bytes and key not in self._peaks:
            self._want_peaks(key, c)
        res = self._peaks.get(key)
        if not res or not res[0]:
            c.create_line(x0, mid, x1, mid, fill=LINE)
            return
        pk = res[0]
        top = max(max(-lo, hi) for lo, hi in pk) or 1.0
        half = (y1 - y0) / 2.0
        pts = []
        for i, (lo, hi) in enumerate(pk):
            pts += [x0 + i, mid - half * hi / top]
        for i in range(len(pk) - 1, -1, -1):
            pts += [x0 + i, mid - half * pk[i][0] / top + 1]
        if len(pts) >= 6:
            c.create_polygon(pts, fill=color, outline='')

    def _want_peaks(self, key, canvas):
        """Read waveforms one at a time between other work, newest request
        first, so scrolling never waits for the files."""
        self._wanted = [w for w in self._wanted if w[0] != key][-40:]
        self._wanted.append((key, canvas))
        if self._peak_job is None:
            self._peak_job = self.after(1, self._read_peaks)

    def _read_peaks(self):
        self._peak_job = None
        if not self._wanted:
            return
        key, canvas = self._wanted.pop()
        if key not in self._peaks:
            self._peaks[key] = wav_peaks(key[0], key[2])
        if canvas.winfo_exists():
            canvas.event_generate('<<Peaks>>')
        if self._wanted:
            self._peak_job = self.after(1, self._read_peaks)

    # ---- the card at the bottom ----------------------------------------
    def lit_numbers(self):
        """Instrument numbers to light up on the kit map."""
        f = self.focus
        if f is None:
            return ()
        if f[0] == 'inst':
            return {F.INST_USER_BASE + r for k, r in self.lists['inst'].sel
                    if k == 'inst'} | {F.INST_USER_BASE + f[1]}
        if f[0] == 'finst':
            return {f[1]}
        if f[0] == 'sample':
            return {F.INST_USER_BASE + i for i in self.br.sample(f[1]).users}
        return ()

    def name(self, key):
        kind, raw = key
        if kind == 'finst':
            return self.br.bank.inst_label(raw)
        if kind == 'fsample':
            return 'Built-in sample %d' % raw
        return self.br.item(kind, raw).name

    def label(self, keys):
        """Text on the drag label."""
        if len(keys) == 1:
            return self.name(keys[0])
        return '%d %ss' % (len(keys), 'sample' if keys[0][0] == 'sample'
                           else 'instrument')

    def _fill_detail(self):
        app, br, d = self.app, self.br, self.detail
        t = self._typing
        if t is not None and t[0] == self.focus and not self._saving and \
                br is not None and t[2]():
            return                      # do not pull the box away mid-word
        self._typing = None
        for w in d.winfo_children():
            w.destroy()
        self.name_entry = None
        if br is None:
            return
        if br.has('kit', app.kit_idx):
            self.map_title.configure(text='%s: what plays where' %
                                     br.kit(app.kit_idx).name)
        f = self.focus
        if f is None or f[0] == 'fsample':
            tk.Label(d, bg=CARD, fg=DIM, font=F_NAME, justify='left',
                     anchor='nw', wraplength=480, text=(
                         'Pick a kit to see its instruments and samples, or '
                         'a sample to see which instruments and kits use '
                         'it.\n\nDrag an instrument or a sample onto a place '
                         'on the left to play it there.')).pack(
                             fill='both', padx=14, pady=4)
            return
        kind, raw = f
        many = len(self.lists[LIST_OF[kind]].sel)
        top = tk.Frame(d, bg=CARD)
        top.pack(fill='x', padx=14)
        if kind == 'finst' or many > 1:
            text = self.name(f) if many <= 1 else '%s picked' % plural(
                many, {'kit': 'kit', 'sample': 'sample'}.get(
                    kind, 'instrument'))
            tk.Label(top, text=text, bg=CARD, fg=TEXT, font=F_BIG,
                     anchor='w').pack(side='left')
            if many > 1:
                self._buttons(d, f, many)
                return
        else:
            self.name_entry = self._field(top, kind, raw, 'name', F_BIG, 24)
        tk.Label(top, text={'finst': 'built-in instrument', 'kit': 'kit %d' % (
            raw + 1), 'inst': 'instrument %d' % raw,
            'sample': 'sample %d' % raw}[kind], bg=CARD, fg=FAINT,
            font=F_SUB).pack(side='right')
        getattr(self, '_detail_' + kind)(d, raw)
        if kind != 'finst':
            for p in br.item(kind, raw).problems[:1]:
                tk.Label(d, text='!  ' + p, bg=CARD, fg=ALERT, font=F_SUB,
                         anchor='w').pack(fill='x', padx=14)
        self._buttons(d, f, 1)

    def _detail_kit(self, d, k):
        br, kit = self.br, self.br.kit(k)
        row = self._row(d)
        self._field(row, 'kit', k, 'level', label='Level')
        sams = br.samples_of_kit(k)
        self._line(d, '%s on %s, %s (%s)' % (
            plural(len({n for _p, n, _t in kit.pads}), 'instrument'),
            plural(len(kit.pads), 'place'), plural(len(sams), 'sample'),
            BR.size_text(br.size(sams))))
        have = {t for _p, _n, t in kit.pads}
        gone = [TYPE_NAME[t].lower() for t in ('kick', 'snare', 'hat', 'tom',
                                               'cymbal') if t not in have]
        if kit.pads and gone:
            self._line(d, 'No %s in it.' % ' or '.join(
                [', '.join(gone[:-1]), gone[-1]] if len(gone) > 1 else gone))

    def _detail_inst(self, d, ii):
        it = self.br.inst(ii)
        row = self._row(d)
        self._field(row, 'inst', ii, 'level', label='Level')
        self._field(row, 'inst', ii, 'transpose', label='Transpose')
        kits = self.br.kits_of_inst(it.num)
        self._line(row, 'In ' + ', '.join(self.br.kit(k).name
                                          for k in kits[:3]) +
                   (' and %d more' % (len(kits) - 3) if len(kits) > 3 else '')
                   if kits else 'Not in any kit', side='left')
        c = tk.Canvas(d, bg=CARD, height=64, highlightthickness=0,
                      cursor='hand2')
        c.pack(fill='x', padx=14, pady=(6, 2))
        col = TYPE_COLOR[it.type]

        def draw(e=None):
            c.delete('all')
            w = c.winfo_width()
            if it.zones:
                draw_zones(c, it.zones, 0, 0, w, 48, col, CARD)
            c.create_text(0, 64, anchor='sw', text='soft', fill=FAINT,
                          font=F_SUB)
            c.create_text(w / 2, 64, anchor='s', fill=FAINT, font=F_SUB,
                          text='click to hear that velocity')
            c.create_text(w, 64, anchor='se', text='hard', fill=FAINT,
                          font=F_SUB)
        c.bind('<Configure>', draw)
        c.bind('<Button-1>', lambda e: self.play(('inst', ii), clamp(
            int(1 + 127.0 * e.x / max(1, c.winfo_width())), 1, 127)))
        self.zone_canvas = c

    def _detail_finst(self, d, num):
        self._line(d, 'This sound lives inside the MPS-10, so it cannot be '
                      'heard or changed here.')
        self._line(d, 'In ' + ', '.join(self.br.kit(k).name for k in
                                        self.br.kits_of_inst(num)[:6]))

    def _detail_sample(self, d, si):
        s = self.br.sample(si)
        row = self._row(d)
        self._field(row, 'sample', si, 'bpm', label='BPM')
        names = [self.br.inst(i).name for i in s.users]
        self._line(row, '%.2f s, %s  ·  %s' % (
            s.secs, BR.size_text(s.bytes), 'used by ' + ', '.join(names[:3]) +
            (' and %d more' % (len(names) - 3) if len(names) > 3 else '')
            if names else 'not used by any instrument'), side='left')
        c = tk.Canvas(d, bg=BG, height=62, highlightthickness=0,
                      cursor='hand2')
        c.pack(fill='x', padx=14, pady=(6, 2))

        def draw(e=None):
            c.delete('all')
            self._wave(c, s, 4, 4, max(20, c.winfo_width() - 4), 58,
                       TYPE_COLOR[s.type])
        c.bind('<Configure>', draw)
        c.bind('<<Peaks>>', draw)
        c.bind('<Button-1>', lambda e: self.play(('sample', si)))

    def _row(self, d):
        row = tk.Frame(d, bg=CARD)
        row.pack(fill='x', padx=14, pady=(6, 0))
        return row

    def _line(self, d, text, side=None):
        lab = tk.Label(d, text=text, bg=CARD, fg=DIM, font=F_SUB, anchor='w',
                       justify='left')
        if side:
            lab.pack(side=side)
        else:
            lab.pack(fill='x', padx=14, pady=(4, 0))
        return lab

    BUF = {'kit': 'kit', 'inst': 'instrument', 'sample': 'sample'}

    def _field(self, parent, kind, raw, key, font=F_NAME, width=6,
               label=None):
        """An edit box for one value; Return or leaving it saves the value
        as one undo step."""
        buf = self.BUF[kind]
        f = next(x for x in F2.FIELDS[buf] if x.key == key)
        rec = F.record_offset(buf, raw)
        data = self.app.bank.buf[buf]
        if label:
            tk.Label(parent, text=label, bg=CARD, fg=DIM, font=F_SUB).pack(
                side='left', padx=(0, 5))
        old = f.fmt(f.get(data, rec))
        v = tk.StringVar(value=old)
        e = tk.Entry(parent, textvariable=v, width=width, bg=FIELD, fg=TEXT,
                     insertbackground=TEXT, relief='flat', font=font,
                     highlightthickness=1, highlightbackground=FIELD,
                     highlightcolor=ACCENT)
        e.pack(side='left', padx=(0, 14), ipady=2)

        def save(_e=None):
            txt = v.get()
            if txt == old or self._saving:
                return
            try:
                val = f.parse(txt)
            except ValueError:
                v.set(old)
                self.app.flash('%s: "%s" is not a number.' % (f.label, txt))
                return
            if key == 'name' and not txt.strip():
                v.set(old)
                self.app.flash('A name cannot be empty.')
                return
            self._saving = True
            try:
                self.app.label_next('Change %s' % (label or f.label))
                f.set(data, rec, val)
                self.app.bank.mark_dirty(buf)
                self.app.after_param_change(None, rebuild=True)
            finally:
                self._saving = False
                self._typing = None

        def cancel(_e=None):
            v.set(old)
            self._typing = None
            self.lists[LIST_OF[kind]].canvas.focus_set()
            return 'break'

        def done(_e=None):
            self.lists[LIST_OF[kind]].canvas.focus_set()    # saves
            return 'break'
        def typing(_e=None):
            self._typing = ((kind, raw), save, lambda: v.get() != old)
        e.bind('<FocusIn>', typing)
        e.bind('<Return>', done)
        e.bind('<FocusOut>', save)
        e.bind('<Escape>', cancel)
        e.var = v
        return e

    def save_typed(self):
        """Keep a value that is still being typed, before moving on."""
        if self._typing is not None and not self._saving:
            self._typing[1]()
            self._typing = None

    def _buttons(self, d, f, many):
        kind, raw = f
        row = tk.Frame(d, bg=CARD)
        row.pack(side='bottom', fill='x', padx=14)
        keys = self.lists[LIST_OF[kind]].picked() or [f]
        if kind in ('inst', 'sample') and many == 1:
            Chip(row, '▶ Play', lambda: self.play(f)).pack(side='left',
                                                          padx=(0, 5))
        if kind == 'sample':
            if many == 1:
                Chip(row, 'Waveform', lambda: WaveEditor(
                    self.app, raw)).pack(side='left', padx=(0, 5))
            Chip(row, 'New instrument from %s' % ('it' if many == 1 else
                                                  'them'),
                 lambda: self.new_inst(keys)).pack(side='left', padx=(0, 5))
        if many == 1:
            Chip(row, {'kit': 'Full kit editor', 'sample': 'All settings'}.get(
                kind, 'Edit layers'), lambda: self.open_full(f)).pack(
                    side='left', padx=(0, 5)) if kind != 'finst' else None
        if kind != 'finst':
            more = Chip(row, 'More ▾', lambda: None)
            more.command = lambda: self.menu(keys, at=more)
            more.pack(side='left')

    # ---- actions -------------------------------------------------------
    def play(self, key, velocity=None):
        """Hear an instrument (at a velocity) or a sample."""
        app = self.app
        kind, raw = key
        if kind == 'sample':
            return app.play_sample(raw)
        if kind != 'inst':
            return app.flash('That sound lives inside the MPS-10, so the '
                             'editor cannot play it.')
        if velocity is None:
            velocity = 100 if app.prefs['click_velocity_mode'] == \
                'position' else app.prefs['click_velocity']
        vs = A.voices(app.bank, F.INST_USER_BASE + raw, velocity,
                      app.rr_counter if app.prefs['round_robin'] else None)
        if not vs:
            return app.flash('Nothing to play at velocity %d.' % velocity)
        if not app.player.available:
            return app.flash('No audio player found.')
        app.player.stop_pad('lib')
        for path, gain, _loop, _osc, _blk in vs:
            app.player.play(path, gain * app.prefs['volume'] / 100.0,
                            pad='lib')
        app.flash('%s at velocity %d' % (self.name(key), velocity))
        app._update_stop_led()
        app._schedule_poll()

    def play_or_stop(self):
        """Space: stop what sounds, else play what is picked."""
        if self.app.player.playing:
            self.app.stop_all()
        elif self.focus and self.focus[0] in ('inst', 'sample'):
            self.play(self.focus)
        return 'break'

    def focus_name(self):
        if self.name_entry is not None:
            self.name_entry.focus_set()
            self.name_entry.selection_range(0, 'end')
        return 'break'

    def ghost(self, text):
        w = tk.Toplevel(self)
        w.overrideredirect(True)
        try:
            w.attributes('-topmost', True)
        except tk.TclError:
            pass
        tk.Label(w, text=text[:40], bg=PICK, fg=TEXT, font=F_SUB, padx=8,
                 pady=3).pack()
        return w

    def drop(self, keys, xr, yr):
        """Instruments or samples dropped at screen xr, yr: only the kit map
        takes them. Several instruments fill places from there on; several
        samples become one instrument, first = loudest."""
        app, m = self.app, self.map
        x, y = xr - m.winfo_rootx(), yr - m.winfo_rooty()
        p = m.pad_at(x, y)
        if p is None or not (0 <= x <= m.winfo_width() and
                             0 <= y <= m.winfo_height()):
            return app.flash('Drop it on one of the places at the bottom '
                             'left to play it there.')
        app.focus_area = 'pad'
        if keys[0][0] == 'sample':
            raws = [r for k, r in keys if k == 'sample']
            if len(raws) == 1:
                return app._drop_on_pad(p, 'sample', raws[0])
            ii = app.new_inst_from_samples(raws)
            if ii is not None:
                app.set_pad_inst(p, F.INST_USER_BASE + ii)
            return None
        nums = [F.INST_USER_BASE + r if k == 'inst' else r for k, r in keys
                if k in ('inst', 'finst')]
        for q, num in zip(range(p, 15), nums):
            app.set_pad_inst(q, num)
        return None

    def new_inst(self, keys):
        self.app.new_inst_from_samples([r for k, r in keys if k == 'sample'])

    def delete_picked(self):
        f = self.focus
        if f is None or f[0] not in KINDS:
            return 'break'
        raws = [r for k, r in self.lists[f[0]].picked() if k == f[0]] or \
            [f[1]]
        app = self.app
        if f[0] == 'kit':
            app.delete_kits(raws)
        elif f[0] == 'sample':
            app.delete_samples(raws)
        else:
            self._actions('inst', raws)[-1][1]()
        return 'break'

    def _actions(self, kind, raws):
        """The Tables window's actions, so both offer the same things."""
        spec = {'kit': KitSpec, 'inst': InstSpec,
                'sample': SampleSpec}[kind](self.app)
        spec.table = self               # they call table.refresh()
        return spec.actions(raws)

    def menu(self, keys, e=None, at=None):
        keys = [k for k in keys if k[0] in KINDS]
        if not keys:
            return
        app, kind = self.app, keys[0][0]
        raws = [r for _k, r in keys]
        app.focus_area = 'lib:' + kind
        self.sync_library()
        m = Menu(self, tearoff=0)
        m.add_command(label='Open in the full editor',
                      command=lambda: self.open_full(keys[0]))
        if kind == 'inst' and len(raws) == 1:
            pm = Menu(m, tearoff=0)
            kit = self.br.kit(app.kit_idx)
            have = {p: n for p, n, _t in kit.pads}
            for p in range(15):
                now = self.br.bank.inst_label(have[p]) if p in have else \
                    'empty'
                pm.add_command(
                    label='%s  (%s)' % (PAD_LONG[p].capitalize(), now),
                    command=lambda p=p: app.set_pad_inst(
                        p, F.INST_USER_BASE + raws[0]))
            m.add_cascade(label='Put it in %s' % kit.name, menu=pm)
        if kind == 'sample':
            m.add_command(label='New instrument from %s' % (
                'it' if len(raws) == 1 else 'these %d' % len(raws)),
                command=lambda: self.new_inst(keys))
        m.add_separator()
        if kind != 'inst' or len(raws) == 1:
            m.add_command(label='Copy', command=app.copy)
            can = app.paste_label()
            m.add_command(label=can or 'Paste', command=app.paste,
                          state='normal' if can else 'disabled')
        for item in self._actions(kind, raws):
            if item is None:
                if m.type('end') != 'separator':
                    m.add_separator()
                continue
            if item[0] in ('Copy kit', 'Paste kit over these'):
                continue
            state = 'normal' if len(item) < 3 or item[2] else 'disabled'
            if isinstance(item[1], list):
                sm = Menu(m, tearoff=0)
                for lab, fn in item[1]:
                    sm.add_command(label=lab, command=fn)
                m.add_cascade(label=item[0], menu=sm, state=state)
            else:
                m.add_command(label=item[0], command=item[1], state=state)
        self.popup(m, e, at)

    def popup(self, m, e=None, at=None):
        self._ctx = m
        x, y = (e.x_root, e.y_root) if e is not None else (
            at.winfo_rootx(), at.winfo_rooty() + at.winfo_height())
        try:
            m.tk_popup(x, y)
        finally:
            m.grab_release()

    def sync_library(self):
        """Copy / Paste read the library panel's selection: match it."""
        lib = self.app.library
        if lib is None or self.br is None:
            return
        lib.unused.set(False)
        if lib.q.get():
            lib.q.set('')
        lib.fill()
        for kind in KINDS:
            raws = {r for k, r in self.lists[kind].sel if k == kind}
            lb = lib.lists[kind].lb
            lb.selection_clear(0, 'end')
            for i, (raw, _lab) in enumerate(lib.lists[kind].items):
                if raw in raws:
                    lb.selection_set(i)

    def leave(self, fn):
        """Go to the full editor and show something there."""
        self.app.set_layout(self.app.layout)
        fn()
        self.app.flash('View > Library view brings the lists back.')

    def open_full(self, key):
        """Every parameter of an item, in the full editor."""
        app = self.app
        kind, raw = key
        if kind not in KINDS:
            return app.flash('That sound lives inside the MPS-10, so there '
                             'is nothing to edit here.')

        def go():
            if kind == 'kit':
                app.mode, app.page_idx['kit'] = 'kit', 1
                app.set_kit(raw)
            elif kind == 'inst':
                app.set_inst(raw)
                app.mode, app.page_idx['inst'] = 'inst', 2    # LAYOUT
                app.render_lcd()
            else:
                app.sample_idx = raw
                app.mode, app.page_idx['sample'] = 'sample', 1
                app.render_lcd()
        self.leave(go)


def draw_zones(c, zones, x0, y0, x1, y1, color, bg):
    """An instrument's velocity ranges from soft (left) to hard (right):
    brighter = harder, split into rows where takes alternate. Oscillators
    that sound at the same time are drawn one above the other."""
    a = [z for z in zones if z.osc == 1]
    b = [z for z in zones if z.osc == 2]
    stacked = any(p.lo <= q.hi and q.lo <= p.hi for p in a for q in b)
    lanes = [a, b] if stacked else [zones]
    lh = (y1 - y0) / float(len(lanes))
    for n, lane in enumerate(lanes):
        t, h = y0 + n * lh, lh - (2 if stacked else 0)
        for z in lane:
            xa = x0 + (x1 - x0) * (z.lo - 1) / 127.0
            xb = max(xa + 2, x0 + (x1 - x0) * z.hi / 127.0 - 1)
            col = mix(color, bg, 0.7 * (1 - z.hi / 127.0))
            rr = len(z.samples)
            for j in range(rr):
                ya = t + h * j / float(rr)
                yb = t + h * (j + 1) / float(rr) - (1 if j < rr - 1 else 0)
                empty = not z.samples[j]
                c.create_rectangle(xa, ya, xb, max(ya + 1, yb),
                                   fill=bg if empty else col,
                                   outline=col if empty else '')
