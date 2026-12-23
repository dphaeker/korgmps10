"""The App window: builds the panel, LCD and menus and combines the
controllers.
"""


import os
import sys
import tkinter as tk
from tkinter import messagebox, ttk

import mps10_audio as A
import mps10_format as F
import mps10_log as L
import mps10_settings as S
try:
    import mps10_presets as P
except Exception:                                   # generated data is optional
    P = None

from .browser import BrowserView
from .controllers.blocks import BlockMixin
from .controllers.clipboard import ClipboardMixin
from .controllers.dragdrop import DragDropMixin
from .controllers.factory import FactoryMixin
from .controllers.files import FileMixin
from .controllers.history import HistoryMixin
from .controllers.log import LogMixin, trace
from .controllers.midi import MidiMixin
from .controllers.pads import PadMixin
from .controllers.sound import SoundMixin
from .controllers.tools import ToolsMixin
from .pages import LAYOUTS, MODES, MODE_LABELS
from .pages.inst import BlockLayoutPage, LayerListPage
from .pages.kit import KitTopPage
from .panels import InspectorPanel, LibraryPanel
from .theme import (
    BODY, BODY_EDGE, C_LCD_H, C_LCD_W, C_LCD_Y, C_SIDE_W, C_UNIT_H,
    DEFAULT_BANK, FONT, F_LCD, F_LCD_BIG, F_LCD_TITLE, F_PANEL, INSP_H,
    LCD_BG, LCD_CURSOR, LCD_CYAN, LCD_DIM, LCD_FG, LCD_H, LCD_TAB, LCD_W,
    LED_OFF, LED_RED, LIB_W, PANEL, PANEL_EDGE, PANEL_H, PANEL_W, PANEL_X,
    PANEL_Y, RIGHT_CLICK, UNIT_H, WIN_W, pad_rects, pad_rects_compact)
from .util import clamp
from .widgets import (
    Menu,
    AutoScrollbar, FlatButton, Knob, PanelButton, _wheel_scroll)


