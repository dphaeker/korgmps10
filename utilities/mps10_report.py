#!/usr/bin/env python3
"""Turn an MPS-10 "All User Data" bank into a readable text report.

    python3 mps10_report.py <bank>                 summary + links + checks
    python3 mps10_report.py <bank> --full          ...plus every field
    python3 mps10_report.py diff <bankA> <bankB>   field-level differences

<bank> is an ALL_DATA2/<Name> folder. The report shows what links to what:

    KIT pad  ->  INST number  ->  OSC blocks  ->  SAMPLE number  ->  SAMPLE/NNNN.WAV

and lists everything that looks inconsistent (dangling links, missing WAVs,
gaps, odd field combinations) under CHECKS. Standard library only.
"""
import os
import struct
import sys
import wave

import mps10_format as F

FILES = {
    'sample': 'user_sample.dat',
    'instrument': 'user_instrument.dat',
    'kit': 'user_kit.dat',
    'instcategory': 'user_instcategory.dat',
    'samplecategory': 'user_samplecategory.dat',
}
FORM = {'sample': 'sample', 'instrument': 'instrument', 'kit': 'kit',
        'instcategory': 'category', 'samplecategory': 'category'}
PAD_NAMES = ['PAD%d' % (i + 1) for i in range(10)] + \
            ['TRG%s' % c for c in 'ABCD'] + ['PEDAL']
INIT_KIT = 'Init Kit'


# ---------------------------------------------------------------- loading
def wav_frames(path):
    """(frames, rate, bits, channels) of a WAV, or None if unreadable.
    Walks the chunks itself so WAVE_FORMAT_EXTENSIBLE-sized fmt chunks and
    trailing metadata chunks don't trip the stdlib reader."""
    try:
        with open(path, 'rb') as fh:
            b = fh.read()
    except OSError:
        return None
    if b[:4] != b'RIFF' or b[8:12] != b'WAVE':
        return None
    o, fmt, data = 12, None, None
    while o + 8 <= len(b):
        cid = b[o:o + 4]
        sz = struct.unpack_from('<I', b, o + 4)[0]
        if cid == b'fmt ':
            fmt = struct.unpack_from('<HHIIHH', b, o + 8)
        elif cid == b'data':
            data = sz
        o += 8 + sz + (sz & 1)
    if not fmt or data is None or not fmt[4]:
        return None
    return data // fmt[4], fmt[2], fmt[5], fmt[1]


class BankData:
    def __init__(self, path):
        self.path = path
        self.buf = {}
        for k, fn in FILES.items():
            p = os.path.join(path, fn)
            self.buf[k] = bytearray(open(p, 'rb').read()) \
                if os.path.exists(p) else None
        sd = os.path.join(path, 'SAMPLE')
        self.wavs = {}
        if os.path.isdir(sd):
            for fn in os.listdir(sd):
                stem, ext = os.path.splitext(fn)
                if ext.upper() == '.WAV' and stem.isdigit() and \
                        not fn.startswith('.'):
                    self.wavs[int(stem)] = os.path.join(sd, fn)
        self.other_sample_files = sorted(
            fn for fn in (os.listdir(sd) if os.path.isdir(sd) else [])
            if not (fn.upper().endswith('.WAV') and fn[:-4].isdigit()))

    def valid(self, kind):
        b = self.buf.get(kind)
        if b is None:
            return []
        form = FORM[kind]
        return [i for i in range(F.RECORD_COUNT[form])
                if F.record_offset(form, i + 1) <= len(b)
                and F.is_valid(b, form, i)]

    def rec(self, kind, i):
        return F.record_offset(FORM[kind], i)

    def name(self, kind, i):
        return F.read_name(self.buf[kind], FORM[kind], i)


