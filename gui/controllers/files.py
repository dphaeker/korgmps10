"""Opening, saving, backups, importing WAVs / folders / presets, deleting kits,
INSTs and samples.
"""


import os
from tkinter import filedialog, messagebox, simpledialog

import mps10_backup as MB
import mps10_delete as MD
import mps10_format as F
import mps10_import as MI
import mps10_preset as PR
import mps10_undo as UN
import mps10_usage as UG
from mps10_bank import Bank

from ..dialogs import BatchImportDialog, QuickInstDialog, UsbExportDialog


class FileMixin(object):
    """Opening, saving, backups, importing WAVs / folders / presets, deleting kits, INSTs and samples."""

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

    def _sample_number(self, kind, raw):
        if kind == 'sample':
            return F.SAMPLE_USER_BASE + raw
        if kind == 'fsample':
            return raw                  # factory sample: its own number
        return MI.add_sample(self.bank, raw, 0x80, None, [])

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

    def delete_kits(self, ks, ask=True):
        """Reset several kits to Init Kit with one question and one undo
        step."""
        ks = sorted(set(ks))
        if len(ks) == 1:
            return self.delete_item('kit', ks[0], ask)
        b = self.bank
        if b is None or not ks:
            return False
        self.commit()
        names = ', '.join('U%03d' % (k + 1) for k in ks[:12]) + \
            (' ...' if len(ks) > 12 else '')
        if ask and not messagebox.askyesno(
                'Delete kits', 'Reset %d kits (%s) to an empty Init Kit?\n\n'
                'All their pads, effects and settings are cleared. The kit '
                'slots stay (the MPS-10 always has 100 user kits). Nothing is '
                'written until you press WRITE.' % (len(ks), names),
                parent=self):
            return False
        for k in ks:
            MD.delete_kit(b, k)
        self.commit('Delete %d kits' % len(ks), merge=False)
        if self.library is not None:
            self.library.last = None
            self.library.kits.lb.selection_clear(0, 'end')
        self._usage = None
        self.update_status()
        self.redraw_pads()
        self.render_lcd()
        self.flash('%d kits reset to Init Kit (unsaved).' % len(ks), ms=8000)
        return True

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

    def import_preset(self, path=None, folder=False):
        """A drum preset (Ableton .adg, Logic .exs / .patch, Kontakt .nki,
        Battery .nbkt) -> INSTs + kit. *folder*: pick a Logic .patch
        bundle as a folder (file dialogs may not show it as a file)."""
        self.label_next('Import drum preset')
        if self.bank is None or not self.bank.is_loaded('instrument'):
            return None
        if path is None and folder:
            path = filedialog.askdirectory(
                title='Choose a Logic Drum Machine Designer .patch',
                parent=self)
        elif path is None:
            path = filedialog.askopenfilename(
                title='Choose a drum preset',
                filetypes=[('Drum presets', '*.adg *.exs *.nki *.nbkt '
                            '*.patch'),
                           ('Ableton Drum Rack', '*.adg'),
                           ('Logic Sampler', '*.exs'),
                           ('Logic Drum Machine Designer', '*.patch'),
                           ('Kontakt', '*.nki'), ('Battery 4', '*.nbkt'),
                           ('All files', '*.*')])
        if not path:
            return None
        path = PR.preset_path(path)
        try:
            pads = PR.read_preset(path)
        except Exception as e:                 # unreadable / unsupported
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
        return BatchImportDialog(self, os.path.dirname(path.rstrip('/\\')),
                                 preset=path)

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
