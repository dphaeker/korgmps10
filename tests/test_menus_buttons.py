"""
tests/test_menus_buttons.py — every menu item and button either does its job,
is greyed out, or says why it cannot do it now.
"""
import os
import sys
import unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import test_user_errors as UE       # noqa: E402
import mps10_format as F            # noqa: E402

if UE.G is not None:
    import tkinter as tk            # noqa: E402
    import gui.dialogs as GD        # noqa: E402
    import gui.panels as GP         # noqa: E402
    import gui.tables as GT         # noqa: E402
    import gui.wave_editor as GW    # noqa: E402
    from gui.widgets import FlatButton, PanelButton     # noqa: E402


class Event(object):
    x = y = x_root = y_root = 5
    state = 0


class FakeDevice(object):
    """Stands in for a connected MPS-10; remembers what was sent."""
    ch = g = 9

    def __init__(self):
        self.calls = []

    def poll(self):
        return []

    def __getattr__(self, name):
        return lambda *a: self.calls.append(name)


def items(menu):
    """{label: (index, state)} of a menu."""
    return {menu.entrycget(i, 'label'): (i, str(menu.entrycget(i, 'state')))
            for i in range(menu.index('end') + 1)
            if menu.type(i) not in ('separator', 'tearoff')}


def buttons(w):
    out = {}
    for c in w.winfo_children():
        if isinstance(c, PanelButton):
            out[c.text] = c
        elif isinstance(c, FlatButton):
            out[c.cget('text')] = c
        out.update(buttons(c))
    return out


def click(b):
    b.event_generate('<ButtonPress-1>', x=6, y=6)
    b.event_generate('<ButtonRelease-1>', x=6, y=6)


