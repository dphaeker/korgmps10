"""Batch tools: WAV edits, level matching, humanize, velocity presets, kit
templates.
"""


import os
import random
import shutil
import time
from tkinter import simpledialog

import mps10_audio as A
import mps10_fields as F2
import mps10_format as F
import mps10_import as MI
import mps10_undo as UN
import mps10_balance as BAL
import mps10_wavtools as WT

from ..tables import TablesWindow


class ToolsMixin(object):
    """Batch tools: WAV edits, level matching, humanize, velocity presets, kit templates."""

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
            try:
                shutil.copy2(path, keep)
            except OSError as e:            # disk full: leave the WAV alone
                err = str(e)
                if os.path.exists(keep):
                    os.remove(keep)
                continue
            try:
                _n, rate = WT.frames_and_rate(path)
                if how == 'normalize':
                    WT.normalize(path)
                elif how == 'fade_in':
                    WT.fade_in(path, arg * rate / 1000.0)
                elif how == 'fade_out':
                    WT.fade_out(path, arg * rate / 1000.0)
                elif how == 'gain':                 # arg: {sample: dB}
                    WT.gain(path, arg[si])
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
            try:
                self.bank.save_kind('sample')
            except OSError as e:
                err = 'NOT SAVED, press WRITE: %s' % e
        if hasattr(self.bank, 'build_wav_map'):
            self.bank.build_wav_map()
        word = {'normalize': 'Normalize', 'fade_in': 'Fade in',
                'fade_out': 'Fade out', 'crop': 'Crop',
                'gain': 'Balance levels of'}[how]
        self.commit('%s %d sample%s' % (word, done, '' if done == 1 else 's'),
                    moves=moves, saved=crop_saved)
        self.flash('%s: %d sample%s%s' % (word, done, '' if done == 1 else
                                          's', ' (%s)' % err if err else ''))
        self.after_param_change(None, rebuild=True)
        return done

    def balance_kits(self, ks=None):
        """Raise the quiet drums (hi-hats, rides...) of kits *ks* (default:
        the current kit) by changing their WAVs, one gain per INST, and
        make INSTs whose soft hits are silent play from velocity 1."""
        if self.bank is None or not self.bank.is_loaded('instrument'):
            return None
        ks = [self.kit_idx] if ks is None else list(ks)
        insts = []
        for k in ks:
            insts += [ii for ii in BAL.kit_insts(self.bank, k)
                      if ii not in insts]
        try:
            plan = BAL.plan(self.bank, insts)
        except (OSError, ValueError, EOFError) as e:
            return self.flash('Balance levels: %s' % e)
        fixes = BAL.soft_hit_fixes(self.bank, insts)
        buf = self.bank.buf['instrument']
        for off, _v in fixes:
            buf[off] = 1
        if fixes:
            self.bank.mark_dirty('instrument')
        gains = {si: g for g, samples in plan.values() for si in samples}
        if gains:
            self.wav_edit(sorted(gains), 'gain', gains)
        elif fixes:
            self.label_next('Fix silent soft hits')
            self.commit()
            self.after_param_change(None, rebuild=True)
        lines = BAL.describe(self.bank, plan)
        msg = ('Raised %d INST%s: %s' % (len(lines), '' if len(lines) == 1
                                          else 's', ', '.join(lines))
               if lines else 'Levels already balanced')
        if fixes:
            msg += '; %d INST%s now play soft hits' % (
                len(fixes), '' if len(fixes) == 1 else 's')
        self.flash(msg + '.')
        return plan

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
