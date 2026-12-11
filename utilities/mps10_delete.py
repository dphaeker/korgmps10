"""
mps10_delete.py — delete kits, INSTs and samples from a bank the way the
MPS-10 itself leaves an empty slot.

The device never zeroes a record. An unused slot holds a fixed default record
with the Flag byte set to 0xFF and a slot name ("Sample 9249",
"Instrument 3004"). User kits are never "empty": all 100 always exist, and an
unused one is the "Init Kit" record. The templates below were copied from a
device-written bank (every empty slot there is byte-identical apart from the
name).

What each delete does:

* Kit:    the slot becomes "Init Kit" again. Nothing else refers to a kit.
* INST:   the slot becomes the empty default, and every kit pad that played
          it is set to OFF (INST 0).
* Sample: the record is removed and the samples after it move down one slot
          (records and SAMPLE/NNNN.WAV files), so numbering stays contiguous
          like the device writes it. Every INST block that pointed at a moved
          sample is renumbered; blocks that played the deleted sample are
          cleared (sample 0). The deleted WAV is kept in the bank's backup
          folder, not erased.

Sample deletes touch files on disk, so delete_sample() saves the bank right
after (with a backup snapshot of every .dat first). Kit and INST deletes only
change the in-memory buffers, like any other edit.
"""
import base64
import os
import shutil
import time
import zlib

import mps10_format as F
import mps10_backup as MB
import mps10_settings as S

_TEMPLATES = {
    'sample': 'eNoLTswtyElVsDQysWTACaQZGR7oNfwHMVMYGBhBBAwAAA9HBs0=',
    'instrument': 'eNrzzCsuKSrNTc0rUTA2MDBhgIEUEPEfwmJkrK9nSEmByzEyUA5S4MQA8BmZmFl'
                  'Y2diJdelI9j8AvD8Xlg==',
    'kit': 'eNrzzMssUfDOLGFAAyn/GWgKngMBmMHECAKkaodqYGMHU3PApBEHJ8zxRpwMFgz8kQz'
           'E8lOo57FRs0gGASOIDwCIxxUl',
}
_EMPTY_NAME = {'sample': 'Sample %d', 'instrument': 'Instrument %d'}


def empty_record(kind, idx):
    """The device's default record for an unused slot of *kind*."""
    rec = bytearray(zlib.decompress(base64.b64decode(_TEMPLATES[kind])))
    assert len(rec) == F.RECORD_SIZE[kind]
    if kind in _EMPTY_NAME:
        F.set_field(rec, 0, 'name',
                    _EMPTY_NAME[kind] % (F.RECORD_NUM_BASE[kind] + idx))
    return rec


def _put(buf, kind, idx, rec):
    o = F.record_offset(kind, idx)
    buf[o:o + F.RECORD_SIZE[kind]] = rec


def _move(buf, kind, src, dst):
    """Copy record src to slot dst (keeps the record's own name)."""
    s = F.record_offset(kind, src)
    _put(buf, kind, dst, bytes(buf[s:s + F.RECORD_SIZE[kind]]))


# ---------------------------------------------------------------- kits
def delete_kit(bank, k):
    """Reset user kit *k* to Init Kit."""
    _put(bank.buf['kit'], 'kit', k, empty_record('kit', k))
    bank.mark_dirty('kit')


# ---------------------------------------------------------------- INSTs
def pads_using_inst(bank, num):
    kb = bank.buf.get('kit')
    out = []
    if kb is None:
        return out
    for k in range(F.KIT_COUNT):
        o = F.record_offset('kit', k) + 640
        for p in range(15):
            if F.get_field(kb, o + 16 * p, 'u16') == num:
                out.append((k, p))
    return out


def delete_inst(bank, ii):
    """Empty user INST slot *ii* and switch off the kit pads that played it.
    Returns the [(kit, pad)] that were switched off."""
    num = F.INST_USER_BASE + ii
    _put(bank.buf['instrument'], 'instrument', ii,
         empty_record('instrument', ii))
    bank.mark_dirty('instrument')
    pads = pads_using_inst(bank, num)
    kb = bank.buf['kit']
    for k, p in pads:
        F.set_field(kb, F.record_offset('kit', k) + 640 + 16 * p, 'u16', 0)
    if pads:
        bank.mark_dirty('kit')
    return pads


# ---------------------------------------------------------------- samples
def _block_offsets(bank):
    """(abs offset, sample number) of every OSC block in every valid INST."""
    ib = bank.buf.get('instrument')
    if ib is None:
        return
    for ii in bank.valid_indices('instrument'):
        o = F.record_offset('instrument', ii)
        for base in (F.OSC1_BASE, F.OSC2_BASE):
            for b in range(8):
                off = o + base + 84 + 16 * b
                yield off, F.get_field(ib, off, 'u16')


