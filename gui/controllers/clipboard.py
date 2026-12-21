"""Copy / paste of pads, blocks, kits, INSTs and samples, by where you last
clicked.
"""


import tkinter as tk

import mps10_delete as MD
import mps10_format as F
import mps10_layout as LY

from ..pages.inst import BlockLayoutPage, LayerListPage
from ..theme import PAD_LONG
from ..util import clamp


class ClipboardMixin(object):
    """Copy / paste of pads, blocks, kits, INSTs and samples, by where you last clicked."""

    # ---- copy / paste ------------------------------------------------------
    def _key_copy(self, e):
        if isinstance(self.focus_get(), tk.Entry):
            return
        self.copy()
        return 'break'

    def _key_paste(self, e):
        if isinstance(self.focus_get(), tk.Entry):
            return
        self.paste()
        return 'break'

    def _kit_rec(self, k):
        o = F.record_offset('kit', k)
        return o, o + F.RECORD_SIZE['kit']

    def clip_area(self):
        """Where Copy / Paste act: the part you clicked last. Blocks only
        count while they are on the screen or in the inspector; else it is
        the pad."""
        area = self.focus_area
        if area == 'blocks' and (self.inst_idx is None or not (
                self.v_insp.get() or isinstance(
                    self.page, (BlockLayoutPage, LayerListPage)))):
            return 'pad'
        return area

    def set_clip(self, clip):
        self.clip = clip
        self.update_menus()

    def copy(self):
        """Copy what is picked where you last clicked: pads, blocks, or a
        kit / INST / sample in the library."""
        if not self.need_bank('kit'):
            return
        area = self.clip_area()
        clip = None
        if area == 'blocks':
            cells = self.target_cells()
            if cells:
                buf = self.bank.buf['instrument']
                layers, _sp = LY.load(buf, self.inst_idx, self._osc_base())
                groups = {}
                for r, c in cells:
                    groups.setdefault(r, []).append(layers[r]['blocks'][c])
                clip = {'kind': 'blocks',
                        'layers': [(layers[r]['rec'], groups[r])
                                   for r in sorted(groups)],
                        'label': '%d block%s' % (len(cells), '' if
                                                 len(cells) == 1 else 's')}
        elif area.startswith('lib:'):
            kind = area[4:]
            raw = self.library.lists[kind].selected() if self.library else None
            if raw is not None:
                many = self.library.lists['kit'].selected_all() \
                    if kind == 'kit' else []
                if len(many) > 1:
                    clip = self._kits_clip(many)
                elif kind == 'kit':
                    a, z = self._kit_rec(raw)
                    clip = {'kind': 'kit', 'data': bytes(
                        self.bank.buf['kit'][a:z]), 'src': raw,
                        'label': 'kit %s' % F.read_name(
                            self.bank.buf['kit'], 'kit', raw)}
                elif kind == 'inst':
                    clip = {'kind': 'inst', 'idx': raw, 'label': 'INST %s' %
                            F.read_name(self.bank.buf['instrument'],
                                        'instrument', raw)}
                else:
                    many = self.library.lists['sample'].selected_all()
                    clip = {'kind': 'sample', 'idx': raw, 'label':
                            'sample %s' % F.read_name(
                                self.bank.buf['sample'], 'sample', raw)}
                    if len(many) > 1:
                        clip = {'kind': 'samples', 'idx': many[0],
                                'many': many,
                                'label': '%d samples' % len(many)}
        else:
            pads = sorted(self.sel_pads) or [self.pad_idx]
            o = F.record_offset('kit', self.kit_idx) + 640
            buf = self.bank.buf['kit']
            clip = {'kind': 'pads', 'pads': [
                (p, bytes(buf[o + 16 * p:o + 16 * p + 16])) for p in pads],
                'label': PAD_LONG[pads[0]] if len(pads) == 1 else
                '%d pads' % len(pads)}
        if not clip:
            self.flash('Nothing picked to copy.')
        else:
            self.set_clip(clip)
            self.pad_clip = clip['pads'][0][1] if clip['kind'] == 'pads' \
                else self.pad_clip
            self.flash('Copied %s' % clip['label'])

    def paste_label(self):
        """Menu text for Paste here, or None when nothing fits."""
        c, area = self.clip, self.clip_area()
        if not c:
            return None
        k = c['kind']
        if area == 'pad':
            if k == 'pads':
                return 'Paste %s' % c['label']
            if k in ('inst', 'sample'):
                return 'Paste %s onto the pad' % c['label']
        if area == 'blocks':
            if k == 'blocks':
                return 'Paste %s' % c['label']
            if k == 'samples':
                return 'Paste %s onto the blocks' % c['label']
            if k == 'sample':
                return 'Paste %s onto the blocks' % c['label']
            if k == 'inst':
                return 'Paste the layers of %s' % c['label']
        if k == 'kits':
            return '%s %s starting at U%03d' % (
                'Move' if c.get('move') else 'Paste', c['label'],
                self._paste_kit_target() + 1)
        if area == 'lib:kit' and k == 'kit':
            return 'Paste %s over this kit' % c['label']
        if area == 'lib:inst' and k in ('inst', 'blocks'):
            return 'Paste %s as a new INST' % c['label']
        if k == 'kit':
            return 'Paste %s over this kit' % c['label']
        return None

    def paste(self):
        if not self.need_bank('kit'):
            return None
        c, area = self.clip, self.clip_area()
        if not c:
            return self.flash('Nothing copied yet.')
        if not self.paste_label():
            return self.flash("Can't paste %s here." % c['label'])
        k = c['kind']
        if k == 'kits':                 # kits paste wherever you clicked last
            return self.paste_kits(c, self._paste_kit_target())
        if k == 'kit':
            k_to = self.kit_idx
            if area == 'lib:kit' and self.library:
                sel = self.library.lists['kit'].selected()
                k_to = self.kit_idx if sel is None else sel
            return self.paste_kit(c, k_to)
        if area == 'pad':
            if k == 'pads':
                return self.paste_pads(c)
            if k == 'inst':
                for p in sorted(self.sel_pads) or [self.pad_idx]:
                    self.set_pad_inst(p, F.INST_USER_BASE + c['idx'],
                                      'Paste INST on %s' % PAD_LONG[p])
                return None
            return self._drop_on_pad(self.pad_idx, 'sample', c['idx'])
        if area == 'blocks':
            if k == 'blocks':
                return self.paste_blocks(c['layers'])
            if k == 'samples':
                return self.set_blocks_samples(
                    [F.SAMPLE_USER_BASE + r for r in c['many']])
            if k == 'sample':
                return self.set_blocks_sample(
                    F.SAMPLE_USER_BASE + c['idx'])
            layers, _sp = LY.load(self.bank.buf['instrument'], c['idx'],
                                  F.OSC1_BASE)
            return self.paste_blocks([(l['rec'], l['blocks'])
                                      for l in layers])
        if area == 'lib:inst':
            return self.duplicate_inst(c)

    def paste_pads(self, c):
        buf = self.bank.buf['kit']
        o = F.record_offset('kit', self.kit_idx) + 640
        pads = c['pads']
        if len(pads) == 1:
            targets = [(p, pads[0][1]) for p in
                       (sorted(self.sel_pads) or [self.pad_idx])]
        else:                                   # same places as copied
            targets = pads
        self.label_next('Paste %s' % c['label'])
        for p, data in targets:
            buf[o + 16 * p:o + 16 * p + 16] = data
        self.bank.mark_dirty('kit')
        self._follow_pad()
        self.flash('Pasted %s onto %s' % (c['label'], PAD_LONG[targets[0][0]]
                                          if len(targets) == 1 else
                                          '%d pads' % len(targets)))
        self.after_param_change(None, rebuild=True)

    def _kits_clip(self, ks, move=False):
        ks = sorted(ks)
        buf = self.bank.buf['kit']
        items = []
        for k in ks:
            a, z = self._kit_rec(k)
            items.append((k, bytes(buf[a:z])))
        return {'kind': 'kits', 'items': items, 'move': move,
                'label': '%d kit%s' % (len(ks), '' if len(ks) == 1 else 's')}

    def cut_kits(self, ks):
        """Pick kits to move: Paste then puts them at the new place and
        resets the old slots to Init Kit."""
        self.focus_area = 'lib:kit'
        self.set_clip(self._kits_clip(ks, move=True))
        self.flash('Cut %s: pick where they go, then Paste.'
                   % self.clip['label'])

    def _paste_kit_target(self):
        sel = []
        if self.focus_area == 'lib:kit' and self.library:
            sel = self.library.lists['kit'].selected_all()
        return min(sel) if sel else self.kit_idx

    def paste_kits(self, c, start):
        """Put copied (or cut) kits into slots start, start+1, ..."""
        items = c['items']
        if start + len(items) > 100:
            return self.flash('%d kits do not fit after U%03d (there are 100 '
                              'kit slots).' % (len(items), start + 1))
        buf = self.bank.buf['kit']
        dest = list(range(start, start + len(items)))
        self.label_next('%s %s' % ('Move' if c.get('move') else 'Paste',
                                   c['label']))
        for k, (_src, data) in zip(dest, items):
            a, z = self._kit_rec(k)
            buf[a:z] = data
        if c.get('move'):
            for src, _data in items:
                if src not in dest:
                    MD.delete_kit(self.bank, src)
            self.set_clip(None)
        self.bank.mark_dirty('kit')
        self.kit_idx = start
        if self.library is not None:
            lb = self.library.kits.lb
            lb.selection_clear(0, 'end')
        self.flash('%s %s to U%03d-U%03d' % (
            'Moved' if c.get('move') else 'Pasted', c['label'], start + 1,
            dest[-1] + 1))
        self.after_param_change(None, rebuild=True)

    def paste_kit(self, c, k):
        a, z = self._kit_rec(k)
        self.label_next('Paste kit')
        self.bank.buf['kit'][a:z] = c['data']
        self.bank.mark_dirty('kit')
        self.kit_idx = k
        self.flash('Pasted %s over U%03d' % (c['label'], k + 1))
        self.after_param_change(None, rebuild=True)

    def duplicate_inst(self, c):
        buf = self.bank.buf['instrument']
        if c['kind'] == 'blocks':
            src = self.inst_idx
        else:
            src = c['idx']
        idx = F.find_free_slot(buf, 'instrument')
        if idx is None or src is None:
            return self.flash('No free INST slots left.')
        a = F.record_offset('instrument', src)
        z = a + F.RECORD_SIZE['instrument']
        b = F.record_offset('instrument', idx)
        self.label_next('Paste INST')
        buf[b:b + (z - a)] = buf[a:z]
        name = F.read_name(buf, 'instrument', src)
        F.set_field(buf, b, 'name', (name[:21] + ' 2')[:24], 24)
        self.bank.mark_dirty('instrument')
        self.set_inst(idx)
        if c['kind'] == 'blocks':
            def fn(layers, spares):
                spares[:0] = [blk for l in layers for blk in l['blocks']]
                layers[:] = [{'rec': r, 'blocks': list(bl)}
                             for r, bl in c['layers']]
                LY.spread(layers)
                return 'New INST from %s' % c['label']
            return self.edit_layout('Paste blocks as INST', fn, inst=idx)
        self.flash('New INST U%04d: copy of %s' % (idx, name))
        self.after_param_change(None, rebuild=True)
        return idx

    def paste_blocks(self, groups):
        """One layer copied: its blocks become round robins of the current
        layer. Several layers: they are added as new layers after the
        current one and the velocity is spread evenly."""
        groups = [(r, list(b)) for r, b in groups if b]
        if not groups:
            return None

        def fn(layers, spares):
            room = LY.MAX_BLOCKS - LY.block_count(layers)
            if room <= 0:
                raise ValueError('All 8 blocks are used: remove one first.')
            li = clamp(self.layer, 0, max(0, len(layers) - 1))
            if len(groups) == 1 and layers:
                take = groups[0][1][:room]
                layers[li]['blocks'].extend(take)
                n = len(take)
                msg = 'Pasted %d block%s as round robins of layer %d' % (
                    n, '' if n == 1 else 's', li + 1)
            else:
                new, n = [], 0
                for rec, blocks in groups:
                    take = blocks[:room - n]
                    if take:
                        new.append({'rec': rec, 'blocks': take})
                        n += len(take)
                layers[li + 1:li + 1] = new
                LY.spread(layers)
                msg = 'Pasted %d layer%s' % (len(new), '' if len(new) == 1
                                              else 's')
            total = sum(len(b) for _r, b in groups)
            if n < total:
                msg += ' (%d did not fit: 8 blocks per OSC)' % (total - n)
            return msg
        return self.edit_layout('Paste blocks', fn)
