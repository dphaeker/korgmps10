"""Editing an INST's block layout: layers, round robins, several blocks at
once, OSC2 on / off.
"""


import os
from tkinter import filedialog, messagebox, simpledialog

import mps10_format as F
import mps10_import as MI
import mps10_layout as LY

from ..util import clamp
from ..widgets import Chooser, Menu


class BlockMixin(object):
    """Editing an INST's block layout: layers, round robins, several blocks at once, OSC2 on / off."""

    # ---- block layout: several blocks at once ---------------------------
    def _osc_base(self):
        return F.OSC1_BASE if self.osc == 0 else F.OSC2_BASE

    def layout_rows(self, inst=None, osc_base=None):
        inst = self.inst_idx if inst is None else inst
        return F.osc_block_layout(
            self.bank.buf['instrument'], F.record_offset('instrument', inst),
            self._osc_base() if osc_base is None else osc_base)

    @staticmethod
    def on_layers(rows):
        n = 0
        while n < 8 and rows[n]['velocity_bottom']:
            n += 1
        return n

    def current_cell(self):
        if self.inst_idx is None:
            return None
        rows = self.layout_rows()
        if self.layer < self.on_layers(rows):
            for c, cell in enumerate(rows[self.layer]['cells']):
                if cell[2] == self.block:
                    return self.layer, c
        return None

    def target_cells(self):
        """The picked blocks, else the current one: [(layer, col)]."""
        if self.inst_idx is None or not self.bank.is_loaded('instrument'):
            return []
        rows = self.layout_rows()
        on = self.on_layers(rows)
        sel = {(r, c) for r, c in self.sel_blocks
               if r < on and c < len(rows[r]['cells'])}
        if not sel:
            sel = {self.current_cell()} - {None}
        return sorted(sel)

    def edit_layout(self, label, fn, inst=None, osc_base=None):
        """Run fn(layers, spares) -> message on the OSC's layout and write
        it back as one undo step."""
        inst = self.inst_idx if inst is None else inst
        if inst is None or not self.bank.is_loaded('instrument'):
            return None
        ob = self._osc_base() if osc_base is None else osc_base
        buf = self.bank.buf['instrument']
        layers, spares = LY.load(buf, inst, ob)
        try:
            msg = fn(layers, spares)
            layers = LY.store(buf, inst, ob, layers, spares)
        except ValueError as e:
            self.flash(str(e))
            return None
        self.label_next(label)
        self.bank.mark_dirty('instrument')
        self.sel_blocks = set()
        if inst == self.inst_idx:
            self.layer = clamp(self.layer, 0, len(layers) - 1)
            cells = self.layout_rows()[self.layer]['cells']
            if self.block not in [c[2] for c in cells]:
                self.block = cells[0][2]
        if msg:
            self.flash(msg)
        self.after_param_change(None, rebuild=True)
        return msg

    def remove_blocks(self, cells=None):
        if self.inst_idx is None:
            return
        cells = cells or self.target_cells()
        if not cells:
            return

        def fn(layers, spares):
            n = len(layers)
            gone = LY.remove(layers, cells)
            spares[:0] = gone
            lost = n - len(layers)
            return 'Removed %d block%s%s' % (
                len(gone), '' if len(gone) == 1 else 's',
                ' and %d layer%s' % (lost, '' if lost == 1 else 's')
                if lost else '')
        self.edit_layout('Remove blocks', fn)

    def remove_layers(self, layers):
        rows = self.layout_rows()
        self.remove_blocks([(r, c) for r in layers
                            for c in range(len(rows[r]['cells']))])

    def _set_blocks(self, cells, label, write):
        rows = self.layout_rows()
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + self._osc_base()
        self.label_next(label)
        for r, c in cells:
            write(buf, b + 84 + 16 * rows[r]['cells'][c][2])
        self.bank.mark_dirty('instrument')
        self.after_param_change(None, rebuild=True)

    def set_blocks_level(self, v, cells=None):
        cells = cells or self.target_cells()
        v = clamp(int(v), 0, 100)
        self._set_blocks(cells, 'Set level of %d blocks' % len(cells),
                         lambda buf, o: buf.__setitem__(o + 4, v))
        self.flash('Level %d on %d block%s' % (v, len(cells),
                                              '' if len(cells) == 1 else 's'))

    def ask_blocks_level(self):
        cells = self.target_cells()
        if not cells:
            return
        rows = self.layout_rows()
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + self._osc_base()
        r, c = cells[0]
        cur = buf[b + 84 + 16 * rows[r]['cells'][c][2] + 4]
        v = simpledialog.askinteger(
            'Level', 'Level for %d block%s (0-100):' % (
                len(cells), '' if len(cells) == 1 else 's'),
            minvalue=0, maxvalue=100, initialvalue=cur, parent=self)
        if v is not None:
            self.set_blocks_level(v, cells)

    def set_blocks_sample(self, num, cells=None):
        cells = cells or self.target_cells()
        self._set_blocks(cells, 'Set sample of %d blocks' % len(cells),
                         lambda buf, o: F.set_field(buf, o, 'u16', num))

    def choose_blocks_sample(self):
        cells = self.target_cells()
        if not cells:
            return
        one = len(cells) == 1
        Chooser(self, 'Sample%s for %d block%s' % (
            '' if one else 's', len(cells), '' if one else 's'),
            self.sample_choices(), None,
            lambda v: self.set_blocks_samples(v, cells), multi=True,
            on_preview=self.preview_sample)

    def set_blocks_samples(self, nums, cells=None):
        """One sample: onto every picked block. Several: the first onto the
        first picked block, the second onto the second, and so on; samples
        left over are added as round robins of the last picked layer."""
        nums = list(nums)
        cells = cells or self.target_cells()
        if not nums or not cells or self.inst_idx is None:
            return
        if len(nums) == 1:
            return self.set_blocks_sample(nums[0], cells)
        rows = self.layout_rows()
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + self._osc_base()
        pairs = list(zip(cells, nums))
        self.label_next('Set samples of %d blocks' % len(pairs))
        for (r, c), num in pairs:
            F.set_field(buf, b + 84 + 16 * rows[r]['cells'][c][2], 'u16', num)
        self.bank.mark_dirty('instrument')
        rest = nums[len(pairs):]
        if rest:
            self.commit()
            self.add_samples(rest, layer=cells[-1][0])
            self.flash('%d samples on the picked blocks, %d added as round '
                       'robins' % (len(pairs), len(rest)))
        else:
            self.after_param_change(None, rebuild=True)
            self.flash('%d samples put on %d blocks%s' % (
                len(pairs), len(pairs), '' if len(cells) == len(pairs) else
                ' (%d picked blocks left as they were)'
                % (len(cells) - len(pairs))))

    def spread_velocities(self):
        def fn(layers, spares):
            LY.spread(layers)
            return 'Velocity spread evenly over %d layer%s' % (
                len(layers), '' if len(layers) == 1 else 's')
        self.edit_layout('Spread velocities', fn)

    def play_block(self):
        cells = self.target_cells()
        if not cells:
            return
        r, c = cells[0]
        sn = self.layout_rows()[r]['cells'][c][3]
        if not F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
            return self.flash('That block plays no user sample.')
        path = self.bank.wav_path_for_sample(sn - F.SAMPLE_USER_BASE)
        if not self.player.available:
            self.flash('No audio player found.')
        elif path:
            self.player.play(path, self.prefs['volume'] / 100.0, pad='lib')
            self._update_stop_led()
            self._schedule_poll()

    def add_samples(self, nums, layer=None, as_layers=False, replace=None,
                    inst=None, osc_base=None):
        """Put sample numbers *nums* into the layout: onto block *replace*
        (layer, col) first, then as round robins of *layer* (default: the
        current one) or, with as_layers, as new velocity layers."""
        nums = list(nums)
        if not nums:
            return None
        layer = self.layer if layer is None else layer

        def fn(layers, spares):
            tmpl = spares[0] if spares else bytes(16)
            done, skipped = 0, 0
            rest = nums
            if replace is not None:
                r, c = replace
                blk = layers[r]['blocks'][c]
                layers[r]['blocks'][c] = LY.with_sample(blk, rest[0])
                tmpl, rest, done = blk, rest[1:], 1
            elif layers:
                li = min(layer, len(layers) - 1)
                tmpl = layers[li]['blocks'][0]
            if as_layers or not layers:
                k = LY.add_layers(layers, len(layers), rest, tmpl)
                where = 'as new velocity layers'
            else:
                li = min(layer, len(layers) - 1)
                k = LY.add_round_robins(layers, li, rest, tmpl)
                where = 'as round robins of layer %d' % (li + 1)
            done += k
            skipped = len(rest) - k
            if not done:
                raise ValueError('All 8 blocks are used: remove one first.')
            msg = 'Added %d sample%s %s' % (done, '' if done == 1 else 's',
                                             where)
            if skipped:
                msg += ' (%d did not fit: 8 blocks per OSC)' % skipped
            return msg
        return self.edit_layout('Add %d samples' % len(nums), fn, inst,
                                osc_base)

    def add_wavs(self, as_layers=False):
        if self.inst_idx is None:
            return
        paths = filedialog.askopenfilenames(
            parent=self, title='WAV files to add',
            filetypes=[('WAV files', '*.wav *.WAV')])
        if not paths:
            return
        try:
            nums = [self._sample_number('file', p) for p in sorted(paths)]
        except (ValueError, OSError) as e:
            messagebox.showerror('Add WAVs', str(e), parent=self)
            return
        self.add_samples(nums, as_layers=as_layers)

    # ---- layers from a folder of velocity WAVs ----------------------------
    def layers_from_folder(self, folder=None):
        """Replace the open OSC's layout with a folder of WAVs: velocity
        groups (V1..V11 folders or names) become layers, loudest first,
        and _a/_b tails round robins, fitted into the 8 blocks."""
        if self.inst_idx is None:
            return None
        folder = folder or filedialog.askdirectory(
            parent=self, title='Folder of velocity WAVs')
        if not folder:
            return None
        paths = []
        for root, _dirs, files in os.walk(folder):
            paths += [os.path.join(root, f) for f in files
                      if MI.is_wav(f) and not f.startswith('._')]
        if not paths:
            return self.flash('No WAV files in that folder.')
        fit = MI.fit_osc(MI.group_files(paths))          # soft -> loud
        used = [p for layer in fit for p in layer]
        try:
            nums = {p: MI.add_sample(self.bank, p) for p in used}
        except (ValueError, OSError) as e:
            messagebox.showerror('Fill layers', str(e), parent=self)
            return None
        bottoms = MI.velocity_bottoms(len(fit))

        def fn(layers, spares):
            tmpl = layers[0]['blocks'][0] if layers else \
                (spares[0] if spares else bytes(16))
            spares[:0] = [blk for l in layers for blk in l['blocks']]
            layers[:] = [{'rec': bytes([bt]) + bytes(7),
                          'blocks': [LY.with_sample(tmpl, nums[p])
                                     for p in layer]}
                         for layer, bt in zip(fit[::-1], bottoms[::-1])]
            return '%d layer%s, %d block%s from %s' % (
                len(fit), '' if len(fit) == 1 else 's', len(used),
                '' if len(used) == 1 else 's', os.path.basename(folder))
        return self.edit_layout('Fill layers from folder', fn)

    def block_menu(self, e):
        """Right-click menu for the picked blocks (LAYOUT grid or LIST)."""
        cells = self.target_cells()
        if not cells:
            return 'break'
        n = len(cells)
        layers = sorted({r for r, _c in cells})
        m = Menu(self, tearoff=0)
        m.add_command(label='Remove %s' % ('this block' if n == 1 else
                                           '%d blocks' % n),
                      command=lambda: self.remove_blocks(cells))
        m.add_command(label='Remove layer%s %s' % (
            '' if len(layers) == 1 else 's',
            ', '.join(str(r + 1) for r in layers)),
            command=lambda: self.remove_layers(layers))
        m.add_separator()
        self.focus_area = 'blocks'
        m.add_command(label='Copy %s' % ('block' if n == 1 else
                                         '%d blocks' % n), command=self.copy)
        can = self.paste_label()
        m.add_command(label=can or 'Paste', command=self.paste,
                      state='normal' if can else 'disabled')
        m.add_separator()
        m.add_command(label='Set level...', command=self.ask_blocks_level)
        m.add_command(label='Choose sample...',
                      command=self.choose_blocks_sample)
        m.add_command(label='Play', command=self.play_block)
        m.add_separator()
        m.add_command(label='Add WAVs as round robins...',
                      command=lambda: self.add_wavs(False))
        m.add_command(label='Add WAVs as new layers...',
                      command=lambda: self.add_wavs(True))
        m.add_command(label='Spread velocity evenly',
                      command=self.spread_velocities)
        m.add_command(label='Fill layers from a folder...',
                      command=self.layers_from_folder)
        m.add_separator()
        m.add_command(label='Level-match layers and round robins',
                      command=lambda: self.match_levels(self.inst_idx))
        m.add_command(label='Humanize round robins...',
                      command=lambda: self.ask_humanize([self.inst_idx]))
        self._block_ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def toggle_osc2(self, ii=None, on=None):
        """Turn the INST's OSC2 on or off (its blocks are kept, so turning
        it back on brings them back)."""
        ii = self.inst_idx if ii is None else ii
        if ii is None or self.bank is None or \
                not self.bank.is_loaded('instrument'):
            return None
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', ii) + 27
        on = (not buf[o]) if on is None else bool(on)
        if bool(buf[o]) == on:
            return on
        self.label_next('OSC2 %s' % ('on' if on else 'off'))
        buf[o] = 1 if on else 0
        self._osc1_floor(ii, on)
        self.bank.mark_dirty('instrument')
        if not on and self.osc == 1 and ii == self.inst_idx:
            self.osc = 0
            self.sel_blocks = set()
            self.layer = self.block = 0
        self.after_param_change(None, rebuild=True)
        self.flash('OSC2 of %s is %s.' % (F.read_name(
            buf, 'instrument', ii), 'ON' if on else 'OFF (its blocks are '
            'kept; turn it on to get them back)'))
        return on

    def _osc1_floor(self, ii, osc2_on):
        """An import that splits layers over OSC1 and OSC2 starts OSC1 at a
        high velocity. With OSC2 off, OSC1's lowest layer must start at 1 or
        soft hits are silent; with OSC2 back on, it starts again just above
        OSC2's top layer."""
        buf = self.bank.buf['instrument']
        rec = F.record_offset('instrument', ii)

        def bottoms(ob):
            b = rec + ob + 20
            out = []
            for li in range(8):
                if not buf[b + 8 * li]:
                    break
                out.append(b + 8 * li)
            return out
        one = bottoms(F.OSC1_BASE)
        if not one:
            return
        low = one[-1]
        if not osc2_on:
            buf[low] = 1
            return
        two = bottoms(F.OSC2_BASE)
        if buf[low] != 1 or not two:
            return
        top = buf[two[0]]
        step = (top - buf[two[1]]) if len(two) > 1 else \
            max(1, 127 // (len(one) + len(two)))
        above = buf[one[-2]] if len(one) > 1 else 128
        if top + step < above:
            buf[low] = top + step

    def osc2_menu(self, e):
        if self.inst_idx is None:
            return 'break'
        on = bool(self.bank.buf['instrument'][
            F.record_offset('instrument', self.inst_idx) + 27])
        m = Menu(self, tearoff=0)
        m.add_command(label='Turn OSC2 %s' % ('off' if on else 'on'),
                      command=lambda: self.toggle_osc2(on=not on))
        self._osc2_menu = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'
