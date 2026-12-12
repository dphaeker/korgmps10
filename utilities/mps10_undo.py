"""
mps10_undo.py — undo / redo for every edit, using the command pattern.

Each user action becomes a Command with do() and undo(). The editor does not
have to describe its edits: History keeps a copy of the bank's buffers as
they were after the last action, and when an action finishes, commit()
compares the live buffers with that copy and records exactly which bytes
changed (BankEdit). Actions that also touch files on disk carry FileMove
commands (a WAV copied in by an import, WAVs renamed by a sample delete),
and actions that saved the bank save again when undone or redone, so the
.dat files and the WAVs never disagree.

    h = History(bank)
    ... edit bank.buf[...] ...
    h.commit('Set PAD Level')     # records a command (nothing if no change)
    h.undo(); h.redo()

Quick repeats of the same edit (turning a knob, dragging a velocity point)
merge into one step. Each step remembers which kit / pad / page the editor was
on, so undo and redo can show where the change happened.
"""
import os
import shutil
import time

import mps10_backup as MB

CHUNK = 64          # diff granularity; runs are merged, so this is only speed
MAX_STEPS = 200
MERGE_SECONDS = 1.2


def diff_runs(old, new):
    """[(start, old_bytes, new_bytes)] covering every byte that differs.
    Fast: compares CHUNK-byte slices (in C), then trims each run."""
    runs = []
    n = min(len(old), len(new))
    i = 0
    start = None
    while i < n:
        j = min(i + CHUNK, n)
        if old[i:j] != new[i:j]:
            if start is None:
                start = i
        elif start is not None:
            runs.append((start, i))
            start = None
        i = j
    if start is not None:
        runs.append((start, n))
    out = []
    for s, e in runs:
        while s < e and old[s] == new[s]:
            s += 1
        while e > s and old[e - 1] == new[e - 1]:
            e -= 1
        if s < e:
            out.append((s, bytes(old[s:e]), bytes(new[s:e])))
    return out


# ------------------------------------------------------------- commands
class Command(object):
    label = ''

    def do(self, bank):
        raise NotImplementedError

    def undo(self, bank):
        raise NotImplementedError


class BankEdit(Command):
    """Byte changes to the bank's buffers: {kind: [(start, old, new)]}."""

    def __init__(self, changes):
        self.changes = changes

    def do(self, bank):
        for kind, runs in self.changes.items():
            buf = bank.buf[kind]
            for s, _old, new in runs:
                buf[s:s + len(new)] = new

    def undo(self, bank):
        for kind, runs in self.changes.items():
            buf = bank.buf[kind]
            for s, old, _new in runs:
                buf[s:s + len(old)] = old

    def size(self):
        return sum(len(o) + len(n) for runs in self.changes.values()
                   for _s, o, n in runs)


class FileMove(Command):
    """A file that the action moved from *src* to *dst*."""

    def __init__(self, src, dst):
        self.src, self.dst = src, dst

    def do(self, bank):
        if os.path.exists(self.src):
            os.makedirs(os.path.dirname(self.dst), exist_ok=True)
            shutil.move(self.src, self.dst)

    def undo(self, bank):
        if os.path.exists(self.dst):
            os.makedirs(os.path.dirname(self.src), exist_ok=True)
            shutil.move(self.dst, self.src)


class FileSwap(Command):
    """An action rewrote file *a* in place; *b* holds the old content. Undo
    and redo swap the two. (src / dst are blank so the history does not
    take it for a newly imported WAV.)"""
    src = dst = ''

    def __init__(self, a, b):
        self.a, self.b = a, b

    def _swap(self):
        if os.path.exists(self.a) and os.path.exists(self.b):
            tmp = self.a + '.swap'
            os.replace(self.a, tmp)
            os.replace(self.b, self.a)
            os.replace(tmp, self.b)

    def do(self, bank):
        self._swap()

    def undo(self, bank):
        self._swap()


class Step(Command):
    """One undo step: a bank edit plus any file moves, in order. *saved*
    means the action wrote the bank, so undo/redo write it again."""

    def __init__(self, label, edit, moves=(), saved=False, view=None):
        self.label = label
        self.edit = edit
        self.moves = list(moves)
        self.saved = saved
        self.view = view             # where the editor was, shown on undo
        self.time = time.time()

    def do(self, bank):
        for m in self.moves:
            m.do(bank)
        self.edit.do(bank)

    def undo(self, bank):
        self.edit.undo(bank)
        for m in reversed(self.moves):
            m.undo(bank)


