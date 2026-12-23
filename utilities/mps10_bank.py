"""
mps10_bank.py — the in-memory MPS-10 "ALL DATA" bank (no GUI).

Holds the five editable .dat files as bytearrays with dirty tracking, resolves
samples to their WAV files, and saves with backups. Shared by the front-panel
editor (mps10_gui.py), the import/report tools and the tests.
"""
import filecmp
import glob
import os
import shutil
import time
import wave

import mps10_format as F
import mps10_backup as MB
import mps10_settings as S

try:
    import mps10_presets as P
except Exception:                       # generated data is optional
    P = None

try:
    import mps10_factory as FAC         # names read from the device
except Exception:
    FAC = None


# Folders the MPS-10 puts in every "All User Data" set, even when empty. A set
# written without LOOPER/TRACK got "Import Error" on the device (the most
# likely cause), and an empty folder is easy to lose when copying, so exports
# always recreate them.
DEVICE_DIRS = ('SAMPLE', os.path.join('LOOPER', 'TRACK'))


def ensure_device_dirs(bank_dir):
    for d in DEVICE_DIRS:
        os.makedirs(os.path.join(bank_dir, d), exist_ok=True)


class BankError(ValueError):
    """The folder cannot be opened as a bank; the text says why."""


def write_atomic(path, data):
    """Write *data* to *path* so that a full or unplugged drive never leaves
    a half-written file: the old one stays until the new one is complete."""
    tmp = path + '.tmp'
    try:
        with open(tmp, 'wb') as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _is_bank(path):
    return os.path.isfile(os.path.join(path, 'user_kit.dat'))


def find_banks(path, depth=3):
    """Bank folders for the folder a person picked: itself, the bank it is
    inside of (SAMPLE, LOOPER...), or the banks below it (the flash drive,
    MPS_10 or ALL_DATA2)."""
    path = os.path.abspath(path)
    if _is_bank(path):
        return [path]
    if os.path.basename(path).upper() in ('SAMPLE', 'LOOPER') and \
            _is_bank(os.path.dirname(path)):
        return [os.path.dirname(path)]
    out = []

    def visit(d, left):
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        for n in names:
            p = os.path.join(d, n)
            if n.startswith(('.', '_')) or not os.path.isdir(p):
                continue
            if _is_bank(p):
                out.append(p)
            elif left > 1 and n.upper() in ('MPS_10', 'ALL_DATA2',
                                            'ALL_DATA'):
                visit(p, left - 1)
    visit(path, depth)
    return out


