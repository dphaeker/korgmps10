"""INST mode screens: INST edit, velocity, block layout, block edit, layer
list.
"""


import tkinter as tk
from tkinter import ttk

import mps10_fields as F2
import mps10_format as F
import mps10_layout as LY
from mps10_bank import Bank

from .base import Page
from ..theme import (
    FONT, F_LCD, F_LCD_B, F_LCD_S, LCD_BG, LCD_BOX, LCD_CURSOR, LCD_CYAN,
    LCD_DIM, LCD_FG, LCD_ORANGE, LCD_PURPLE, LCD_TAB, MULTI_MASK,
    PAD_LONG, PAD_SEL, RIGHT_CLICK, WARN)
from ..util import PAD_OPTS, VEL_BOTTOM, clamp, curve_y, fmt_signed
from ..widgets import AutoScrollbar, Chooser, FlatButton, Param, ParamList


# ---- INST mode ------------------------------------------------------------
class InstBase(Page):
    def ok(self):
        return self.app.inst_idx is not None and \
            self.bank.is_loaded('instrument')

    def osc_base(self):
        return F.OSC1_BASE if self.app.osc == 0 else F.OSC2_BASE

    def header_extra(self, hdr):
        app = self.app
        osc2_on = self.ok() and bool(self.bank.buf['instrument'][
            F.record_offset('instrument', app.inst_idx) + 27])
        if self.ok():
            # one click turns OSC2 on / off (like a pad's ON / OFF)
            sw = tk.Label(hdr, text=' OSC2 %s ' % ('ON' if osc2_on else 'OFF'),
                          font=F_LCD_S + ('bold',),
                          bg='#123d22' if osc2_on else '#3a1616',
                          fg=LCD_CURSOR if osc2_on else WARN, cursor='hand2')
            sw.pack(side='right', padx=(2, 6))
            sw.bind('<Button-1>', lambda e: app.toggle_osc2())
            self.osc2_switch = sw
        for i, (name, col) in reversed(list(enumerate(
                (('OSC1', LCD_ORANGE), ('OSC2', LCD_PURPLE))))):
            on = (app.osc == i)
            text = ' %s ' % name if i == 0 or osc2_on or not self.ok() \
                else ' OSC2 (off) '
            lab = tk.Label(hdr, text=text, font=F_LCD_S + ('bold',),
                           bg=col if on else LCD_TAB,
                           fg='#000000' if on else LCD_DIM, cursor='hand2')
            lab.pack(side='right', padx=2)
            lab.bind('<Button-1>', lambda e, i=i: app.set_osc(i))
            if i == 1 and self.ok():
                for seq in RIGHT_CLICK:
                    lab.bind(seq, lambda e: app.osc2_menu(e))
        if self.ok():
            nm = F.read_name(self.bank.buf['instrument'], 'instrument',
                             self.app.inst_idx)
            tk.Label(hdr, text='[%s]' % nm, bg=LCD_BG, fg=LCD_CYAN,
                     font=F_LCD_S + ('bold',)).pack(side='left', padx=6)

    def no_inst(self, body):
        app = self.app
        num = app.pad_inst_number(app.pad_idx)
        kind = Bank.inst_kind(num)
        msg = {'off': '%s has no INST assigned.',
               'preset': '%s plays a preset INST (built into the MPS-10).\n'
                         'Presets cannot be edited from a bank export.',
               'expansion': '%s plays an expansion INST, which is not part '
                            'of this bank.'}.get(kind, '%s')
        tk.Label(body, text=msg % PAD_LONG[app.pad_idx], bg=LCD_BG, fg=WARN,
                 font=F_LCD, justify='left', anchor='w').pack(fill='x', padx=8,
                                                              pady=(10, 6))
        p = app.pad_idx
        put = []
        if kind == 'off':
            put = [Param('Put INST on %s' % PAD_LONG[p], 'pick',
                         get=lambda: None,
                         set=lambda v: app.set_pad_inst(
                             p, F.INST_USER_BASE + v),
                         choices=app.user_inst_choices,
                         fmt=lambda v: '(choose)', rebuild=True, width=24)]
            tgt = app.pad_on_target(p)
            if tgt:
                put.append(Param('Turn %s on' % PAD_LONG[p], 'action',
                                 action=lambda: app.toggle_pad(p),
                                 fmt=lambda: app.bank.inst_label(tgt)))
        ps = put + [Param('Edit user INST', 'pick', get=lambda: app.inst_idx,
                    set=app.set_inst, choices=app.user_inst_choices,
                    fmt=lambda v: '(choose)' if v is None else
                    F.read_name(app.bank.buf['instrument'], 'instrument', v),
                    rebuild=True, width=24),
              Param('New INST...', 'action', action=app.new_instrument,
                    fmt=lambda: 'create'),
              Param('New INST from WAVs...', 'action',
                    action=app.new_inst_from_wavs, fmt=lambda: '1-16 files'),
              Param('Import a folder...', 'action',
                    action=app.import_folder, fmt=lambda: 'INSTs + kits'),
              Param('PAD#', 'enum', get=lambda: app.pad_idx,
                    set=app.select_pad_silent, opts=PAD_OPTS, rebuild=True)]
        self.plist = ParamList(body, app, ps)
        self.plist.pack(fill='both', expand=True)


