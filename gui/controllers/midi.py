"""Connected mode: keeping a USB-connected MPS-10 in step with the editor.
"""


import tkinter as tk
from tkinter import messagebox

import mps10_format as F
import mps10_log as L
import mps10_midi as MIDI
from mps10_bank import Bank

from ..connected import ConnectedWindow
from ..trigger import TriggerWindow
from ..theme import LCD_CURSOR, LCD_DIM, WARN
from ..util import clamp


class MidiMixin(object):
    """Connected mode: keeping a USB-connected MPS-10 in step with the editor."""

    # ---- state setters -------------------------------------------------
    # ---- connected mode (MPS-10 over USB MIDI) ---------------------------
    def open_connected(self):
        w = self.conn_win
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            return w
        self.conn_win = ConnectedWindow(self)
        return self.conn_win

    def open_trigger(self):
        """Device > Pad trigger settings: reads them from the MPS-10 when
        connected, else from the open bank's user_global.dat."""
        w = getattr(self, 'trigger_win', None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            return w
        w = self.trigger_win = TriggerWindow(self)
        if self.midi_ready():
            w.read_device()
        elif self.bank is not None:
            import mps10_trigger as T
            import os
            if os.path.exists(T.global_path(self.bank.path)):
                w.open_bank_file()
        return w

    def _trigger_win(self):
        w = getattr(self, 'trigger_win', None)
        try:
            return w if w is not None and w.winfo_exists() else None
        except tk.TclError:
            return None

    def midi_set_opt(self, key, value):
        self.midi_opts[key] = value
        self.save_prefs({'midi': dict(self.midi_opts)})
        if key in ('follow_kit', 'live') and value:
            self._midi_sent = {}
            self.midi_schedule()

    def midi_connect(self, out_name, in_name=None, conn=None):
        """Open the ports (or use *conn*, for tests) and say hello."""
        self.midi_disconnect(quiet=True)
        try:
            c = conn or MIDI.Connection.open(out_name, in_name)
        except Exception as e:
            messagebox.showerror('Connected mode', str(e), parent=self)
            return None
        c.ch = clamp(int(self.midi_opts.get('channel', 10)), 1, 16) - 1
        c.g = c.ch
        self.midi = c
        # nothing is sent to the port until the MPS-10 answers the inquiry
        self.midi_info = {'port': out_name, 'inp': in_name,
                          'state': 'waiting'}
        self._midi_lost = None
        self._midi_sent = {}
        self._midi_t = 0
        self.save_prefs({'midi': dict(self.midi_opts, out=out_name,
                                      inp=in_name or '')})
        try:
            c.hello()
        except Exception as e:
            self.flash('MIDI: %s' % e)
        self._midi_poll()
        self._update_conn_ui()
        self._midi_ask_job = self.after(
            2500, lambda: self._midi_check_answer(c))
        self.flash('Asking %s for the MPS-10...' % out_name)
        return c

    def _cancel_job(self, name):
        j = getattr(self, name, None)
        setattr(self, name, None)
        if j:
            try:
                self.after_cancel(j)
            except (tk.TclError, ValueError):
                pass

    def midi_ready(self):
        return self.midi is not None and \
            self.midi_info.get('state') == 'ok'

    def midi_can(self, what):
        """Whether the 'kit' / 'inst' device actions can work now."""
        if not self.midi_ready() or self.bank is None:
            return False
        if what == 'inst':
            return self.bank.is_loaded('instrument') and \
                self.inst_idx in self.bank.valid_indices('instrument')
        return self.bank.is_loaded('kit')

    def _midi_check_answer(self, c):
        self._midi_ask_job = None
        if self.midi is c and self.midi_info.get('state') == 'waiting':
            self.midi_info['state'] = 'noanswer'
            L.log('MIDI: no answer from the device')
            self._update_conn_ui()
            self.flash('No answer from %s: is it the MPS-10, and is the '
                       'MPS-10 switched on?' % self.midi_info.get('port'),
                       10000)

    def midi_disconnect(self, quiet=False):
        c, self.midi = self.midi, None
        if not quiet:
            if c is None:
                self.flash('Stopped waiting for the MPS-10.' if
                           self._midi_lost else 'The MPS-10 is not '
                           'connected.')
            self._midi_lost = None
        self._aud_notes = self._aud_snap = None
        for job in ('_midi_job', '_midi_poll_job', '_midi_ask_job',
                    '_aud_restore_job', '_aud_note_job'):
            self._cancel_job(job)
        if c is not None:
            try:
                c.send(MIDI.editor_command(1, c.g))
            except Exception:
                pass
            c.close()
            if not quiet:
                self.flash('Disconnected from the MPS-10.')
        if not quiet or c is not None:
            self._update_conn_ui()

    def _update_conn_ui(self):
        self.update_menus()
        try:
            state = self.midi_info.get('state') if self.midi else None
            if self._midi_lost:
                self.conn_btn.configure(text='○ MPS-10 unplugged, waiting...',
                                        fg=WARN)
            elif state == 'ok':
                txt = '● MPS-10 connected'
                if self.midi_info.get('system'):
                    txt += ' (system %s)' % self.midi_info['system']
                self.conn_btn.configure(text=txt, fg=LCD_CURSOR)
            elif state == 'waiting':
                self.conn_btn.configure(text='◌ Waiting for the MPS-10...',
                                        fg=LCD_DIM)
            elif state == 'noanswer':
                self.conn_btn.configure(text='○ No answer from that port',
                                        fg=WARN)
            else:
                self.conn_btn.configure(text='○ MPS-10 not connected',
                                        fg='#8a8a92')
        except (tk.TclError, AttributeError):
            pass
        w = self.conn_win
        if w is not None:
            try:
                if w.winfo_exists():
                    w.refresh()
            except tk.TclError:
                pass

    def midi_schedule(self, ms=120):
        if getattr(self, 'midi', None) is None or \
                getattr(self, '_midi_job', None):
            return
        try:
            self._midi_job = self.after(ms, self.midi_push)
        except (tk.TclError, RuntimeError):
            self._midi_job = None

    def _kit_record(self, k=None):
        k = self.kit_idx if k is None else k
        a = F.record_offset('kit', k)
        return bytes(self.bank.buf['kit'][a:a + F.RECORD_SIZE['kit']])

    def _inst_record(self, ii):
        a = F.record_offset('instrument', ii)
        return bytes(self.bank.buf['instrument'][
            a:a + F.RECORD_SIZE['instrument']])

    def midi_push(self, force=False):
        """Make the device match the editor: switch to the editor's kit,
        then (live mode) send the kit and the user INSTs on its pads, but
        only what changed since the last send."""
        self._cancel_job('_midi_job')
        c = self.midi
        if not self.midi_ready() or self.bank is None or \
                not self.bank.is_loaded('kit'):
            return 0
        opts, sent, n = self.midi_opts, self._midi_sent, 0
        if force:
            sent.clear()
        try:
            k = self.kit_idx
            if (opts.get('follow_kit') or force) and sent.get('kit') != k:
                c.select_kit(k)
                n += 3
                sent.clear()
                sent['kit'] = k
                if opts.get('live') or force:   # let it load, then send
                    self._midi_job = self.after(150, self.midi_push)
                    return n
            if not (opts.get('live') or force):
                return n
            rec = self._kit_record()
            if sent.get('kitrec') != rec:
                c.send_current_kit(rec)
                n += 1
                sent['kitrec'] = rec
                for key in [x for x in sent if isinstance(x, int)]:
                    del sent[key]               # pads reloaded from memory
            if self.bank.is_loaded('instrument'):
                for p in range(15):
                    num = self.pad_inst_number(p)
                    if Bank.inst_kind(num) != 'user':
                        continue
                    ir = self._inst_record(num - F.INST_USER_BASE)
                    if sent.get(p) != ir:
                        c.send_current_inst(p, ir)
                        n += 1
                        sent[p] = ir
        except Exception as e:
            self.flash('MIDI send failed: %s' % e, 8000)
            return n
        if n and force:
            self.flash('Sent kit U%03d and %d INST(s) to the MPS-10.'
                       % (self.kit_idx + 1, max(0, n - 1)))
        return n

    def _midi_poll(self):
        self._cancel_job('_midi_poll_job')
        c = self.midi
        lost = getattr(self, '_midi_lost', None)
        if c is None and not lost:
            return
        self._midi_t = getattr(self, '_midi_t', 0) + 1
        if c is not None:
            for data in c.poll():
                self.midi_receive(data)
        real = c.mido is not None if c is not None else bool(lost)
        if real and self._midi_t % 50 == 0:          # every 2 s
            ins, outs = MIDI.list_ports(c.mido if c else None)
            if c is not None and self.midi_info.get('port') not in outs:
                port = (self.midi_info.get('port'),
                        self.midi_info.get('inp'))
                self.midi_disconnect(quiet=True)
                self._midi_lost = port
                self._update_conn_ui()
                self.flash('The MPS-10 was unplugged or switched off. It '
                           'reconnects when it comes back.', 10000)
            elif c is None and lost and lost[0] in outs:
                self._midi_lost = None
                self.midi_connect(lost[0], lost[1] if lost[1] in ins
                                  else None)
                return
        try:
            self._midi_poll_job = self.after(40, self._midi_poll)
        except tk.TclError:
            pass

    def midi_receive(self, data):
        m = MIDI.parse(data)
        c = self.midi
        if m is None or c is None:
            return
        k = m['kind']
        if self.factory_receive(m):
            return
        L.log('MIDI in: %s', k)
        if k == 'identity':
            self.midi_info.update(m)
            self.midi_info['state'] = 'ok'
            c.g = m['channel']
            self._update_conn_ui()
            self.flash('Connected to the MPS-10 (system %s).' % m['system'])
            self.midi_schedule()
        elif k == 'result':
            if m['code'] not in (0, 0x10):
                self.flash('MPS-10 says: %s' % m['text'], 8000)
        elif k == 'cc' and m['cc'] == 0x20:
            self._midi_bank_lsb = m['value']
        elif k == 'program' and self.midi_opts.get('follow_device'):
            if self._midi_bank_lsb in (None, 1) and \
                    0 <= m['program'] < 100 and m['program'] != self.kit_idx:
                self._midi_sent = {'kit': m['program']}   # no echo back
                self.set_kit(m['program'])
                self.flash('MPS-10 switched to kit U%03d'
                           % (m['program'] + 1))
        elif k == 'note':
            w = self._trigger_win()
            if w is not None:
                w.on_note(m['note'], m['velocity'])
        elif k == 'dump' and m['object'] == MIDI.O_UTILITY and \
                getattr(self, '_midi_want_util', False):
            self._midi_want_util = False
            w = self._trigger_win() or self.open_trigger()
            if w.load(m['data'], 'device'):
                self.flash('Read the pad trigger settings from the MPS-10.')
        elif k == 'dump' and m['object'] == MIDI.O_CUR_KIT and \
                self._midi_want_kit:
            self._midi_want_kit = False
            rec = m['data']
            if len(rec) != F.RECORD_SIZE['kit']:
                return self.flash('MPS-10 sent a kit of %d bytes, expected '
                                  '%d.' % (len(rec), F.RECORD_SIZE['kit']))
            a = F.record_offset('kit', self.kit_idx)
            self.label_next('Get kit from the MPS-10')
            self.bank.buf['kit'][a:a + len(rec)] = rec
            self.bank.mark_dirty('kit')
            self._midi_sent['kitrec'] = bytes(rec)
            self.after_param_change(None, rebuild=True)
            self.flash("Loaded the MPS-10's current kit into U%03d "
                       '(unsaved, Undo to go back).' % (self.kit_idx + 1))

    def _need_midi(self):
        if not self.midi_ready():
            self.open_connected()
            self.flash('Connect to the MPS-10 first (Device > Connected '
                       'mode).')
            return False
        return self.need_bank()

    def _midi_try(self, fn, *args):
        """Send something; False (and a message) when the cable was pulled
        or the port died."""
        try:
            fn(*args)
            return True
        except Exception as e:              # rtmidi has its own errors
            self.flash('Could not reach the MPS-10: %s. Check the USB cable '
                       'and connect again.' % e, 10000)
            return False

    def midi_send_now(self):
        if self._need_midi() and self.need_bank('kit'):
            self.midi_push(force=True)

    def midi_get_kit(self):
        if self._need_midi() and self.need_bank('kit'):
            self._midi_want_kit = self._midi_try(
                self.midi.request_current_kit)

    def midi_write_inst(self, ask=True):
        if not self._need_midi() or not self.need_bank('instrument'):
            return False
        ii = self.inst_idx
        if ii not in self.bank.valid_indices('instrument'):
            return self.flash('Pick a user INST first.')
        name = F.read_name(self.bank.buf['instrument'], 'instrument', ii)
        if ask and not messagebox.askyesno(
                'Write INST', 'Write INST U%04d "%s" into the MPS-10\'s '
                'memory?\n\nThis replaces user INST U%04d on the device. '
                'Its samples must already be on the device (samples cannot '
                'go over MIDI).' % (ii, name, ii), parent=self):
            return False
        if not self._midi_try(self.midi.write_inst, ii,
                              self._inst_record(ii)):
            return False
        self.flash('Wrote INST U%04d to the MPS-10.' % ii)
        return True

    def midi_write_kit(self, ask=True):
        if not self._need_midi() or not self.need_bank('kit'):
            return False
        k = self.kit_idx
        name = F.read_name(self.bank.buf['kit'], 'kit', k)
        if ask and not messagebox.askyesno(
                'Write kit', 'Write kit U%03d "%s" into the MPS-10\'s '
                'memory?\n\nThis replaces user kit U%03d on the device. '
                'The INSTs it uses are not written: use "Write this INST" '
                'for those.' % (k + 1, name, k + 1), parent=self):
            return False
        if not self._midi_try(self.midi.write_kit, k, self._kit_record(k)):
            return False
        self.flash('Wrote kit U%03d to the MPS-10.' % (k + 1))
        return True