class TestMenusButtons(UE.Base):
    setUp = UE.TestEditor.setUp
    patch, start = UE.TestEditor.patch, UE.TestEditor.start
    close = staticmethod(UE.TestEditor.close)

    def menu(self, name, app=None):
        """A menu of the menu bar, as it looks when it is opened."""
        bar = (app or self.app).menubar
        m = bar.nametowidget(bar.entrycget(name, 'menu'))
        m.tk.call(m.cget('postcommand'))
        return m

    def on(self, menu, *labels):
        got = {k: v[1] for k, v in items(menu).items()}
        for lab in labels:
            key = [k for k in got if k.startswith(lab)]
            self.assertTrue(key, lab)
            self.assertEqual(got[key[0]], 'normal', lab)

    def off(self, menu, *labels):
        got = {k: v[1] for k, v in items(menu).items()}
        for lab in labels:
            key = [k for k in got if k.startswith(lab)]
            self.assertTrue(key, lab)
            self.assertEqual(got[key[0]], 'disabled', lab)

    def pick(self, menu, label):
        i = [v[0] for k, v in items(menu).items() if k.startswith(label)][0]
        menu.invoke(i)
        self.app.update()

    def says(self, text, app=None):
        self.assertIn(text, (app or self.app).status_var.get())

    def make_inst(self, idx=0, sample=0):
        b = self.app.bank
        F.create_instrument_record(b.buf['instrument'], idx, 'TEST %d' % idx)
        o = F.record_offset('instrument', idx) + F.OSC1_BASE + 84
        F.set_field(b.buf['instrument'], o, 'u16',
                    F.SAMPLE_USER_BASE + sample)
        b.mark_dirty('instrument')

    def connect(self):
        dev = self.app.midi = FakeDevice()
        self.app.midi_info = {'state': 'ok', 'port': 'MPS-10'}
        return dev

    # ---- the menu bar ------------------------------------------------
    def test_without_a_bank(self):
        app = self.start(os.path.join(self.tmp, 'nowhere'))
        self.on(self.menu('File', app), 'Open bank', 'Quit')
        self.off(self.menu('File', app), 'Write', 'Save to USB', 'Save copy',
                 'Revert', 'Backup', 'Import WAV...', 'New INST',
                 'Import WAV folder', 'Import Logic', 'Import drum')
        self.off(self.menu('Edit', app), 'Undo', 'Redo', 'Copy', 'Paste',
                 'Balance')
        self.off(self.menu('View', app), 'Tables')
        self.assertTrue(app.load_bank(self.dir))
        # right after opening, without the menus having been opened again
        bar = app.menubar
        fm = bar.nametowidget(bar.entrycget('File', 'menu'))
        self.on(fm, 'Write', 'Save copy', 'Import WAV...')

    def test_revert_undo_and_paste_follow_the_edits(self):
        app = self.app
        self.off(self.menu('File'), 'Revert')
        self.off(self.menu('Edit'), 'Undo', 'Redo', 'Paste')
        app.bank.buf['kit'][F.record_offset('kit', 0) + 24] = 55
        app.bank.mark_dirty('kit')
        app.after_param_change(None)
        self.on(self.menu('File'), 'Revert')
        self.on(self.menu('Edit'), 'Undo')
        self.pick(self.menu('Edit'), 'Copy')
        self.on(app.edit_menu, 'Paste')
        self.pick(self.menu('Edit'), 'Undo')
        self.on(self.menu('Edit'), 'Redo')

    def test_device_items_need_the_device(self):
        names = ('Send this kit', 'Write this INST', 'Write this kit',
                 "Get the MPS-10's", 'Disconnect')
        self.off(self.menu('Device'), *names)
        win = buttons(self.app.open_connected())
        gated = [win[k] for k in ('Send kit + INSTs now',
                                  'Write INST to MPS-10...',
                                  'Write kit to MPS-10...',
                                  "Get MPS-10's kit")]
        self.assertFalse(any(b.enabled for b in gated))
        self.app.midi_send_now()
        self.says('Connect to the MPS-10 first')
        dev = self.connect()
        self.make_inst()
        self.app.set_inst(0)
        self.app.render_lcd()
        self.on(self.menu('Device'), *names)
        self.assertTrue(all(b.enabled for b in gated))
        self.app.update()
        click(gated[2])
        self.assertIn('write_kit', dev.calls)
        self.pick(self.menu('Device'), 'Disconnect')
        self.off(self.menu('Device'), *names)

    # ---- right-click menus -------------------------------------------
    def test_copy_block_copies_the_block_on_any_page(self):
        app = self.app
        self.make_inst()
        app.set_inst(0)
        app.v_insp.set(True)
        app.mode = 'kit'
        app.render_lcd()
        with mock.patch.object(tk.Menu, 'tk_popup'):
            app.block_menu(Event())
        self.pick(app._block_ctx, 'Copy block')
        self.assertEqual(app.clip['kind'], 'blocks')
        # without the inspector no blocks are in sight: Copy means the pad
        app.v_insp.set(False)
        app.focus_area = 'blocks'
        app.copy()
        self.assertEqual(app.clip['kind'], 'pads')

    def test_a_pad_whose_inst_is_gone(self):
        app = self.app
        o = F.record_offset('kit', app.kit_idx) + 640
        for num, there in ((F.INST_USER_BASE + 60, False),
                           (F.INST_USER_BASE + 1, True)):
            self.make_inst(1)
            F.set_field(app.bank.buf['kit'], o, 'u16', num)
            with mock.patch.object(tk.Menu, 'tk_popup'):
                app.pad_menu(0, Event())
            self.assertEqual('Edit its INST' in items(app._pad_ctx), there)

    def table_menu(self, tab, n):
        self.app.open_tables(tab)
        self.app.update()
        t = self.app.tables_win.current()
        t.refresh()
        t.tree.selection_set(t.tree.get_children()[:n])
        with mock.patch.object(tk.Menu, 'tk_popup'), \
                mock.patch.object(t.tree, 'identify_row', lambda y: ''):
            t._menu(Event())
        return t._ctx

    def test_table_menus_grey_out_what_cannot_be_done(self):
        app = self.app
        app.templates = {}
        self.off(self.table_menu(0, 1), 'Paste kit', 'Arrange')
        app.templates = {'T': {'kick': [0]}}
        app.clip = {'kind': 'kit', 'data': b'', 'label': 'x'}
        self.on(self.table_menu(0, 1), 'Paste kit', 'Arrange')
        o = F.record_offset('kit', app.kit_idx) + 640
        F.set_field(app.bank.buf['kit'], o, 'u16', 0)
        self.off(self.table_menu(3, 1), 'Turn OFF', 'Paste')
        self.on(self.table_menu(3, 1), 'Turn ON')
        F.set_field(app.bank.buf['kit'], o, 'u16', 5)
        self.on(self.table_menu(3, 1), 'Turn OFF')
        m = self.table_menu(3, 1)
        self.off(m, 'Turn ON')
        dm = m.nametowidget(m.entrycget('Set to default', 'menu'))
        self.on(dm, 'INST')
        self.off(dm, 'Pan')

    def test_deleting_several_insts_asks_once_and_undoes_once(self):
        app = self.app
        for i in range(3):
            self.make_inst(i)
        app.commit('Make')
        have = app.bank.valid_indices('instrument')
        self.boxes.clear()
        self.pick(self.table_menu(1, 2), 'Delete')
        self.assertEqual(len(self.boxes), 1)
        self.assertEqual(len(app.bank.valid_indices('instrument')),
                         len(have) - 2)
        app.undo()
        self.assertEqual(app.bank.valid_indices('instrument'), have)

    def test_parameter_menu(self):
        app = self.app
        self.make_inst()
        app.set_inst(0)
        app.mode, app.page_idx['inst'] = 'inst', 0
        app.render_lcd()
        pl = app.page.plist
        by = {p.label: i for i, p in enumerate(pl.params)}
        with mock.patch.object(tk.Menu, 'tk_popup'):
            pl._ctxm = None
            info = next(i for i, p in enumerate(pl.params)
                        if p.kind == 'info')
            pl._ctx(info, Event())
            self.assertIsNone(pl._ctxm)     # a line of text has no menu
            level, transp = by['Level'], by['Transpose']
            pl.params[level].set(99)
            pl._ctx(level, Event())
            self.pick(pl._ctxm, 'Copy value')
            self.says('Copied Level')
            pl._ctx(transp, Event())        # goes from -24 to +12
            self.off(pl._ctxm, 'Paste value')
            pl._ctx(by['OSC1 Level'], Event())
            self.on(pl._ctxm, 'Paste value')

    # ---- buttons -------------------------------------------------------
    def test_a_grey_button_ignores_clicks(self):
        hits = []
        top = tk.Toplevel(self.app)
        for cls in (PanelButton, FlatButton):
            b = cls(top, 'Go', lambda: hits.append(1))
            b.pack()
            top.update()
            b.set_enabled(False)
            click(b)
            self.assertEqual(hits, [], cls)
            b.set_enabled(True)
            click(b)
            self.assertEqual(hits.pop(), 1, cls)

    def test_panel_buttons_without_a_bank(self):
        app = self.start(os.path.join(self.tmp, 'nowhere'))
        for layout in ('panel', 'compact'):
            app.set_layout(layout)
            app.update()
            for text, b in buttons(app.unit).items():
                app.status_var.set('')
                click(b)
                self.says('Open a bank first', app)

    def test_kit_buttons_stop_at_the_ends(self):
        app = self.app
        app.set_kit(0)
        app.step_record(-1)
        self.says('first kit')
        app.set_kit(F.KIT_COUNT - 1)
        app.step_record(1)
        self.says('last kit')
        app.mode, app.page_idx['kit'] = 'kit', 0
        app.press_exit()
        self.says('first screen')

    def test_library_play_with_nothing_to_play(self):
        app = self.app
        app.library.lists['inst'].lb.selection_clear(0, 'end')
        app.library.play('inst')
        self.says('Pick a sample')
        with mock.patch.object(GP.A, 'voices', lambda *a: []):
            self.make_inst()
            app.library.fill()
            app.library.lists['inst'].lb.selection_set(0)
            app.library.play('inst')
        self.says('Nothing to play there')

    def test_opening_the_list_page_plays_nothing(self):
        app = self.app
        self.make_inst()
        app.set_inst(0)
        app.focus_area = 'pad'
        with mock.patch.object(app, 'play_block') as play:
            app.mode, app.page_idx['inst'] = 'inst', 4
            app.render_lcd()
            app.update()
            play.assert_not_called()
            self.assertEqual(app.focus_area, 'pad')
            self.make_two_layers()
            app.render_lcd()
            app.update()
            tv = app.page.tree
            tv.selection_set(tv.get_children()[1])
            app.update()
            play.assert_called_once_with()

    def make_two_layers(self):
        o = F.record_offset('instrument', 0) + F.OSC1_BASE + 20
        self.app.bank.buf['instrument'][o] = 64
        self.app.bank.buf['instrument'][o + 8] = 1

    def test_pop_up_buttons(self):
        app = self.app
        trig = app.open_trigger()
        self.assertFalse(any(b.enabled for b in trig.gated))
        trig.load(bytes(1026), 'device')
        self.assertTrue(all(b.enabled for b in trig.gated))
        with mock.patch.object(GD.U, 'find_drives', lambda: []):
            d = GD.UsbExportDialog(app)
        self.assertFalse(d.ok_btn.enabled)
        d.root.set(self.tmp)
        self.assertTrue(d.ok_btn.enabled)
        d.destroy()
        empty = os.path.join(self.tmp, 'empty')
        os.makedirs(empty)
        d = GD.BatchImportDialog(app, empty)
        d.run()
        self.assertIn('Choose a folder', d.status.cget('text'))
        d.destroy()
        self.make_inst(0)
        self.make_inst(1)
        d = GT.CompareWindow(app, 'instrument', 0, 1)
        d.tree.selection_set(())
        d.copy_rows('A', 'B')
        self.assertRegex(d.count.cget('text'), 'Click the rows|No diff')
        os.remove(app.bank.wav_path_for_sample(0))
        self.assertFalse(any(b.enabled for b in GW.WaveEditor(app, 0).btns))

    def test_rename_without_a_change_is_not_an_edit(self):
        app = self.app
        GD.RenameDialog(app, 'kit', [0, 1]).run()
        self.assertFalse(app.bank.dirty)
        self.says('No names changed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
