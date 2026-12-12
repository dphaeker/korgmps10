"""
tests/test_mcp.py — the stdio MCP server (utilities/mps10_mcp.py), driven
over a real pipe the way Claude Desktop / Claude Code drive it.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, 'utilities'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mps10_format as F            # noqa: E402
import helpers                      # noqa: E402

SERVER = os.path.join(ROOT, 'utilities', 'mps10_mcp.py')


class MCPServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bank = helpers.synth_bank(os.path.join(self.tmp, 'B'),
                                       with_wavs=True)
        self.p = subprocess.Popen([sys.executable, SERVER],
                                  stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        self.n = 0
        r = self.rpc('initialize', {'protocolVersion': '2025-06-18',
                                    'capabilities': {},
                                    'clientInfo': {'name': 't',
                                                   'version': '0'}})
        self.assertEqual(r['result']['serverInfo']['name'], 'mps10')
        self.p.stdin.write(json.dumps(
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'}) + '\n')

    def tearDown(self):
        self.p.stdin.close()
        self.p.wait(5)
        self.p.stdout.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rpc(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': self.n,
                                       'method': method,
                                       'params': params or {}}) + '\n')
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def call(self, name, **args):
        args.setdefault('bank', self.bank)
        r = self.rpc('tools/call', {'name': name, 'arguments': args})
        return r['result']['content'][0]['text'], r['result']['isError']

    def test_list_is_small(self):
        tools = self.rpc('tools/list')['result']['tools']
        self.assertEqual({t['name'] for t in tools},
                         {'banks', 'ls', 'get', 'set', 'uses', 'check'})
        self.assertLess(len(json.dumps(tools)), 2500)

    def test_ls_get_set(self):
        self.assertEqual(self.call('ls', kind='sample')[0],
                         '0 KICK1\n1 SNARE\n2 HAT')
        self.assertEqual(self.call('ls', kind='inst', q='pad')[0],
                         '1 PAD INST')
        text, err = self.call('set', kind='inst', i=0,
                              v={'name': 'NEW', 'level': 80})
        self.assertFalse(err)
        self.assertIn('name=NEW', text)
        self.assertIn('level=80', self.call('get', kind='inst', i=0)[0])
        data = open(os.path.join(self.bank, 'user_instrument.dat'),
                    'rb').read()
        self.assertTrue(F.verify_checksum(data))
        self.assertEqual(F.read_name(data, 'instrument', 0), 'NEW')
        # block sample by S<n>, shown with its name
        self.call('set', kind='inst', i=0, v={'osc1_s0': 'S1'})
        self.assertIn('osc1_s0=S1 SNARE',
                      self.call('get', kind='inst', i=0, k='osc1_s0')[0])

    def test_kit_pad_by_user_inst(self):
        self.call('set', kind='kit', i=0, v={'pad0_inst': 'U1'})
        self.assertIn('pad0_inst=U1 PAD INST',
                      self.call('get', kind='kit', i=0, k='pad0_')[0])
        self.assertIn('kit 0 USER KIT pad',
                      self.call('uses', kind='inst', i=1)[0])

    def test_errors_are_short(self):
        text, err = self.call('set', kind='inst', i=0, v={'nope': 1})
        self.assertTrue(err)
        self.assertIn('unknown key nope', text)
        self.assertTrue(self.call('get', kind='inst', i=9999)[1])
        self.assertTrue(self.call('ls', kind='x')[1])

    def test_check_and_fix(self):
        self.assertIn('LOOPER/TRACK', self.call('check')[0])
        p = os.path.join(self.bank, 'user_kit.dat')
        data = bytearray(open(p, 'rb').read())
        data[F.HEADER_SIZE + 30] ^= 1                # break the checksum
        open(p, 'wb').write(data)
        self.assertIn('user_kit.dat: wrong checksum', self.call('check')[0])
        text, _ = self.call('check', fix=True)
        self.assertIn('fixed user_kit.dat', text)
        self.assertNotIn('wrong checksum', text)


if __name__ == '__main__':
    unittest.main()
