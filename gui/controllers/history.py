"""Undo / redo: every edit becomes one step (command pattern, see
utilities/mps10_undo.py).
"""

from mps10_undo import FileMove


class HistoryMixin(object):
    """Undo / redo: every edit becomes one step (command pattern, see utilities/mps10_undo.py)."""

    # ---- undo / redo -------------------------------------------------------
    def label_next(self, label):
        """Name the step the next recorded change belongs to."""
        self._next_label = label

    def _view(self):
        return {'mode': self.mode, 'page_idx': dict(self.page_idx),
                'kit_idx': self.kit_idx, 'pad_idx': self.pad_idx,
                'inst_idx': self.inst_idx, 'sample_idx': self.sample_idx,
                'osc': self.osc}

    def commit(self, label=None, key=None, **kw):
        """Record whatever changed in the bank since the last step (no-op
        when nothing did). Every edit path ends up here."""
        self.midi_schedule()
        h = self.history
        if h is None or self.bank is None or h.applying:
            return None
        # an explicit label wins, then the one the action announced
        label = label or self._next_label or 'Edit'
        step = h.commit(label, key=key or label, view=self._view(), **kw)
        if step is not None:
            self._next_label = None
            self._usage = None
            self._update_undo_ui()
        return step

    def _update_undo_ui(self):
        h = self.history
        u = h.undo_label() if h else ''
        r = h.redo_label() if h else ''
        em = getattr(self, 'edit_menu', None)
        if em is not None:
            em.entryconfigure(0, label='Undo %s' % u if u else 'Undo',
                              state='normal' if u else 'disabled')
            em.entryconfigure(1, label='Redo %s' % r if r else 'Redo',
                              state='normal' if r else 'disabled')
        for btn, on in ((getattr(self, 'undo_btn', None), u),
                        (getattr(self, 'redo_btn', None), r)):
            if btn is not None:
                btn.configure(state='normal' if on else 'disabled')

    def _restore_view(self, v):
        if not v or self.bank is None:
            return
        self.mode = v['mode']
        self.page_idx.update(v['page_idx'])
        self.kit_idx, self.pad_idx = v['kit_idx'], v['pad_idx']
        self.osc = v['osc']
        insts = self.bank.valid_indices('instrument')
        ii = v['inst_idx']
        self.inst_idx = ii if ii in insts else (insts[0] if insts else None)
        si = v['sample_idx']
        sams = self.bank.valid_indices('sample')
        self.sample_idx = si if si in sams else (sams[0] if sams else None)
        self.layer = self.block = 0

    def _apply_history(self, forward):
        h = self.history
        if h is None:
            return None
        if forward:
            step = h.redo()
        else:
            self.commit()
            step = h.undo()
        if step is None:
            self.flash('Nothing to %s.' % ('redo' if forward else 'undo'))
            return None
        self._usage = None
        if step.saved and any(isinstance(m, FileMove) for m in step.moves):
            self._samples_renumbered()       # a sample delete, or its undo
        self._restore_view(step.view)
        if self.library is not None:
            self.library.last = None
        self.update_status()
        self.redraw_pads()
        self.render_lcd()
        self._update_undo_ui()
        self.flash('%s: %s%s' % ('Redo' if forward else 'Undo', step.label,
                                 ' (bank saved)' if step.saved else ''))
        return step

    def undo(self):
        return self._apply_history(False)

    def redo(self):
        return self._apply_history(True)