class InstTopPage(InstBase):
    tab = 'INST'
    title = 'INST'

    def header_extra(self, hdr):
        if self.ok():
            Page.header_extra(self, hdr)

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app, i, f = self.app, self.app.inst_idx, self.fld
        num = F.INST_USER_BASE + i
        pad_num = app.pad_inst_number(app.pad_idx)
        if pad_num == num:
            where = '%s plays this INST' % PAD_LONG[app.pad_idx]
            assign = []
        else:
            where = '%s plays %s' % (PAD_LONG[app.pad_idx],
                                     app.bank.inst_label(pad_num))
            assign = [Param('Assign to %s' % PAD_LONG[app.pad_idx], 'action',
                            action=app.assign_inst_to_pad,
                            fmt=lambda: 'assign')]
        ps = [Param('PAD#', 'enum', get=lambda: app.pad_idx,
                    set=app.select_pad_follow, opts=PAD_OPTS, rebuild=True),
              Param('INST', 'pick', get=lambda: app.inst_idx, set=app.set_inst,
                    choices=app.user_inst_choices, rebuild=True, width=24,
                    fmt=lambda v: '[%s]' % F.read_name(
                        app.bank.buf['instrument'], 'instrument', v)),
              Param(where, 'info', get=lambda: '', color=LCD_CYAN)] + assign + [
              f('instrument', i, 0, 'Name', 'name', size=24, width=24),
              f('instrument', i, 24, 'Level', 'u8', lo=0, hi=100,
                fmt=lambda v: '%03d' % v),
              f('instrument', i, 25, 'Transpose', 's8', lo=-24, hi=12,
                fmt=fmt_signed),
              f('instrument', i, 26, 'BPM Refer to', opts=F.BPM_BASE_BLOCK,
                width=14),
              f('instrument', i, 27, 'OSC2', opts=F.ONOFF),
              Param('Category', 'pick', get=f('instrument', i, 28, '').get,
                    set=f('instrument', i, 28, '').set,
                    choices=lambda: app.category_choices('instcategory'),
                    fmt=lambda v: app.bank.category_name('instcategory', v))]
        for osc, ob, col in (('OSC1', F.OSC1_BASE, LCD_ORANGE),
                             ('OSC2', F.OSC2_BASE, LCD_PURPLE)):
            ps += [Param(osc, 'header'),
                   f('instrument', i, ob + 2, '%s Level' % osc, 'u8', lo=0,
                     hi=100, color=col),
                   f('instrument', i, ob + 3, '%s M.Tune' % osc,
                     opts=[(0, 'Disable'), (1, 'Enable')], color=col),
                   f('instrument', i, ob + 0, '%s Trigger' % osc,
                     opts=F.TRIGGER_TYPE, color=col),
                   f('instrument', i, ob + 1, '%s Mono/Poly' % osc,
                     opts=F.MONO_POLY, color=col)]
        ps += [Param('Create', 'header'),
               Param('New INST from WAVs...', 'action',
                     action=app.new_inst_from_wavs, fmt=lambda: '1-16 files'),
               Param('Import a folder...', 'action',
                     action=app.import_folder, fmt=lambda: 'INSTs + kits'),
               Param('Import a drum preset...', 'action',
                     action=app.import_preset, fmt=lambda: '.adg'),
               Param('New empty INST...', 'action', action=app.new_instrument,
                     fmt=lambda: 'create')]
        self.plist = ParamList(body, app, ps, height=app.LCD_BODY_H,
                               label_w=17)
        self.plist.pack(fill='both', expand=True)


