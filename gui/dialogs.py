"""Dialog windows: quick INST, batch import, Save to USB, batch rename.
"""


import os
import tkinter as tk
from tkinter import filedialog, messagebox

import mps10_balance as BAL
import mps10_fields as F2
import mps10_format as F
import mps10_import as MI
import mps10_preset as PR
import mps10_usb as U

from .theme import (
    FONT, F_LCD, F_LCD_B, F_LCD_S, F_LCD_TITLE, LCD_BG, LCD_BOX, LCD_CURSOR,
    LCD_CYAN, LCD_DIM, LCD_FG, LCD_TAB, PAD_LONG, PAD_NAMES, PANEL,
    PANEL_BG, WARN)
from .widgets import AutoScrollbar, PanelButton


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
            return self.status.configure(text='Add at least one WAV first.')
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
            self.pads = PR.read_preset(preset)
            title = 'Import a drum preset'
            base = os.path.splitext(os.path.basename(preset.rstrip('/\\')))[0]
        else:
            title = 'Import a folder of WAVs'
            base = os.path.basename(root.rstrip('/\\')) or 'IMPORT'
        super().__init__(app, title, 900, 640)
        self.root_dir = preset or root
        self.osc2 = tk.BooleanVar(value=True)
        self.cat = tk.StringVar(value=MI.short_name(base, 24))
        self.kits = tk.BooleanVar(value=True)
        self.balance = tk.BooleanVar(value=True)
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
        self.check(r, 'Balance levels: raise quiet drums like hi-hats (one '
                   'gain per INST, changes only the imported copies)',
                   self.balance)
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
            return self.status.configure(
                text='Tick at least one INST to import.' if self.rows else
                'Choose a folder with WAVs in it first.')
        self.ok_btn.set_enabled(False)
        report, made, cache, made_plans = [], [], {}, []
        skipped = []
        err = None
        try:
            icat = MI.ensure_category(bank, 'instcategory', self.cat.get())
            scat = MI.ensure_category(bank, 'samplecategory', self.cat.get())
            for n, r in enumerate(chosen):
                p = r['plan']
                p.name = MI.short_name(r['name'].get().strip() or p.name)
                self.status.configure(text='Importing %d of %d: %s'
                                      % (n + 1, len(chosen), p.name))
                self.update()
                try:
                    ii = MI.apply_plan(bank, p, icat, scat, cache, report)
                except MI.BadWav as e:      # the others can still go in
                    skipped.append('Skipped %s: %s' % (
                        p.name, str(e).splitlines()[0]))
                    continue
                made.append((ii, p.source))
                made_plans.append((ii, p))
            if self.balance.get() and made:
                self.status.configure(text='Balancing levels...')
                self.update()
                bal = BAL.plan(bank, [ii for ii, _s in made],
                               only=bank.new_wavs)
                BAL.apply(bal)
                if bal:
                    report.insert(0, 'Balanced levels: ' + ', '.join(
                        BAL.describe(bank, bal)))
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
        if skipped:
            msg = '%s%s\n\n%s' % ('\n'.join(skipped[:8]), (
                '\n... and %d more' % (len(skipped) - 8))
                if len(skipped) > 8 else '', msg)
        if err:
            msg = 'Stopped: %s\n\n%s' % (err, msg)
        if report:
            msg += '\n\n' + '\n'.join(report[:8])
            if len(report) > 8:
                msg += '\n... and %d more' % (len(report) - 8)
        (messagebox.showwarning if err or skipped else messagebox.showinfo)(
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
            self.ok_btn.set_enabled(False)
            return None
        try:
            p = U.plan(self.app.bank, root, self.name.get())
        except OSError as e:                # the bank's own drive is gone
            self.info.configure(text='')
            self.warn.configure(text='Could not read the bank: %s' % e)
            self.ok_btn.set_enabled(False)
            return None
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
        self.ok_btn.set_enabled(bool(p['name']) and os.path.isdir(root) and
                                not self.busy)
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
        if p['no_wav'] and not messagebox.askyesno(
                'Save to USB', '%d sample(s) in this bank have no WAV file. '
                'If the MPS-10 refuses the import, it clears its own user '
                'data.\n\nSave it anyway?' % p['no_wav'], icon='warning',
                default='no', parent=self):
            return
        root = U.drive_root(self.root.get())
        if self.busy:
            return
        self.busy, self.stop = True, False
        self.ok_btn.set_enabled(False)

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
            self.ok_btn.set_enabled(True)
            return
        self.busy = False
        self.destroy()
        self.app.flash('Saved to %s' % dest, 10000)
        messagebox.showinfo('Save to USB', 'Saved "%s" to\n%s\n\n%s\n\n'
                            'Eject the drive before you unplug it.'
                            % (p['name'], dest, self.STEPS.replace('\n', ' ')),
                            parent=self.app)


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
        todo = [(i, new) for i, old, new in zip(self.ids, self.names,
                                                self.new_names())
                if new and new != old]
        if not todo:
            self.destroy()
            return app.flash('No names changed.')
        app.label_next('Rename %d' % len(todo))
        for i, new in todo:
            F.set_field(buf, F.record_offset(self.kind, i), 'name', new, 24)
        app.bank.mark_dirty(self.kind)
        self.destroy()
        app.flash('Renamed %d.' % len(todo))
        app.after_param_change(None, rebuild=True)
        if self.done:
            self.done()