class Bank:
    """Holds a user bank in memory as bytearrays with dirty tracking."""

    # kind -> filename (categories handled separately)
    FILES = {
        'sample': 'user_sample.dat',
        'instrument': 'user_instrument.dat',
        'kit': 'user_kit.dat',
        'instcategory': 'user_instcategory.dat',
        'samplecategory': 'user_samplecategory.dat',
    }
    # which "form kind" each buffer uses
    FORM_KIND = {
        'sample': 'sample', 'instrument': 'instrument', 'kit': 'kit',
        'instcategory': 'category', 'samplecategory': 'category',
    }

    def __init__(self, path, backup_on_load=True):
        self.path = path
        self.buf = {}
        self.dirty = set()
        self.orig = {}
        self.backup_path = None
        self.new_wavs = []          # WAVs copied in since the last save
        self.backup_error = ''      # why there is no restore point
        self.load()
        self.build_wav_map()
        # Guarantee a restore point exists on disk BEFORE any edit.
        if backup_on_load:
            try:
                self.backup_path = MB.create_backup(path, 'load')
            except Exception as e:
                self.backup_path = None
                self.backup_error = str(e)

    def holds(self, path):
        """Is *path* this bank's own folder, or somewhere in it?"""
        here = os.path.realpath(self.path)
        return (os.path.realpath(path) + os.sep).startswith(here + os.sep)

    def missing_files(self):
        """The .dat files every device export has that are not there."""
        return [self.FILES[k] for k in ('kit', 'instrument', 'sample')
                if self.buf.get(k) is None]

    def load(self):
        for kind, fn in self.FILES.items():
            p = os.path.join(self.path, fn)
            if os.path.exists(p):
                try:
                    with open(p, 'rb') as fh:
                        data = fh.read()
                except OSError as e:
                    raise BankError('Could not read %s: %s'
                                    % (fn, e.strerror or e))
                why = F.file_problem(kind, data)
                if why:
                    raise BankError(
                        '%s %s.\n\nCopy the bank from the flash drive again, '
                        'or restore the file from the bank\'s %s folder.'
                        % (fn, why, S.backup_subdir()))
                self.buf[kind] = bytearray(data)
                self.orig[kind] = bytearray(data)
            else:
                self.buf[kind] = None
                self.orig[kind] = None
        self.dirty = set()
        self._bad_cs = {k for k, b in self.orig.items()
                        if b is not None and not F.verify_checksum(b)}

    def build_wav_map(self):
        """frames -> wav filename, for resolving sample End Point to a WAV."""
        self.wav_by_frames = {}
        self.wav_files = []
        d = os.path.join(self.path, S.sample_subdir())
        for p in sorted(glob.glob(d + '/*.WAV') + glob.glob(d + '/*.wav')):
            try:
                w = wave.open(p)
                fr = w.getnframes()
                w.close()
                self.wav_by_frames.setdefault(fr, []).append(os.path.basename(p))
                self.wav_files.append(os.path.basename(p))
            except Exception:
                self.wav_files.append(os.path.basename(p))

    def wav_for_sample(self, si):
        """WAV filename for a user sample index (End-Point frame match), ''."""
        if self.buf.get('sample') is None:
            return ''
        end = F.get_field(self.buf['sample'],
                          F.record_offset('sample', si) + 28, 'u32')
        c = self.wav_by_frames.get(end + 1)
        if c:
            own = '%04d.WAV' % si            # WAV number == sample index
            for name in c:
                if name.upper() == own:
                    return name
            return c[0]
        return self.wav_files[si] if si < len(self.wav_files) else ''

    def sample_label(self, sn):
        """Display label for a sample number: the sample's own name for a
        valid user sample (falling back to its WAV file, then a slot hint),
        else a note that it is a preset/expansion or empty. '' for number 0."""
        if not sn:
            return ''
        if F.SAMPLE_USER_BASE <= sn <= F.SAMPLE_USER_END:
            si = sn - F.SAMPLE_USER_BASE
            if self.buf.get('sample') is not None and \
                    F.is_valid(self.buf['sample'], 'sample', si):
                return (F.read_name(self.buf['sample'], 'sample', si) or
                        self.wav_for_sample(si) or
                        'sample #%d' % si)
            return '(empty #%d)' % si
        if sn <= F.SAMPLE_PRESET_END:
            name = FAC.shared().sample_name(sn) if FAC else None
            if name:
                return 'P%04d %s' % (sn, name)
        return 'preset #0x%04X' % sn

    def sample_number_for_wav(self, path):
        """Sample number of the user sample whose End Point matches this WAV's
        frame count, or None when no sample record resolves to that file."""
        if self.buf.get('sample') is None:
            return None
        try:
            w = wave.open(path)
            fr = w.getnframes()
            w.close()
        except Exception:
            return None
        buf = self.buf['sample']
        for si in range(F.SAMPLE_COUNT):
            if not F.is_valid(buf, 'sample', si):
                continue
            end = F.get_field(buf, F.record_offset('sample', si) + 28, 'u32')
            if end + 1 == fr:
                return F.SAMPLE_USER_BASE + si
        return None

    def is_loaded(self, kind):
        return self.buf.get(kind) is not None

    def mark_dirty(self, kind):
        self.dirty.add(kind)

    def is_dirty(self, kind):
        return kind in self.dirty

    def changed_bytes(self, kind):
        if not self.is_loaded(kind):
            return 0
        a, b = self.orig[kind], self.buf[kind]
        return sum(1 for i in range(min(len(a), len(b))) if a[i] != b[i])

    def bad_checksums(self):
        """Loaded .dat files whose stored checksum is wrong (the MPS-10
        would reject them). Saving rewrites the checksum."""
        return [self.FILES[k] for k in self.bad_checksum_kinds()]

    def backup_dir(self):
        d = os.path.join(self.path, MB.BACKUP_ROOT_NAME)
        os.makedirs(d, exist_ok=True)
        return d

    def save_kind(self, kind):
        """Back up then write one buffer. Returns (backup_path, checksum_note)."""
        if not os.path.isdir(self.path):    # don't recreate it half empty
            raise OSError('The bank folder is gone: %s' % self.path)
        fn = self.FILES[kind]
        src = os.path.join(self.path, fn)
        stamp = time.strftime('%Y%m%d_%H%M%S')
        bpath = os.path.join(self.backup_dir(),
                             '%s.%s.bak' % (fn, stamp))
        n = 1
        while os.path.exists(bpath):         # two saves within a second
            n += 1
            bpath = os.path.join(self.backup_dir(),
                                 '%s.%s_%d.bak' % (fn, stamp, n))
        if os.path.exists(src):
            shutil.copy2(src, bpath)
        else:
            bpath = None
        out = self.buf[kind]
        F.device_fixups(kind, out)
        cs = F.recompute_checksum(out)
        note = 'checksum recomputed (0x%04X)' % cs
        write_atomic(src, out)
        if kind == 'sample':
            self.new_wavs = []       # their records are on disk now
        self.orig[kind] = bytearray(out)
        self.dirty.discard(kind)
        self._bad_cs.discard(kind)
        return bpath, note

    def bad_checksum_kinds(self):
        return sorted(self._bad_cs)

    def needs_save(self):
        """True if there are edits, or a file on disk has a wrong checksum."""
        return bool(self.dirty) or bool(self.bad_checksum_kinds())

    def save_all(self):
        """Write every edited file, plus any whose on-disk checksum is wrong."""
        results = []
        for kind in sorted(self.dirty | set(self.bad_checksum_kinds())):
            results.append((kind,) + self.save_kind(kind))
        self.new_wavs = []           # saved: they now belong to the bank
        return results

    def save_copy(self, dest_dir, with_files=True):
        """Write all loaded buffers to dest_dir with fresh checksums.

        With *with_files* the rest of the bank folder (SAMPLE/ WAVs,
        startup_param.dat, LOOPER/ ...) is copied too, so dest_dir is a
        complete bank the MPS-10 can load. Files already there with the same
        content are skipped (a normalized WAV keeps its size)."""
        os.makedirs(dest_dir, exist_ok=True)
        written = []
        if with_files and os.path.abspath(dest_dir) != \
                os.path.abspath(self.path):
            own = set(self.FILES.values())
            for root, dirs, files in os.walk(self.path):
                rel = os.path.relpath(root, self.path)
                dirs[:] = [d for d in dirs if not d.startswith('.') and
                           not (rel == '.' and d == S.backup_subdir())]
                os.makedirs(os.path.join(dest_dir, rel), exist_ok=True)
                for fn in files:
                    if fn.startswith('.') or (rel == '.' and fn in own):
                        continue
                    src = os.path.join(root, fn)
                    dst = os.path.join(dest_dir, rel, fn)
                    if os.path.exists(dst) and \
                            filecmp.cmp(src, dst, shallow=False):
                        continue
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copyfile(src, dst)      # data only, no Mac xattrs
        if with_files:
            ensure_device_dirs(dest_dir)
        for kind in self.buf:
            if self.buf[kind] is None:
                continue
            fn = self.FILES[kind]
            out = bytearray(self.buf[kind])
            F.device_fixups(kind, out)
            F.recompute_checksum(out)
            with open(os.path.join(dest_dir, fn), 'wb') as fh:
                fh.write(out)
            written.append(fn)
        return written


    # ---- labels used by the front-panel editor ----
    def inst_label(self, num):
        """Display name for an INST number as stored on a kit pad."""
        if F.INST_USER_BASE <= num <= F.INST_USER_END:
            ii = num - F.INST_USER_BASE
            buf = self.buf.get('instrument')
            if buf is not None and F.is_valid(buf, 'instrument', ii):
                return F.read_name(buf, 'instrument', ii) or 'U%04d' % ii
            return '(empty user INST %d)' % ii
        if F.INST_EXP_BASE <= num <= F.INST_EXP_END:
            return 'Expansion #%d' % (num - F.INST_EXP_BASE)
        if num == 0:
            return '-- OFF --'
        name = FAC.shared().inst_name(num) if FAC else None
        if name:                        # read from the device: verified
            return name
        names = getattr(P, 'PRESET_INST_NAMES', None) if P else None
        if names and num < len(names):
            ok = getattr(P, 'PRESET_INST_NAMES_VERIFIED', False)
            return names[num] + ('' if ok else ' ?')
        return 'Preset #%d' % num

    @staticmethod
    def inst_kind(num):
        """'off' | 'user' | 'preset' | 'expansion' for a pad's INST number."""
        if num == 0:
            return 'off'
        if F.INST_USER_BASE <= num <= F.INST_USER_END:
            return 'user'
        if F.INST_EXP_BASE <= num <= F.INST_EXP_END:
            return 'expansion'
        return 'preset'

    def valid_indices(self, kind):
        """Indices of valid records for a buffer kind ('' list if absent)."""
        buf = self.buf.get(kind)
        if buf is None:
            return []
        fk = self.FORM_KIND[kind]
        return [i for i in range(F.RECORD_COUNT[fk]) if F.is_valid(buf, fk, i)]

    def category_name(self, kind, byte):
        """Name for a category byte (0x80+ = user category in *kind* file)."""
        if byte >= 0x80:
            buf = self.buf.get(kind)
            ci = byte - 0x80
            if buf is not None and F.is_valid(buf, 'category', ci):
                return F.read_name(buf, 'category', ci) or 'U%03d' % ci
            return 'U%03d' % ci
        return 'P%03d' % byte

    # ---- record creation shared by both editors ----
    def import_wav(self, src):
        """Copy a WAV into SAMPLE/ and create a sample record that points at
        it (End Point = frames-1). The audio is never modified.

        Returns (sample_index, dest_path, fmt) where fmt is (rate, ch, width).
        Raises ValueError with a readable message on failure."""
        try:
            w = wave.open(src)
            frames, rate = w.getnframes(), w.getframerate()
            ch, width = w.getnchannels(), w.getsampwidth()
            w.close()
        except Exception as e:
            raise ValueError('Could not read WAV:\n%s' % e)
        if self.buf.get('sample') is None:
            raise ValueError('Sample data is not loaded.')
        import mps10_import as MI
        num = MI.add_sample(self, src, category=0x80)
        idx = num - F.SAMPLE_USER_BASE
        dest = os.path.join(self.path, S.sample_subdir(), '%04d.WAV' % idx)
        self.build_wav_map()
        return idx, dest, (rate, ch, width)

    def new_instrument(self, name):
        """Create a minimal instrument in the first free slot; returns index."""
        if self.buf.get('instrument') is None:
            raise ValueError('Instrument data is not loaded.')
        idx = F.find_free_slot(self.buf['instrument'], 'instrument')
        if idx is None:
            raise ValueError('No free instrument slots.')
        F.create_instrument_record(self.buf['instrument'], idx, name.strip()[:24])
        self.mark_dirty('instrument')
        return idx

    def register_wav(self, path):
        """Add a WAV just copied into SAMPLE/ to the frame map."""
        name = os.path.basename(path)
        try:
            w = wave.open(path)
            fr = w.getnframes()
            w.close()
        except Exception:
            return
        lst = self.wav_by_frames.setdefault(fr, [])
        if name not in lst:
            lst.append(name)
            lst.sort()
        if name not in self.wav_files:
            self.wav_files.append(name)
            self.wav_files.sort()

    def wav_path_for_sample(self, si):
        """Absolute path of the WAV a user sample resolves to, or ''."""
        wav = self.wav_for_sample(si)
        return os.path.join(self.path, S.sample_subdir(), wav) if wav else ''

    def samples_without_wav(self):
        """User samples with no WAV: none of their length, none of their
        number."""
        buf = self.buf.get('sample')
        if buf is None:
            return []
        names = {n.upper() for n in self.wav_files}
        return [si for si in self.valid_indices('sample')
                if '%04d.WAV' % si not in names and
                F.get_field(buf, F.record_offset('sample', si) + 28, 'u32')
                + 1 not in self.wav_by_frames]

    def discard_new_wavs(self):
        """Delete WAVs copied into SAMPLE/ since the last save (Revert)."""
        n = 0
        for p in self.new_wavs:
            try:
                os.remove(p)
                n += 1
            except OSError:
                pass
        self.new_wavs = []
        self.build_wav_map()
        return n
