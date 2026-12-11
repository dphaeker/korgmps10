"""
mps10_usage.py — who uses what in a bank: which INSTs play a sample, which
kit pads play an INST, and which samples nothing uses.

Only blocks that can sound are counted: layers with a Bottom Velocity, and
OSC2 only when it is On (same rule as mps10_report.used_blocks).
"""
import mps10_format as F


def _layers(buf, o, base):
    for row in F.osc_block_layout(buf, o, base):
        if not row['velocity_bottom']:
            continue
        for _col, letter, _bi, sn in row['cells']:
            yield row['layer'], letter, sn


class Usage(object):
    """Built once from the bank's buffers; rebuild after edits."""

    def __init__(self, bank):
        self.sample_users = {}     # sample idx -> [(inst idx, osc, layer, blk)]
        self.inst_users = {}       # inst number -> [(kit idx, pad)]
        ib = bank.buf.get('instrument')
        if ib is not None:
            for i in bank.valid_indices('instrument'):
                o = F.record_offset('instrument', i)
                oscs = [(1, F.OSC1_BASE)] + ([(2, F.OSC2_BASE)]
                                             if ib[o + 27] else [])
                for osc, base in oscs:
                    for layer, letter, sn in _layers(ib, o, base):
                        if sn >= F.SAMPLE_USER_BASE:
                            self.sample_users.setdefault(
                                sn - F.SAMPLE_USER_BASE, []).append(
                                    (i, osc, layer, letter))
        kb = bank.buf.get('kit')
        if kb is not None:
            for k in bank.valid_indices('kit'):
                o = F.record_offset('kit', k) + 640
                for p in range(15):
                    num = F.get_field(kb, o + 16 * p, 'u16')
                    if num:
                        self.inst_users.setdefault(num, []).append((k, p))
        self.valid_samples = bank.valid_indices('sample') \
            if bank.buf.get('sample') is not None else []

    def kits_for_sample(self, si):
        """[(kit, pad, inst idx)] reached through the INSTs using sample si."""
        out = []
        for ii in sorted({u[0] for u in self.sample_users.get(si, [])}):
            for k, p in self.inst_users.get(F.INST_USER_BASE + ii, []):
                out.append((k, p, ii))
        return out

    def unused_samples(self):
        return [si for si in self.valid_samples if si not in self.sample_users]

    def unused_insts(self, bank):
        return [i for i in bank.valid_indices('instrument')
                if F.INST_USER_BASE + i not in self.inst_users]
