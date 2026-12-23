#!/usr/bin/env python3
"""mps10_mcp.py — a tiny MCP server (stdio) for MPS-10 user banks.

No dependencies: plain JSON-RPC over stdin/stdout, standard library only.
Built to cost few tokens: six tools with one-line schemas, plain-text
replies, one line per item, and only non-default values unless asked.

Tools (indices are 0-based slots, as in mps10_report):
  ls     kit|inst|sample [q]        -> "i name" lines
  get    kind i [k] [all]           -> key=value (changed from default)
  set    kind i v{key:value}        -> saves at once (.bak backup kept)
  uses   kind [i]                   -> who uses it; no i = unused list
  check  [fix]                      -> checksum / import problems
  banks                             -> bank folders under ALL_DATA2
Every tool takes an optional `bank`: a folder path or a bank name under
ALL_DATA2; empty = default_bank from settings.json.

Claude Code:  claude mcp add mps10 -- python3 /path/to/utilities/mps10_mcp.py
"""
import json
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import mps10_format as F            # noqa: E402
import mps10_fields as FD           # noqa: E402
import mps10_settings as S          # noqa: E402
import mps10_checksum as CK         # noqa: E402
from mps10_bank import Bank         # noqa: E402
from mps10_usage import Usage       # noqa: E402

KINDS = {'kit': 'kit', 'inst': 'instrument', 'instrument': 'instrument',
         'sample': 'sample'}
DEFAULT_NAMES = {'kit': 'Init Kit'}


# ------------------------------------------------------------- helpers
def _all_data2():
    d = S.default_bank()
    return os.path.dirname(d) if d else ''


def bank_path(name):
    if name and os.path.isdir(os.path.expanduser(name)):
        return os.path.expanduser(name)
    if name:
        p = os.path.join(_all_data2(), name)
        if os.path.isdir(p):
            return p
        raise ValueError('no bank %r' % name)
    p = S.default_bank()
    if not p or not os.path.isdir(p):
        raise ValueError('no default bank; pass bank= or set settings.json')
    return p


def load(a):
    return Bank(bank_path(a.get('bank')), backup_on_load=False)


def kind_of(a):
    k = KINDS.get(str(a.get('kind', '')).lower())
    if not k:
        raise ValueError('kind: kit|inst|sample')
    return k


def name(b, kind, i):
    return F.read_name(b.buf[kind], kind, i)


def check_slot(b, kind, i):
    if b.buf.get(kind) is None:
        raise ValueError('bank has no %s file' % kind)
    if not 0 <= i < F.RECORD_COUNT[kind]:
        raise ValueError('i out of range 0-%d' % (F.RECORD_COUNT[kind] - 1))


def show(b, kind, f, v):
    """Value as text; INST and sample numbers get their names."""
    if kind == 'kit' and f.key.endswith('_inst'):
        if F.INST_USER_BASE <= v <= F.INST_USER_END:
            return 'U%d %s' % (v - F.INST_USER_BASE, b.inst_label(v))
        return b.inst_label(v)
    if kind == 'instrument' and re.match(r'osc\d_s\d$', f.key) and \
            v >= F.SAMPLE_USER_BASE:
        si = v - F.SAMPLE_USER_BASE
        return 'S%d %s' % (si, name(b, 'sample', si))
    return f.fmt(v)


def parse(kind, f, v):
    t = str(v).strip()
    m = re.match(r'([US])(\d+)$', t, re.I)
    if m and f.kind == 'u16':      # U3 = user INST 3, S12 = user sample 12
        base = F.INST_USER_BASE if m.group(1).upper() == 'U' \
            else F.SAMPLE_USER_BASE
        n = int(m.group(2))
        last = F.INST_COUNT if base == F.INST_USER_BASE else F.SAMPLE_COUNT
        if n >= last:
            raise ValueError('%s: 0-%d' % (m.group(1).upper(), last - 1))
        return base + n
    return f.parse(t)


# --------------------------------------------------------------- tools
def t_banks(a):
    d = _all_data2()
    if not os.path.isdir(d):
        return 'no ALL_DATA2 folder (set korgmps10_dir in settings.json)'
    return '\n'.join(n for n in sorted(os.listdir(d))
                     if os.path.isdir(os.path.join(d, n)) and
                     not n.startswith('.')) or '(none)'


def t_ls(a):
    b, kind = load(a), kind_of(a)
    q = str(a.get('q', '')).lower()
    out = []
    for i in b.valid_indices(kind):
        n = name(b, kind, i)
        if q and q not in n.lower():
            continue
        if not q and n == DEFAULT_NAMES.get(kind):
            continue
        out.append('%d %s' % (i, n))
    return '\n'.join(out) or '(none)'


def t_get(a):
    b, kind = load(a), kind_of(a)
    i = int(a['i'])
    check_slot(b, kind, i)
    buf, o = b.buf[kind], F.record_offset(kind, i)
    dflt = FD.default_record(kind, i)
    pre = str(a.get('k', '')).lower()
    out = []
    for f in FD.ALL_FIELDS[kind]:
        if pre and not f.key.startswith(pre):
            continue
        v = f.get(buf, o)
        keep = a.get('all') or pre or f.key == 'name' or \
            f.key.endswith('_inst') or v != f.get(dflt, 0)
        if keep:
            out.append('%s=%s' % (f.key, show(b, kind, f, v)))
    return '\n'.join(out) or '(no match)'


