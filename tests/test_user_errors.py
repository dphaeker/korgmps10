"""
tests/test_user_errors.py — ordinary mistakes and bad luck: the wrong folder,
damaged files, a full or unplugged drive, unusual characters, WAVs the
MPS-10 cannot play, a typo in settings.json. None of them may crash the
editor, lose edits, or pass without a message.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import helpers                      # noqa: E402
import mps10_bank as MBK            # noqa: E402
import mps10_format as F            # noqa: E402
import mps10_import as MI           # noqa: E402
import mps10_mcp as MCP             # noqa: E402
import mps10_settings as S          # noqa: E402
import mps10_usb as U               # noqa: E402

try:
    import tkinter as tk            # noqa: E402
    import mps10_gui as G           # noqa: E402
    import gui.controllers.files as GF  # noqa: E402
    import gui.dialogs as GD        # noqa: E402
except Exception:                   # pragma: no cover - no tkinter here
    G = None


def cut(bank, name, size=3000):
    p = os.path.join(bank, name)
    with open(p, 'rb') as fh:
        data = fh.read(size)
    with open(p, 'wb') as fh:
        fh.write(data)


def float_wav(path):
    body = b'\0' * 800
    with open(path, 'wb') as fh:
        fh.write(b'RIFF' + struct.pack('<I', 36 + len(body)) + b'WAVEfmt ' +
                 struct.pack('<IHHIIHH', 16, 3, 2, 48000, 384000, 8, 32) +
                 b'data' + struct.pack('<I', len(body)) + body)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_err_')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.all = os.path.join(self.tmp, 'MPS_10', 'ALL_DATA2')
        self.dir = helpers.synth_bank(os.path.join(self.all, 'ONE'),
                                      with_wavs=True)

    def bank(self, path=None):
        return MBK.Bank(path or self.dir, backup_on_load=False)

    def read(self, name='user_kit.dat'):
        with open(os.path.join(self.dir, name), 'rb') as fh:
            return fh.read()


class TestFiles(Base):
    def test_finds_the_bank_a_folder_means(self):
        for d in (self.dir, os.path.join(self.dir, 'SAMPLE'), self.all,
                  os.path.join(self.tmp, 'MPS_10'), self.tmp):
            self.assertEqual(MBK.find_banks(d), [self.dir], d)
        helpers.synth_bank(os.path.join(self.all, 'TWO'))
        self.assertEqual(len(MBK.find_banks(self.tmp)), 2)
        empty = os.path.join(self.tmp, 'other')
        os.makedirs(empty)
        self.assertEqual(MBK.find_banks(empty), [])

    def test_damaged_files_are_refused(self):
        cut(self.dir, 'user_sample.dat')
        with self.assertRaisesRegex(MBK.BankError, 'cut short'):
            self.bank()
        shutil.copy(os.path.join(self.dir, 'user_kit.dat'),
                    os.path.join(self.dir, 'user_sample.dat'))
        with self.assertRaisesRegex(MBK.BankError, 'not an MPS-10 file'):
            self.bank()

    def test_failed_write_keeps_the_old_file_and_the_edit(self):
        b = self.bank()
        before = self.read()
        b.buf['kit'][F.record_offset('kit', 0) + 24] = 55
        b.mark_dirty('kit')
        with mock.patch.object(MBK.os, 'replace',
                               side_effect=OSError(28, 'disk full')):
            with self.assertRaises(OSError):
                b.save_all()
        self.assertEqual(self.read(), before)
        self.assertTrue(b.is_dirty('kit'))
        self.assertFalse([n for n in os.listdir(self.dir)
                          if n.endswith('.tmp')])
        b.save_all()
        self.assertNotEqual(self.read(), before)

    def test_saving_does_not_recreate_a_folder_that_is_gone(self):
        b = self.bank()
        b.mark_dirty('kit')
        shutil.rmtree(self.dir)
        with self.assertRaisesRegex(OSError, 'gone'):
            b.save_all()
        self.assertFalse(os.path.exists(self.dir))

    def test_two_quick_saves_keep_both_backups(self):
        b = self.bank()
        first = b.save_kind('kit')[0]
        self.assertNotEqual(first, b.save_kind('kit')[0])

    def test_copy_takes_an_edited_wav_of_the_same_size(self):
        b = self.bank()
        out = os.path.join(self.tmp, 'copy')
        b.save_copy(out)
        wav = os.path.join('SAMPLE', '0000.WAV')
        p = os.path.join(self.dir, wav)
        with open(p, 'r+b') as fh:
            fh.seek(-10, 2)
            fh.write(b'\x11' * 10)
        b.save_copy(out)
        with open(p, 'rb') as a, open(os.path.join(out, wav), 'rb') as c:
            self.assertEqual(a.read(), c.read())

    def test_usb_plan_and_verify_name_the_trouble(self):
        os.remove(os.path.join(self.dir, 'SAMPLE', '0002.WAV'))
        b = self.bank()
        p = U.plan(b, self.tmp, 'NEW')
        self.assertEqual(p['no_wav'], 1)
        self.assertIn('0002', '\n'.join(p['warnings']))
        cut(self.dir, 'user_kit.dat')
        self.assertIn('cut short', '\n'.join(U.verify(self.dir)))

    def test_names_with_any_characters(self):
        self.assertEqual(F.device_text('Dave’s – “kit”'), 'Dave\'s - "kit"')
        self.assertEqual(F.device_text('Ünï ő 鼓'), 'Ünï o ?')
        buf = bytearray(40)
        F.set_field(buf, 0, 'name', '鼓 kit')
        self.assertEqual(F.get_field(buf, 0, 'name'), '? kit')

    def test_wav_problems_in_plain_words(self):
        p = os.path.join(self.tmp, 'f.wav')
        float_wav(p)
        self.assertIn('32-bit float', MI.wav_problem(p))
        with open(p, 'wb') as fh:
            fh.write(b'ID3 not a wav')
        self.assertIn('not a readable WAV', MI.wav_problem(p))
        helpers.make_wav(p, 0)
        self.assertIn('no sound', MI.wav_problem(p))
        helpers.make_wav(p, 10)
        self.assertEqual(MI.wav_problem(p), '')

    def test_bad_wav_or_full_disk_leaves_nothing_behind(self):
        b = self.bank()
        good, bad = (os.path.join(self.tmp, n) for n in ('a.wav', 'b.wav'))
        helpers.make_wav(good, 77)
        float_wav(bad)
        n = len(os.listdir(os.path.join(self.dir, 'SAMPLE')))
        with self.assertRaises(MI.BadWav):
            MI.apply_plan(b, MI.InstPlan('X', [good, bad]))

        def half(src, dst):
            with open(dst, 'wb') as fh:
                fh.write(b'RIFF')
            raise OSError(28, 'disk full')
        with mock.patch.object(MI.shutil, 'copyfile', half):
            with self.assertRaises(OSError):
                MI.add_sample(b, good)
        self.assertEqual(len(os.listdir(os.path.join(self.dir, 'SAMPLE'))),
                         n)
        self.assertFalse(b.dirty)

    def test_mcp_rejects_numbers_past_the_last_slot(self):
        with self.assertRaises(ValueError):
            MCP.t_set({'bank': self.dir, 'kind': 'kit', 'i': 0,
                       'v': {'pad0_inst': 'U2000'}})


class TestSettings(Base):
    def setUp(self):
        Base.setUp(self)
        self.path = os.path.join(self.tmp, 'settings.json')
        for name, v in (('SETTINGS_PATH', self.path), ('_cache', None),
                        ('problem', '')):
            p = mock.patch.object(S, name, v)
            p.start()
            self.addCleanup(p.stop)

    def write(self, text):
        with open(self.path, 'w') as fh:
            fh.write(text)

    def test_a_typo_is_reported_and_the_file_kept(self):
        text = '{"korgmps10_dir": "C:\\Users\\me"}'
        self.write(text)
        self.assertEqual(S.korgmps10_dir(), '')
        self.assertIn('settings.json', S.problem)
        S.save({'volume': 60})
        with open(self.path + '.bad') as fh:
            self.assertEqual(fh.read(), text)
        with open(self.path) as fh:
            self.assertEqual(json.load(fh), {'volume': 60})

    def test_wrong_types_and_home_folder(self):
        self.write('{"korgmps10_dir": "~/Korg", "sample_subdir": 5}')
        self.assertEqual(S.korgmps10_dir(), os.path.expanduser('~/Korg'))
        self.assertEqual(S.sample_subdir(), 'SAMPLE')


class TestCommandLine(Base):
    def run_tool(self, *args):
        r = subprocess.run([sys.executable, os.path.join(
            ROOT, 'utilities', args[0])] + list(args[1:]),
            capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_messages_instead_of_tracebacks(self):
        cut(self.dir, 'user_kit.dat')
        for args, want in (
                (('mps10_checksum.py', 'check', '/nope'), 'no such file'),
                (('mps10_checksum.py', 'fix', self.dir), 'cut short'),
                (('mps10_report.py', '/nope'), 'No such folder'),
                (('mps10_trigger.py', 'show', '/nope'), 'Error:'),
                (('mps10_usb.py', 'verify', '/nope'), 'no such folder')):
            code, out = self.run_tool(*args)
            self.assertNotEqual(code, 0, args)
            self.assertIn(want, out)
            self.assertNotIn('Traceback', out)


class TestEditor(Base):
    def setUp(self):
        if G is None:
            self.skipTest('tkinter unavailable')
        Base.setUp(self)
        self.boxes = []
        self.answer = True
        for n in ('showinfo', 'showwarning', 'showerror'):
            self.patch(GF.messagebox, n, lambda t, m='', **k:
                       self.boxes.append(m))
        for n in ('askyesno', 'askokcancel'):
            self.patch(GF.messagebox, n, lambda t, m='', **k:
                       (self.boxes.append(m), self.answer)[1])
        self.patch(S, 'save', lambda u: True)
        self.app = self.start(self.dir)

    def patch(self, obj, name, new):
        p = mock.patch.object(obj, name, new)
        p.start()
        self.addCleanup(p.stop)

    def start(self, path):
        try:
            app = G.App(bank_path=path)
        except tk.TclError as e:
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.addCleanup(self.close, app)
        app.update()
        return app

    @staticmethod
    def close(app):
        try:
            app.destroy()
        except tk.TclError:
            pass

    def said(self, text):
        self.assertIn(text, '\n'.join(self.boxes))

    def test_a_wrong_folder_keeps_the_open_bank(self):
        app, bank = self.app, self.app.bank
        other = os.path.join(self.tmp, 'other')
        os.makedirs(other)
        self.assertFalse(app.load_bank(other))
        self.said('not an MPS-10 bank')
        two = helpers.synth_bank(os.path.join(self.all, 'TWO'))
        self.assertFalse(app.load_bank(self.all))
        self.said('There are 2 banks')
        os.remove(os.path.join(two, 'user_sample.dat'))
        self.assertFalse(app.load_bank(two))
        self.said('user_sample.dat is missing')
        self.assertIs(app.bank, bank)

    def test_menus_without_a_bank_say_what_to_do(self):
        app = self.start(os.path.join(self.tmp, 'nowhere'))
        app.after_idle(lambda: None)
        app._ask_for_bank()
        self.assertIn('nowhere', app.status_var.get())
        for fn in (app.save, app.save_copy, app.save_to_usb, app.import_wav,
                   app.new_instrument, app.import_folder, app.import_preset,
                   app.new_inst_from_wavs, app.backup_now):
            app.status_var.set('')
            fn()
            self.assertIn('Open a bank first', app.status_var.get())

    def test_a_failed_save_is_shown_and_can_be_repeated(self):
        app = self.app
        app.bank.buf['kit'][F.record_offset('kit', 0) + 24] = 55
        app.bank.mark_dirty('kit')
        with mock.patch.object(app.bank, 'save_all',
                               side_effect=OSError('drive gone')):
            app.save()
        self.said('drive gone')
        self.assertTrue(app.bank.dirty)
        app.save()
        self.assertFalse(app.bank.dirty)

    def test_saving_includes_the_value_being_typed(self):
        app = self.app
        app.deiconify()
        app.goto_page(1)
        pl = app.page.plist
        pl.select(1)
        app.focus_force()
        pl.enter()
        app.update()
        pl._edit.focus_force()
        app.update()
        pl._edit.delete(0, 'end')
        pl._edit.insert(0, '42')
        app.save()
        self.assertEqual(self.read()[F.record_offset('kit', 0) + 24], 42)

    def test_nonsense_values_leave_the_field_alone(self):
        app = self.app
        app.goto_page(1)
        pl = app.page.plist
        old = app.bank.buf['kit'][F.record_offset('kit', 0) + 24]
        for text in ('abc', 'inf', 'nan', ''):
            pl.select(1)
            pl.enter()
            pl._edit.delete(0, 'end')
            pl._edit.insert(0, text)
            pl._commit(True)
            app.update()
            self.assertFalse(pl._edit.winfo_exists())
            self.assertIn('not a value', app.status_var.get())
        self.assertEqual(
            app.bank.buf['kit'][F.record_offset('kit', 0) + 24], old)

    def test_quitting_without_saving_leaves_no_stray_wavs(self):
        src = os.path.join(self.tmp, 'new.wav')
        helpers.make_wav(src, 555)
        _i, dest, _f = self.app.bank.import_wav(src)
        self.app.commit('Import')
        self.assertTrue(os.path.exists(dest))
        self.app._on_close()
        self.assertFalse(os.path.exists(dest))

    def test_saved_imports_survive_quitting(self):
        src = os.path.join(self.tmp, 'new.wav')
        helpers.make_wav(src, 555)
        _i, dest, _f = self.app.bank.import_wav(src)
        self.app.bank.save_kind('sample')       # what a crop does
        self.app._on_close()
        self.assertTrue(os.path.exists(dest))

    def test_copies_do_not_cross_into_another_bank(self):
        app = self.app
        app.clip = {'kind': 'inst', 'idx': 1, 'label': 'INST'}
        app.load_bank(helpers.synth_bank(os.path.join(self.all, 'TWO')))
        self.assertIsNone(app.clip)

    def test_a_kit_pastes_after_clicking_anywhere(self):
        app, ks = self.app, F.record_offset('kit', 3)
        app.v_lib.set(True)             # hidden on a small screen
        app.toggle_panel('library')
        app.render_lcd()
        app.focus_area = 'lib:kit'
        app.library.lists['kit'].show(0)
        app.copy()
        for area in ('pad', 'blocks', 'lib:inst', 'lib:kit'):
            app.kit_idx = 3
            app.library.lists['kit'].show(3)
            app.bank.buf['kit'][ks:ks + 24] = bytes(24)
            app.focus_area = area
            app.paste()
            self.assertEqual(F.read_name(app.bank.buf['kit'], 'kit', 3),
                             'USER KIT', area)

    def test_sample_windows_close_when_samples_are_renumbered(self):
        app = self.app
        win = G.WaveEditor(app, 1)
        app.clip = {'kind': 'sample', 'idx': 1, 'label': 'sample'}
        app.delete_item('sample', 0, ask=False)
        self.assertFalse(win.winfo_exists())
        self.assertIsNone(app.clip)

    def test_save_copy_goes_to_a_safe_place(self):
        app = self.app
        docs = os.path.join(self.tmp, 'Documents')
        os.makedirs(docs)
        self.assertEqual(app._copy_dest(docs), docs)
        with open(os.path.join(docs, 'letter.txt'), 'w') as fh:
            fh.write('hi')
        self.assertEqual(app._copy_dest(docs),
                         os.path.join(docs, 'ONE copy'))
        self.assertIsNone(app._copy_dest(os.path.join(self.dir, 'SAMPLE')))
        two = helpers.synth_bank(os.path.join(self.all, 'TWO'))
        self.answer = False
        self.assertIsNone(app._copy_dest(two))
        self.answer = True
        self.assertEqual(app._copy_dest(two), two)

    def test_one_bad_wav_does_not_stop_a_folder_import(self):
        for name in ('KICK', 'SNARE'):
            os.makedirs(os.path.join(self.tmp, 'lib', name))
        helpers.make_wav(os.path.join(self.tmp, 'lib', 'SNARE', 's.wav'),
                         900)
        float_wav(os.path.join(self.tmp, 'lib', 'KICK', 'k.wav'))
        dlg = GD.BatchImportDialog(self.app, os.path.join(self.tmp, 'lib'))
        dlg.balance.set(False)
        dlg.run()
        self.said('Skipped KICK')
        self.said('Imported 1 INSTs')

    def test_unplugged_mid_action(self):
        app = self.app

        def dead(*a):
            raise RuntimeError('port closed')
        self.assertFalse(app._midi_try(dead))
        self.assertIn('USB cable', app.status_var.get())

    def test_unexpected_errors_reach_the_status_bar(self):
        with mock.patch('sys.stderr'):
            try:
                raise KeyError('boom')
            except KeyError:
                self.app.report_callback_exception(*sys.exc_info())
        self.assertIn('boom', self.app.status_var.get())


if __name__ == '__main__':
    unittest.main(verbosity=2)
