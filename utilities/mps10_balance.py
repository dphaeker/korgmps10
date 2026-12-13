"""
mps10_balance.py — even out the loudness of a kit's drums.

Drum sample packs record hi-hats (and rides) far quieter than kicks and
snares: in the Super Dead Drums packs the loudest closed-hat hit is 18-26 dB
below the kick, and the MPS-10's pad Level (default 80, max 100) can only add
about 2 dB. So balancing raises the WAVs themselves:

* each INST gets ONE gain for all its samples, so its velocity layers keep
  their dynamics;
* the gain lifts the INST's loudest hit towards TARGET_DB (loudest 50 ms),
  but never past CEILING_DB peak, and never turns anything down;
* a sample shared by several INSTs is changed once, for the first of them.

Also here: ``soft_hit_fixes`` finds INSTs whose OSC2 is off while OSC1 still
starts at a high velocity (left over from an import that split the layers
over OSC1 and OSC2), which makes soft hits silent.
"""
import os

import mps10_format as F
import mps10_wavtools as WT

TARGET_DB = -14.0
CEILING_DB = -1.0


def inst_samples(bank, ii):
    """{sample index: WAV path} the INST's active layers play."""
    buf = bank.buf['instrument']
    rec = F.record_offset('instrument', ii)
    bases = [F.OSC1_BASE] + ([F.OSC2_BASE] if buf[rec + 27] else [])
    out = {}
    for ob in bases:
        for row in F.osc_block_layout(buf, rec, ob):
            if not row['velocity_bottom']:
                break
            for _c, _l, _bi, sn in row['cells']:
                if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
                    si = sn - F.SAMPLE_USER_BASE
                    p = bank.wav_path_for_sample(si)
                    if p and os.path.exists(p):
                        out[si] = p
    return out


def kit_insts(bank, k):
    """User INST indices on kit *k*'s pads, in pad order, no repeats."""
    kb = bank.buf['kit']
    o = F.record_offset('kit', k) + 640
    out = []
    for p in range(15):
        n = F.get_field(kb, o + 16 * p, 'u16')
        ii = n - F.INST_USER_BASE
        if 0 <= ii < F.INST_COUNT and ii not in out:
            out.append(ii)
    return out


def plan(bank, insts, only=None, target_db=TARGET_DB,
         ceiling_db=CEILING_DB, cache=None):
    """-> {inst index: (gain dB, {sample index: path})} for the INSTs that
    need raising. *only*: limit to these WAV paths (e.g. the ones an import
    just copied in, so samples older kits use are left alone)."""
    cache = {} if cache is None else cache

    def measure(p):
        if p not in cache:
            cache[p] = WT.punch(p)
        return cache[p]
    def norm(p):
        return os.path.normcase(os.path.abspath(p))
    only = None if only is None else {norm(p) for p in only}
    taken, groups = set(), {}
    for ii in insts:
        s = {si: p for si, p in inst_samples(bank, ii).items()
             if si not in taken and (only is None or norm(p) in only)}
        taken.update(s)
        if s:
            groups[ii] = s
    gains = WT.balance_gains({ii: list(s.values())
                              for ii, s in groups.items()}, measure,
                             target_db, ceiling_db)
    return {ii: (g, groups[ii]) for ii, g in gains.items()}


def apply(plan_):
    """Apply a plan to the WAV files. Returns the number of files."""
    n = 0
    for g, samples in plan_.values():
        for p in samples.values():
            WT.gain(p, g)
            n += 1
    return n


def describe(bank, plan_):
    return ['%s +%.1f dB' % (F.read_name(bank.buf['instrument'], 'instrument',
                                         ii).strip(), g)
            for ii, (g, _s) in sorted(plan_.items())]


def soft_hit_fixes(bank, insts):
    """[(offset, velocity bottom)] of OSC1 lowest layers that start above
    velocity 1 while OSC2 is off: those INSTs are silent on soft hits.
    Setting each offset to 1 fixes them."""
    buf = bank.buf['instrument']
    out = []
    for ii in insts:
        rec = F.record_offset('instrument', ii)
        if buf[rec + 27]:
            continue
        b = rec + F.OSC1_BASE + 20
        last = None
        for li in range(8):
            if not buf[b + 8 * li]:
                break
            last = b + 8 * li
        if last is not None and buf[last] > 1:
            out.append((last, buf[last]))
    return out
