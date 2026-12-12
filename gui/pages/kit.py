"""KIT mode screens: kit list, kit edit, PAD EDIT, CC pad, switches, pedal, EQ
and effects.
"""


import tkinter as tk
from tkinter import messagebox

import mps10_format as F
try:
    import mps10_presets as P
except Exception:                                   # generated data is optional
    P = None

from .base import Page
from ..theme import (
    F_LCD_BIG, F_LCD_NAME, F_LCD_S, LCD_BG, LCD_BOX, LCD_CYAN, LCD_DIM,
    LCD_FG, PAD_LONG, WARN)
from ..util import (
    CC_TRANSPOSE_OFF, FX_OPTS, PAD_OPTS, clamp, fmt_cents, fmt_pan,
    fmt_signed, parse_cents)
from ..widgets import LcdList, Param, ParamList


# ---- KIT mode -------------------------------------------------------------
class KitTopPage(Page):
    tab = 'TOP'
    title = 'KIT'

    def render(self, body):
        app = self.app
        k = app.kit_idx
        top = tk.Frame(body, bg=LCD_BG)
        top.pack(fill='x', padx=6, pady=(4, 2))
        box = tk.Frame(top, bg='#1a1d24', highlightthickness=1,
                       highlightbackground=LCD_BOX)
        box.pack(side='left')
        tk.Label(box, text='U%03d' % (k + 1), bg='#1a1d24', fg=LCD_FG,
                 font=F_LCD_BIG, padx=8).pack()
        right = tk.Frame(top, bg=LCD_BG)
        right.pack(side='left', fill='both', expand=True, padx=10)
        name = F.read_name(self.bank.buf['kit'], 'kit', k) if \
            self.bank.is_loaded('kit') else '(no kit file)'
        tk.Label(right, text=name or '(no name)', bg=LCD_BG, fg=LCD_FG,
                 font=F_LCD_NAME, anchor='w').pack(fill='x')
        lvl = self.bank.buf['kit'][F.record_offset('kit', k) + 24] if \
            self.bank.is_loaded('kit') else 0
        tk.Label(right, text='User KIT %d of 100    KIT Level %d' % (k + 1, lvl),
                 bg=LCD_BG, fg=LCD_DIM, font=F_LCD_S, anchor='w').pack(fill='x')
        tk.Label(right, text='Click a pad to edit it, or press EDIT.',
                 bg=LCD_BG, fg=LCD_CYAN, font=F_LCD_S, anchor='w').pack(fill='x')
        items = []
        if self.bank.is_loaded('kit'):
            for i in range(F.KIT_COUNT):
                nm = F.read_name(self.bank.buf['kit'], 'kit', i)
                ok = F.is_valid(self.bank.buf['kit'], 'kit', i)
                items.append((i, 'U%03d  %s%s' % (i + 1, nm,
                                                  '' if ok else '  [empty]')))
        self.list = LcdList(body, items, k, app.set_kit, height=9)
        self.list.pack(fill='both', expand=True, padx=6, pady=4)

    def value(self, d, shift=False):
        self.app.set_kit(clamp(self.app.kit_idx + d * (10 if shift else 1),
                               0, F.KIT_COUNT - 1))

    def cursor(self, d):
        self.value(d)

    def enter(self):
        self.app.goto_page(1)


class KitEditPage(Page):
    tab = 'KIT'
    title = 'KIT EDIT'

    def params(self):
        k = self.app.kit_idx
        return [
            self.fld('kit', k, 0, 'Name', 'name', size=24, width=24),
            self.fld('kit', k, 24, 'KIT Level', 'u8', lo=0, hi=100),
            self.fld('kit', k, 25, 'BPM Base Pad#', opts=[(0xFF, 'No Assign')] +
                     PAD_OPTS),
            Param('', 'header'),
            Param('More KIT settings are on the other pages:', 'header'),
            Param('CC PAD  FOOT SW  PEDAL  EQ  IFX  MFX', 'header'),
            Param('(turn the PAGE knob or click the tabs below)', 'header'),
        ]