def t_set(a):
    b, kind = load(a), kind_of(a)
    i = int(a['i'])
    check_slot(b, kind, i)
    if not F.is_valid(b.buf[kind], kind, i):
        raise ValueError('%s %d is empty' % (kind, i))
    fields = {f.key: f for f in FD.ALL_FIELDS[kind]}
    vals = a.get('v') or {}
    bad = [k for k in vals if k not in fields]
    if bad:
        raise ValueError('unknown key %s (see get all=true)' % ','.join(bad))
    o, out = F.record_offset(kind, i), []
    for k, v in vals.items():
        f = fields[k]
        if kind == 'sample' and k == 'end':
            raise ValueError('end is tied to the WAV length')
        old = f.get(b.buf[kind], o)
        f.set(b.buf[kind], o, parse(kind, f, v))
        new = f.get(b.buf[kind], o)
        if new != old:
            out.append('%s=%s' % (k, show(b, kind, f, new)))
    if not out:
        return 'no change'
    b.mark_dirty(kind)
    b.save_all()
    return 'saved ' + ' '.join(out)


def t_uses(a):
    b, kind = load(a), kind_of(a)
    u = Usage(b)
    pads = [p[1] for p in F.PADNUM]
    if 'i' not in a or a['i'] is None:
        if kind == 'sample':
            ids = u.unused_samples()
        elif kind == 'instrument':
            ids = u.unused_insts(b)
        else:
            raise ValueError('unused list: inst|sample')
        return 'unused: ' + (' '.join(map(str, ids)) or 'none')
    i = int(a['i'])
    out = []
    if kind == 'sample':
        for ii, osc, layer, blk in u.sample_users.get(i, []):
            out.append('inst %d %s osc%d L%d %s' % (
                ii, name(b, 'instrument', ii), osc, layer, blk))
        for k, p, _ii in u.kits_for_sample(i):
            out.append('kit %d %s pad %s' % (k, name(b, 'kit', k), pads[p]))
    elif kind == 'instrument':
        for k, p in u.inst_users.get(F.INST_USER_BASE + i, []):
            out.append('kit %d %s pad %s' % (k, name(b, 'kit', k), pads[p]))
    else:
        raise ValueError('uses: inst|sample')
    return '\n'.join(sorted(set(out))) or 'unused'


def t_check(a):
    path = bank_path(a.get('bank'))
    import mps10_usb as U
    fixed = [os.path.basename(p) for p in CK.find_dat_files([path])
             if a.get('fix') and CK.fix_file(p)]
    out = U.verify(path) + (['fixed ' + ' '.join(fixed)] if fixed else [])
    return '\n'.join(out) or 'ok'


BANK = {'bank': {'type': 'string'}}
KIND = {'kind': {'type': 'string', 'enum': ['kit', 'inst', 'sample']}}
I = {'i': {'type': 'integer'}}


def _schema(props, req=()):
    s = {'type': 'object', 'properties': dict(BANK, **props)}
    if req:
        s['required'] = list(req)
    return s


TOOLS = {
    'banks': (t_banks, 'List bank names.', _schema({})),
    'ls': (t_ls, 'List records as "i name". q filters names.',
           _schema(dict(KIND, q={'type': 'string'}), ['kind'])),
    'get': (t_get, 'Record fields as key=value; only non-default unless '
            'all. k = key prefix (pad0_..pad9_ = PAD 1-10, pad10_..13_ = '
            'TRG A-D, pad14_ = Pedal; osc1_).',
            _schema(dict(KIND, **dict(I, k={'type': 'string'},
                                      all={'type': 'boolean'})),
                    ['kind', 'i'])),
    'set': (t_set, 'Set fields and save. v={key:value}; U3=user INST 3, '
            'S5=user sample 5.',
            _schema(dict(KIND, **dict(I, v={'type': 'object'})),
                    ['kind', 'i', 'v'])),
    'uses': (t_uses, 'Who uses an inst/sample; no i = unused list.',
             _schema(dict(KIND, **I), ['kind'])),
    'check': (t_check, 'Problems that break device import; fix=true '
              'rewrites bad checksums.',
              _schema({'fix': {'type': 'boolean'}})),
}


# ---------------------------------------------------------- JSON-RPC
def handle(msg):
    m, mid = msg.get('method'), msg.get('id')
    if mid is None:                         # notification
        return None
    p = msg.get('params') or {}
    if m == 'initialize':
        return {'protocolVersion': p.get('protocolVersion', '2025-06-18'),
                'capabilities': {'tools': {}},
                'serverInfo': {'name': 'mps10', 'version': '1'}}
    if m == 'ping':
        return {}
    if m == 'tools/list':
        return {'tools': [{'name': n, 'description': d, 'inputSchema': s}
                          for n, (_f, d, s) in TOOLS.items()]}
    if m == 'tools/call':
        t = TOOLS.get(p.get('name'))
        if not t:
            raise LookupError('tool %s' % p.get('name'))
        try:
            text, err = t[0](p.get('arguments') or {}), False
        except Exception as e:              # tool errors go to the model
            text, err = 'error: %s' % (e or type(e).__name__), True
        return {'content': [{'type': 'text', 'text': text}], 'isError': err}
    raise LookupError(m)


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        try:
            res = handle(msg)
            if res is None:
                continue
            out = {'jsonrpc': '2.0', 'id': msg['id'], 'result': res}
        except LookupError as e:
            out = {'jsonrpc': '2.0', 'id': msg.get('id'),
                   'error': {'code': -32601, 'message': 'unknown %s' % e}}
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            out = {'jsonrpc': '2.0', 'id': msg.get('id'),
                   'error': {'code': -32603, 'message': str(e)}}
        sys.stdout.write(json.dumps(out, separators=(',', ':')) + '\n')
        sys.stdout.flush()


if __name__ == '__main__':
    main()
