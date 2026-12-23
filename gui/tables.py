"""Tables window: kits, INSTs, samples and pads with filters (a TableSpec
strategy per tab), and A/B compare.
"""


import tkinter as tk
from tkinter import simpledialog, ttk

import mps10_fields as F2
import mps10_format as F

from .dialogs import RenameDialog
from .theme import (
    FONT, F_LCD_B, F_LCD_S, LCD_BG, LCD_CURSOR, LCD_CYAN, LCD_DIM, LCD_FG,
    PAD_LONG, PANEL_BG, RIGHT_CLICK)
from .util import _num, fmt_pan, fmt_signed
from .wave_editor import WaveEditor
from .widgets import (
    AutoScrollbar, Chooser, FlatButton, Menu, _style_tables)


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
            try:
                self.apply_text(key, ids, v)
            except ValueError as err:
                self.app.flash(str(err))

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
        m = Menu(self, tearoff=0)
        n = len(ids)
        word = '%d %s' % (n, spec.noun if n == 1 else spec.noun + 's')
        m.add_command(label='Open in the editor',
                      command=lambda: spec.open(ids))
        if spec.editable:
            em = Menu(m, tearoff=0)
            dm = Menu(m, tearoff=0)
            for key in spec.editable:
                em.add_command(label=spec.label(key) + '...',
                               command=lambda k=key: self.edit(k, ids))
                if spec.has_default(key):
                    same = all(spec.raw(i, key) == spec.default(i, key)
                               for i in ids)
                    dm.add_command(label='%s (%s)' % (
                        spec.label(key), spec.fmt_default(ids[0], key)),
                        state='disabled' if same else 'normal',
                        command=lambda k=key: self.defaults(k, ids))
            m.add_cascade(label='Edit %s' % word, menu=em)
            m.add_cascade(label='Set to default', menu=dm)
        for item in spec.actions(ids):
            if item is None:
                m.add_separator()
                continue
            state = 'normal' if len(item) < 3 or item[2] else 'disabled'
            if isinstance(item[1], list):
                sm = Menu(m, tearoff=0)
                for lab, fn in item[1]:
                    sm.add_command(label=lab, command=fn)
                m.add_cascade(label=item[0], menu=sm, state=state)
            else:
                m.add_command(label=item[0], command=item[1], state=state)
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
        """Right-click items: (label, command or [(label, command)...]
        [, whether it can be used now]); None = a line."""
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
                ('Paste kit over %s' % ('this one' if len(ids) == 1 else
                                        'these'),
                 lambda: [app.paste_kit(app.clip, k) for k in ids],
                 bool(app.clip) and app.clip['kind'] == 'kit')]
        if len(ids) == 2:
            acts.append(('Compare these two kits', lambda: CompareWindow(
                app, 'kit', ids[0], ids[1])))
        else:
            acts.append(('Compare with...', lambda: CompareWindow(
                app, 'kit', ids[0], None)))
        acts += [None,
                 ('Balance levels (raise quiet hi-hats...)',
                  lambda: app.balance_kits(ids)),
                 ('Save layout as a kit template...',
                  lambda: app.save_kit_template(ids[0])),
                 ('Arrange by kit template', [
                     (n, lambda n=n: [app.arrange_kit(k, n) for k in ids])
                     for n in sorted(app.templates)], bool(app.templates)),
                 None,
                 ('Delete (reset to Init Kit)...',
                  lambda: app.delete_kits(ids))]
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
                 ('Delete...', lambda: app.delete_insts(ids))]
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
        on = [p for p in ids if app.pad_inst_number(p)]
        c = app.clip
        return [None,
                ('Turn OFF', lambda: ([app.set_pad_inst(p, 0) for p in ids],
                                      self.table.refresh()), on),
                ('Turn ON', lambda: ([app.toggle_pad(p) for p in ids
                                      if not app.pad_inst_number(p)],
                                     self.table.refresh()),
                 len(on) < len(ids)),
                ('Copy', pads(app.copy)),
                ('Paste', pads(app.paste),
                 bool(c) and c['kind'] in ('pads', 'inst', 'sample'))]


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
        if s is None or d is None or s == d:
            return self.count.configure(text='Choose two different items')
        if not keys:
            return self.count.configure(
                text='Click the rows to copy first' if
                self.tree.get_children() else 'No differences to copy')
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