class PadEditPage(Page):
    tab = 'PAD'
    title = 'PAD EDIT'

    def header_extra(self, hdr):
        n = len(self.app.sel_pads)
        if n > 1:
            tk.Label(hdr, text='%d pads picked: edits go to all' % n,
                     bg=LCD_BG, fg='#ffd27a', font=F_LCD_S + ('bold',)).pack(
                         side='right', padx=6)
        else:
            tk.Label(hdr, text='EDIT: copy / paste pad', bg=LCD_BG,
                     fg=LCD_DIM, font=F_LCD_S).pack(side='right', padx=6)

    def fld(self, bk, idx, off, label, kind='u8', **kw):
        """Like Page.fld; with several pads picked, a change to this pad's
        field is copied to the same field of the other picked pads."""
        prm = Page.fld(self, bk, idx, off, label, kind, **kw)
        app, p = self.app, self.app.pad_idx
        others = sorted(app.sel_pads - {p})
        if bk != 'kit' or not others or not 640 <= off < 640 + 16 * 15:
            return prm
        size = 2 if kind in ('u16', 's16') else 1
        orig = prm._set

        def put(v):
            orig(v)
            buf = app.bank.buf['kit']
            o = F.record_offset('kit', idx) + off
            src = bytes(buf[o:o + size])
            for q in others:
                o2 = o + 16 * (q - p)
                buf[o2:o2 + size] = src
        prm._set = put
        return prm

    def params(self):
        app, k, p = self.app, self.app.kit_idx, self.app.pad_idx
        base = 640 + 16 * p
        inst = self.fld('kit', k, base, 'INST', 'u16', lo=0, hi=F.INST_EXP_END)
        inst.kind = 'pick'
        inst.width = 26
        inst.choices = app.inst_choices
        inst.fmt = lambda v: '[%s]' % app.bank.inst_label(v)
        inst.rebuild = True
        kind_line = Param(app.pad_sound_type(p), 'info', get=lambda: '',
                          color=app.pad_led(p))
        padsel = Param('PAD#', 'enum', get=lambda: app.pad_idx,
                       set=app.select_pad_silent, opts=PAD_OPTS, rebuild=True)
        on = bool(app.pad_inst_number(p))
        onoff = Param('Pad On/Off (O key)', 'action',
                      action=lambda: app.toggle_pad(p),
                      fmt=lambda: 'ON' if on else 'OFF',
                      color=None if on else WARN)
        onoff.one_click = True
        return [
            padsel, inst, onoff, kind_line,
            self.fld('kit', k, base + 4, 'PAD Level', 'u8', lo=0, hi=100,
                     fmt=lambda v: '%03d' % v),
            self.fld('kit', k, base + 5, 'Pan', 's8', lo=-16, hi=16, fmt=fmt_pan),
            self.fld('kit', k, base + 9, 'PAD Mode', opts=F.PAD_MODE),
            self.fld('kit', k, base + 6, 'Pitch Offset', 's16', lo=-2400,
                     hi=1200, step=1, big=100, fmt=fmt_cents, parse=parse_cents),
            self.fld('kit', k, base + 8, 'IFX Assign', opts=F.EQ_DEST),
            Param('More (not on the device\'s PAD page)', 'header'),
            self.fld('kit', k, base + 10, 'Decay Offset', 's8', lo=-100, hi=0),
            self.fld('kit', k, base + 11, 'OSC1 Output', opts=F.OSC_ROUTE),
            self.fld('kit', k, base + 12, 'OSC2 Output', opts=F.OSC_ROUTE),
            self.fld('kit', k, base + 14, 'Fixed Velocity', 'u8', lo=0, hi=127,
                     fmt=lambda v: 'Off' if v == 0 else str(v)),
            self.fld('kit', k, base + 13, 'Trigger Reserve', opts=F.ONOFF),
        ]

    def enter_edit(self):
        """EDIT on this page: copy / paste the whole pad (16 bytes)."""
        app = self.app
        choice = messagebox.askyesnocancel(
            'PAD Copy / Paste',
            'Yes = copy %s to the clipboard\nNo = paste the clipboard onto %s'
            % (PAD_LONG[app.pad_idx], PAD_LONG[app.pad_idx]), parent=app)
        o = F.record_offset('kit', app.kit_idx) + 640 + 16 * app.pad_idx
        buf = app.bank.buf['kit']
        if choice is True:
            app.pad_clip = bytes(buf[o:o + 16])
            app.flash('Copied %s' % PAD_LONG[app.pad_idx])
        elif choice is False:
            if not app.pad_clip:
                app.flash('Clipboard is empty')
                return
            app.label_next('Paste pad')
            buf[o:o + 16] = app.pad_clip
            app.bank.mark_dirty('kit')
            app.after_param_change(None, rebuild=True)


