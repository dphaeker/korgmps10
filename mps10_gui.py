"""
mps10_gui.py — Korg MINIMA PD-10 (MPS-10) bank editor.

A Tkinter GUI to browse and edit Samples, Instruments, Kits and Categories
from an exported MPS-10 "ALL DATA" user bank. Every field documented in
MPS10_MIDIimp.txt (TABLE 1-4) is exposed, grouped into sections.

Safety model
------------
* The bank is loaded into memory as bytearrays. Only the exact bytes a field
  writes are ever changed; reserved regions and the header checksum field are
  preserved verbatim.
* "Save" writes in place after making a timestamped backup of the .dat file.
* "Save Copy..." writes the edited files to a folder of your choice (use this
  to test an import on the device before overwriting the bank).
* The 16-bit checksum at header 0x10 is NOT yet reverse-engineered, so it is
  left untouched on save and a warning is shown. mps10_format.recompute_checksum
  is a pluggable hook: drop the algorithm in there and saves become valid.
"""
import os
import sys
import time
import shutil
import wave
import glob
import struct
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

import mps10_format as F
import mps10_backup as MB
import mps10_settings as S

# Default bank + folder names come from settings.json (see mps10_settings.py);
# the personal folder paths are no longer hard-coded here.
DEFAULT_BANK = S.default_bank()

# Section grouping by record offset (inclusive ranges).
KIT_SECTIONS = [
    (0, 41, "General"),
    (42, 179, "Continuous Control"),
    (180, 195, "Assignable Switch"),
    (196, 211, "Assignable Pedal"),
    (212, 259, "Kit EQ"),
    (260, 411, "Insert Effects"),
    (412, 639, "Master Effects"),
    (640, 879, "Pads"),
]
INST_SECTIONS = [
    (0, 31, "General"),
    (32, 51, "OSC 1 — Basics & Velocity Response"),
    (52, 115, "OSC 1 — Velocity Layers"),
    (116, 243, "OSC 1 — Sample Blocks A–H"),
    (244, 287, "OSC 1 — Block DISP"),
    (288, 307, "OSC 2 — Basics & Velocity Response"),
    (308, 371, "OSC 2 — Velocity Layers"),
    (372, 499, "OSC 2 — Sample Blocks A–H"),
    (500, 543, "OSC 2 — Block DISP"),
]
SAMPLE_SECTIONS = [(0, 63, "Sample")]
CAT_SECTIONS = [(0, 25, "Category")]
SECTIONS = {"kit": KIT_SECTIONS, "instrument": INST_SECTIONS,
            "sample": SAMPLE_SECTIONS, "category": CAT_SECTIONS}

TABS = [("Samples", "sample"), ("Instruments", "instrument"),
        ("Kits", "kit"), ("Categories", "category")]


def section_for(kind, off):
    for lo, hi, title in SECTIONS[kind]:
        if lo <= off <= hi:
            return title
    return "Other"


def kind_file(kind):
    """Filename for a record kind (category has two files; handled by caller)."""
    return F.RECORD_FILE[kind]