class App(LogMixin, HistoryMixin, FileMixin, BlockMixin, DragDropMixin, ClipboardMixin, ToolsMixin, PadMixin, SoundMixin, FactoryMixin, MidiMixin, tk.Tk):
    """The editor window. Its behaviour lives in the controller mixins
    (gui/controllers/); this class builds the window and the LCD and
    ties them together."""
    LCD_W, LCD_H = LCD_W, LCD_H
    LCD_BODY_H = LCD_H - 30 - 24 - 6

    def __init__(self, bank_path=None):
        super().__init__()
        self.title('MPS-10 Editor')
        self.configure(bg=BODY)
        self.minsize(640, 420)
        self._sized = False
        self.bank = None
        self.mode = 'kit'
        self.page_idx = {m: 0 for m in MODES}
        self.kit_idx, self.pad_idx, self.inst_idx = 0, 0, None
        self.osc, self.layer, self.block = 0, 0, 0
        self.sample_idx = None
        self.pad_clip = None
        self._pad_last = {}         # (kit, pad) -> INST it had before OFF
        self.sel_blocks = set()     # (layer, col) picked on LAYOUT / LIST
        self._layer_lists = []
        self.sel_pads = set()       # pads picked together (Shift-click)
        self.clip = None            # {'kind': ..., 'label': ..., ...}
        self.focus_area = 'pad'     # where Copy / Paste act: pad, blocks,
                                    # lib:kit, lib:inst, lib:sample
        self._pad_press = None
        self.tables_win = None
        self.conn_win = None
        self.trigger_win = None
        self._midi_want_util = False
        self._fac_reader = None     # reading factory names from the device
        self._aud_notes = None      # pad -> (MIDI ch, note) from the device
        self._aud_snap = None       # device kit while a pad is borrowed
        self._aud_req = None
        self.midi = None            # MIDI.Connection when connected
        self.midi_info = {}
        self.midi_opts = {'follow_kit': True, 'live': True,
                          'follow_device': True, 'channel': 10}
        saved = S.get('midi')
        self.midi_opts.update(saved if isinstance(saved, dict) else {})
        self._midi_job = self._midi_poll_job = None
        self._midi_sent = {}        # what the device has now: kit / pads
        self._midi_want_kit = False
        self._midi_bank_lsb = None
        self._midi_lost = None
        self.value_clip = None
        saved = S.get('kit_templates')
        self.templates = dict(saved) if isinstance(saved, dict) else {}
        self.template_name = S.get('kit_template') or ''
        self.page = None
        self._flash_job = None
        self.status_var = tk.StringVar(value='')
        self.prefs = dict(A.DEFAULTS)
        for k in A.DEFAULTS:
            v = S.get(k)
            if type(v) is type(A.DEFAULTS[k]):  # skip hand-typed nonsense
                self.prefs[k] = v
        for k in ('show_library', 'show_inspector'):
            if isinstance(S.get(k), bool):
                self.prefs[k] = S.get(k)
        self.player = A.Player()
        self.rr_counter = {}
        self._poll_job = None
        self._usage = None
        self._block_grids = []
        self.library = self.inspector = self.browser = None
        # 'layout' is the full editor's (panel / compact); the Library view
        # covers it, and remembers which one to go back to
        want = S.get('layout')
        self.browsing = want == 'browser'
        if self.browsing:
            want = S.get('editor_layout')
        self.layout = want if want in LAYOUTS else 'panel'
        self._set_layout_sizes()
        self.history = None
        self._next_label = None
        self._build_menu()
        self._build_toolbar()
        self._update_undo_ui()
        # status bar first, so it keeps its place when the window shrinks
        tk.Label(self, textvariable=self.status_var, anchor='w', bg='#0c0c0d',
                 fg='#b8b8be', font=(FONT, 10), padx=8).pack(fill='x',
                                                            side='bottom')
        # library | (unit over inspector); drag the dividers to resize
        self.main = tk.PanedWindow(self, orient='horizontal', bg='#000000',
                                   sashwidth=6, bd=0, sashrelief='flat')
        self.main.pack(fill='both', expand=True)
        self.right = tk.PanedWindow(self.main, orient='vertical',
                                    bg='#000000', sashwidth=6, bd=0,
                                    sashrelief='flat')
        self._build_unit()
        self._build_side_panels()
        self._bind_keys()
        path = bank_path or DEFAULT_BANK
        self._no_bank_at = '' if not path or os.path.isdir(path) else path
        if not (path and os.path.isdir(path) and self.load_bank(path)):
            self.render_lcd()
            self.after(200, self._ask_for_bank)
        self.protocol('WM_DELETE_WINDOW', self._on_close)

    # ---- construction ------------------------------------------------
    def _build_toolbar(self):
        tb = tk.Frame(self, bg='#0c0c0d')
        tb.pack(fill='x', side='top')
        tk.Label(tb, text='KORG MPS-10  bank editor', bg='#0c0c0d',
                 fg='#e8e8ec', font=(FONT, 11, 'bold'), padx=10).pack(side='left')
        self.path_var = tk.StringVar(value='')
        tk.Label(tb, textvariable=self.path_var, bg='#0c0c0d', fg='#8a8a92',
                 font=(FONT, 10)).pack(side='left', padx=6)
        self.redo_btn = tk.Button(tb, text='Redo ↷', command=lambda:
                                  self.redo(), bg='#1b1c20', fg='#c8c8cc',
                                  activebackground='#2a2c32', relief='flat',
                                  font=(FONT, 9), padx=6, pady=0,
                                  highlightthickness=0, bd=0)
        self.undo_btn = tk.Button(tb, text='↶ Undo', command=lambda:
                                  self.undo(), bg='#1b1c20', fg='#c8c8cc',
                                  activebackground='#2a2c32', relief='flat',
                                  font=(FONT, 9), padx=6, pady=0,
                                  highlightthickness=0, bd=0)
        self.redo_btn.pack(side='right', padx=(2, 8), pady=4)
        self.undo_btn.pack(side='right', padx=2, pady=4)
        self.conn_btn = tk.Button(
            tb, text='○ MPS-10 not connected', command=lambda:
            self.open_connected(), bg='#1b1c20', fg='#8a8a92',
            activebackground='#2a2c32', relief='flat', font=(FONT, 9),
            padx=6, pady=0, highlightthickness=0, bd=0)
        self.conn_btn.pack(side='right', padx=(2, 8), pady=4)
        self.sound_var = tk.StringVar(value='')
        tk.Label(tb, textvariable=self.sound_var, bg='#0c0c0d', fg='#8a8a92',
                 font=(FONT, 10), padx=10).pack(side='right', pady=4)
        self._update_sound_label()

    def _build_menu(self):
        mod = 'Command' if sys.platform == 'darwin' else 'Control'
        acc = 'Cmd' if sys.platform == 'darwin' else 'Ctrl'
        mb = Menu(self)
        # items that only work in some situations: (menu, label, test)
        self._gated = []
        fm = Menu(mb, tearoff=0, postcommand=self.update_menus)
        fm.add_command(label='Open bank...', command=self.browse,
                       accelerator='%s+O' % acc)
        fm.add_command(label='Write (save to bank)', command=self.save,
                       accelerator='%s+S' % acc)
        fm.add_command(label='Save to USB flash drive...',
                       command=self.save_to_usb)
        fm.add_command(label='Save copy to folder...', command=self.save_copy)
        fm.add_command(label='Revert unsaved edits', command=self.revert)
        fm.add_command(label='Backup now', command=self.backup_now)
        fm.add_separator()
        fm.add_command(label='Import WAV...', command=self.import_wav)
        fm.add_command(label='New INST from WAVs...',
                       command=self.new_inst_from_wavs)
        fm.add_command(label='Import WAV folder (INSTs + kits)...',
                       command=self.import_folder)
        fm.add_command(label='Import Logic Drum Machine Designer .patch...',
                       command=lambda: self.import_preset(folder=True))
        fm.add_command(label='Import drum preset (Ableton, Logic, Kontakt, '
                       'Battery)...',
                       command=self.import_preset)
        fm.add_separator()
        fm.add_command(label='Quit', command=self._on_close,
                       accelerator='%s+Q' % acc)
        mb.add_cascade(label='File', menu=fm)
        has_bank = lambda: self.bank is not None
        for lab in ('Write*', 'Save to USB*', 'Save copy*', 'Backup*',
                    'Import WAV...', 'New INST*', 'Import WAV folder*',
                    'Import Logic*', 'Import drum preset*'):
            self._gated.append((fm, lab, has_bank))
        self._gated.append((fm, 'Revert*', self._can_revert))
        em = Menu(mb, tearoff=0, postcommand=self.update_menus)
        em.add_command(label='Undo', command=self.undo,
                       accelerator='%s+Z' % acc)
        em.add_command(label='Redo', command=self.redo,
                       accelerator='%s+Shift+Z' % acc)
        em.add_separator()
        em.add_command(label='Copy', command=self.copy,
                       accelerator='%s+C' % acc)
        em.add_command(label='Paste', command=self.paste,
                       accelerator='%s+V' % acc)
        em.add_separator()
        em.add_command(label='Balance levels of this kit (raise quiet '
                       'hi-hats...)', command=lambda: self.balance_kits())
        mb.add_cascade(label='Edit', menu=em)
        self.edit_menu = em
        self._gated += [
            (em, 'Copy', has_bank),
            (em, 'Paste', lambda: self.bank is not None and
             self.clip is not None),
            (em, 'Balance*', lambda: self.bank is not None and
             self.bank.is_loaded('kit') and
             self.bank.is_loaded('instrument'))]

        sm = Menu(mb, tearoff=0)
        self.v_audio = tk.BooleanVar(value=bool(self.prefs['audio_on']))
        sm.add_checkbutton(label='Play pads when clicked',
                           variable=self.v_audio,
                           command=lambda: self.set_pref(
                               'audio_on', self.v_audio.get()))
        vm = Menu(sm, tearoff=0)
        self.v_vel = tk.StringVar(value=self._vel_key())
        vm.add_radiobutton(label='From where you click (bottom soft, top '
                           'loud)', variable=self.v_vel, value='position',
                           command=lambda: self.set_click_velocity('position'))
        vm.add_separator()
        for v in (127, 100, 80, 64, 40, 20):
            vm.add_radiobutton(label='Fixed %d' % v, variable=self.v_vel,
                               value=str(v),
                               command=lambda v=v: self.set_click_velocity(v))
        vm.add_command(label='Fixed, other value...',
                       command=self.ask_click_velocity)
        sm.add_cascade(label='Click velocity', menu=vm)
        self.v_padfix = tk.BooleanVar(
            value=bool(self.prefs['use_pad_fixed_velocity']))
        sm.add_checkbutton(label="Use the pad's Fixed Velocity when it is set",
                           variable=self.v_padfix,
                           command=lambda: self.set_pref(
                               'use_pad_fixed_velocity', self.v_padfix.get()))
        self.v_rr = tk.BooleanVar(value=bool(self.prefs['round_robin']))
        sm.add_checkbutton(label='Cycle round robins', variable=self.v_rr,
                           command=lambda: self.set_pref(
                               'round_robin', self.v_rr.get()))
        om = Menu(sm, tearoff=0)
        self.v_vol = tk.IntVar(value=int(self.prefs['volume']))
        for v in (100, 80, 60, 40, 20):
            om.add_radiobutton(label='%d%%' % v, variable=self.v_vol, value=v,
                               command=lambda v=v: self.set_pref('volume', v))
        sm.add_cascade(label='Volume', menu=om)
        sm.add_separator()
        sm.add_command(label='Stop all sounds', command=self.stop_all,
                       accelerator='Space')
        sm.add_command(label='Audio player: %s' % self.player.describe(),
                       state='disabled')
        tm = Menu(sm, tearoff=0)
        self.template_menu = tm
        self.v_template = tk.StringVar(value=self.template_name)
        self._fill_template_menu()
        sm.add_cascade(label='Kit template for imports', menu=tm)
        mb.add_cascade(label='Settings', menu=sm)
        vw = Menu(mb, tearoff=0, postcommand=self.update_menus)
        self.v_lib = tk.BooleanVar(value=True)
        self.v_insp = tk.BooleanVar(value=True)
        vw.add_checkbutton(label='Library panel (samples, INSTs, kits, files)',
                           variable=self.v_lib,
                           command=lambda: self.toggle_panel('library'))
        vw.add_checkbutton(label='Inspector panel (pad, velocity, layout, FX)',
                           variable=self.v_insp,
                           command=lambda: self.toggle_panel('inspector'))
        self.view_menu = vw
        vw.add_command(label='Tables: kits, INSTs, samples, pads...',
                       command=self.open_tables, accelerator='%s+T' % acc)
        self._gated.append((vw, 'Tables*', has_bank))
        vw.add_separator()
        self.v_layout = tk.StringVar(value='browser' if self.browsing else
                                     self.layout)
        vw.add_radiobutton(label='Library view: kits, instruments, samples',
                           value='browser', variable=self.v_layout,
                           command=lambda: self.set_layout('browser'),
                           accelerator='%s+B' % acc)
        vw.add_radiobutton(label='Layout: MPS-10 panel', value='panel',
                           variable=self.v_layout,
                           command=lambda: self.set_layout('panel'))
        vw.add_radiobutton(label='Layout: compact (pads on top, big screen)',
                           value='compact', variable=self.v_layout,
                           command=lambda: self.set_layout('compact'))
        mb.add_cascade(label='View', menu=vw)
        dm = Menu(mb, tearoff=0, postcommand=self.update_menus)
        dm.add_command(label='Connected mode (MPS-10 over USB)...',
                       command=self.open_connected,
                       accelerator='%s+K' % acc)
        dm.add_command(label='Pad trigger settings (soft hits, curves)...',
                       command=self.open_trigger)
        dm.add_command(label='Read factory sounds from the MPS-10...',
                       command=self.factory_read)
        dm.add_separator()
        dm.add_command(label='Send this kit and its INSTs now',
                       command=self.midi_send_now)
        dm.add_command(label="Write this INST to the MPS-10's memory...",
                       command=self.midi_write_inst)
        dm.add_command(label="Write this kit to the MPS-10's memory...",
                       command=self.midi_write_kit)
        dm.add_command(label="Get the MPS-10's current kit",
                       command=self.midi_get_kit)
        dm.add_separator()
        dm.add_command(label='Disconnect', command=self.midi_disconnect)
        self._gated += [
            (dm, 'Send this kit*', lambda: self.midi_can('kit')),
            (dm, 'Write this INST*', lambda: self.midi_can('inst')),
            (dm, 'Write this kit*', lambda: self.midi_can('kit')),
            (dm, 'Get the*', lambda: self.midi_can('kit')),
            (dm, 'Disconnect', lambda: bool(self.midi or self._midi_lost))]
        mb.add_cascade(label='Device', menu=dm)
        self.config(menu=mb)
        self.menubar = mb
        self.bind('<%s-o>' % mod, lambda e: self.browse())
        self.bind('<%s-q>' % mod, lambda e: self._on_close())
        if mod == 'Command':
            self.bind('<Command-s>', lambda e: self.save())
        for mod in ('Control', 'Command'):
            self.bind('<%s-t>' % mod, lambda e: self.open_tables())
            self.bind('<%s-k>' % mod, lambda e: self.open_connected())
            self.bind('<%s-b>' % mod, lambda e: self.toggle_browser())
            self.bind('<%s-f>' % mod, lambda e: self.browsing and
                      self.browser.focus_search())
            self.bind('<%s-c>' % mod, self._key_copy)
            self.bind('<%s-v>' % mod, self._key_paste)
            self.bind('<%s-z>' % mod, lambda e: self.undo())
            self.bind('<%s-Z>' % mod, lambda e: self.redo())
            self.bind('<%s-Shift-z>' % mod, lambda e: self.redo())
        self.bind('<Control-y>', lambda e: self.redo())

    def _can_revert(self):
        if self.bank is None:
            return False
        # a value still being typed counts as an edit
        return bool(self.bank.dirty) or isinstance(self.focus_get(), tk.Entry)

    def update_menus(self):
        """Grey out the menu bar items that cannot do anything now. Runs
        when a menu opens and whenever the bank, clipboard or connection
        changes (so that a shortcut never meets a stale grey item)."""
        for menu, lab, test in getattr(self, '_gated', ()):
            try:
                menu.entryconfigure(lab, state='normal' if test() else
                                    'disabled')
            except (tk.TclError, KeyError, AttributeError):
                pass
        w = getattr(self, 'conn_win', None)
        if w is not None:
            try:
                if w.winfo_exists():
                    w.gate()
            except (tk.TclError, AttributeError):   # still being built
                pass

    def _build_side_panels(self):
        self.library = LibraryPanel(self)
        self.inspector = InspectorPanel(self)
        self.browser = BrowserView(self)
        sw = self.winfo_screenwidth()
        lib = self.prefs.get('show_library')
        ins = self.prefs.get('show_inspector')
        if lib is None:
            lib = sw >= WIN_W + LIB_W
        if ins is None:
            ins = True
        self.v_lib.set(bool(lib))
        self.v_insp.set(bool(ins))
        self.layout_panels()

    def layout_panels(self):
        """Library on the left, the unit with the inspector below it. The
        dividers can be dragged; the window can be any size (the unit
        scrolls when it does not fit)."""
        for pw in (self.main, self.right):
            for w in pw.panes():
                pw.forget(w)
        for lab in ('Library panel*', 'Inspector panel*'):
            self.view_menu.entryconfigure(
                lab, state='disabled' if self.browsing else 'normal')
        if self.browsing:
            self.main.add(self.browser, minsize=560, stretch='always')
            self._first_size(WIN_W + 16, 860)
            return
        if self.v_lib.get():
            self.main.add(self.library, width=LIB_W, minsize=200,
                          stretch='never')
        self.main.add(self.right, minsize=320, stretch='always')
        self.right.add(self.unit_box, height=self.unit_h, minsize=160,
                       stretch='always')
        if self.v_insp.get():
            self.right.add(self.inspector, height=INSP_H, minsize=120,
                           stretch='always')
        self._first_size(
            WIN_W + 16 + (LIB_W + 6 if self.v_lib.get() else 0),
            64 + self.unit_h + (INSP_H + 6 if self.v_insp.get() else 0))

    def _first_size(self, w, h):
        """Size the window once, at the start, to fit the screen."""
        if not self._sized:
            self._sized = True
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.geometry('%dx%d' % (min(w, sw - 20), min(h, sh - 80)))

    def toggle_panel(self, which):
        var = self.v_lib if which == 'library' else self.v_insp
        self.set_pref('show_' + which, bool(var.get()))
        self.layout_panels()
        if which == 'inspector' and var.get():
            self.inspector.rebuild()

    def _build_unit(self):
        box = tk.Frame(self.right, bg=BODY)
        self.unit_box = box
        uh = self.unit_h
        c = tk.Canvas(box, width=WIN_W, height=uh, bg=BODY,
                      highlightthickness=0, scrollregion=(0, 0, WIN_W, uh))
        c.grid(row=0, column=0, sticky='nsew')
        sy = AutoScrollbar(box, c, command=c.yview, width=12)
        sx = AutoScrollbar(box, c, command=c.xview, width=12,
                           orient='horizontal')
        c.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        _wheel_scroll(c)
        self.unit = c
        compact = self.layout == 'compact'
        if compact:
            self.rects, self.stop_rect = pad_rects_compact()
        else:
            self.rects = pad_rects()
            self.stop_rect = (self.rects[12][0], self.rects[14][1],
                              self.rects[13][2], self.rects[14][3])
        # body outline
        c.create_rectangle(4, 4, WIN_W - 4, uh - 4, outline=BODY_EDGE,
                           width=2)
        for p, (x0, y0, x1, y1) in self.rects.items():
            tag = 'pad%d' % p
            c.tag_bind(tag, '<Button-1>',
                       lambda e, p=p: self.click_pad(p, e))
            # a quick second click plays again (open the INST from the
            # right-click menu or with EDIT)
            c.tag_bind(tag, '<Double-Button-1>',
                       lambda e, p=p: self.click_pad(p, e))
            for seq in RIGHT_CLICK:
                c.tag_bind(tag, seq, lambda e, p=p: self.pad_menu(p, e))
            c.tag_bind(tag, '<B1-Motion>', self._pad_motion)
            c.tag_bind(tag, '<ButtonRelease-1>', self._pad_release)
        if not compact:
            c.create_text(18, self.rects[10][1] - 8, anchor='w',
                          text='EXTERNAL INPUTS', fill='#6a6a72',
                          font=(FONT, 8, 'bold'))
            rx = self.rects[12][0]
            c.create_text(rx + 6, self.rects[12][1] - 8, anchor='w',
                          text='EXTERNAL INPUTS', fill='#6a6a72',
                          font=(FONT, 8, 'bold'))
        self._build_stop_button()
        if compact:
            self._build_panel_compact()
        else:
            self._build_panel()

    def _build_stop_button(self):
        """STOP ALL at the lower right, mirroring the pedal pad."""
        c = self.unit
        x0, y0, x1, y1 = self.stop_rect
        tag = 'stopall'
        c.create_rectangle(x0, y0, x1, y1, fill='#2b1a1c', outline='#0b0b0c',
                           width=2, tags=tag)
        cx = (x0 + x1) / 2.0
        c.create_text(cx, (y0 + y1) / 2.0 - 4, text='■  STOP ALL',
                      fill='#f0f0f3', font=(FONT, 12, 'bold'), tags=tag)
        self.stop_led = c.create_rectangle(cx - 36, y1 - 9, cx + 36, y1 - 4,
                                           fill=LED_OFF, outline='',
                                           tags=tag)
        c.create_text(x1 - 6, y1 - 3, anchor='se', text='Space',
                      fill='#8a6a6e', font=(FONT, 7, 'bold'), tags=tag)
        c.tag_bind(tag, '<Button-1>', lambda e: self.stop_all())
        c.tag_bind(tag, '<Enter>', lambda e: c.configure(cursor='hand2'))
        c.tag_bind(tag, '<Leave>', lambda e: c.configure(cursor=''))

    def _set_layout_sizes(self):
        if self.layout == 'compact':
            self.LCD_W, self.LCD_H = C_LCD_W, C_LCD_H
            self.unit_h = C_UNIT_H
        else:
            self.LCD_W, self.LCD_H = LCD_W, LCD_H
            self.unit_h = UNIT_H
        self.LCD_BODY_H = self.LCD_H - 30 - 24 - 6

    def toggle_browser(self):
        self.set_layout(self.layout if self.browsing else 'browser')

    def save(self):
        if self.browsing:
            self.browser.save_typed()    # a value still being typed
        return super().save()

    # Copy and Paste read the library panel's selection; in the Library view
    # that is what is picked in its lists
    def copy(self):
        if self.browsing:
            self.browser.sync_library()
        return super().copy()

    def paste(self):
        if self.browsing:
            self.browser.sync_library()
        return super().paste()

    def _browse(self, on):
        """Show the Library view, or go back to the full editor. The unit
        stays built (and up to date) behind the Library view."""
        self.browser.save_typed()
        self.browsing = on
        self.v_layout.set('browser' if on else self.layout)
        self.save_prefs({'layout': 'browser' if on else self.layout,
                         'editor_layout': self.layout})
        self.layout_panels()
        if on:
            self.focus_area = 'lib:kit'
            self.browser.reload()
            self.browser.lists['kit'].canvas.focus_set()
        else:
            self.render_lcd()
        self.update_status()

    def set_layout(self, name):
        """Switch between the Library view, the MPS-10 panel and the compact
        layout."""
        if name == 'browser' or self.browsing:
            if name == 'browser' and not self.browsing:
                self._browse(True)
            elif name in LAYOUTS:
                self._browse(False)
        if name not in LAYOUTS or name == self.layout:
            return
        self.layout = name
        if hasattr(self, 'v_layout'):
            self.v_layout.set(name)
        self.save_prefs({'layout': name})
        self._set_layout_sizes()
        self._block_grids = []
        self._layer_lists = []
        self.page = None
        old = self.unit_box
        self._build_unit()
        self.layout_panels()
        old.destroy()
        if self.v_insp.get():
            self.update_idletasks()
            try:
                self.right.sash_place(0, 0, self.unit_h)
            except tk.TclError:
                pass
        self.redraw_pads()
        self.render_lcd()
        self.update_status()
        self._update_stop_led()

    def _build_panel_compact(self):
        """Compact layout: the screen fills the width under the pads, with a
        column of plain buttons on its left."""
        y = C_LCD_Y
        col = tk.Frame(self.unit, bg=BODY)
        self.unit.create_window(12, y, window=col, anchor='nw',
                                width=C_SIDE_W, height=C_LCD_H + 8)

        def head(text):
            tk.Label(col, text=text, bg=BODY, fg='#8a8a92',
                     font=(FONT, 8, 'bold'), anchor='w').pack(
                         fill='x', pady=(6, 1))

        def row():
            f = tk.Frame(col, bg=BODY)
            f.pack(fill='x', pady=1)
            return f
        head('MODE')
        self.mode_btns = {}
        for m, lab in MODE_LABELS:
            b = FlatButton(col, lab, lambda m=m: self.set_mode(m))
            b.pack(fill='x', pady=1)
            self.mode_btns[m] = b
        head('PAGE')
        r = row()
        FlatButton(r, '◀', lambda: self.turn_page(-1)).pack(
            side='left', fill='x', expand=True, padx=(0, 1))
        FlatButton(r, '▶', lambda: self.turn_page(1)).pack(
            side='left', fill='x', expand=True, padx=(1, 0))
        head('VALUE')
        r = row()
        FlatButton(r, '−', lambda: self.turn_value(-1)).pack(
            side='left', fill='x', expand=True, padx=(0, 1))
        FlatButton(r, '+', lambda: self.turn_value(1)).pack(
            side='left', fill='x', expand=True, padx=(1, 0))
        FlatButton(col, 'Enter', self.press_enter).pack(fill='x', pady=1)
        r = row()
        self.btn_edit = FlatButton(r, 'Edit', self.press_edit)
        self.btn_exit = FlatButton(r, 'Exit', self.press_exit)
        self.btn_edit.pack(side='left', fill='x', expand=True, padx=(0, 1))
        self.btn_exit.pack(side='left', fill='x', expand=True, padx=(1, 0))
        head('RECORD')
        r = row()
        self.btn_minus = FlatButton(r, '− Prev', lambda: self.step_record(-1))
        self.btn_plus = FlatButton(r, 'Next +', lambda: self.step_record(1))
        self.btn_minus.pack(side='left', fill='x', expand=True, padx=(0, 1))
        self.btn_plus.pack(side='left', fill='x', expand=True, padx=(1, 0))
        self.btn_write = FlatButton(col, 'Write (save)', self.save)
        self.btn_write.pack(fill='x', pady=(10, 1))
        # the screen
        x = 12 + C_SIDE_W + 12
        bez = tk.Frame(self.unit, bg='#050506', highlightthickness=1,
                       highlightbackground='#55555c')
        self.unit.create_window(x, y, window=bez, anchor='nw',
                                width=self.LCD_W + 8, height=self.LCD_H + 8)
        self.lcd = tk.Frame(bez, bg=LCD_BG, width=self.LCD_W,
                            height=self.LCD_H)
        self.lcd.pack_propagate(False)
        self.lcd.place(x=3, y=3)

    def _build_panel(self):
        pf = tk.Frame(self.unit, bg=PANEL, width=PANEL_W, height=PANEL_H,
                      highlightthickness=2, highlightbackground=PANEL_EDGE)
        pf.pack_propagate(False)
        pf.grid_propagate(False)
        self.unit.create_window(PANEL_X, PANEL_Y, window=pf, anchor='nw')
        # left column: page (METRONOME) knob, KIT + / -
        left = tk.Frame(pf, bg=PANEL)
        left.place(x=6, y=8, width=96, height=PANEL_H - 16)
        self.page_knob = Knob(left, 44, 'METRONOME', self.turn_page,
                              sub='◀ PAGE ▶')
        self.page_knob.pack(pady=(0, 10))
        tk.Label(left, text='KIT', bg=PANEL, fg='#c8c8cc',
                 font=F_PANEL).pack()
        self.btn_plus = PanelButton(left, '+', lambda: self.step_record(1),
                                    w=72, h=52, font=(FONT, 18, 'bold'),
                                    sub='INS')
        self.btn_plus.pack(pady=2)
        self.btn_minus = PanelButton(left, '−', lambda: self.step_record(-1),
                                     w=72, h=52, font=(FONT, 18, 'bold'),
                                     sub='DEL')
        self.btn_minus.pack(pady=2)
        # LCD
        bez = tk.Frame(pf, bg='#050506', highlightthickness=1,
                       highlightbackground='#55555c')
        bez.place(x=106, y=8, width=self.LCD_W + 8, height=self.LCD_H + 8)
        self.lcd = tk.Frame(bez, bg=LCD_BG, width=self.LCD_W,
                            height=self.LCD_H)
        self.lcd.pack_propagate(False)
        self.lcd.place(x=3, y=3)
        # right column: VALUE knob, EDIT / WRITE / EXIT
        right = tk.Frame(pf, bg=PANEL)
        right.place(x=106 + self.LCD_W + 14, y=8, width=PANEL_W - self.LCD_W
                    - 130, height=PANEL_H - 16)
        self.value_knob = Knob(right, 62, 'VALUE', self.turn_value,
                               on_press=self.press_enter, sub='● ENTER')
        self.value_knob.pack(pady=(0, 8))
        self.btn_edit = PanelButton(right, 'EDIT', self.press_edit, w=70)
        self.btn_write = PanelButton(right, 'WRITE', self.save, w=70)
        self.btn_exit = PanelButton(right, 'EXIT', self.press_exit, w=70)
        for b in (self.btn_edit, self.btn_write, self.btn_exit):
            b.pack(pady=3)
        # mode buttons under the LCD
        modes = tk.Frame(pf, bg=PANEL)
        modes.place(x=106, y=self.LCD_H + 20, width=self.LCD_W + 8, height=50)
        tk.Label(modes, text='MODE', bg=PANEL, fg='#c8c8cc',
                 font=F_PANEL).pack()
        row = tk.Frame(modes, bg=PANEL)
        row.pack()
        self.mode_btns = {}
        for m, lab in MODE_LABELS:
            b = PanelButton(row, lab, lambda m=m: self.set_mode(m), w=104)
            b.pack(side='left', padx=3)
            self.mode_btns[m] = b
        logo = tk.Frame(pf, bg=PANEL)
        logo.place(x=106 + self.LCD_W + 12, y=self.LCD_H + 20,
                   width=PANEL_W - self.LCD_W - 124, height=50)
        tk.Label(logo, text='MPS-10', bg=PANEL, fg='#e8e8ec',
                 font=(FONT, 13, 'bold')).pack(anchor='w')
        tk.Label(logo, text='EDITOR', bg=PANEL, fg='#8a8a92',
                 font=(FONT, 7, 'bold')).pack(anchor='w')

    def _bind_keys(self):
        def guard(fn):
            def h(e):
                if self.browsing or isinstance(self.focus_get(), tk.Entry):
                    return              # the Library view has its own keys
                fn(e)
            return h

        def guard_tree(fn):
            def h(e):
                if self.browsing or isinstance(self.focus_get(), (
                        tk.Entry, ttk.Treeview)):
                    return
                fn(e)
            return h
        self.bind('<Up>', guard_tree(
            lambda e: self.page and self.page.cursor(-1)))
        self.bind('<Down>', guard_tree(
            lambda e: self.page and self.page.cursor(1)))
        self.bind('<Left>', guard(lambda e: self.turn_page(-1)))
        self.bind('<Right>', guard(lambda e: self.turn_page(1)))
        self.bind('<Return>', guard_tree(lambda e: self.press_enter()))
        self.bind('<Escape>', guard(lambda e: self.press_exit()))
        for k, d in (('plus', 1), ('equal', 1), ('minus', -1),
                     ('KP_Add', 1), ('KP_Subtract', -1)):
            self.bind('<%s>' % k, guard(lambda e, d=d: self.turn_value(d)))
        self.bind('<Prior>', guard(lambda e: self.step_record(-1)))
        self.bind('<Next>', guard(lambda e: self.step_record(1)))
        self.bind('<Control-s>', lambda e: self.save())
        self.bind('<space>', lambda e: isinstance(
            self.focus_get(), tk.Entry) or self.stop_all())
        self.bind('<o>', guard(lambda e: self.toggle_pad()))
        for k in ('Delete', 'BackSpace'):
            self.bind('<%s>' % k, guard(lambda e: isinstance(
                self.page, (BlockLayoutPage, LayerListPage)) and
                self.remove_blocks()))
        self.bind('<O>', guard(lambda e: self.toggle_pad()))
        self.bind('<Command-s>', lambda e: self.save())

    def update_status(self):
        b = self.bank
        self.update_menus()
        if b is None:
            self.status_var.set('No bank loaded.')
            return
        rp = os.path.basename(b.backup_path) if b.backup_path else None
        rp_txt = ('   |   restore point: %s' % rp) if rp else ''
        if not b.dirty:
            bad = b.bad_checksums()
            cs_txt = ('   |   WRONG CHECKSUM on disk: %s (WRITE fixes it)'
                      % ', '.join(bad)) if bad else ''
            self.status_var.set('No unsaved changes.%s%s' % (rp_txt, cs_txt))
        else:
            parts = ['%s (%d bytes)' % (k, b.changed_bytes(k))
                     for k in sorted(b.dirty)]
            self.status_var.set('UNSAVED: %s   press WRITE to save%s'
                                % (', '.join(parts), rp_txt))
        self.btn_write.set_lit(b.needs_save(), LED_RED)
        if self.browser is not None:
            self.browser.show_dirty()
        self._update_undo_ui()

    def flash(self, text, ms=4000):
        self.status_var.set(text)
        if self._flash_job:
            self.after_cancel(self._flash_job)
            self._flash_job = None
        if ms:
            self._flash_job = self.after(ms, self.update_status)

    def destroy(self):
        try:
            self.midi_disconnect(quiet=True)
        except Exception:
            pass
        if getattr(self, '_flash_job', None):
            try:
                self.after_cancel(self._flash_job)
            except tk.TclError:
                pass
            self._flash_job = None
        if getattr(self, '_poll_job', None):
            try:
                self.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        super().destroy()

    # ---- choices -----------------------------------------------------------
    def user_inst_choices(self):
        buf = self.bank.buf.get('instrument')
        return [(i, 'U%04d  %s' % (i, F.read_name(buf, 'instrument', i)))
                for i in self.bank.valid_indices('instrument')]

    def inst_choices(self):
        out = [(0, '-- OFF --')]
        buf = self.bank.buf.get('instrument')
        for i in self.bank.valid_indices('instrument'):
            out.append((F.INST_USER_BASE + i, 'USER  %s'
                        % F.read_name(buf, 'instrument', i)))
        fac = self.factory_inst_choices()
        if fac:                         # names read from the device
            return out + fac
        names = getattr(P, 'PRESET_INST_NAMES', []) if P else []
        mark = '' if getattr(P, 'PRESET_INST_NAMES_VERIFIED', False) else ' ?'
        for n, nm in enumerate(names):
            if n == 0:
                continue
            out.append((n, 'P%04d %s%s' % (n, nm, mark)))
        return out

    def sample_choices(self):
        out = [(0, '--- (no sample)')]
        buf = self.bank.buf.get('sample')
        for si in self.bank.valid_indices('sample'):
            out.append((F.SAMPLE_USER_BASE + si, '%04d  %s'
                        % (si, F.read_name(buf, 'sample', si))))
        return out + self.factory_sample_choices()

    def preview_sample(self, sn):
        """Hear sample number *sn* while choosing: a user sample plays its
        WAV here, a factory sample plays on the connected MPS-10."""
        if not sn or self.bank is None:
            return
        if sn <= F.SAMPLE_PRESET_END:
            if self.midi_ready():
                self.audition('fsample', sn)
            return
        if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END and \
                self.prefs['audio_on'] and self.player.available:
            path = self.bank.wav_path_for_sample(sn - F.SAMPLE_USER_BASE)
            if path:
                self.player.stop_pad('lib')
                self.player.play(path, self.prefs['volume'] / 100.0,
                                 pad='lib')
                self._update_stop_led()
                self._schedule_poll()

    def preview_inst(self, num, pad=None):
        """Hear an INST while choosing one for a pad."""
        if self.bank is None or not num:
            return
        from mps10_bank import Bank as _B
        if _B.inst_kind(num) == 'user':
            import mps10_audio as _A
            vs = _A.voices(self.bank, num, 100)
            if vs and self.prefs['audio_on'] and self.player.available:
                self.player.stop_pad('lib')
                self.player.play(vs[0][0], self.prefs['volume'] / 100.0,
                                 pad='lib')
                self._update_stop_led()
                self._schedule_poll()
        elif self.midi_ready():
            self.audition('finst', num, pad)

    def category_choices(self, bk):
        out = [(0x80 + ci, 'U%03d  %s' % (ci, self.bank.category_name(
            bk, 0x80 + ci))) for ci in self.bank.valid_indices(bk)]
        out += [(v, 'P%03d  (preset category)' % v) for v in range(0x80)]
        return out

    def set_kit(self, k):
        self.kit_idx = k
        self.redraw_pads()
        if self.page and isinstance(self.page, KitTopPage):
            self.page.list.show(k)
            self.render_lcd()
        else:
            self.render_lcd()

    def set_inst(self, i):
        if i != self.inst_idx:
            self.sel_blocks = set()
        self.inst_idx = i
        self.layer = self.block = 0

    def set_osc(self, o):
        self.osc = o
        self.sel_blocks = set()
        self.layer = self.block = 0
        self.render_lcd()

    def set_layer(self, l):
        self.layer = clamp(l, 0, 7)

    def set_block(self, b):
        self.block = clamp(b, 0, 7)

    def step_record(self, d):
        """KIT +/- : next/previous KIT, INST or SAMPLE depending on mode."""
        if not self.need_bank():
            return
        if self.mode == 'inst':
            word, old = 'INST', self.inst_idx
            ids = self.bank.valid_indices('instrument')
        elif self.mode == 'sample':
            word, old = 'sample', self.sample_idx
            ids = self.bank.valid_indices('sample')
        else:
            word, old = 'kit', self.kit_idx
            ids = list(range(F.KIT_COUNT))
        if not ids:
            return self.flash('This bank has no %ss yet.' % word)
        new = ids[clamp(ids.index(old) + d, 0, len(ids) - 1)] \
            if old in ids else ids[0]
        if new == old:
            return self.flash('That is the %s %s.' % (
                'first' if d < 0 else 'last', word))
        if word == 'kit':
            return self.set_kit(new)
        if word == 'INST':
            self.set_inst(new)
        else:
            self.sample_idx = new
        self.render_lcd()

    # ---- controls ------------------------------------------------------
    def set_mode(self, m):
        if not self.need_bank():
            return
        if m == 'inst' and self.inst_idx is None:
            self._follow_pad()
        self.mode = m
        self.page_idx[m] = 0
        self.render_lcd()

    def goto_page(self, i):
        self.page_idx[self.mode] = clamp(i, 0, len(MODES[self.mode]) - 1)
        self.render_lcd()

    def turn_page(self, d, shift=False):
        if not self.need_bank():
            return
        n = len(MODES[self.mode])
        self.page_idx[self.mode] = (self.page_idx[self.mode] + d) % n
        self.render_lcd()

    def turn_value(self, d, shift=False):
        if self.need_bank() and self.page:
            self.page.value(d, shift)

    def press_enter(self):
        if self.need_bank() and self.page:
            self.page.enter()

    def press_edit(self):
        if not self.need_bank():
            return
        if self.page_idx[self.mode] == 0:
            self.goto_page(1)
        elif hasattr(self.page, 'enter_edit'):
            self.page.enter_edit()
        else:
            self.flash('Already on an edit screen: pick a value and press '
                       'ENTER, or press EXIT to go back.')

    def press_exit(self):
        if not self.need_bank():
            return
        if self.page_idx[self.mode] > 0:
            self.goto_page(0)
        elif self.mode != 'kit':
            self.set_mode('kit')
        else:
            self.flash('Already at the first screen.')

    def _refresh_tables(self):
        w = self.tables_win
        if w is not None:
            try:
                if w.winfo_exists():
                    w.refresh()
            except tk.TclError:
                self.tables_win = None

    def after_param_change(self, p, rebuild=False):
        if p is not None and getattr(p, 'label', None) and \
                p.kind not in ('action', 'info', 'header'):
            self.commit('Change %s' % p.label)
        else:
            self.commit()
        if self.bank:
            self.update_status()
            self.redraw_pads()
        if self.tables_win is not None:
            self.after_idle(self._refresh_tables)
        if rebuild or (p is not None and p.rebuild):
            self.render_lcd()
        else:
            if self.page:
                self.page.refresh()
            if self.inspector is not None and self.v_insp.get():
                self.inspector.refresh()
            self._usage = None
            if self.browsing:
                self.browser.refresh()

    # ---- LCD -----------------------------------------------------------
    def render_lcd(self):
        self.commit()                    # record any edit not yet recorded
        self.update_menus()
        for w in self.lcd.winfo_children():
            w.destroy()
        for m, b in self.mode_btns.items():
            b.set_lit(m == self.mode)
        if self.bank is None:
            tk.Label(self.lcd, text='MPS-10', bg=LCD_BG, fg=LCD_FG,
                     font=F_LCD_BIG).pack(pady=(90, 4))
            tk.Label(self.lcd, text='No bank loaded.\nUse File > "Open bank..." and '
                     'pick a folder like\nMPS_10/ALL_DATA2/User01',
                     bg=LCD_BG, fg=LCD_DIM, font=F_LCD).pack()
            self.page = None
            if self.browser is not None and self.browsing:
                self.browser.refresh()
            return
        pages = MODES[self.mode]
        idx = self.page_idx[self.mode]
        self.page = pages[idx](self)
        hdr = tk.Frame(self.lcd, bg=LCD_BG, height=30)
        hdr.pack(fill='x')
        hdr.pack_propagate(False)
        tk.Label(hdr, text=self.page.title, bg=LCD_BG, fg=LCD_FG,
                 font=F_LCD_TITLE).pack(side='left', padx=6)
        self.page.header_extra(hdr)
        foot = tk.Canvas(self.lcd, height=24, bg=LCD_TAB, highlightthickness=0)
        foot.pack(side='bottom', fill='x')
        body = tk.Frame(self.lcd, bg=LCD_BG)
        body.pack(fill='both', expand=True)
        self._block_grids = [g for g in self._block_grids
                             if g[0].winfo_exists()]
        self._layer_lists = [g for g in self._layer_lists
                             if g[0].winfo_exists()]
        self.page.render(body)
        self._draw_tabs(foot, pages, idx)
        self._side_rebuild()

    def _side_rebuild(self):
        self._usage = None
        if self.browsing:
            if self.browser is not None:
                self.browser.refresh()
            return
        if self.inspector is not None and self.v_insp.get():
            self.inspector.rebuild()
        if self.library is not None and self.v_lib.get():
            self.library.refresh()

    def _draw_tabs(self, foot, pages, idx):
        foot.create_text(10, 12, text='↻', fill=LCD_CURSOR,
                         font=(FONT, 12, 'bold'))
        n = len(pages)
        x0, w = 22, (self.LCD_W - 26) / float(n)
        small = n > 5
        for i, pg in enumerate(pages):
            x = x0 + i * w
            on = i == idx
            tag = 'tab%d' % i
            foot.create_rectangle(x, 0, x + w, 24, fill=LCD_TAB, outline='',
                                  tags=(tag,))
            foot.create_text(x + w / 2, 11, text=pg.tab, tags=(tag,),
                             fill=LCD_CYAN if on else '#9aa0ab',
                             font=(FONT, 8 if small else 10,
                                   'bold' if on else 'normal'))
            if on:
                foot.create_line(x + 3, 22, x + w - 3, 22, fill=LCD_CYAN,
                                 width=2)
            foot.tag_bind(tag, '<Button-1>', lambda e, i=i: self.goto_page(i))

    def _on_close(self):
        self.finish_typing()
        if self.bank and self.bank.dirty:
            if not messagebox.askyesno('Unsaved changes',
                                       'You have unsaved changes. Quit anyway?',
                                       parent=self):
                return
        try:
            self.player.stop_all()
        except Exception:
            pass
        self.midi_disconnect(quiet=True)
        if self.bank:
            self.bank.discard_new_wavs()     # imports that were not saved
        self.destroy()


trace(App)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        print('Log file:', L.start())
    except OSError as e:                    # read-only folder: run without
        print('No log file (%s)' % e)
    try:
        app = App(path)
    except tk.TclError as e:
        sys.exit('The editor needs a screen to open its window on: %s' % e)
    app.mainloop()