class CcPadPage(Page):
    tab = 'CC'
    title = 'KIT EDIT / CC PAD'

    def render(self, body):
        k = self.app.kit_idx
        f = self.fld

        def tr(i):
            p = f('kit', k, 120 + i, 'Transpose CC%d' % (i + 1), 's8',
                  lo=CC_TRANSPOSE_OFF, hi=12,
                  fmt=lambda v: 'Off' if v == CC_TRANSPOSE_OFF else '%+d' % v)
            return p
        ps = [Param('TRANS (Transpose)', 'header'),
              f('kit', k, 42, 'Transpose', opts=F.ONOFF)] + \
            [tr(i) for i in range(4)] + \
            [Param('NOTE (Note Delay)', 'header'),
             f('kit', k, 124, 'Note Delay', opts=F.ONOFF)] + \
            [f('kit', k, 125 + i, 'Delay CC%d' % (i + 1), opts=F.NOTE_DELAY)
             for i in range(4)] + \
            [f('kit', k, 129, 'Length', 'u8', lo=1, hi=4)] + \
            [f('kit', k, 130 + i, 'Rhythm Pattern %d' % (i + 1), 'u8', lo=1, hi=9)
             for i in range(5)] + \
            [Param('MFX (CC effect)', 'header'),
             f('kit', k, 50, 'Effect', opts=F.ONOFF),
             f('kit', k, 51, 'Param1 Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 52, 'Param2 Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 53, 'Effect Assign', 'u8', lo=0, hi=8),
             f('kit', k, 56, 'Effect Transition', 'u8', lo=0, hi=100),
             Param('FILTER', 'header'),
             f('kit', k, 46, 'Filter', opts=F.ONOFF),
             f('kit', k, 47, 'Cutoff Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 48, 'Resonance Offset', 's8', lo=-100, hi=100,
               fmt=fmt_signed),
             f('kit', k, 49, 'Filter Assign', 'u8', lo=0, hi=8),
             f('kit', k, 55, 'Filter Transition', 'u8', lo=0, hi=100),
             f('kit', k, 54, 'Transition', 'u8', lo=0, hi=100),
             Param('Pads controlled by the CC pads', 'header')] + \
            [f('kit', k, 60 + 4 * i, PAD_LONG[i], opts=F.ONOFF)
             for i in range(15)]
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)


class FootSwPage(Page):
    tab = 'F.SW'
    title = 'KIT EDIT / Foot SW'

    def params(self):
        k, f = self.app.kit_idx, self.fld
        ps = []
        for s in range(2):
            b = 180 + 8 * s
            ps += [Param('Foot SW %d' % (s + 1), 'header'),
                   f('kit', k, b, 'Function', opts=F.SWITCH_FUNC, width=18),
                   f('kit', k, b + 1, 'Polarity', opts=F.POLARITY),
                   f('kit', k, b + 2, 'Exchange PAD 1', opts=PAD_OPTS),
                   f('kit', k, b + 3, 'Exchange PAD 2', opts=PAD_OPTS)]
        return ps


class PedalPage(Page):
    tab = 'PEDAL'
    title = 'KIT EDIT / Exp Pedal'

    def params(self):
        k, f = self.app.kit_idx, self.fld
        return [
            f('kit', k, 196, 'Function', opts=F.PEDAL_FUNC, width=16),
            f('kit', k, 197, 'Min', 's8', lo=-100, hi=100),
            f('kit', k, 198, 'Max', 's8', lo=-100, hi=100),
            f('kit', k, 199, 'Curve', opts=F.CURVE7),
            f('kit', k, 202, 'Polarity', opts=F.POLARITY),
            f('kit', k, 200, 'Pedal PAD', opts=PAD_OPTS),
            Param('PAD Exchange', 'header'),
            f('kit', k, 201, 'PAD Exchange', opts=F.ONOFF),
            f('kit', k, 203, 'Position', 'u8', lo=1, hi=99),
            f('kit', k, 204, 'Exchange PAD 1', opts=PAD_OPTS),
            f('kit', k, 205, 'Exchange PAD 2', opts=PAD_OPTS),
        ]


