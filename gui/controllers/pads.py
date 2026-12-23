"""The 15 pads: drawing, clicking, on / off, choosing their INST.
"""



import mps10_format as F
from mps10_bank import Bank

from ..theme import (
    CYAN, FONT, F_PAD_NUM, F_PAD_TXT, GREEN, MAGENTA, MULTI_MASK, PAD_FACE,
    PAD_HATCH, PAD_LONG, PAD_NAMES, PAD_SEL)
from ..widgets import Chooser, Menu


class PadMixin(object):
    """The 15 pads: drawing, clicking, on / off, choosing their INST."""

    # ---- pads ------------------------------------------------------------
    def pad_inst_number(self, p):
        if self.bank is None or not self.bank.is_loaded('kit'):
            return 0
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        return F.get_field(self.bank.buf['kit'], o, 'u16')

    def _user_inst_repeat(self, ii):
        buf = self.bank.buf.get('instrument')
        if buf is None or not F.is_valid(buf, 'instrument', ii):
            return False
        o = F.record_offset('instrument', ii)
        return buf[o + F.OSC1_BASE + 1] == 2 or \
            (buf[o + 27] and buf[o + F.OSC2_BASE + 1] == 2)

    def pad_led(self, p):
        num = self.pad_inst_number(p)
        kind = Bank.inst_kind(num)
        if kind == 'off':
            return GREEN
        if kind == 'user' and self._user_inst_repeat(num - F.INST_USER_BASE):
            return CYAN
        return MAGENTA

    def pad_sound_type(self, p):
        num = self.pad_inst_number(p)
        kind = Bank.inst_kind(num)
        if kind == 'off':
            return '● No assignment'
        if kind == 'user':
            return ('● Repeat' if self._user_inst_repeat(
                num - F.INST_USER_BASE) else '■ One Shot') + '  (user INST)'
        return '■ %s INST' % kind.capitalize()

    def redraw_pads(self):
        self.midi_schedule()
        self._redraw_pads()

    def _redraw_pads(self):
        c = self.unit
        c.delete('pads')
        for p, (x0, y0, x1, y1) in self.rects.items():
            tag = ('pads', 'pad%d' % p)
            sel = (p == self.pad_idx)
            small = p >= 10 or p >= 6 and p <= 9
            picked = p in self.sel_pads
            c.create_rectangle(x0, y0, x1, y1, fill=PAD_FACE,
                               outline='#ffd27a' if picked else
                               (PAD_SEL if sel else '#0b0b0c'),
                               width=3 if sel or picked else 2, tags=tag)
            if p < 10:                                    # rubber hatch
                step = 14
                for k in range(int(x0) + step, int(x1 + (y1 - y0)), step):
                    xa, ya = k, y0 + 3
                    xb, yb = k - (y1 - y0 - 14), y1 - 11
                    if xb < x0 + 3:
                        yb = ya + (xa - x0 - 3)
                        xb = x0 + 3
                    if xa > x1 - 3:
                        ya = ya + (xa - (x1 - 3))
                        xa = x1 - 3
                    if ya < yb:
                        c.create_line(xa, ya, xb, yb, fill=PAD_HATCH, tags=tag)
            led = self.pad_led(p) if self.bank else GREEN
            lw = min(120, (x1 - x0) * 0.5)
            cx = (x0 + x1) / 2.0
            c.create_rectangle(cx - lw / 2, y1 - 9, cx + lw / 2, y1 - 4,
                               fill=led, outline='', tags=tag)
            label = PAD_NAMES[p]
            if 6 <= p <= 9:
                label = '%s  CC%d' % (label, p - 5)
            c.create_text(x0 + 10, y0 + 8, anchor='nw', text=label,
                          fill='#ffffff' if sel else '#bdbdc3',
                          font=F_PAD_NUM, tags=tag)
            if self.bank:
                num = self.pad_inst_number(p)
                name = self.bank.inst_label(num)
                tx, tw = cx, (x1 - x0) - 20
                ty = (y0 + y1) / 2.0 - (2 if small else 0)
                fnt = F_PAD_TXT if small else (FONT, 12, 'bold')
                if self.layout == 'compact' and p < 10:
                    ty = (y0 + 24 + y1 - 10) / 2.0   # under the number
                    tw = (x1 - x0) - 12
                    fnt = F_PAD_TXT
                elif p >= 10:            # A-D, pedal: name beside the label
                    if num == 0:
                        name = 'OFF'
                    lab_w = self._label_w(label) + 16
                    tx = (x0 + lab_w + x1) / 2.0
                    tw = x1 - x0 - lab_w - 8
                c.create_text(tx, ty,
                              text=name, width=tw,
                              fill='#7d7d84' if num == 0 else '#f0f0f3',
                              font=fnt, justify='center', tags=tag)
        c.tag_raise('pads')

    def _label_w(self, text):
        import tkinter.font as tkfont
        if not hasattr(self, '_pad_font'):
            self._pad_font = tkfont.Font(font=F_PAD_NUM)
        return self._pad_font.measure(text)

    def click_pad(self, p, event=None):
        if self.bank is None:
            return
        self.focus_area = 'pad'
        if event is not None and getattr(event, 'state', 0) & MULTI_MASK:
            if not self.sel_pads:
                self.sel_pads = {self.pad_idx}
            self.sel_pads ^= {p}
            if self.sel_pads:
                self.pad_idx = p if p in self.sel_pads else \
                    min(self.sel_pads)
            self._follow_pad()
            self._pad_press = None
            self.redraw_pads()
            self.render_lcd()
            return
        self.sel_pads = set()
        if event is not None:
            self._pad_press = (p, self.unit.canvasx(event.x),
                               self.unit.canvasy(event.y))
        vel = self.click_velocity(p, event)
        num = self.pad_inst_number(p)
        same = p == self.pad_idx and self.inst_idx is not None and \
            num == F.INST_USER_BASE + self.inst_idx
        self.pad_idx = p
        if not same:                    # keep the picked block on replays
            self._follow_pad()
        self.redraw_pads()
        self.render_lcd()
        self.play_pad(p, vel)

    def pad_to_inst(self, p):
        if self.bank is None:
            return
        self.pad_idx = p
        self._follow_pad()
        self.mode = 'inst'
        self.page_idx['inst'] = 0
        self.redraw_pads()
        self.render_lcd()

    def _follow_pad(self):
        num = self.pad_inst_number(self.pad_idx)
        if Bank.inst_kind(num) == 'user':
            self.inst_idx = num - F.INST_USER_BASE
            self.layer = self.block = 0

    def select_pad_silent(self, p):
        self.pad_idx = p
        self.redraw_pads()

    def select_pad_follow(self, p):
        self.pad_idx = p
        self._follow_pad()
        self.redraw_pads()

    def assign_inst_to_pad(self):
        if self.inst_idx is None:
            return
        self.label_next('Put INST on %s' % PAD_LONG[self.pad_idx])
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * self.pad_idx
        F.set_field(self.bank.buf['kit'], o, 'u16',
                    F.INST_USER_BASE + self.inst_idx)
        self.bank.mark_dirty('kit')
        self.after_param_change(None, rebuild=True)

    # ---- pad on / off ----------------------------------------------------
    def set_pad_inst(self, p, num, label=None):
        """Point pad *p* of the current kit at INST number *num* (0 = OFF)."""
        if self.bank is None or not self.bank.is_loaded('kit'):
            return
        cur = self.pad_inst_number(p)
        self.pad_idx = p
        if num == cur:
            self.select_pad_follow(p)
            self.render_lcd()
            return
        if num == 0 and cur:
            self._pad_last[(self.kit_idx, p)] = cur
        self.label_next(label or ('Turn %s off' % PAD_LONG[p] if num == 0
                                  else 'Set INST on %s' % PAD_LONG[p]))
        o = F.record_offset('kit', self.kit_idx) + 640 + 16 * p
        F.set_field(self.bank.buf['kit'], o, 'u16', num)
        self.bank.mark_dirty('kit')
        self._follow_pad()
        self.flash('%s is OFF' % PAD_LONG[p] if num == 0 else '%s now plays %s'
                   % (PAD_LONG[p], self.bank.inst_label(num)))
        self.after_param_change(None, rebuild=True)

    def _inst_ok(self, num):
        kind = Bank.inst_kind(num)
        if kind == 'user':
            return F.is_valid(self.bank.buf['instrument'], 'instrument',
                              num - F.INST_USER_BASE)
        return kind != 'off'

    def pad_on_target(self, p):
        """INST an OFF pad gets when turned on: what it had before it was
        turned off, else the INST being edited; None = ask."""
        num = self._pad_last.get((self.kit_idx, p))
        if num and self._inst_ok(num):
            return num
        if self.inst_idx is not None and self.bank.is_loaded('instrument') \
                and self._inst_ok(F.INST_USER_BASE + self.inst_idx):
            return F.INST_USER_BASE + self.inst_idx
        return None

    def toggle_pad(self, p=None):
        """Turn a pad OFF, or back on with the INST it had (or the INST
        being edited). With nothing to turn on to, ask for an INST."""
        if self.bank is None or not self.bank.is_loaded('kit'):
            return
        p = self.pad_idx if p is None else p
        if self.pad_inst_number(p):
            return self.set_pad_inst(p, 0)
        num = self.pad_on_target(p)
        if num is None:
            return self.choose_pad_inst(p)
        self.set_pad_inst(p, num, 'Turn %s on' % PAD_LONG[p])

    def choose_pad_inst(self, p=None):
        if self.bank is None or not self.bank.is_loaded('kit'):
            return
        p = self.pad_idx if p is None else p
        Chooser(self, 'INST for %s' % PAD_LONG[p], self.inst_choices(),
                self.pad_inst_number(p), lambda v: self.set_pad_inst(p, v),
                on_preview=lambda v: self.preview_inst(v, p))

    def pad_menu(self, p, e):
        if self.bank is None or not self.bank.is_loaded('kit'):
            return 'break'
        self.select_pad_follow(p)
        self.render_lcd()
        num = self.pad_inst_number(p)
        m = Menu(self, tearoff=0)
        if p not in self.sel_pads:
            self.sel_pads = set()
        if num:
            m.add_command(label='Turn %s OFF' % PAD_LONG[p],
                          command=lambda: self.set_pad_inst(p, 0))
        else:
            on = self.pad_on_target(p)
            m.add_command(label='Turn %s ON (%s)' % (
                PAD_LONG[p], self.bank.inst_label(on)) if on else
                'Turn %s ON...' % PAD_LONG[p],
                command=lambda: self.toggle_pad(p))
        m.add_command(label='Choose INST for %s...' % PAD_LONG[p],
                      command=lambda: self.choose_pad_inst(p))
        m.add_separator()
        self.focus_area = 'pad'
        m.add_command(label='Copy %s' % (PAD_LONG[p] if len(self.sel_pads) < 2
                                         else '%d pads' % len(self.sel_pads)),
                      command=self.copy)
        can = self.paste_label()
        m.add_command(label=can or 'Paste', command=self.paste,
                      state='normal' if can else 'disabled')
        m.add_separator()
        m.add_command(label='Edit pad', command=lambda: self.edit_pad(p))
        if Bank.inst_kind(num) == 'user' and self._inst_ok(num):
            m.add_command(label='Edit its INST',
                          command=lambda: self.pad_to_inst(p))
            ii = num - F.INST_USER_BASE
            on2 = bool(self.bank.buf['instrument'][
                F.record_offset('instrument', ii) + 27])
            m.add_command(label='Turn its OSC2 %s' % ('off' if on2 else 'on'),
                          command=lambda: self.toggle_osc2(ii, not on2))
        self._pad_ctx = m
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()
        return 'break'

    def edit_pad(self, p):
        self.pad_idx = p
        self._follow_pad()
        self.mode = 'kit'
        self.page_idx['kit'] = 2                          # PAD EDIT
        self.redraw_pads()
        self.render_lcd()