class VelocityPage(InstBase):
    tab = 'VELOCITY'
    title = 'Velocity'

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        i, ob, f = self.app.inst_idx, self.osc_base(), self.fld
        ps = [f('instrument', i, ob + 4, 'V Response', opts=F.ONOFF),
              f('instrument', i, ob + 5, 'Velocity 1', 'u8', lo=1, hi=127),
              f('instrument', i, ob + 8, 'Level 1', 'u8', lo=0, hi=100),
              f('instrument', i, ob + 11, 'Curve A', opts=F.CURVE7),
              f('instrument', i, ob + 6, 'Velocity 2', 'u8', lo=1, hi=127),
              f('instrument', i, ob + 9, 'Level 2', 'u8', lo=0, hi=100),
              f('instrument', i, ob + 12, 'Curve B', opts=F.CURVE7),
              f('instrument', i, ob + 7, 'Velocity 3', 'u8', lo=1, hi=127),
              f('instrument', i, ob + 10, 'Level 3', 'u8', lo=0, hi=100),
              Param('Curve preset', 'action', fmt=lambda: 'choose',
                    action=lambda: Chooser(
                        self.app, 'Velocity curve preset',
                        [(n, p[0]) for n, p in enumerate(F2.VEL_PRESETS)],
                        None, lambda n: self.app.apply_vel_preset(
                            [self.app.inst_idx], F2.VEL_PRESETS[n],
                            osc_only=True)))]
        row = tk.Frame(body, bg=LCD_BG)
        row.pack(fill='both', expand=True)
        self.plist = ParamList(row, self.app, ps, label_w=11, value_w=7)
        self.plist.pack(side='left', fill='y', anchor='n')
        self.graph = tk.Canvas(row, width=200, height=200, bg=LCD_BG,
                               highlightthickness=0)
        self.graph.pack(side='left', padx=6, pady=6, anchor='n')
        self.graph.bind('<ButtonPress-1>', self._grab)
        self.graph.bind('<B1-Motion>', self._drag)
        self.graph.bind('<ButtonRelease-1>', self._drop)
        self._held = None
        self.draw_graph()

    GX0, GY0, GW, GH = 22, 8, 170, 170

    def _point_values(self):
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', self.app.inst_idx) + self.osc_base()
        return buf, o

    def _grab(self, e):
        """Pick the velocity point nearest the click (drag to move it)."""
        self.app.label_next('Drag velocity point')
        buf, o = self._point_values()
        if not buf[o + 4]:
            return
        best, dist = None, 1e9
        for n in range(3):
            x = self.GX0 + self.GW * (buf[o + 5 + n] - 1) / 126.0
            y = self.GY0 + self.GH * (1 - buf[o + 8 + n] / 100.0)
            d = (x - e.x) ** 2 + (y - e.y) ** 2
            if d < dist:
                best, dist = n, d
        if dist <= 18 ** 2:
            self._held = best
            self.graph.configure(cursor='fleur')

    def _drag(self, e):
        if self._held is None:
            return
        buf, o = self._point_values()
        n = self._held
        vel = int(round(1 + 126 * (e.x - self.GX0) / float(self.GW)))
        lvl = int(round(100 * (1 - (e.y - self.GY0) / float(self.GH))))
        lo = buf[o + 5 + n - 1] if n > 0 else 1
        hi = buf[o + 5 + n + 1] if n < 2 else 127
        buf[o + 5 + n] = clamp(vel, lo, hi)
        buf[o + 8 + n] = clamp(lvl, 0, 100)
        self.bank.mark_dirty('instrument')
        self.draw_graph()

    def _drop(self, e):
        if self._held is None:
            return
        self._held = None
        self.graph.configure(cursor='')
        self.app.after_param_change(None)

    def refresh(self):
        Page.refresh(self)
        if self.ok():
            self.draw_graph()

    def draw_graph(self):
        g = self.graph
        g.delete('all')
        buf = self.bank.buf['instrument']
        o = F.record_offset('instrument', self.app.inst_idx) + self.osc_base()
        on = buf[o + 4]
        v = [buf[o + 5], buf[o + 6], buf[o + 7]]
        lv = [buf[o + 8], buf[o + 9], buf[o + 10]]
        ca, cb = buf[o + 11], buf[o + 12]
        x0, y0, w, h = self.GX0, self.GY0, self.GW, self.GH
        g.create_rectangle(x0, y0, x0 + w, y0 + h, outline=LCD_BOX)
        for q in (0.25, 0.5, 0.75):
            g.create_line(x0 + w * q, y0, x0 + w * q, y0 + h, fill='#1c1f26')
            g.create_line(x0, y0 + h * q, x0 + w, y0 + h * q, fill='#1c1f26')
        g.create_text(x0 + w, y0 + h + 10, text='Velocity', anchor='e',
                      fill=LCD_DIM, font=F_LCD_S)
        g.create_text(x0 - 4, y0, text='Lvl', anchor='ne', fill=LCD_DIM,
                      font=F_LCD_S)

        def xy(vel, lvl):
            return (x0 + w * (vel - 1) / 126.0, y0 + h * (1 - lvl / 100.0))
        col = LCD_ORANGE if self.app.osc == 0 else LCD_PURPLE
        if not on:
            g.create_line(x0, y0, x0 + w, y0, fill=col, width=2)
            g.create_text(x0 + w / 2, y0 + h / 2, text='V Response Off',
                          fill=LCD_DIM, font=F_LCD_S)
            return
        pts = [xy(1, lv[0]), xy(v[0], lv[0])]
        for (va, la, vb, lb, c) in ((v[0], lv[0], v[1], lv[1], ca),
                                    (v[1], lv[1], v[2], lv[2], cb)):
            for s in range(1, 21):
                t = s / 20.0
                pts.append(xy(va + (vb - va) * t, la + (lb - la) * curve_y(t, c)))
        pts.append(xy(127, lv[2]))
        g.create_line(*[c for p in pts for c in p], fill=col, width=2)
        for n in range(3):
            x, y = xy(v[n], lv[n])
            g.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill=LCD_ORANGE
                               if n == 1 else col, outline='')
            g.create_text(x + 6, y - 8, text=str(n + 1), fill=LCD_FG,
                          font=F_LCD_S)
        g.create_text(x0 + 4, y0 + h - 4, anchor='sw', text='drag the points',
                      fill='#4a505c', font=(FONT, 8))