def blocks_using_sample(bank, si):
    """Number of INST blocks (any layer, either OSC) pointing at sample si."""
    num = F.SAMPLE_USER_BASE + si
    return sum(1 for _off, sn in _block_offsets(bank) if sn == num)


def sample_delete_plan(bank, si):
    """What delete_sample(si) would do: (moves, wav, problems).

    moves is [(old idx, new idx, old wav path or '')] for the samples after
    si; wav is the deleted sample's WAV path ('' if none); problems lists
    reasons the delete cannot go ahead safely (empty list = OK)."""
    buf = bank.buf['sample']
    problems = []
    if not F.is_valid(buf, 'sample', si):
        problems.append('Sample #%d is already empty.' % si)
    wav = bank.wav_path_for_sample(si)
    later = [i for i in bank.valid_indices('sample') if i > si]
    moves = [(i, i - 1, bank.wav_path_for_sample(i)) for i in later]
    sdir = os.path.join(bank.path, S.sample_subdir())
    gone = {os.path.normcase(os.path.abspath(p))
            for p in [wav] + [m[2] for m in moves] if p}
    for old, new, path in moves:
        if not path:
            continue
        dst = os.path.join(sdir, '%04d.WAV' % new)
        if os.path.exists(dst) and \
                os.path.normcase(os.path.abspath(dst)) not in gone:
            problems.append('%s is in the way of sample #%d.'
                            % (os.path.basename(dst), old))
    return moves, wav, problems


def delete_sample(bank, si):
    """Delete user sample *si*, close the gap, fix INST references, save.

    Returns a dict: cleared (blocks that lost their sample), renumbered
    (blocks pointed at a new number), moved (samples shifted down), wav
    (where the deleted WAV was kept, or ''), backup (snapshot folder),
    moves ([(src, dst)] file moves done, in order, so they can be undone)."""
    moves, wav, problems = sample_delete_plan(bank, si)
    if problems:
        raise ValueError('\n'.join(problems))
    # 1. restore point for every .dat as it is on disk, plus unsaved edits
    #    are about to be written, so snapshot first
    snap = MB.create_backup(bank.path, 'delete', force=True)
    # 2. buffers: shift the later records down, empty the last slot
    sb = bank.buf['sample']
    num = F.SAMPLE_USER_BASE + si
    remap = {F.SAMPLE_USER_BASE + o: F.SAMPLE_USER_BASE + n
             for o, n, _p in moves}
    for old, new, _p in moves:
        _move(sb, 'sample', old, new)
    top = moves[-1][0] if moves else si
    _put(sb, 'sample', top, empty_record('sample', top))
    bank.mark_dirty('sample')
    cleared = renumbered = 0
    ib = bank.buf.get('instrument')
    for off, sn in list(_block_offsets(bank)):
        if sn == num:
            F.set_field(ib, off, 'u16', 0)
            cleared += 1
        elif sn in remap:
            F.set_field(ib, off, 'u16', remap[sn])
            renumbered += 1
    if cleared or renumbered:
        bank.mark_dirty('instrument')
    # 3. files: keep the deleted WAV in the backups, shift the rest down
    kept = ''
    done = []                       # (src, dst) file moves, in order
    if wav and os.path.exists(wav):
        d = os.path.join(bank.backup_dir(), 'deleted_samples')
        os.makedirs(d, exist_ok=True)
        kept = os.path.join(d, '%s_%s' % (time.strftime('%Y%m%d_%H%M%S'),
                                          os.path.basename(wav)))
        shutil.move(wav, kept)
        done.append((wav, kept))
    sdir = os.path.join(bank.path, S.sample_subdir())
    renamed = {}
    for old, new, path in moves:
        if path and os.path.exists(path):
            dst = os.path.join(sdir, '%04d.WAV' % new)
            os.replace(path, dst)
            done.append((path, dst))
            renamed[os.path.abspath(path)] = dst
    bank.new_wavs = [renamed.get(os.path.abspath(p), p)
                     for p in bank.new_wavs
                     if not (wav and os.path.abspath(p) ==
                             os.path.abspath(wav))]
    if hasattr(bank, '_next_sample'):
        bank._next_sample = min(bank._next_sample, top)
    bank.build_wav_map()
    # 4. the .dat files must match the renamed WAVs, so save now
    bank.save_all()
    return {'cleared': cleared, 'renumbered': renumbered,
            'moved': len(moves), 'wav': kept, 'backup': snap,
            'moves': done}