# ------------------------------------------------------------- history
class History(object):
    def __init__(self, bank, max_steps=MAX_STEPS):
        self.bank = bank
        self.max_steps = max_steps
        self.undo_stack = []
        self.redo_stack = []
        self.applying = False
        self._open = None            # (label, key) of a step that may merge
        self.reset()

    # -- state ------------------------------------------------------------
    def reset(self):
        """Forget all steps and take the current bank as the starting point
        (after opening, revert)."""
        self.undo_stack, self.redo_stack = [], []
        self.base = {k: bytearray(b) for k, b in self.bank.buf.items()
                     if b is not None}
        self._known_wavs = list(getattr(self.bank, 'new_wavs', []))
        self._open = None

    def can_undo(self):
        return bool(self.undo_stack)

    def can_redo(self):
        return bool(self.redo_stack)

    def undo_label(self):
        return self.undo_stack[-1].label if self.undo_stack else ''

    def redo_label(self):
        return self.redo_stack[-1].label if self.redo_stack else ''

    def _changes(self, base):
        out = {}
        for k, b in self.bank.buf.items():
            if b is None or k not in base:
                continue
            if base[k] != b:
                runs = diff_runs(base[k], b)
                if runs:
                    out[k] = runs
        return out

    def _trash_dir(self):
        d = os.path.join(self.bank.path, MB.BACKUP_ROOT_NAME, 'undo_trash')
        os.makedirs(d, exist_ok=True)
        return d

    def _new_files(self):
        """WAVs the bank copied in since the last commit, as FileMoves from
        a trash spot (where undo parks them) to their place in SAMPLE/."""
        now = list(getattr(self.bank, 'new_wavs', []))
        known = set(self._known_wavs)
        moves = []
        for p in now:
            if p not in known and os.path.exists(p):
                self._serial = getattr(self, '_serial', 0) + 1
                stamp = '%d_%d' % (int(time.time() * 1000), self._serial)
                moves.append(FileMove(os.path.join(
                    self._trash_dir(), stamp + '_' + os.path.basename(p)), p))
        self._known_wavs = now
        return moves

    # -- recording --------------------------------------------------------
    def commit(self, label='Edit', key=None, moves=(), saved=False,
               view=None, merge=True):
        """Record what changed since the last commit as one step. Returns
        the Step, or None when nothing changed. A commit with the same
        *key* (default: the label) within MERGE_SECONDS of the last one
        extends that step instead of adding a new one."""
        if self.applying:
            return None
        changes = self._changes(self.base)
        files = self._new_files() + list(moves)
        if not changes and not files and not saved:
            return None
        key = key or label
        now = time.time()
        last = self.undo_stack[-1] if self.undo_stack else None
        if (merge and last is not None and not files and not saved and
                not last.moves and not last.saved and
                self._open == key and now - last.time < MERGE_SECONDS and
                not self.redo_stack):
            # rebuild the state before *last*, then diff against it
            before = {k: bytearray(b) for k, b in self.base.items()}
            for kind, runs in last.edit.changes.items():
                for s, old, _n in runs:
                    before[kind][s:s + len(old)] = old
            last.edit = BankEdit(self._changes(before))
            last.time = now
            self._sync_base(changes)
            return last
        step = Step(label, BankEdit(changes), files, saved, view)
        self.undo_stack.append(step)
        del self.undo_stack[:-self.max_steps]
        self.redo_stack = []
        self._open = key
        self._sync_base(changes)
        return step

    def _sync_base(self, changes=None):
        if changes is None:
            self.base = {k: bytearray(b) for k, b in self.bank.buf.items()
                         if b is not None}
            return
        for kind, runs in changes.items():
            b = self.bank.buf[kind]
            for s, _old, new in runs:
                self.base[kind][s:s + len(new)] = b[s:s + len(new)]

    # -- applying ---------------------------------------------------------
    def _after_apply(self, step, forward):
        bank = self.bank
        if step.moves:
            created = [m.dst for m in step.moves
                       if os.path.dirname(m.src) == self._trash_dir()]
            nw = [p for p in getattr(bank, 'new_wavs', [])
                  if p not in created]
            if forward:
                nw += created
            bank.new_wavs = nw
            self._known_wavs = list(nw)
            if hasattr(bank, 'build_wav_map'):
                bank.build_wav_map()
            bank._next_sample = 0       # slots may have been freed
        # dirty = differs from what is on disk
        bank.dirty = {k for k, b in bank.buf.items()
                      if b is not None and bank.orig.get(k) is not None and
                      b != bank.orig[k]}
        if step.saved:
            bank.save_all()
            self._known_wavs = list(getattr(bank, 'new_wavs', []))
        self._sync_base()
        self._open = None

    def undo(self):
        """Undo the last step. Returns it (for its label / view) or None."""
        if not self.undo_stack:
            return None
        self.commit('Edit', merge=False)        # don't lose a stray edit
        step = self.undo_stack.pop()
        self.applying = True
        try:
            step.undo(self.bank)
            self._after_apply(step, False)
        finally:
            self.applying = False
        self.redo_stack.append(step)
        return step

    def redo(self):
        if not self.redo_stack:
            return None
        step = self.redo_stack.pop()
        self.applying = True
        try:
            step.do(self.bank)
            self._after_apply(step, True)
        finally:
            self.applying = False
        self.undo_stack.append(step)
        return step