class Bank:
    """Holds a user bank in memory as bytearrays with dirty tracking."""

    # kind -> filename (categories handled separately)
    FILES = {
        'sample': 'user_sample.dat',
        'instrument': 'user_instrument.dat',
        'kit': 'user_kit.dat',
        'instcategory': 'user_instcategory.dat',
        'samplecategory': 'user_samplecategory.dat',
    }
    # which "form kind" each buffer uses
    FORM_KIND = {
        'sample': 'sample', 'instrument': 'instrument', 'kit': 'kit',
        'instcategory': 'category', 'samplecategory': 'category',
    }

    def __init__(self, path, backup_on_load=True):
        self.path = path
        self.buf = {}
        self.dirty = set()
        self.orig = {}
        self.backup_path = None
        self.load()
        self.build_wav_map()
        # Guarantee a restore point exists on disk BEFORE any edit.
        if backup_on_load:
            try:
                self.backup_path = MB.create_backup(path, 'load')
            except Exception:
                self.backup_path = None

    def load(self):
        for kind, fn in self.FILES.items():
            p = os.path.join(self.path, fn)
            if os.path.exists(p):
                data = open(p, 'rb').read()
                self.buf[kind] = bytearray(data)
                self.orig[kind] = bytearray(data)
            else:
                self.buf[kind] = None
                self.orig[kind] = None
        self.dirty = set()

    def build_wav_map(self):
        """frames -> wav filename, for resolving sample End Point to a WAV."""
        self.wav_by_frames = {}
        self.wav_files = []
        d = os.path.join(self.path, S.sample_subdir())
        for p in sorted(glob.glob(d + '/*.WAV') + glob.glob(d + '/*.wav')):
            try:
                w = wave.open(p)
                fr = w.getnframes()
                w.close()
                self.wav_by_frames.setdefault(fr, []).append(os.path.basename(p))
                self.wav_files.append(os.path.basename(p))
            except Exception:
                self.wav_files.append(os.path.basename(p))

    def is_loaded(self, kind):
        return self.buf.get(kind) is not None

    def mark_dirty(self, kind):
        self.dirty.add(kind)

    def is_dirty(self, kind):
        return kind in self.dirty

    def changed_bytes(self, kind):
        if not self.is_loaded(kind):
            return 0
        a, b = self.orig[kind], self.buf[kind]
        return sum(1 for i in range(min(len(a), len(b))) if a[i] != b[i])

    def backup_dir(self):
        d = os.path.join(self.path, MB.BACKUP_ROOT_NAME)
        os.makedirs(d, exist_ok=True)
        return d

    def save_kind(self, kind):
        """Back up then write one buffer. Returns (backup_path, checksum_note)."""
        fn = self.FILES[kind]
        src = os.path.join(self.path, fn)
        stamp = time.strftime('%Y%m%d_%H%M%S')
        bpath = os.path.join(self.backup_dir(),
                             '%s.%s.bak' % (fn, stamp))
        if os.path.exists(src):
            shutil.copy2(src, bpath)
        else:
            bpath = None
        out = bytearray(self.buf[kind])
        cs = F.recompute_checksum(out)
        note = 'checksum recomputed' if cs is not None else \
               'checksum LEFT UNCHANGED (algorithm unknown)'
        with open(src, 'wb') as fh:
            fh.write(out)
        self.dirty.discard(kind)
        return bpath, note

    def save_all(self):
        results = []
        for kind in sorted(self.dirty):
            results.append((kind,) + self.save_kind(kind))
        return results

    def save_copy(self, dest_dir):
        """Write all loaded buffers to dest_dir (no checksum change)."""
        os.makedirs(dest_dir, exist_ok=True)
        written = []
        for kind in self.buf:
            if self.buf[kind] is None:
                continue
            fn = self.FILES[kind]
            out = bytearray(self.buf[kind])
            with open(os.path.join(dest_dir, fn), 'wb') as fh:
                fh.write(out)
            written.append(fn)
        return written


# form-kind each buffer uses (category buffers share the 'category' fields)
BANK_FORM_KIND = {
    'sample': 'sample', 'instrument': 'instrument', 'kit': 'kit',
    'instcategory': 'category', 'samplecategory': 'category',
}

LABEL_W = 30
WIDGET_W = 14


def storage_kind(field):
    """Enums are stored as a single byte."""
    return 'u8' if field['kind'] == 'enum' else field['kind']


