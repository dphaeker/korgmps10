"""Page: the base class of every LCD screen (template method: render / params /
refresh).
"""


import mps10_fields as F2
import mps10_format as F
from mps10_bank import Bank

from ..widgets import Param, ParamList


# ------------------------------------------------------------ pages --------
class Page:
    """One LCD screen. Subclasses build widgets in render(); the default
    knob / cursor handling drives self.plist."""
    tab = ''
    title = ''

    def __init__(self, app):
        self.app = app
        self.plist = None

    @property
    def bank(self):
        return self.app.bank

    def params(self):
        return []

    def render(self, body):
        ps = self.params()
        if ps:
            self.plist = ParamList(body, self.app, ps, height=self.app.LCD_BODY_H)
            self.plist.pack(fill='both', expand=True)

    def header_extra(self, hdr):
        pass

    def value(self, d, shift=False):
        if self.plist:
            self.plist.nudge(d, shift)

    def enter(self):
        if self.plist:
            self.plist.enter()

    def cursor(self, d):
        if self.plist:
            self.plist.move(d)

    def refresh(self):
        if self.plist:
            self.plist.paint()

    # -- field helpers -------------------------------------------------
    def fld(self, bk, idx, off, label, kind='u8', **kw):
        """Param bound to a byte field of record *idx* in buffer *bk*."""
        fk = Bank.FORM_KIND[bk]
        base = F.record_offset(fk, idx)
        app = self.app
        storage = 'u8' if kind == 'enum' else kind
        ptype = {'enum': 'enum', 'name': 'name'}.get(kind, 'num')
        if 'opts' in kw:
            ptype = 'enum'
            storage = 'u8' if kind in ('enum', 'u8') else kind
        rng = {'u8': (0, 255), 's8': (-128, 127), 'u16': (0, 65535),
               's16': (-32768, 32767), 'u32': (0, 0xFFFFFFFF)}.get(storage,
                                                                 (0, 0))
        kw.setdefault('lo', rng[0])
        kw.setdefault('hi', rng[1])

        def get():
            return F.get_field(app.bank.buf[bk], base + off, storage,
                               kw.get('size', 24))

        def put(v):
            F.set_field(app.bank.buf[bk], base + off, storage, v,
                        kw.get('size', 24))
            app.bank.mark_dirty(bk)

        prm = Param(label, ptype, get=get, set=put, **kw)
        if fk in ('kit', 'instrument', 'sample'):
            def default():
                return F.get_field(F2.default_record(fk, idx), off, storage,
                                   kw.get('size', 24))
            prm.default = default
        return prm


def _list_title(n):
    return n