def cat_label(bank, kind, byte):
    """'U001 My Cat' for a category byte of a sample (kind='samplecategory')
    or INST (kind='instcategory')."""
    if byte < 0x80:
        return 'P%03d' % byte
    i = byte - 0x80
    b = bank.buf.get(kind)
    if b is None:
        return 'U%03d' % i
    if not F.is_valid(b, 'category', i):
        return 'U%03d (INVALID category)' % i
    return 'U%03d %s' % (i, F.read_name(b, 'category', i))


def sample_label(bank, num):
    if num == 0:
        return '-'
    if F.SAMPLE_USER_BASE <= num <= F.SAMPLE_USER_END:
        i = num - F.SAMPLE_USER_BASE
        b = bank.buf.get('sample')
        if b is not None and F.is_valid(b, 'sample', i):
            return 'S%04d %s' % (i, F.read_name(b, 'sample', i))
        return 'S%04d (EMPTY user sample)' % i
    return 'preset sample #%d' % num


def inst_label(bank, num):
    if num == 0:
        return '-- OFF --'
    if F.INST_USER_BASE <= num <= F.INST_USER_END:
        i = num - F.INST_USER_BASE
        b = bank.buf.get('instrument')
        if b is not None and F.is_valid(b, 'instrument', i):
            return 'I%04d %s' % (i, F.read_name(b, 'instrument', i))
        return 'I%04d (EMPTY user INST)' % i
    if F.INST_EXP_BASE <= num <= F.INST_EXP_END:
        return 'expansion INST #%d' % (num - F.INST_EXP_BASE)
    return 'preset INST #%d' % num


def used_blocks(bank, i):
    """[(osc, layer, rr_col, block_letter, sample_number)] actually used by
    INST i (layers with Velocity Bottom > 0; OSC2 only when it is On)."""
    b = bank.buf['instrument']
    o = bank.rec('instrument', i)
    out = []
    oscs = [(1, F.OSC1_BASE)]
    if b[o + 27]:
        oscs.append((2, F.OSC2_BASE))
    for osc, base in oscs:
        for row in F.osc_block_layout(b, o, base):
            if not row['velocity_bottom']:
                continue
            for col, letter, _bi, sn in row['cells']:
                out.append((osc, row['layer'], col, letter, sn))
    return out