class FormBuilder:
    """Scrollable, section-grouped form for one record kind/buffer."""

    def __init__(self, parent, buffer_kind, bank, on_change):
        self.bk = buffer_kind
        self.fk = BANK_FORM_KIND[buffer_kind]
        self.bank = bank
        self.on_change = on_change
        self.fields = F.RECORD_FIELDS[self.fk]
        self.rows = []            # (field, var, wtype, aux)
        self._sections = []       # collapsible section frames
        self._index = 0
        self._loading = False
        self._build(parent)

    def _build(self, parent):
        wrap = tk.Frame(parent)
        wrap.pack(fill='both', expand=True)

        # collapse / expand all bar
        bar = tk.Frame(wrap)
        bar.pack(fill='x', side='top', pady=(0, 2))
        tk.Button(bar, text='- Collapse all', command=self.collapse_all,
                  padx=4).pack(side='left')
        tk.Button(bar, text='+ Expand all', command=self.expand_all,
                  padx=4).pack(side='left', padx=(4, 0))

        # scrollable area
        body = tk.Frame(wrap)
        body.pack(fill='both', expand=True)
        canvas = tk.Canvas(body, highlightthickness=0)
        sb = ttk.Scrollbar(body, orient='vertical', command=canvas.yview)
        self.inner = tk.Frame(canvas)
        self.inner.bind('<Configure>',
                        lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.create_window((0, 0), window=self.inner, anchor='nw')
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.canvas = canvas

        def _up(e):   canvas.yview_scroll(-1, 'units')
        def _dn(e):   canvas.yview_scroll(1, 'units')
        for w in (canvas, self.inner):
            w.bind('<Button-4>', _up)
            w.bind('<Button-5>', _dn)
            w.bind('<MouseWheel>',
                   lambda e: _up(e) if e.delta > 0 else _dn(e))

        # group fields into order-preserving sections, one collapsible each
        sections = []
        cur_title, cur_fields = None, None
        for field in self.fields:
            sec = section_for(self.fk, field['off'])
            if sec != cur_title:
                cur_title, cur_fields = sec, []
                sections.append((sec, cur_fields))
            cur_fields.append(field)
        for title, fields in sections:
            self._build_section(title, fields)

    def _build_section(self, title, fields):
        head = tk.Frame(self.inner)
        head.pack(fill='x', pady=(8, 0))
        arrow = tk.Label(head, text='\u25bc', width=2)          # ▼
        arrow.pack(side='left')
        lbl = tk.Label(head, text=title, font=('TkDefaultFont', 10, 'bold'),
                       anchor='w')
        lbl.pack(side='left', fill='x', expand=True)
        content = tk.Frame(self.inner)
        content.pack(fill='x')
        state = {'open': True}

        def toggle(_=None):
            if state['open']:
                content.pack_forget()
                arrow.config(text='\u25b6')                     # ▶
                state['open'] = False
            else:
                content.pack(fill='x', after=head)
                arrow.config(text='\u25bc')
                state['open'] = True

        for w in (head, arrow, lbl):
            w.bind('<Button-1>', toggle)
        self._sections.append({'head': head, 'content': content,
                               'state': state, 'toggle': toggle})
        for field in fields:
            self._add_row(field, content)

    def collapse_all(self):
        for s in self._sections:
            if s['state']['open']:
                s['toggle']()

    def expand_all(self):
        for s in self._sections:
            if not s['state']['open']:
                s['toggle']()

    def _add_row(self, field, parent):
        row = tk.Frame(parent)
        row.pack(fill='x', pady=1)
        tk.Label(row, text=field['label'], width=LABEL_W, anchor='w',
                 justify='left').pack(side='left')
        kind = field['kind']
        if kind == 'name':
            var = tk.StringVar()
            w = tk.Entry(row, textvariable=var, width=26)
            w.pack(side='left')
            w.bind('<KeyRelease>', lambda e, f=field: self._on_name(f))
            w.bind('<FocusOut>', lambda e, f=field: self._on_name(f))
            self.rows.append((field, var, 'name', None))
        elif field.get('ro'):
            var = tk.StringVar()
            tk.Label(row, textvariable=var, anchor='w', relief='sunken',
                     width=WIDGET_W, bg='#f0f0f0').pack(side='left')
            self.rows.append((field, var, 'ro', None))
        elif kind == 'enum':
            opts = field['opts']
            v2l = {v: lab for v, lab in opts}
            l2v = {lab: v for v, lab in opts}
            var = tk.StringVar()
            w = ttk.Combobox(row, textvariable=var, state='readonly',
                             values=[lab for _, lab in opts], width=WIDGET_W)
            w.pack(side='left')
            w.bind('<<ComboboxSelected>>',
                   lambda e, f=field: self._on_enum(f))
            self.rows.append((field, var, 'enum', (v2l, l2v)))
        else:
            lo, hi = field.get('rng', (0, 255))
            scale = field.get('scale')
            var = tk.StringVar()
            if scale:
                w = tk.Spinbox(row, from_=lo / scale, to=hi / scale,
                               increment=1.0 / scale, format='%.2f',
                               textvariable=var, width=WIDGET_W,
                               command=lambda f=field: self.after_num(f))
            else:
                w = tk.Spinbox(row, from_=lo, to=hi, increment=1,
                               textvariable=var, width=WIDGET_W,
                               command=lambda f=field: self.after_num(f))
            w.pack(side='left')
            w.bind('<KeyRelease>', lambda e, f=field: self._on_num(f))
            w.bind('<FocusOut>', lambda e, f=field: self._on_num(f))
            self.rows.append((field, var, 'num', (scale, lo, hi)))
        if field.get('note'):
            tk.Label(row, text=field['note'], anchor='w', fg='#666').pack(
                side='left', padx=4)

    def after_num(self, field):
        self.inner.after_idle(lambda: self._on_num(field))

    def _row_for(self, field):
        for r in self.rows:
            if r[0] is field:
                return r
        return None

    # ---- populate / write-back ----
    def populate(self, index):
        buf = self.bank.buf.get(self.bk)
        if buf is None:
            return
        self._index = index
        self._loading = True
        base = F.record_offset(self.fk, index)
        for field, var, wtype, aux in self.rows:
            sk = storage_kind(field)
            val = F.get_field(buf, base + field['off'], sk,
                              field.get('size', 24))
            if wtype == 'name':
                var.set(val)
            elif wtype == 'ro':
                var.set(str(val))
            elif wtype == 'enum':
                var.set(aux[0].get(val, ''))
            else:
                scale = aux[0]
                var.set(('%.2f' % (val / scale)) if scale else str(val))
        self._loading = False

    def _changed(self):
        if not self._loading:
            self.bank.mark_dirty(self.bk)
            if self.on_change:
                self.on_change(self.bk)

    def _on_name(self, field):
        r = self._row_for(field)
        if not r:
            return
        size = field.get('size', 24)
        F.set_field(self.bank.buf[self.bk],
                    F.record_offset(self.fk, self._index) + field['off'],
                    'name', r[1].get()[:size], size)
        self._changed()

    def _on_enum(self, field):
        r = self._row_for(field)
        if not r:
            return
        val = r[3][1].get(r[1].get())
        if val is None:
            return
        F.set_field(self.bank.buf[self.bk],
                    F.record_offset(self.fk, self._index) + field['off'],
                    'u8', val)
        self._changed()

    def _on_num(self, field):
        r = self._row_for(field)
        if not r:
            return
        scale, lo, hi = r[3]
        try:
            disp = float(r[1].get())
        except ValueError:
            return
        raw = int(round(disp * scale)) if scale else int(round(disp))
        raw = max(lo, min(hi, raw))
        F.set_field(self.bank.buf[self.bk],
                    F.record_offset(self.fk, self._index) + field['off'],
                    storage_kind(field), raw)
        self._changed()


class EditorPanel(tk.Frame):
    """Left record list + right form + reference readout for one buffer."""

    def __init__(self, parent, app, buffer_kind):
        super().__init__(parent)
        self.app = app
        self.bk = buffer_kind
        self.fk = BANK_FORM_KIND[buffer_kind]
        self.count = F.RECORD_COUNT[self.fk]
        self._items = []
        self._build()

    def _build(self):
        top = tk.Frame(self)
        top.pack(fill='x', pady=2)
        tk.Label(top, text='Filter:').pack(side='left')
        self.search = tk.StringVar()
        tk.Entry(top, textvariable=self.search, width=18).pack(side='left', padx=2)
        self.search.trace_add('write', lambda *a: self.refresh_list())
        self.show_empty = tk.BooleanVar(value=False)
        tk.Checkbutton(top, text='show empty slots', variable=self.show_empty,
                       command=self.refresh_list).pack(side='left', padx=6)
        if self.bk == 'sample':
            tk.Button(top, text='Import WAV…', command=self.import_wav,
                      ).pack(side='left', padx=6)
        elif self.bk == 'instrument':
            tk.Button(top, text='New Instrument…', command=self.new_instrument,
                      ).pack(side='left', padx=6)
        self.count_lbl = tk.Label(top, text='')
        self.count_lbl.pack(side='right')

        body = tk.Frame(self)
        body.pack(fill='both', expand=True)
        left = tk.Frame(body)
        left.pack(side='left', fill='y')
        lb = tk.Listbox(left, width=34, exportselection=False)
        sb = ttk.Scrollbar(left, orient='vertical', command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.pack(side='left', fill='y')
        sb.pack(side='left', fill='y')
        lb.bind('<<ListboxSelect>>', self.on_select)
        self.list = lb

        right = tk.Frame(body)
        right.pack(side='left', fill='both', expand=True, padx=(6, 0))
        self.refs = tk.Text(right, height=11, wrap='word', relief='sunken',
                            bg='#fbfbfb', state='disabled')
        self.refs.pack(side='bottom', fill='x', pady=(4, 0))
        self.form = FormBuilder(right, self.bk, self.app.bank,
                                self.on_change)
        self.refresh_list()

    def refresh_list(self):
        buf = self.app.bank.buf.get(self.bk)
        self.list.delete(0, 'end')
        self._items = []
        if buf is None:
            self.count_lbl.config(text='(not loaded)')
            return
        q = self.search.get().strip().lower()
        show_all = self.show_empty.get()
        for i in range(self.count):
            valid = F.is_valid(buf, self.fk, i)
            if not (show_all or valid):
                continue
            name = F.read_name(buf, self.fk, i)
            if q and q not in name.lower() and q not in str(i):
                continue
            self.list.insert('end', '%4d  %s%s'
                             % (i, name, '' if valid else '  [empty]'))
            self._items.append(i)
        self.count_lbl.config(text='%d shown' % len(self._items))

    def on_select(self, event=None):
        sel = self.list.curselection()
        if not sel:
            return
        idx = self._items[sel[0]]
        self.form.populate(idx)
        self.update_refs(idx)

    def on_change(self, bk):
        self.app.update_status()
        sel = self.list.curselection()
        if sel:
            i = sel[0]
            if i < len(self._items):
                ri = self._items[i]
                valid = F.is_valid(self.app.bank.buf[self.bk], self.fk, ri)
                name = F.read_name(self.app.bank.buf[self.bk], self.fk, ri)
                self.list.delete(i)
                self.list.insert(i, '%4d  %s%s'
                                 % (ri, name, '' if valid else '  [empty]'))

    def _select_index(self, idx):
        """Select the list row for record idx if it is currently visible."""
        for pos, ri in enumerate(self._items):
            if ri == idx:
                self.list.selection_clear(0, 'end')
                self.list.selection_set(pos)
                self.list.see(pos)
                self.on_select()
                return True
        return False

    def import_wav(self):
        """Copy a WAV into SAMPLE/ and create a sample record that points at
        it (End Point = frames-1). The WAV audio itself is never modified."""
        src = filedialog.askopenfilename(
            title='Import WAV',
            filetypes=[('WAV audio', '*.WAV *.wav'), ('All files', '*.*')])
        if not src:
            return
        try:
            w = wave.open(src)
            frames = w.getnframes()
            rate = w.getframerate()
            ch = w.getnchannels()
            width = w.getsampwidth()
            w.close()
        except Exception as e:
            messagebox.showerror('Import WAV', 'Could not read WAV:\n%s' % e)
            return
        bank = self.app.bank
        if bank.buf.get('sample') is None:
            messagebox.showerror('Import WAV', 'Sample data is not loaded.')
            return
        idx = F.find_free_slot(bank.buf['sample'], 'sample')
        if idx is None:
            messagebox.showerror('Import WAV', 'No free sample slots.')
            return
        sample_dir = os.path.join(bank.path, S.sample_subdir())
        os.makedirs(sample_dir, exist_ok=True)
        nums = []
        for p in (glob.glob(sample_dir + '/*.WAV')
                  + glob.glob(sample_dir + '/*.wav')):
            b = os.path.basename(p).split('.')[0]
            if b.isdigit():
                nums.append(int(b))
        # keep the WAV number aligned with the sample index when possible
        wav_num = idx if idx not in nums else ((max(nums) + 1) if nums else 0)
        dest = os.path.join(sample_dir, '%04d.WAV' % wav_num)
        shutil.copy2(src, dest)
        name = os.path.splitext(os.path.basename(src))[0][:24]
        F.create_sample_record(bank.buf['sample'], idx, name, frames)
        bank.mark_dirty('sample')
        bank.build_wav_map()
        self.refresh_list()
        self._select_index(idx)
        self.app.update_status()
        if (rate, ch, width) != (48000, 2, 3):
            messagebox.showwarning(
                'Import WAV',
                'Imported "%s" as sample #%d.\n\nNote: this WAV is %d Hz / '
                '%d ch / %d-byte, while the bank\'s existing samples are '
                '48000 Hz / 2 ch / 3-byte. The device may play it back '
                'differently.' % (os.path.basename(dest), idx, rate, ch,
                                  width))

    def new_instrument(self):
        """Create a fresh, minimal instrument record in the first free slot."""
        name = simpledialog.askstring('New Instrument', 'Instrument name:',
                                      initialvalue='NEW INST', parent=self)
        if not name:
            return
        name = name.strip()[:24]
        if not name:
            return
        bank = self.app.bank
        if bank.buf.get('instrument') is None:
            messagebox.showerror('New Instrument',
                                 'Instrument data is not loaded.')
            return
        idx = F.find_free_slot(bank.buf['instrument'], 'instrument')
        if idx is None:
            messagebox.showerror('New Instrument', 'No free instrument slots.')
            return
        F.create_instrument_record(bank.buf['instrument'], idx, name)
        bank.mark_dirty('instrument')
        self.refresh_list()
        self._select_index(idx)
        self.app.update_status()

    def update_refs(self, idx):
        {'sample': self._refs_sample, 'instrument': self._refs_inst,
         'kit': self._refs_kit, 'category': self._refs_cat}[self.fk](idx)

    def _set_refs(self, text):
        self.refs.config(state='normal')
        self.refs.delete('1.0', 'end')
        self.refs.insert('1.0', text)
        self.refs.config(state='disabled')

    def _wav_for_sample_idx(self, si):
        bank = self.app.bank
        end = F.get_field(bank.buf['sample'],
                          F.record_offset('sample', si) + 28, 'u32')
        c = bank.wav_by_frames.get(end + 1)
        return (c[0] if c else
                (bank.wav_files[si] if si < len(bank.wav_files) else ''))

    def _refs_sample(self, idx):
        bank = self.app.bank
        buf = bank.buf[self.bk]
        end = F.get_field(buf, F.record_offset('sample', idx) + 28, 'u32')
        wav = self._wav_for_sample_idx(idx)
        self._set_refs(
            'Sample number : 0x%04X (%d)\nWAV file      : %s\n'
            'End Point     : %d  (frames = %d)'
            % (F.SAMPLE_USER_BASE + idx, F.SAMPLE_USER_BASE + idx,
               wav or '(no matching WAV)', end, end + 1))

    def _refs_inst(self, idx):
        bank = self.app.bank
        buf = bank.buf[self.bk]
        base = F.record_offset('instrument', idx)
        lines = ['Instrument number : 0x%04X (%d)'
                 % (F.INST_USER_BASE + idx, F.INST_USER_BASE + idx)]
        for osc, ob in (('OSC1', 0), ('OSC2', 256)):
            refs = []
            for b in range(8):
                sn = F.get_field(buf, base + ob + 116 + 16 * b, 'u16')
                if sn == 0:
                    continue
                sname = wav = ''
                if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
                    si = sn - F.SAMPLE_USER_BASE
                    sname = F.read_name(bank.buf['sample'], 'sample', si)
                    w = self._wav_for_sample_idx(si)
                    wav = (' -> ' + w) if w else ''
                refs.append('  %s Block %s: #0x%04X %s%s'
                            % (osc, 'ABCDEFGH'[b], sn, sname, wav))
            if refs:
                lines.append(osc + ' sample blocks:')
                lines.extend(refs)
        self._set_refs('\n'.join(lines))

    def _refs_kit(self, idx):
        bank = self.app.bank
        buf = bank.buf[self.bk]
        base = F.record_offset('kit', idx)
        lines = ['Kit number : 0x%03X (%d)'
                 % (F.KIT_USER_BASE + idx, F.KIT_USER_BASE + idx),
                 'Pads -> instrument:']
        for p in range(15):
            num = F.get_field(buf, base + 640 + 16 * p, 'u16')
            label = ('PAD%d' % (p + 1)) if p < 10 else \
                    (('TRG %s' % 'ABCD'[p - 10]) if p < 14 else 'PEDAL')
            if num == 0:
                lines.append('  %-6s (empty)' % label)
            elif F.INST_USER_BASE <= num <= F.INST_USER_END:
                ii = num - F.INST_USER_BASE
                iname = F.read_name(bank.buf['instrument'], 'instrument', ii)
                lines.append('  %-6s #0x%04X  user INST "%s"'
                             % (label, num, iname))
            else:
                lines.append('  %-6s #0x%04X  preset/expansion' % (label, num))
        self._set_refs('\n'.join(lines))

    def _refs_cat(self, idx):
        self._set_refs('Category index %d' % idx)


class App(tk.Tk):
    def __init__(self, bank_path=None):
        super().__init__()
        self.title('MPS-10 Bank Editor — Kits / Instruments / Samples')
        self.geometry('1200x780')
        self.bank = None
        self.panels = {}
        self._build_toolbar()
        self.status_var = tk.StringVar(value='')
        tk.Label(self, textvariable=self.status_var, anchor='w',
                 relief='sunken', padx=6).pack(fill='x', side='bottom')
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill='both', expand=True, padx=6, pady=6)
        self.bind('<Control-s>', lambda e: self.save())
        self.load_bank(bank_path or DEFAULT_BANK)
        self.protocol('WM_DELETE_WINDOW', self._on_close)

    def _build_toolbar(self):
        tb = tk.Frame(self)
        tb.pack(fill='x', padx=6, pady=6)
        tk.Label(tb, text='Bank folder:').pack(side='left')
        self.path_var = tk.StringVar(value=DEFAULT_BANK)
        tk.Entry(tb, textvariable=self.path_var).pack(side='left', fill='x',
                                                       expand=True, padx=4)
        tk.Button(tb, text='Browse…', command=self.browse).pack(side='left', padx=2)
        tk.Button(tb, text='Load', command=self.reload).pack(side='left', padx=2)
        tk.Button(tb, text='Save', command=self.save).pack(side='left', padx=2)
        tk.Button(tb, text='Save Copy…', command=self.save_copy).pack(side='left', padx=2)
        tk.Button(tb, text='Revert', command=self.revert).pack(side='left', padx=2)

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.path_var.get() or os.path.expanduser('~'))
        if d:
            self.path_var.set(d)
            self.load_bank(d)

    def reload(self):
        self.load_bank(self.path_var.get())

    def load_bank(self, path):
        if not os.path.isdir(path):
            messagebox.showerror('Load failed', 'Not a folder: ' + path)
            return
        self.bank = Bank(path)
        self._rebuild()
        self.update_status()

    def _rebuild(self):
        while self.nb.tabs():
            self.nb.forget(self.nb.tabs()[0])
        self.panels = {}
        for title, bk in (('Samples', 'sample'), ('Instruments', 'instrument'),
                          ('Kits', 'kit')):
            p = EditorPanel(self.nb, self, bk)
            self.nb.add(p, text=title)
            self.panels[bk] = p
        cf = tk.Frame(self.nb)
        self.nb.add(cf, text='Categories')
        for bk, title in (('instcategory', 'Instrument Categories'),
                          ('samplecategory', 'Sample Categories')):
            wrap = tk.Frame(cf)
            wrap.pack(side='left', fill='both', expand=True)
            tk.Label(wrap, text=title, font=('TkDefaultFont', 10, 'bold')
                     ).pack(anchor='w')
            p = EditorPanel(wrap, self, bk)
            p.pack(fill='both', expand=True)
            self.panels[bk] = p

    def update_status(self):
        if self.bank is None:
            self.status_var.set('')
            return
        bk = os.path.basename(self.bank.backup_path) if self.bank.backup_path else None
        bk_txt = ('  |  restore point: %s' % bk) if bk else ''
        dirty = sorted(self.bank.dirty)
        if not dirty:
            self.status_var.set(
                'Bank loaded — no unsaved changes.%s  NOTE: the 16-bit checksum '
                'algorithm is unknown, so saved files keep their original checksum.'
                % bk_txt)
        else:
            parts = ['%s (%d bytes)' % (k, self.bank.changed_bytes(k))
                     for k in dirty]
            self.status_var.set('UNSAVED: ' + ', '.join(parts) +
                                '  — checksum will be left unchanged on save.' + bk_txt)

    def _on_close(self):
        if self.bank and self.bank.dirty:
            if not messagebox.askyesno('Unsaved changes',
                                       'You have unsaved changes. Quit anyway?'):
                return
        self.destroy()

    def save(self):
        if self.bank is None:
            return
        if not self.bank.dirty:
            messagebox.showinfo('Save', 'Nothing to save — no changes.')
            return
        msg = ('Write the edited .dat files back to the bank?\n\n'
               'A timestamped backup of each file is made first.\n\n'
               'WARNING: the 16-bit checksum algorithm is not yet known, so the '
               'checksum field is left unchanged. The PD-10 may reject the edited '
               'file on import. Use "Save Copy…" to test on the device first.')
        if not messagebox.askokcancel('Save', msg):
            return
        results = self.bank.save_all()
        lines = []
        for kind, bpath, note in results:
            lines.append('%s -> %s' % (kind, note))
            if bpath:
                lines.append('   backup: %s' % bpath)
        messagebox.showinfo('Saved', '\n'.join(lines))
        for p in self.panels.values():
            p.refresh_list()
        self.update_status()

    def save_copy(self):
        if self.bank is None:
            return
        d = filedialog.askdirectory(initialdir=os.path.expanduser('~'))
        if not d:
            return
        written = self.bank.save_copy(d)
        messagebox.showinfo('Save Copy',
                            'Wrote %d file(s) to:\n%s' % (len(written), d))

    def revert(self):
        if self.bank is None:
            return
        if not self.bank.dirty:
            return
        if messagebox.askyesno('Revert', 'Discard all unsaved changes?'):
            self.bank.load()
            for p in self.panels.values():
                p.refresh_list()
            self.update_status()


def main():
    app = App()
    app.mainloop()


if __name__ == '__main__':
    main()
