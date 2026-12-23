"""Logging of what happens in the editor (decorator pattern).

`trace(App)` wraps the App's action methods so each call writes one line
to the run's log; `LogMixin` logs every undo step with the records it
changed, and every Tk callback error with its traceback. The log file
itself is mps10_log (output/ in the run folder, newest 10 kept); nothing is
written unless mps10_gui.main() started it.
"""
import functools

import mps10_format as F
import mps10_log as L

# App methods whose calls are logged, with their arguments
TRACED = (
    # files
    'load_bank', 'save', 'save_copy', 'save_to_usb', 'import_preset',
    'import_folder', 'import_wav', 'new_instrument', 'new_inst_from_wavs',
    'new_inst_from_samples', 'delete_item', 'delete_kits', 'delete_samples',
    # navigation
    'set_layout', 'set_mode', 'set_kit', 'set_inst', 'set_osc', 'goto_page',
    # edits
    'copy', 'paste', 'cut_kits', 'set_pad_inst', 'toggle_pad', 'toggle_osc2',
    'undo', 'redo', 'match_levels', 'humanize', 'apply_vel_preset',
    'set_template', 'save_kit_template', 'arrange_kit', 'balance_kits',
    # sound
    'play_pad', 'play_sample', 'play_inst', 'play_block',
    # windows
    'open_tables', 'open_connected', 'open_trigger', 'wav_edit',
    # MIDI
    'midi_connect', 'midi_disconnect', 'midi_get_kit', 'midi_write_inst',
    'midi_write_kit',
    # status-bar messages the editor shows
    'flash',
    '_on_close',
)


def _args(a, k):
    parts = [L.short(v) for v in a] + ['%s=%s' % (n, L.short(v))
                                       for n, v in k.items()]
    return ', '.join(parts)


def trace(cls, names=TRACED):
    """Wrap *names* on *cls* so each call is logged first."""
    for n in names:
        fn = cls.__dict__.get(n) or getattr(cls, n, None)
        if fn is None or getattr(fn, '_logged', False):
            continue

        def make(fn, n):
            @functools.wraps(fn)
            def wrapper(self, *a, **k):
                L.log('%s(%s)', n, _args(a, k))
                return fn(self, *a, **k)
            wrapper._logged = True
            return wrapper
        setattr(cls, n, make(fn, n))
    return cls


def describe(step):
    """'instrument 3, kit 0 + 2 file moves' for an undo step."""
    out = []
    for kind, runs in sorted(step.edit.changes.items()):
        size = F.RECORD_SIZE.get(kind)
        if not size:
            out.append(kind)
            continue
        recs = sorted({(s - F.HEADER_SIZE) // size for s, _o, _n in runs
                       if s >= F.HEADER_SIZE})
        out.append('%s %s' % (kind, ', '.join(map(str, recs[:20])) +
                              (' ...' if len(recs) > 20 else '')))
    if step.moves:
        out.append('%d file change(s)' % len(step.moves))
    if step.saved:
        out.append('saved')
    return '; '.join(out) or 'nothing'


class LogMixin(object):
    def commit(self, label=None, key=None, **kw):
        step = super().commit(label, key, **kw)
        if step is not None:
            L.log('Change: %s -> %s', step.label, describe(step))
        return step

    def report_callback_exception(self, exc, val, tb):
        L.log('ERROR in the editor: %s: %s', exc.__name__, val)
        import traceback
        L.log('%s', ''.join(traceback.format_exception(exc, val, tb)))
        super().report_callback_exception(exc, val, tb)
        try:                    # there may be no terminal to see it in
            self.flash('Something went wrong and the last action may not '
                       'have finished: %s (%s). Details are in the output '
                       'folder.' % (val, exc.__name__), 15000)
        except Exception:
            pass