class BlockLayoutPage(InstBase):
    tab = 'LAYOUT'
    title = 'Block Layout'

    def layout(self):
        rec = F.record_offset('instrument', self.app.inst_idx)
        return F.osc_block_layout(self.bank.buf['instrument'], rec,
                                  self.osc_base())

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app, i, ob, f = self.app, self.app.inst_idx, self.osc_base(), self.fld
        lay = app.layer
        rows = self.layout()
        cells = rows[lay]['cells']
        if cells and app.block not in [c[2] for c in cells]:
            app.block = cells[0][2]
        bb = ob + 84 + 16 * app.block
        blocks = [(c[2], 'Block %s' % c[1]) for c in cells] or \
            [(app.block, 'Block %s' % 'ABCDEFGH'[app.block])]
        sample = f('instrument', i, bb, 'SAMPLE', 'u16')
        ps = [Param('Layer #', 'num', get=lambda: app.layer + 1,
                    set=lambda v: app.set_layer(v - 1), lo=1, hi=8,
                    rebuild=True),
              f('instrument', i, ob + 20 + 8 * lay, 'Bottom Velocity',
                opts=VEL_BOTTOM, rebuild=True),
              f('instrument', i, ob + 21 + 8 * lay, 'Round Robin', 'u8', lo=0,
                hi=7, fmt=lambda v: '%dset' % (v + 1), rebuild=True),
              Param('Block #', 'enum', get=lambda: app.block,
                    set=app.set_block, opts=blocks, rebuild=True),
              f('instrument', i, bb + 4, 'Level', 'u8', lo=0, hi=100),
              Param('SAMPLE', 'pick', get=sample.get, set=sample.set,
                    choices=app.sample_choices, rebuild=True, width=14,
                    preview=app.preview_sample,
                    fmt=lambda v: app.bank.sample_label(v) or '---')]
        row = tk.Frame(body, bg=LCD_BG)
        row.pack(fill='both', expand=True)
        self.plist = ParamList(row, app, ps, label_w=12, value_w=8)
        self.plist.pack(side='left', fill='y', anchor='n')
        self.grid = tk.Canvas(row, width=200, height=292, bg=LCD_BG,
                              highlightthickness=0)
        self.grid.pack(side='left', padx=4, pady=4, anchor='n')
        self.app._block_grids.append((self.grid, self))
        self.grid.bind('<ButtonPress-1>', self._press)
        self.grid.bind('<B1-Motion>', self._motion)
        self.grid.bind('<ButtonRelease-1>', self._release)
        self.grid.bind('<Motion>', self._hover)
        self.grid.bind('<Leave>', lambda e: self.hilite(None))
        for seq in RIGHT_CLICK:
            self.grid.bind(seq, self._menu)
        self._from = None
        self.draw_grid()

    def refresh(self):
        Page.refresh(self)
        if self.ok():
            self.draw_grid()

    CW, CH, GX, GY = 20, 22, 38, 18

    def draw_grid(self):
        g, rows = self.grid, self.layout()
        g.delete('all')
        g.create_text(self.GX + 4 * self.CW, 6, text='Round Robin →',
                      fill=LCD_DIM, font=F_LCD_S)
        for r in range(8):
            row = rows[r]
            y = self.GY + r * self.CH
            vb = row['velocity_bottom']
            g.create_text(self.GX - 4, y + self.CH / 2,
                          text=str(vb) if vb else 'off', anchor='e',
                          fill=LCD_FG if vb else LCD_DIM, font=(FONT, 8))
            if r == self.app.layer:
                g.create_line(self.GX - 1, y + 2, self.GX - 1, y + self.CH - 2,
                              fill='#ffffff', width=3)
            for c in range(8):
                x = self.GX + c * self.CW
                cell = row['cells'][c] if c < len(row['cells']) else None
                if cell is None:
                    g.create_rectangle(x + 1, y + 1, x + self.CW - 1,
                                       y + self.CH - 1, fill='#15171c',
                                       outline='')
                    continue
                _col, letter, bidx, sn = cell
                sel = (r == self.app.layer and bidx == self.app.block)
                fill = PAD_SEL if sel else ('#1f6f8b' if sn else '#173540')
                if not vb:
                    fill = '#2a3036'
                g.create_rectangle(x + 1, y + 1, x + self.CW - 1,
                                   y + self.CH - 1, fill=fill, outline='')
                g.create_text(x + self.CW / 2, y + self.CH / 2, text=letter,
                              fill='#000000' if sel else LCD_FG, font=(FONT, 8,
                                                                      'bold'))
                if (r, c) in self.app.sel_blocks:
                    g.create_rectangle(x + 1, y + 1, x + self.CW - 1,
                                       y + self.CH - 1, outline='#ffd27a',
                                       width=2)
        g.create_text(7, self.GY + 4 * self.CH, text='Velocity',
                      angle=90, fill=LCD_DIM, font=F_LCD_S)
        g.create_text(self.GX - 34, self.GY + 8 * self.CH + 34, anchor='nw',
                      text='drag onto a block to swap, or onto an empty '
                      'square for a round robin. Shift-click picks several; '
                      'right-click or Delete removes.',
                      fill='#6a7080', font=(FONT, 8), width=196, tags='hint')
        self.hilite(None)

    # ---- hover / drag highlight ---------------------------------------
    def block_at(self, rc, rows=None):
        """(letter, block index, sample number) of the block at cell rc,
        or None for an empty square."""
        if rc is None:
            return None
        rows = rows or self.layout()
        cells = rows[rc[0]]['cells']
        if rc[1] < len(cells):
            _c, letter, bidx, sn = cells[rc[1]]
            return letter, bidx, sn
        return None

    def _sample_text(self, blk):
        letter, _b, sn = blk
        return 'Block %s: %s' % (letter, self.bank.sample_label(sn) or
                                 '(no sample)')

    def drop_plan(self, src, dst):
        """What dropping the block at *src* on cell *dst* does:
        (ok, cell that lights up, text)."""
        rows = self.layout()
        seq = [len(r['cells']) for r in rows]
        sr, sc = src
        dr, dc = dst
        if dst == src:
            return None
        here = self.block_at(dst, rows)
        if here is not None:
            return True, dst, 'Swap block %s with %s' % (
                self.block_at(src, rows)[0], here[0])
        if not rows[dr]['velocity_bottom']:
            return False, dst, 'Layer %d is off (set its Bottom Velocity)' % (
                dr + 1)
        n = seq[dr] + (0 if sr == dr else 1)
        text = 'Move to layer %d as round robin %d' % (dr + 1, n)
        if sr != dr and seq[sr] < 2:
            text += ' (layer %d goes away)' % (sr + 1)
        return True, (dr, n - 1), text

    def sample_drop_plan(self, dst, n=1):
        rows = self.layout()
        on = self.app.on_layers(rows)
        blk = self.block_at(dst, rows)
        free = LY.MAX_BLOCKS - sum(len(rows[r]['cells']) for r in range(on))
        what = 'the sample' if n == 1 else '%d samples' % n
        if dst[0] < on and blk is not None:
            if n == 1:
                return True, dst, 'Put the sample on block %s' % blk[0]
            return True, dst, 'Block %s gets the first, %d more as round ' \
                'robins' % (blk[0], n - 1)
        if free <= 0:
            return False, dst, 'All 8 blocks are used: remove one first'
        if dst[0] < on:
            return True, (dst[0], len(rows[dst[0]]['cells'])), \
                'Add %s to layer %d as round robins' % (what, dst[0] + 1)
        return True, (on, 0), 'Add %s as new velocity layers' % what

    def hilite(self, plan):
        """Light up one square: plan = (ok, (row, col), text), or None to
        show the selected block's sample."""
        g = self.grid
        try:
            g.delete('hot')
        except tk.TclError:
            return
        if plan is None:
            rows = self.layout()
            sel = next(((r, c) for r in range(8)
                        for c, cell in enumerate(rows[r]['cells'])
                        if r == self.app.layer and cell[2] == self.app.block),
                       None)
            blk = self.block_at(sel, rows)
            text = self._sample_text(blk) if blk else ''
            ok, rc = True, None
        else:
            ok, rc, text = plan
        col = LCD_CURSOR if ok else WARN
        if rc is not None:
            x = self.GX + rc[1] * self.CW
            y = self.GY + rc[0] * self.CH
            g.create_rectangle(x, y, x + self.CW, y + self.CH, outline=col,
                               width=3, tags='hot')
        g.create_text(self.GX - 34, self.GY + 8 * self.CH + 3, anchor='nw',
                      text=text, fill=col if plan else LCD_FG,
                      font=(FONT, 9, 'bold'), tags='hot', width=196)

    def _hover(self, e):
        if self._from is not None:
            return
        rc = self._cell(e)
        blk = self.block_at(rc)
        self.hilite((True, rc, self._sample_text(blk)) if blk else None)

    def _cell(self, e):
        r = int((e.y - self.GY) // self.CH)
        c = int((e.x - self.GX) // self.CW)
        if 0 <= r < 8 and 0 <= c < 8 and e.x >= self.GX and e.y >= self.GY:
            return r, c
        return None

    def _click(self, e):
        rc = self._cell(e)
        if rc is None:
            return
        r, c = rc
        cells = self.layout()[r]['cells']
        self.app.sel_blocks = set()
        self.app.layer = r
        if c < len(cells):
            self.app.block = cells[c][2]
        self.app.render_lcd()

    def _press(self, e):
        rc = self._cell(e)
        self._from = None
        self._toggled = False
        self.app.focus_area = 'blocks'
        if rc is None:
            return
        if e.state & MULTI_MASK:                # Shift / Cmd / Ctrl-click
            self._toggled = True
            self.toggle(rc)
            return 'break'
        cells = self.layout()[rc[0]]['cells']
        if rc[1] < len(cells):
            self._from = rc
            self._letter = cells[rc[1]][1]

    def _motion(self, e):
        if self._from is None:
            return
        g = self.grid
        g.delete('ghost')
        g.create_rectangle(e.x - self.CW / 2, e.y - self.CH / 2,
                           e.x + self.CW / 2, e.y + self.CH / 2,
                           outline=LCD_CURSOR, width=2, tags='ghost')
        g.create_text(e.x, e.y, text=self._letter, fill=LCD_CURSOR,
                      font=(FONT, 8, 'bold'), tags='ghost')
        g.configure(cursor='fleur')
        dst = self._cell(e)
        plan = self.drop_plan(self._from, dst) if dst else None
        if plan:
            self.hilite(plan)
        else:
            g.delete('hot')

    def toggle(self, rc):
        """Add or take a block out of the multi-selection."""
        app = self.app
        rows = self.layout()
        if self.block_at(rc, rows) is None or \
                not rows[rc[0]]['velocity_bottom']:
            return
        if not app.sel_blocks:
            cur = app.current_cell()
            if cur and cur != rc:
                app.sel_blocks.add(cur)
        app.sel_blocks ^= {rc}
        self.draw_grid()

    def _menu(self, e):
        self.app.focus_area = 'blocks'
        rc = self._cell(e)
        rows = self.layout()
        if rc is None or self.block_at(rc, rows) is None or \
                not rows[rc[0]]['velocity_bottom']:
            return 'break'
        if rc not in self.app.sel_blocks:
            self.app.sel_blocks = set()
            self.app.layer, self.app.block = rc[0], self.block_at(rc, rows)[1]
            self.draw_grid()
        return self.app.block_menu(e)

    def _release(self, e):
        if getattr(self, '_toggled', False):
            self._toggled = False
            return
        src, self._from = self._from, None
        self.grid.delete('ghost')
        self.hilite(None)
        self.grid.configure(cursor='')
        dst = self._cell(e)
        if src is None or dst is None or dst == src:
            return self._click(e)
        msg = self.move_block(src, dst)
        if msg:
            self.app.flash(msg)
        self.app.after_param_change(None, rebuild=True)

    def move_block(self, src, dst):
        """Drag and drop on the grid. Onto another block: the two swap
        (sample, level, tune, envelope ...). Onto an empty cell of a layer
        that is on: the block moves there, so that layer gains a round robin
        and the other loses one. Returns a message for the status bar."""
        self.app.label_next('Move block')
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.app.inst_idx) + \
            self.osc_base()
        rows = self.layout()
        seq = [[c[2] for c in row['cells']] for row in rows]
        sr, sc = src
        dr, dc = dst
        sb = seq[sr][sc]
        data = [bytes(buf[b + 84 + 16 * k:b + 100 + 16 * k]) for k in range(8)]
        if dc < len(seq[dr]):                       # swap two blocks
            db = seq[dr][dc]
            buf[b + 84 + 16 * sb:b + 100 + 16 * sb] = data[db]
            buf[b + 84 + 16 * db:b + 100 + 16 * db] = data[sb]
            self.app.layer, self.app.block = dr, db
            self.bank.mark_dirty('instrument')
            return 'Swapped blocks %s and %s' % ('ABCDEFGH'[sb],
                                                 'ABCDEFGH'[db])
        if not rows[dr]['velocity_bottom']:
            return 'Layer %d is off: set its Bottom Velocity first.' % (dr + 1)
        seq[sr].pop(sc)
        seq[dr].append(sb)
        gone = ''
        if not seq[sr]:
            # its only block left: the layer goes away and the layers below
            # move up (the device keeps the layers that are on first, and
            # the last one starts at velocity 1)
            on = [li for li in range(8) if rows[li]['velocity_bottom']]
            recs = [bytes(buf[b + 20 + 8 * li:b + 28 + 8 * li])
                    for li in range(8)]
            last = sr == on[-1]
            del recs[sr]
            recs.append(bytes(8))
            for li in range(8):
                buf[b + 20 + 8 * li:b + 28 + 8 * li] = recs[li]
            del seq[sr]
            seq.append([])
            if dr > sr:
                dr -= 1
            if last:
                buf[b + 20 + 8 * (len(on) - 2)] = 1
            gone = ', layer %d removed' % (sr + 1)
            sr = None
        order = [k for row in seq for k in row]
        order += [k for k in range(8) if k not in order]
        for new, old in enumerate(order):
            buf[b + 84 + 16 * new:b + 100 + 16 * new] = data[old]
        for li in (sr, dr):
            if li is not None:
                buf[b + 21 + 8 * li] = max(0, len(seq[li]) - 1)
        self.app.layer = dr
        self.app.block = order.index(sb)
        self.bank.mark_dirty('instrument')
        return 'Moved block to layer %d (now %d round robins%s)' % (
            dr + 1, len(seq[dr]), gone)


class BlockEditPage(InstBase):
    tab = 'BLOCK'
    title = 'Block Edit'

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app, i, ob, f = self.app, self.app.inst_idx, self.osc_base(), self.fld
        rec = F.record_offset('instrument', i)
        rows = F.osc_block_layout(self.bank.buf['instrument'], rec, ob)
        used, layer_of = set(), {}
        for row in rows:
            for c in row['cells']:
                layer_of[c[2]] = row['layer']
                if row['velocity_bottom']:
                    used.add(c[2])
        tabs = tk.Canvas(body, width=420, height=30, bg=LCD_BG,
                         highlightthickness=0)
        tabs.pack(anchor='w', padx=6, pady=(4, 2))
        cur_layer = layer_of.get(app.block)
        for b in range(8):
            x = 4 + b * 50
            sel = b == app.block
            fill = PAD_SEL if sel else ('#1f6f8b' if b in used else '#2a2d33')
            tabs.create_rectangle(x, 2, x + 44, 22, fill=fill, outline='',
                                  tags=('b%d' % b,))
            tabs.create_text(x + 22, 12, text='ABCDEFGH'[b], tags=('b%d' % b,),
                             fill='#000000' if sel else (LCD_FG if b in used
                                                         else LCD_DIM),
                             font=F_LCD_B)
            if cur_layer is not None and layer_of.get(b) == cur_layer:
                tabs.create_line(x + 4, 26, x + 40, 26, fill='#ffffff', width=2)
            tabs.tag_bind('b%d' % b, '<Button-1>',
                          lambda e, b=b: (app.set_block(b), app.render_lcd()))
        bb = ob + 84 + 16 * app.block
        sample = f('instrument', i, bb, 'SAMPLE', 'u16')
        sn = sample.get()
        wav = ''
        if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
            wav = self.bank.wav_for_sample(sn - F.SAMPLE_USER_BASE)
        ps = [Param('Block', 'enum', get=lambda: app.block, set=app.set_block,
                    opts=[(b, 'ABCDEFGH'[b]) for b in range(8)], rebuild=True),
              Param('Sample', 'pick', get=sample.get, set=sample.set,
                    choices=app.sample_choices, rebuild=True, width=24,
                    preview=app.preview_sample,
                    fmt=lambda v: '[%s]' % (app.bank.sample_label(v) or '---')),
              Param('WAV file', 'info', get=lambda: wav or '-'),
              f('instrument', i, bb + 4, 'Level', 'u8', lo=0, hi=100,
                fmt=lambda v: '%03d' % v),
              f('instrument', i, bb + 5, 'Transpose', 's8', lo=-24, hi=12,
                fmt=fmt_signed),
              f('instrument', i, bb + 6, 'Tune', 'u8', lo=0, hi=100,
                fmt=lambda v: '%03d' % v),
              f('instrument', i, bb + 7, 'Envelope', opts=F.ONOFF),
              f('instrument', i, bb + 8, 'Attack Time', 'u8', lo=0, hi=100),
              f('instrument', i, bb + 9, 'Decay Time', 'u8', lo=0, hi=100),
              f('instrument', i, bb + 10, 'Decay Curve', opts=F.CURVE7)]
        self.plist = ParamList(body, app, ps, label_w=13,
                               height=app.LCD_BODY_H - 40)
        self.plist.pack(fill='both', expand=True)


class LayerListPage(InstBase):
    """Every block of the OSC as one row: layer, velocity range, round
    robin, sample, level, transpose. Select several rows (Shift / Cmd-click)
    and remove them, set their level or sample in one go, or add WAVs."""
    tab = 'LIST'
    title = 'Layer List'
    COLS = (('layer', 'Layer', 46), ('vel', 'Velocity', 72),
            ('rr', 'RR', 34), ('block', 'Blk', 34),
            ('sample', 'Sample', 230), ('level', 'Level', 48),
            ('tr', 'Transp.', 58))

    def render(self, body):
        if not self.ok():
            return self.no_inst(body)
        app = self.app
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', app.inst_idx) + self.osc_base()
        rows = app.layout_rows()
        st = ttk.Style(app)
        st.configure('Lcd.Treeview', background=LCD_BG, foreground=LCD_FG,
                     fieldbackground=LCD_BG, rowheight=21, font=F_LCD_S,
                     borderwidth=0)
        st.configure('Lcd.Treeview.Heading', background='#1d2026',
                     foreground=LCD_CYAN, font=F_LCD_S + ('bold',))
        st.map('Lcd.Treeview', background=[('selected', '#123d22')],
               foreground=[('selected', LCD_CURSOR)])
        top = tk.Frame(body, bg=LCD_BG)
        top.pack(fill='both', expand=True, padx=4, pady=(4, 0))
        h = max(4, (app.LCD_BODY_H - 110) // 21)
        tv = ttk.Treeview(top, columns=[c[0] for c in self.COLS],
                          show='headings', selectmode='extended',
                          style='Lcd.Treeview', height=h)
        for key, name, w in self.COLS:
            tv.heading(key, text=name)
            tv.column(key, width=w, stretch=(key == 'sample'),
                      anchor='w' if key == 'sample' else 'center')
        tv.tag_configure('first', background='#12161c')
        hi = 127
        for r in range(app.on_layers(rows)):
            vb = rows[r]['velocity_bottom']
            for c, (_cc, letter, bi, sn) in enumerate(rows[r]['cells']):
                o = b + 84 + 16 * bi
                tr = buf[o + 5] - 256 if buf[o + 5] > 127 else buf[o + 5]
                tv.insert('', 'end', iid='%d,%d' % (r, c), values=(
                    r + 1 if c == 0 else '',
                    '%d-%d' % (vb, hi) if c == 0 else '', c + 1, letter,
                    self.bank.sample_label(sn) or '---', buf[o + 4],
                    fmt_signed(tr)), tags=('first',) if c == 0 else ())
            hi = vb - 1
        tv.pack(side='left', fill='both', expand=True)
        sb = AutoScrollbar(top, tv, command=tv.yview, width=8)
        tv.configure(yscrollcommand=sb.set)
        sel = app.sel_blocks or ({app.current_cell()} - {None})
        ids = ['%d,%d' % rc for rc in sorted(sel) if tv.exists('%d,%d' % rc)]
        # Tk reports this first selection later, like a click: _sel skips it
        self._shown = ids
        if ids:
            tv.selection_set(ids)
            tv.see(ids[0])
        tv.bind('<<TreeviewSelect>>', self._sel)
        tv.bind('<Double-Button-1>', self._double)
        tv.bind('<Return>', self._open_key)
        tv.bind('<Button-1>', lambda e: tv.focus_set(), add='+')
        for seq in RIGHT_CLICK:
            tv.bind(seq, self._menu)
        self.tree = tv
        app._layer_lists.append((tv, self))
        if app.focus_area == 'blocks':
            tv.after_idle(lambda: tv.winfo_exists() and tv.focus_set())
            if ids:
                tv.focus(ids[0])
        btns = tk.Frame(body, bg=LCD_BG)
        btns.pack(fill='x', padx=4, pady=4)
        for text, cmd in (('Remove', app.remove_blocks),
                          ('Level...', app.ask_blocks_level),
                          ('Sample...', app.choose_blocks_sample),
                          ('Play', app.play_block),
                          ('+ Round robins...',
                           lambda: app.add_wavs(as_layers=False)),
                          ('+ Layers...', lambda: app.add_wavs(as_layers=True)),
                          ('From folder...', app.layers_from_folder),
                          ('Spread velocity', app.spread_velocities)):
            FlatButton(btns, text, cmd, font=(FONT, 9, 'bold')).pack(
                side='left', padx=(0, 4))

    def cells(self):
        return [tuple(int(x) for x in i.split(','))
                for i in self.tree.selection()]

    def _sel(self, e=None):
        shown, self._shown = self._shown, None
        if shown and set(shown) == set(self.tree.selection()):
            return
        app = self.app
        app.focus_area = 'blocks'
        cells = self.cells()
        app.sel_blocks = set(cells) if len(cells) > 1 else set()
        if cells:
            r, c = cells[-1] if len(cells) == 1 else cells[0]
            cell = app.layout_rows()[r]['cells'][c]
            app.layer, app.block = r, cell[2]
            if len(cells) == 1 and app.prefs.get('audio_on', True):
                app.play_block()

    def _open_key(self, e):
        iid = self.tree.focus()
        if iid:
            self._open(None, iid)
        return 'break'

    def _double(self, e):
        """Double click: edit Level / Transp. in place, else open the
        block on the BLOCK page."""
        iid = self.tree.identify_row(e.y)
        col = self.tree.identify_column(e.x)
        if iid and col in ('#6', '#7'):
            return self.edit_cell(iid, 'level' if col == '#6' else 'tr')
        return self._open(e)

    def edit_cell(self, iid, key):
        tv, app = self.tree, self.app
        col = '#6' if key == 'level' else '#7'
        x, y, w, h = tv.bbox(iid, col)
        var = tk.StringVar(value=str(tv.set(iid, key)).lstrip('+'))
        ent = tk.Entry(tv, textvariable=var, bg='#15171c', fg=LCD_CURSOR,
                       insertbackground=LCD_CURSOR, font=F_LCD_S,
                       relief='flat', justify='center')
        ent.place(x=x, y=y, width=w, height=h)
        ent.focus_set()
        ent.select_range(0, 'end')
        cell = tuple(int(v) for v in iid.split(','))
        self._edit = ent

        def done(save):
            if not ent.winfo_exists():
                return
            txt = var.get().strip()
            ent.destroy()
            if not save:
                return
            try:
                v = int(float(txt))
            except ValueError:
                return app.flash('Not a number: %s' % txt)
            cells = self.cells() if cell in self.cells() else [cell]
            if key == 'level':
                app.set_blocks_level(v, cells)
            else:
                v = clamp(v, -24, 12)
                app._set_blocks(cells, 'Set transpose',
                                lambda buf, o: buf.__setitem__(o + 5,
                                                               v & 0xFF))
        ent.bind('<Return>', lambda e: (done(True), 'break')[1])
        ent.bind('<KP_Enter>', lambda e: (done(True), 'break')[1])
        ent.bind('<Escape>', lambda e: (done(False), 'break')[1])
        ent.bind('<FocusOut>', lambda e: done(True))
        return ent

    def _open(self, e, iid=None):
        iid = iid or self.tree.identify_row(e.y)
        if not iid:
            return
        r, c = (int(x) for x in iid.split(','))
        app = self.app
        app.sel_blocks = set()
        app.layer, app.block = r, app.layout_rows()[r]['cells'][c][2]
        app.goto_page(3)                                  # BLOCK edit

    def _menu(self, e):
        iid = self.tree.identify_row(e.y)
        if not iid:
            return 'break'
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
            self._sel()
        return self.app.block_menu(e)