class EqPage(Page):
    tab = 'EQ'
    title = 'KIT EDIT / EQ'

    def render(self, body):
        k, f = self.app.kit_idx, self.fld
        ps = []
        for base, tag in ((212, 'IFX1 EQ'), (228, 'IFX2 EQ'), (244, 'Main EQ')):
            ps += [Param(tag, 'header'),
                   f('kit', k, base, 'EQ', opts=F.ONOFF),
                   f('kit', k, base + 1, 'Input Trim', 'u8', lo=0, hi=100),
                   f('kit', k, base + 2, 'Output Level', 'u8', lo=0, hi=200),
                   f('kit', k, base + 3, 'Low Freq', 'u8', lo=0, hi=96),
                   f('kit', k, base + 4, 'Low Gain', 's8', lo=-36, hi=36,
                     fmt=lambda v: '%+.1fdB' % (v / 2.0)),
                   f('kit', k, base + 5, 'Mid Freq', 'u8', lo=0, hi=96),
                   f('kit', k, base + 6, 'Mid Gain', 's8', lo=-36, hi=36,
                     fmt=lambda v: '%+.1fdB' % (v / 2.0)),
                   f('kit', k, base + 7, 'Mid Q', 'u8', lo=0, hi=95),
                   f('kit', k, base + 8, 'High Freq', 'u8', lo=0, hi=96),
                   f('kit', k, base + 9, 'High Gain', 's8', lo=-36, hi=36,
                     fmt=lambda v: '%+.1fdB' % (v / 2.0))]
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)


def fx_block_params(page, k, eb, sb, tag, trim_hi=100):
    """Header + on/off, type, trim, level and the named parameters of the
    current effect type (names from MPS10_MIDIFXimp.txt)."""
    f = page.fld
    t = page.app.bank.buf['kit'][F.record_offset('kit', k) + eb + 3]
    ps = [Param(tag, 'header'),
          f('kit', k, eb, 'On/Off', opts=F.ONOFF),
          f('kit', k, eb + 3, 'Type', opts=FX_OPTS, width=22, rebuild=True),
          f('kit', k, eb + 1, 'Input Trim', 'u8', lo=0, hi=trim_hi),
          f('kit', k, eb + 2, 'Output Level', 'u8', lo=0, hi=100)]
    named = P.FX_TYPES.get(t, ('', '', {}))[2] if P else {}
    for idx in sorted(named, key=lambda i: (named[i][1] == 0, named[i][1], i)):
        pname, knob = named[idx]
        lab = ('★ ' if knob else '   ') + pname
        ps.append(f('kit', k, sb + 2 * (idx - 1), lab, 'u16', lo=0, hi=65535))
    return ps


class IfxPage(Page):
    tab = 'IFX'
    title = 'KIT EDIT / Insert FX'

    def render(self, body):
        k = self.app.kit_idx
        ps = fx_block_params(self, k, 260, 272, 'IFX1') + \
            fx_block_params(self, k, 336, 348, 'IFX2')
        ps.append(Param('★ = shown as a knob on the device; values are raw',
                        'header'))
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)


class MfxPage(Page):
    tab = 'MFX'
    title = 'KIT EDIT / Main FX'

    def render(self, body):
        k = self.app.kit_idx
        ps = fx_block_params(self, k, 412, 424, 'MFX (Master)') + \
            fx_block_params(self, k, 488, 500, 'REVERB') + \
            fx_block_params(self, k, 564, 576, 'FILTER')
        self.plist = ParamList(body, self.app, ps, label_w=16, value_w=14,
                               height=self.app.LCD_BODY_H)
        self.plist.pack(fill='both', expand=True)
