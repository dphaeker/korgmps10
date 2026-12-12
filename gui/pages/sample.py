"""SAMPLE and UTILITY mode screens: samples, waveform, categories.
"""


import os
import tkinter as tk

import mps10_format as F

from .base import Page
from ..theme import (
    FONT, F_LCD, F_LCD_S, LCD_BG, LCD_BOX, LCD_CURSOR, LCD_CYAN, LCD_DIM,
    MAGENTA, WARN)
from ..util import wav_peaks
from ..widgets import LcdList, Param, ParamList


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
