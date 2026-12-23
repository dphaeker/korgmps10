"""The side panels: library (left) and inspector (bottom).
"""


import os
import tkinter as tk
from tkinter import filedialog

import mps10_audio as A
import mps10_format as F
import mps10_import as MI
from mps10_bank import Bank

from .pages import PAGE_CLASSES
from .theme import (
    FONT, F_LCD, F_LCD_B, F_LCD_S, INSP_H, INSP_W, LCD_BG, LCD_BOX,
    LCD_CURSOR, LCD_CYAN, LCD_DIM, LCD_FG, LIB_W, MULTI_MASK, PAD_LONG,
    PAD_NAMES, PANEL_BG, RIGHT_CLICK, WARN)
from .util import fx_name, wav_peaks
from .widgets import (
    Menu,
    AutoScrollbar, PanelButton, ParamList, _List, _Tabs, _wheel_scroll)


class LibraryPanel(tk.Frame):
    """Left panel. BROWSE: kits, INSTs and samples each in their own list.
    Clicking one goes to it in the editor; whatever the editor shows is
    selected here. The current kit's INSTs and samples are listed first
    (marked ●). Details show where an item is used. FILES: WAVs in a folder
    (click one to hear it). FACTORY: the MPS-10's built-in INSTs and samples
    (names read from the device; click one to hear it on the device).
    Anything can be dragged onto a pad or a LAYOUT block."""

    TABS = ('BROWSE', 'FILES', 'FACTORY')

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
        self.facbox = tk.Frame(self.stack, bg=PANEL_BG)
        self.fac_msg = tk.Label(self.facbox, text='', bg=PANEL_BG,
                                fg=LCD_DIM, font=F_LCD_S, justify='left',
                                anchor='w', wraplength=LIB_W - 20)
        self.fac_msg.pack(fill='x')
        self.fac_btn = PanelButton(self.facbox, 'Read from MPS-10',
                                   lambda: self.app.factory_read(), w=150,
                                   h=22, led=False, font=(FONT, 9))
        self.fac_btn.pack(anchor='w', pady=(2, 4))
        self.finsts = _List(self.facbox, 'FACTORY INSTS', 8)
        self.fsamples = _List(self.facbox, 'FACTORY SAMPLES', 10)
        for l in (self.finsts, self.fsamples):
            l.pack(fill='both', expand=True, pady=(2, 0))
        self.lists = {'kit': self.kits, 'inst': self.insts,
                      'sample': self.samples, 'file': self.filelist,
                      'finst': self.finsts, 'fsample': self.fsamples}
        for l in self.lists.values():
            l.keep_multi = l in (self.kits, self.samples, self.filelist,
                                 self.fsamples)
        for kind, l in self.lists.items():
            if kind in ('kit', 'sample', 'file', 'fsample'):  # several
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
            if kind in ('finst', 'fsample'):
                for seq in RIGHT_CLICK:
                    l.lb.bind(seq, lambda e, k=kind: self._fmenu(e, k))
            elif kind != 'file':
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
        tk.Label(btns, text='click: hear it / go to it\n'
                      'double click: open · drag: pad/block', justify='left',
                 bg=PANEL_BG, fg='#4a505c', font=(FONT, 8)).pack(side='left',
                                                                padx=6)
        self.fill()

    # ---- content -------------------------------------------------------
    def set_tab(self, i):
        self.tab = i
        for f in (self.browse, self.filebox, self.facbox):
            f.pack_forget()
        (self.browse, self.filebox, self.facbox)[i].pack(fill='both',
                                                         expand=True)
        if i == 2:
            self.fill()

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
        self._fill_factory(q)
        n_i = len(self.insts.items)
        self.kits.title.configure(text='KITS  (%d)' % len(self.kits.items))
        self.insts.title.configure(text='INSTS  (%d%s)' % (
            n_i, ', ● = in this kit' if hot_i else ''))
        self.samples.title.configure(text='SAMPLES  (%d)'
                                     % len(self.samples.items))
        self.sync()

    def _fill_factory(self, q):
        cat = self.app.factory
        hot = set()
        if self.app.bank is not None and self.app.bank.is_loaded('kit'):
            hot = {self.app.pad_inst_number(p) for p in range(15)}
        self.finsts.set_items([(n, '%s  [%s]' % (name, cn))
                               for n, cn, name in cat.listing('inst', q)],
                              hot)
        self.fsamples.set_items([(n, '%s  [%s]' % (name, cn))
                                 for n, cn, name in cat.listing('sample', q)])
        self.finsts.title.configure(text='FACTORY INSTS  (%d)'
                                    % len(self.finsts.items))
        self.fsamples.title.configure(text='FACTORY SAMPLES  (%d)'
                                      % len(self.fsamples.items))
        if cat.is_empty():
            msg = ('INSTs below are from Korg\'s printed preset list. The '
                   'factory SAMPLE names are not printed anywhere: they come '
                   'from the MPS-10 itself. Connect it (Device > Connected '
                   'mode), then read them once:')
        else:
            msg = ('Click to hear it on the MPS-10. Drag an INST onto a pad, '
                   'a sample onto a pad or a LAYOUT block.')
            if cat.read_at:
                msg += ' (read %s)' % cat.read_at
        self.fac_msg.configure(text=msg)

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
        elif kind in ('finst', 'fsample'):
            self.show_details(kind, raw)
            if len(self.lists[kind].lb.curselection()) == 1:
                app.audition(kind, raw)
        else:
            self.show_details(kind, raw)
            if kind == 'file' and \
                    len(self.lists[kind].lb.curselection()) == 1:
                self.play('file')                 # hear the WAV

    # ---- right-click menu ---------------------------------------------
    def _menu(self, e, kind):
        """Right-click on a kit, INST or sample: select it, then offer
        Go to / Play / Delete."""
        lb = self.lists[kind].lb
        i = lb.nearest(e.y)
        if i < 0 or i >= lb.size():
            return 'break'
        if not (kind in ('kit', 'sample') and i in lb.curselection()):
            lb.selection_clear(0, 'end')
            lb.selection_set(i)
        lb.activate(i)
        raw = self.lists[kind].items[i][0]
        if kind == 'sample' and len(lb.curselection()) > 1:
            return self._multi_sample_menu(e)
        if kind == 'kit' and len(lb.curselection()) > 1:
            return self._multi_kit_menu(e)
        m = Menu(self, tearoff=0)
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
        if kind == 'kit':
            m.add_command(label='Cut kit (to move it)',
                          command=lambda: app.cut_kits([raw]))
            m.add_command(label='Balance levels (raise quiet hi-hats...)',
                          command=lambda: app.balance_kits([raw]))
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

    def _fmenu(self, e, kind):
        """Right-click on a factory INST or sample."""
        lb = self.lists[kind].lb
        i = lb.nearest(e.y)
        if i < 0 or i >= lb.size():
            return 'break'
        if i not in lb.curselection():
            lb.selection_clear(0, 'end')
            lb.selection_set(i)
        lb.activate(i)
        app = self.app
        raws = self.lists[kind].selected_all()
        raw = self.lists[kind].items[i][0]
        pad = PAD_LONG[app.pad_idx]
        m = Menu(self, tearoff=0)
        m.add_command(label='Play on the MPS-10',
                      command=lambda: app.audition(kind, raw))
        m.add_separator()
        if kind == 'finst':
            m.add_command(label='Put on %s' % pad,
                          command=lambda: app.set_pad_factory_inst(
                              app.pad_idx, raw))
        else:
            nums = list(raws)
            ok = 'normal' if app.inst_idx is not None else 'disabled'
            m.add_command(label='Put on the picked block%s' % (
                's (in order)' if len(nums) > 1 else ''), state=ok,
                command=lambda: app.set_blocks_samples(nums))
            m.add_command(label='Add to the layer list as round robins',
                          state=ok, command=lambda: app.add_samples(nums))
            m.add_command(label='Add to the layer list as velocity layers',
                          state=ok, command=lambda: app.add_samples(
                              nums, as_layers=True))
            m.add_command(label='New INST from %s on %s' % (
                'it' if len(nums) == 1 else 'these', pad),
                command=lambda: app.new_inst_from_factory(nums))
        self._ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def _multi_kit_menu(self, e):
        """Right-click on a group of picked kits."""
        app = self.app
        app.focus_area = 'lib:kit'
        ks = self.lists['kit'].selected_all()
        m = Menu(self, tearoff=0)
        m.add_command(label='%d kits picked' % len(ks), state='disabled')
        m.add_separator()
        m.add_command(label='Copy %d kits' % len(ks), command=app.copy)
        m.add_command(label='Cut %d kits (to move them)' % len(ks),
                      command=lambda: app.cut_kits(ks))
        can = app.paste_label()
        m.add_command(label=can or 'Paste', command=app.paste,
                      state='normal' if can else 'disabled')
        m.add_separator()
        m.add_command(label='Balance levels of %d kits' % len(ks),
                      command=lambda: app.balance_kits(ks))
        m.add_separator()
        m.add_command(label='Delete %d kits (reset to Init Kit)...' % len(ks),
                      command=lambda: app.delete_kits(ks))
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
        m = Menu(self, tearoff=0)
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

    def _details_finst(self, num):
        app = self.app
        cat = app.factory
        d = cat.insts.get(num)
        if d is None:                       # from the printed preset list
            row = next((x for x in cat.listing('inst') if x[0] == num), None)
            return [('%s\n' % (row[2] if row else 'INST P%04d' % num), 'h'),
                    ('Factory INST %d   category %s\n' % (
                        num, row[1] if row else '?'), 'dim'),
                    ('From Korg\'s printed preset list: the number is a guess '
                     'until the names are read from the MPS-10 (Device '
                     'menu).\n', 'dim'),
                    ('\nDrag onto a pad to use it there.\n', 'dim')]
        out = [('%s\n' % d.get('name', 'INST P%04d' % num), 'h'),
               ('Factory INST P%04d   category %s\n' % (
                   num, cat.cat_name('inst', d.get('cat', 0))), 'dim')]
        sams = [cat.sample_name(s) or ('#%d' % s) for s in d.get('samples',
                                                                 ())]
        if sams:
            out.append(('Samples: %s\n' % ', '.join(sams[:8]) +
                        (' ...' if len(sams) > 8 else ''), None))
        pads = [PAD_NAMES[p] for p in range(15)
                if app.bank is not None and app.bank.is_loaded('kit') and
                app.pad_inst_number(p) == num]
        if pads:
            out.append(('In this kit on pad %s\n' % ', '.join(pads), None))
        out.append(('\nDrag onto a pad to use it there.\n', 'dim'))
        return out

    def _details_fsample(self, sn):
        cat = self.app.factory
        d = cat.samples.get(sn, {})
        out = [('%s\n' % d.get('name', 'sample P%04d' % sn), 'h'),
               ('Factory sample P%04d   category %s\n' % (
                   sn, cat.cat_name('sample', d.get('cat', 0))), 'dim')]
        if d.get('frames'):
            out.append(('%.2f s%s%s\n' % (
                d['frames'] / 48000.0, '   loop' if d.get('loop') else '',
                '   %.2f BPM' % d['bpm'] if d.get('bpm') else ''), None))
        users = [cat.inst_name(n) for n in cat.sample_users(sn)]
        if users:
            out.append(('Used by factory INST%s: %s\n' % (
                's' if len(users) > 1 else '', ', '.join(users[:6]) +
                (' ...' if len(users) > 6 else '')), None))
        out.append(('\nDrag onto a LAYOUT block (or several onto the layer '
                    'list) to use it in your INST, or onto a pad for a new '
                    'INST. It stays on the device: the bank only stores its '
                    'number.\n', 'dim'))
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
        kind = kind or 'kit'                # nothing clicked yet
        if kind != 'file' and not app.need_bank():
            return
        raw = self.lists[kind].selected()
        if kind in ('finst', 'fsample'):
            if raw is not None:
                app.audition(kind, raw)
            return
        path = None
        if kind == 'sample' and raw is not None:
            path = app.bank.wav_path_for_sample(raw)
        elif kind == 'file':
            path = raw
        elif kind == 'inst' and raw is not None:
            vs = A.voices(app.bank, F.INST_USER_BASE + raw, 100)
            path = vs[0][0] if vs else None
        if raw is None or kind == 'kit':
            return app.flash('Pick a sample, INST or WAV file in the list '
                             'to play it. Click a pad to hear the kit.')
        app._play_path(path)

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
        sel = lb.curselection() if kind in ('sample', 'file', 'fsample') \
            else ()
        multi = raw is not None and n in sel and len(sel) > 1 and \
            not e.state & MULTI_MASK
        if multi:                       # drag the whole selection
            items = self.lists[kind].items
            raw = [items[i][0] for i in sel if i < len(items)]
            lab = '%d %ss' % (len(raw), {'sample': 'sample',
                                         'fsample': 'factory sample'}.get(
                                             kind, 'WAV file'))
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
            cls = PAGE_CLASSES[cls_name]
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
