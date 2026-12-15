"""Drag and drop: library items onto pads / blocks / the layer list, pads onto
pads.
"""


import tkinter as tk
from tkinter import messagebox

import mps10_format as F

from ..theme import COPY_MASK, F_LCD_S, LCD_CURSOR, PAD_LONG


class DragDropMixin(object):
    """Drag and drop: library items onto pads / blocks / the layer list, pads onto pads."""

    def hilite_blocks(self, kind, x, y, n=1):
        """While a sample is dragged from the library, light up the LAYOUT
        square under the pointer (kind None = drag ended)."""
        w = self.winfo_containing(x, y) if kind else None
        for grid, page in self._block_grids:
            try:
                if w is grid and kind in ('sample', 'file', 'fsample'):
                    ev = type('E', (), {'x': x - grid.winfo_rootx(),
                                        'y': y - grid.winfo_rooty()})
                    rc = page._cell(ev)
                    page.hilite(page.sample_drop_plan(rc, n) if rc else None)
                else:
                    page.hilite(None)
            except tk.TclError:
                continue

    def drop_item(self, kind, raw, x, y):
        """Something dragged from the library was dropped at screen x, y:
        onto a pad (assign / make an INST) or a LAYOUT block (use the
        sample there)."""
        if self.bank is None:
            return
        w = self.winfo_containing(x, y)
        raws = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        for grid, page in self._block_grids:
            try:
                if w is grid and kind in ('sample', 'file', 'fsample'):
                    ev = type('E', (), {'x': x - grid.winfo_rootx(),
                                        'y': y - grid.winfo_rooty()})
                    rc = page._cell(ev)
                    if rc is not None:
                        return self._drop_on_block(page, rc, kind, raws)
            except tk.TclError:
                continue
        for tv, page in self._layer_lists:
            try:
                if w is tv and kind in ('sample', 'file', 'fsample'):
                    return self._drop_on_list(page, kind, raws)
            except tk.TclError:
                continue
        raw = raws[0]
        if w is self.unit and len(raws) > 1 and kind in ('sample', 'file', 'fsample'):
            cx = self.unit.canvasx(x - self.unit.winfo_rootx())
            cy = self.unit.canvasy(y - self.unit.winfo_rooty())
            for p, (x0, y0, x1, y1) in self.rects.items():
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    ii = self._drop_on_pad(p, kind, raw)
                    if ii is not None:
                        try:
                            nums = [self._sample_number(kind, r)
                                    for r in raws[1:]]
                        except (ValueError, OSError) as e:
                            messagebox.showerror('Drop', str(e), parent=self)
                            return ii
                        self.add_samples(nums, layer=0, inst=ii,
                                         osc_base=F.OSC1_BASE)
                    return ii
        if w is self.unit:
            cx = self.unit.canvasx(x - self.unit.winfo_rootx())
            cy = self.unit.canvasy(y - self.unit.winfo_rooty())
            for p, (x0, y0, x1, y1) in self.rects.items():
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    return self._drop_on_pad(p, kind, raw)
        self.flash('Drop it on a pad, or on a block on the LAYOUT page.')

    def _drop_on_pad(self, p, kind, raw):
        b = self.bank
        self.label_next('Drop %s on %s' % (kind, PAD_LONG[p]))
        if kind == 'kit':
            self.set_kit(raw)
            return None
        if kind == 'finst':
            return self.set_pad_factory_inst(p, raw)
        try:
            if kind == 'inst':
                ii = raw
            elif kind == 'fsample':
                ii = self._inst_from_sample(
                    self.factory.sample_name(raw) or 'P%04d' % raw, raw)
            else:
                num = self._sample_number(kind, raw)
                name = F.read_name(b.buf['sample'], 'sample',
                                   num - F.SAMPLE_USER_BASE)
                ii = self._inst_from_sample(name, num)
        except (ValueError, OSError) as e:
            messagebox.showerror('Drop', str(e), parent=self)
            return None
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        F.set_field(b.buf['kit'], o, 'u16', F.INST_USER_BASE + ii)
        b.mark_dirty('kit')
        self.pad_idx = p
        self.set_inst(ii)
        self.flash('%s now plays %s' % (PAD_LONG[p], F.read_name(
            b.buf['instrument'], 'instrument', ii)))
        self.after_param_change(None, rebuild=True)
        return ii

    # ---- pads: drag one onto another ---------------------------------------
    def _pad_at(self, cx, cy):
        for p, (x0, y0, x1, y1) in self.rects.items():
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                return p
        return None

    def _pad_motion(self, e):
        st = self._pad_press
        if st is None:
            return
        c = self.unit
        cx, cy = c.canvasx(e.x), c.canvasy(e.y)
        if not getattr(self, '_pad_dragging', False):
            if abs(cx - st[1]) + abs(cy - st[2]) < 8:
                return
            self._pad_dragging = True
        c.delete('padghost')
        src = st[0]
        dst = self._pad_at(cx, cy)
        copy = bool(e.state & COPY_MASK)
        if dst is not None and dst != src:
            x0, y0, x1, y1 = self.rects[dst]
            c.create_rectangle(x0 + 2, y0 + 2, x1 - 2, y1 - 2,
                               outline=LCD_CURSOR, width=4, tags='padghost')
        c.create_rectangle(cx - 60, cy - 14, cx + 60, cy + 14,
                           fill='#123d22', outline=LCD_CURSOR,
                           tags='padghost')
        c.create_text(cx, cy, text='%s %s' % ('Copy' if copy else 'Move',
                                              PAD_LONG[src]),
                      fill=LCD_CURSOR, font=F_LCD_S + ('bold',),
                      tags='padghost')
        c.configure(cursor='fleur')

    def _pad_release(self, e):
        st, self._pad_press = self._pad_press, None
        dragging = getattr(self, '_pad_dragging', False)
        self._pad_dragging = False
        c = self.unit
        c.delete('padghost')
        c.configure(cursor='')
        if st is None or not dragging:
            return
        dst = self._pad_at(c.canvasx(e.x), c.canvasy(e.y))
        if dst is not None and dst != st[0]:
            self.move_pad(st[0], dst, copy=bool(e.state & COPY_MASK))

    def move_pad(self, src, dst, copy=False):
        """Swap two pads (INST, level, pan, mode ...), or copy src onto
        dst."""
        buf = self.bank.buf['kit']
        o = F.record_offset('kit', self.kit_idx) + 640
        a = bytes(buf[o + 16 * src:o + 16 * src + 16])
        b = bytes(buf[o + 16 * dst:o + 16 * dst + 16])
        self.label_next('%s %s to %s' % ('Copy' if copy else 'Swap',
                                         PAD_LONG[src], PAD_LONG[dst]))
        buf[o + 16 * dst:o + 16 * dst + 16] = a
        if not copy:
            buf[o + 16 * src:o + 16 * src + 16] = b
        self.bank.mark_dirty('kit')
        self.pad_idx = dst
        self.sel_pads = set()
        self._follow_pad()
        self.flash('%s %s %s %s' % ('Copied' if copy else 'Swapped',
                                    PAD_LONG[src], 'onto' if copy else 'and',
                                    PAD_LONG[dst]))
        self.after_param_change(None, rebuild=True)

    def _drop_on_list(self, page, kind, raws):
        try:
            nums = [self._sample_number(kind, x) for x in raws]
        except (ValueError, OSError) as e:
            messagebox.showerror('Drop', str(e), parent=self)
            return None
        cells = page.cells()
        layer = cells[0][0] if cells else self.layer
        return self.add_samples(nums, layer=layer)

    def _drop_on_block(self, page, rc, kind, raw):
        r, c = rc
        raws = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        rows = page.layout()
        on = self.on_layers(rows)
        if len(raws) > 1 or r >= on or c >= len(rows[r]['cells']):
            try:
                nums = [self._sample_number(kind, x) for x in raws]
            except (ValueError, OSError) as e:
                messagebox.showerror('Drop', str(e), parent=self)
                return None
            on_block = r < on and c < len(rows[r]['cells'])
            return self.add_samples(
                nums, layer=min(r, max(0, on - 1)), as_layers=r >= on,
                replace=(r, c) if on_block else None)
        raw = raws[0]
        self.label_next('Drop %s on a block' % kind)
        cells = rows[r]['cells']
        try:
            num = self._sample_number(kind, raw)
        except (ValueError, OSError) as e:
            messagebox.showerror('Drop', str(e), parent=self)
            return None
        blk = cells[c][2]
        buf = self.bank.buf['instrument']
        b = F.record_offset('instrument', self.inst_idx) + page.osc_base()
        F.set_field(buf, b + 84 + 16 * blk, 'u16', num)
        self.bank.mark_dirty('instrument')
        self.layer, self.block = r, blk
        self.flash('Block %s now plays %s' % ('ABCDEFGH'[blk],
                                              self.bank.sample_label(num)))
        self.after_param_change(None, rebuild=True)
        return blk