# ---------------------------------------------------------------- report
def report(path, full=False):
    bank = BankData(path)
    L = []
    w = L.append
    checks = []

    def chk(msg):
        checks.append(msg)

    w('MPS-10 bank report: %s' % os.path.abspath(path))
    w('=' * 78)

    # headers / checksums
    w('\nFILES')
    for k, fn in FILES.items():
        b = bank.buf[k]
        if b is None:
            w('  %-24s MISSING' % fn)
            chk('%s is missing' % fn)
            continue
        ok = F.verify_checksum(b)
        w('  %-24s %8d bytes  magic %s  version %d  count %d  checksum %04X %s'
          % (fn, len(b), bytes(b[:4]).decode('latin1'),
             struct.unpack_from('<I', b, 8)[0],
             struct.unpack_from('<I', b, 12)[0], F.stored_checksum(b),
             'ok' if ok else 'WRONG (should be %04X)' % F.compute_checksum(b)))
        if not ok:
            chk('%s: wrong checksum' % fn)
    for d in ('SAMPLE', os.path.join('LOOPER', 'TRACK')):
        if not os.path.isdir(os.path.join(path, d)):
            chk('folder %s/ is missing' % d)
    if bank.other_sample_files:
        chk('SAMPLE/ has files that are not NNNN.WAV: %s'
            % ', '.join(bank.other_sample_files[:10]))

    if any(bank.buf[k] is None for k in ('sample', 'instrument', 'kit')):
        w('\n(cannot link records: a main .dat file is missing)')
        return '\n'.join(L + ['\nCHECKS'] + ['  ! ' + c for c in checks])

    samples = bank.valid('sample')
    insts = bank.valid('instrument')
    kits = bank.valid('kit')

    # reverse links
    sample_users = {}
    for i in insts:
        for osc, layer, col, letter, sn in used_blocks(bank, i):
            sample_users.setdefault(sn, set()).add(i)
    inst_users = {}
    kb = bank.buf['kit']
    for k in kits:
        o = bank.rec('kit', k)
        for p in range(15):
            n = struct.unpack_from('<H', kb, o + 640 + 16 * p)[0]
            inst_users.setdefault(n, set()).add(k)

    # categories
    for kind, title in (('samplecategory', 'SAMPLE CATEGORIES'),
                        ('instcategory', 'INST CATEGORIES')):
        w('\n%s (valid user categories)' % title)
        for i in bank.valid(kind):
            w('  U%03d  byte 0x%02X  %s' % (i, 0x80 + i, bank.name(kind, i)))

    # samples
    sb = bank.buf['sample']
    w('\nSAMPLES  (%d valid)' % len(samples))
    w('  slot  number  name                      frames   WAV          '
      'cat              used by INST')
    for i in samples:
        o = bank.rec('sample', i)
        g = lambda off, k: F.get_field(sb, o + off, k)
        end = g(28, 'u32')
        wf = bank.wavs.get(i)
        info = wav_frames(wf) if wf else None
        if wf is None:
            wtxt = 'MISSING'
            chk('S%04d %s: SAMPLE/%04d.WAV is missing'
                % (i, bank.name('sample', i), i))
        elif info is None:
            wtxt = 'UNREADABLE'
            chk('S%04d: SAMPLE/%04d.WAV is not a readable WAV' % (i, i))
        else:
            wtxt = '%dk/%db/%dch' % (info[1] // 1000, info[2], info[3])
            if info[0] != end + 1:
                chk('S%04d %s: End Point %d but the WAV has %d frames '
                    '(expected End = frames-1)'
                    % (i, bank.name('sample', i), end, info[0]))
        users = sorted(sample_users.get(F.SAMPLE_USER_BASE + i, ()))
        w('  %4d  0x%04X  %-24s %8d   %-12s %-16s %s'
          % (i, F.SAMPLE_USER_BASE + i, bank.name('sample', i), end + 1,
             wtxt, cat_label(bank, 'samplecategory', g(42, 'u8'))[:16],
             ' '.join('I%04d' % u for u in users) or '(unused)'))
        if g(36, 'u8') == 0 and g(32, 'u32'):
            chk('S%04d: Loop Off but Loop Point = %d (device writes 0)'
                % (i, g(32, 'u32')))
        if g(40, 'u16') and g(38, 'u16') == 0xFFFF:
            chk('S%04d: BPM %.2f with Measure Off (device sets Measure 1)'
                % (i, g(40, 'u16') / 100.0))
        if g(24, 'u32') > end:
            chk('S%04d: Start Point after End Point' % i)
        c = g(42, 'u8')
        if c >= 0x80 and not F.is_valid(bank.buf['samplecategory'] or
                                        bytearray(4000), 'category',
                                        c - 0x80):
            chk('S%04d: category U%03d is not a valid category'
                % (i, c - 0x80))
    if samples:
        gaps = [i for i in range(max(samples) + 1) if i not in set(samples)]
        if gaps:
            chk('sample slots not used below the highest one (%d): %s'
                % (max(samples), gaps[:20]))
    extra = sorted(set(bank.wavs) - set(samples))
    if extra:
        chk('WAVs with no valid sample record: %s'
            % ', '.join('%04d.WAV' % x for x in extra[:20]))

    # instruments
    ib = bank.buf['instrument']
    w('\nINSTRUMENTS  (%d valid)' % len(insts))
    for i in insts:
        o = bank.rec('instrument', i)
        num = F.INST_USER_BASE + i
        users = sorted(inst_users.get(num, ()))
        w('\n  I%04d  number %d (0x%04X)  "%s"   level %d  cat %s  OSC2 %s'
          % (i, num, num, bank.name('instrument', i), ib[o + 24],
             cat_label(bank, 'instcategory', ib[o + 28]),
             'On' if ib[o + 27] else 'Off'))
        w('         used by kits: %s'
          % (', '.join('K%03d %s' % (k, bank.name('kit', k)) for k in users)
             or '(none)'))
        c = ib[o + 28]
        if c >= 0x80 and not F.is_valid(bank.buf['instcategory'] or
                                        bytearray(4000), 'category',
                                        c - 0x80):
            chk('I%04d: category U%03d is not a valid category'
                % (i, c - 0x80))
        for osc, base in ((1, F.OSC1_BASE), (2, F.OSC2_BASE)):
            if osc == 2 and not ib[o + 27]:
                continue
            ob = o + base
            w('    OSC%d  level %d  vel.resp %s  vel %s  levels %s'
              % (osc, ib[ob + 2], 'On' if ib[ob + 4] else 'Off',
                 list(ib[ob + 5:ob + 8]), list(ib[ob + 8:ob + 11])))
            nblocks = 0
            last_vb = 128
            for row in F.osc_block_layout(ib, o, base):
                vb = row['velocity_bottom']
                if not vb:
                    continue
                if vb >= last_vb:
                    chk('I%04d OSC%d: layer %d Velocity Bottom %d is not '
                        'below the layer above (%d)'
                        % (i, osc, row['layer'], vb, last_vb))
                last_vb = vb
                nblocks += row['round_robins']
                cells = ', '.join('%s=%s' % (letter, sample_label(bank, sn))
                                  for _c, letter, _b, sn in row['cells'])
                w('      layer %d  vel >= %3d  x%d  %s'
                  % (row['layer'], vb, row['round_robins'], cells))
                for _c, letter, _b, sn in row['cells']:
                    if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END and \
                            not F.is_valid(sb, 'sample',
                                           sn - F.SAMPLE_USER_BASE):
                        chk('I%04d OSC%d block %s -> empty user sample S%04d'
                            % (i, osc, letter, sn - F.SAMPLE_USER_BASE))
                    if sn == 0:
                        chk('I%04d OSC%d block %s used by layer %d has no '
                            'sample' % (i, osc, letter, row['layer']))
            if nblocks > 8:
                chk('I%04d OSC%d: layers need %d blocks (max 8)'
                    % (i, osc, nblocks))

    # kits
    w('\nKITS  (%d valid; untouched "%s" kits are listed by number only)'
      % (len(kits), INIT_KIT))
    inits = []
    for k in kits:
        o = bank.rec('kit', k)
        pads = [struct.unpack_from('<H', kb, o + 640 + 16 * p)[0]
                for p in range(15)]
        if bank.name('kit', k) == INIT_KIT and not any(
                F.INST_USER_BASE <= n <= F.INST_USER_END for n in pads):
            inits.append(k)
            continue
        w('\n  K%03d  "%s"' % (k, bank.name('kit', k)))
        for p, n in enumerate(pads):
            w('    %-6s -> %s' % (PAD_NAMES[p], inst_label(bank, n)))
            if F.INST_USER_BASE <= n <= F.INST_USER_END and \
                    not F.is_valid(ib, 'instrument', n - F.INST_USER_BASE):
                chk('K%03d %s -> empty user INST I%04d'
                    % (k, PAD_NAMES[p], n - F.INST_USER_BASE))
    if inits:
        w('\n  %s: %s' % (INIT_KIT, ' '.join('K%03d' % k for k in inits)))

    # duplicate names (informational)
    for kind, tag in (('sample', 'S'), ('instrument', 'I'), ('kit', 'K')):
        seen = {}
        for i in bank.valid(kind):
            seen.setdefault(bank.name(kind, i), []).append(i)
        for nm, ids in seen.items():
            if len(ids) > 1 and nm != INIT_KIT:
                chk('note: %d %s records share the name "%s": %s'
                    % (len(ids), kind, nm,
                       ' '.join('%s%04d' % (tag, x) for x in ids)))

    if full:
        w('\nALL FIELDS OF VALID RECORDS')
        for kind in ('samplecategory', 'instcategory', 'sample',
                     'instrument', 'kit'):
            for i in bank.valid(kind):
                w('\n  [%s %d] %s' % (kind, i, bank.name(kind, i)))
                for label, val in record_fields(bank, kind, i):
                    w('    %-40s %s' % (label, val))

    w('\nCHECKS')
    w('\n'.join('  ! ' + c for c in checks) if checks else '  (nothing)')
    return '\n'.join(L)


def record_fields(bank, kind, i):
    b = bank.buf[kind]
    o = bank.rec(kind, i)
    out = []
    for f in F.RECORD_FIELDS[FORM[kind]]:
        k = f['kind']
        if k == 'enum':
            v = F.get_field(b, o + f['off'], 'u8')
            names = dict(f['opts'])
            out.append((f['label'], '%s (%d)' % (names.get(v, '?'), v)))
        elif k == 'name':
            out.append((f['label'], repr(F.get_field(b, o + f['off'], 'name',
                                                     f.get('size', 24)))))
        else:
            out.append((f['label'], F.get_field(b, o + f['off'], k)))
    rs = F.RECORD_SIZE[FORM[kind]]
    out.append(('(raw bytes)', bytes(b[o:o + rs]).hex()))
    return out


def diff(path_a, path_b):
    a, b = BankData(path_a), BankData(path_b)
    L = ['MPS-10 bank diff', '  A = %s' % os.path.abspath(path_a),
         '  B = %s' % os.path.abspath(path_b), '']
    for kind in FILES:
        ba, bb = a.buf[kind], b.buf[kind]
        if ba is None or bb is None:
            L.append('%s: only in %s' % (FILES[kind], 'B' if ba is None
                                          else 'A'))
            continue
        form = FORM[kind]
        rs = F.RECORD_SIZE[form]
        n = 0
        for i in range(F.RECORD_COUNT[form]):
            o = F.record_offset(form, i)
            if ba[o:o + rs] == bb[o:o + rs]:
                continue
            n += 1
            va, vb = F.is_valid(ba, form, i), F.is_valid(bb, form, i)
            L.append('\n%s #%d   A: %s%s   B: %s%s'
                     % (kind, i, F.read_name(ba, form, i) if va else '(empty)',
                        '', F.read_name(bb, form, i) if vb else '(empty)', ''))
            fa = dict(record_fields(a, kind, i))
            fb = dict(record_fields(b, kind, i))
            for label, x in fa.items():
                if label == '(raw bytes)':
                    continue
                if fb.get(label) != x:
                    L.append('    %-40s %s  ->  %s' % (label, x, fb.get(label)))
            covered = set()
            for fld in F.RECORD_FIELDS[form]:
                size = {'u8': 1, 's8': 1, 'enum': 1, 'u16': 2, 's16': 2,
                        'u32': 4, 'name': fld.get('size', 24)}[fld['kind']]
                covered.update(range(fld['off'], fld['off'] + size))
            raw = [j for j in range(rs) if j not in covered and
                   ba[o + j] != bb[o + j]]
            if raw:
                L.append('    undocumented bytes: %s' % ', '.join(
                    '%d: %02X -> %02X' % (j, ba[o + j], bb[o + j])
                    for j in raw[:40]))
        L.append('\n%s: %d record(s) differ' % (FILES[kind], n))
    wa, wb = set(a.wavs), set(b.wavs)
    L.append('\nWAVs only in A: %s' % sorted(wa - wb)[:40])
    L.append('WAVs only in B: %s' % sorted(wb - wa)[:40])
    return '\n'.join(L)


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 0
    folders = [a for a in argv if a != 'diff' and not a.startswith('--')]
    if len(folders) != (2 if argv[0] == 'diff' else 1):
        print(__doc__)
        return 2
    for d in folders:
        if not os.path.isdir(d):
            print('No such folder: %s' % d)
            return 2
    if argv[0] == 'diff':
        print(diff(argv[1], argv[2]))
        return 0
    print(report(argv[0], full='--full' in argv))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
