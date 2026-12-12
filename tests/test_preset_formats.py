"""
tests/test_preset_formats.py — Logic .exs / .patch, Kontakt .nki and
Battery .nbkt readers (mps10_preset_more.py) and the read_preset dispatcher.
Files are built with the module's small test writers.
"""
import os
import plistlib
import shutil
import struct
import sys
import tempfile
import unittest
import unittest.mock as mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_preset as PR           # noqa: E402
import mps10_preset_more as PM      # noqa: E402
import helpers                      # noqa: E402

try:
    import tkinter                  # noqa: F401,E402
    import mps10_gui as G           # noqa: E402
    _TK = True
except Exception:                   # pragma: no cover
    G = None
    _TK = False

KIT = [dict(wav='PK_KICK_V1.wav', key=36, lo=1, hi=63),
       dict(wav='PK_KICK_V2.wav', key=36, lo=64, hi=127),
       dict(wav='PK_HAT_CLOSED.wav', key=42, group=1),
       dict(wav='PK_HAT_OPEN.wav', key=46, group=1),
       dict(wav='PK_SNARE.wav', key=38)]


def _wav(path):
    import wave
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b'\0\0' * 480)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='mps10_pf_')
        self.pack = os.path.join(self.tmp, 'pack')
        for z in KIT:
            _wav(os.path.join(self.pack, 'SAMPLES', z['wav']))
        self.pdir = os.path.join(self.pack, '_PRESETS')
        os.makedirs(self.pdir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, data):
        p = os.path.join(self.pdir, name)
        with open(p, 'wb') as fh:
            fh.write(data)
        return p

    def check_kit(self, pads, choke=True):
        by = {p.note: p for p in pads}
        self.assertEqual(sorted(by), [36, 38, 42, 46])
        self.assertEqual([(os.path.basename(f), lo, hi)
                          for f, lo, hi in by[36].zones],
                         [('PK_KICK_V1.wav', 1, 63),
                          ('PK_KICK_V2.wav', 64, 127)])
        self.assertTrue(all(p.missing == 0 for p in pads))
        if choke:
            self.assertEqual(by[42].choke, 1)
            self.assertEqual(by[46].choke, 1)
            self.assertEqual(by[36].choke, 0)
        return by


class TestReaders(Case):
    def test_exs(self):
        p = self.write('kit.exs', PM._make_exs(
            KIT, groups=(('MAIN', 0), ('HATS', 1))))
        by = self.check_kit(PR.read_preset(p))
        self.assertEqual(by[46].name, 'HAT OPEN')       # pack prefix dropped
        self.assertEqual(by[36].name, 'KICK V')

    def test_nki_and_nbkt(self):
        data = PM._make_hsin(PM._make_ni_payload(
            KIT, groups=(('Main', 1.0, 0), ('Hats', 1.0, 3))))
        self.check_kit(PR.read_preset(self.write('kit.nki', data)))
        by = self.check_kit(PR.read_preset(self.write('kit.nbkt', data)))
        self.assertEqual(by[42].name, 'Hats')           # Battery: cell name

    def test_patch_folder(self):
        bundle = os.path.join(self.pdir, 'Kit.patch')
        os.makedirs(bundle)
        chans = []
        for i, z in enumerate(KIT[2:]):
            cst = 'pad%d.cst' % i
            with open(os.path.join(bundle, cst), 'wb') as fh:
                fh.write(b'\x07' * 40 + PM._make_exs([dict(z, group=0)]))
            chans.append({'Channel_metaPluginNoteNr': z['key'],
                          'Channel_metaPluginNoteNrOutput': z['key'],
                          'Channel_name': 'Pad %d' % i, 'Filename': cst})
        chans.append({'Channel_name': 'Kit', 'Filename': 'none.cst'})
        with open(os.path.join(bundle, 'data.plist'), 'wb') as fh:
            plistlib.dump({'channels': chans}, fh)
        inner = os.path.join(bundle, 'data.plist')
        self.assertEqual(PR.preset_path(inner), bundle)
        pads = PR.read_preset(inner)
        self.assertEqual([p.note for p in pads], [38, 42, 46])
        self.assertTrue(all(p.zones[0][1:] == (1, 127) for p in pads))
        self.assertIn(bundle, PR.find_presets(self.pack))

    def test_find_presets_lists_every_format(self):
        for n in ('a.exs', 'b.nki', 'c.nbkt', 'd.tci', 'e.txt'):
            self.write(n, b'x')
        got = {os.path.basename(p) for p in PR.find_presets(self.pack)}
        self.assertEqual(got, {'a.exs', 'b.nki', 'c.nbkt'})

    def test_unreadable(self):
        with self.assertRaises(ValueError) as e:
            PR.read_preset(self.write('x.tci', b'TRIGGER COMPRESSED'))
        self.assertIn('Trigger', str(e.exception))
        for n, data in (('x.exs', b'\0' * 200), ('x.nki', b'\0' * 200),
                        ('x.nbkt', struct.pack('<QI4s', 0, 1, b'hsin')),
                        ('x.foo', b'')):
            with self.assertRaises(ValueError):
                PR.read_preset(self.write(n, data))

    def test_plans_accept_results(self):
        p = self.write('kit.exs', PM._make_exs(
            KIT, groups=(('MAIN', 0), ('HATS', 1))))
        pads = PR.read_preset(p)
        self.assertEqual(len(PR.plans(pads, False)), len(pads))


@unittest.skipUnless(_TK, 'needs tkinter')
class TestGuiImport(Case):
    def setUp(self):
        super().setUp()
        self.dir = helpers.synth_bank(os.path.join(self.tmp, 'bank'),
                                      with_wavs=True)
        patch = mock.patch.object(G.App, 'save_prefs', lambda a, u: None)
        patch.start()
        self.addCleanup(patch.stop)
        try:
            self.app = G.App(bank_path=self.dir)
        except Exception as e:
            self.skipTest('cannot open a Tk window here: %s' % e)
        self.app.update()

    def tearDown(self):
        self.app.destroy()
        super().tearDown()

    def test_import_nki(self):
        p = self.write('kit.nki', PM._make_hsin(PM._make_ni_payload(
            KIT, groups=(('Main', 1.0, 0), ('Hats', 1.0, 3)))))
        dlg = self.app.import_preset(p)
        self.app.update()
        self.assertEqual(len(dlg.rows), 4)
        dlg.destroy()

    def test_tci_warns(self):
        p = self.write('kit.tci', b'TRIGGER')
        with mock.patch.object(G.messagebox, 'showerror') as err:
            self.assertIsNone(self.app.import_preset(p))
        self.assertIn('Trigger', err.call_args[0][1])


if __name__ == '__main__':
    unittest.main()
