"""LCD screens, one module per mode. MODES is the registry of pages per mode.
"""


from .inst import (
    BlockEditPage, BlockLayoutPage, InstBase, InstTopPage, LayerListPage,
    VelocityPage)
from .kit import (
    CcPadPage, EqPage, FootSwPage, IfxPage, KitEditPage, KitTopPage, MfxPage,
    PadEditPage, PedalPage)
from .sample import (
    CategoryPage, DataPage, SampleCategoryPage, SampleEditPage, SampleTopPage)


MODES = {
    'kit': [KitTopPage, KitEditPage, PadEditPage, CcPadPage, FootSwPage,
            PedalPage, EqPage, IfxPage, MfxPage],
    'inst': [InstTopPage, VelocityPage, BlockLayoutPage, BlockEditPage,
             LayerListPage],
    'sample': [SampleTopPage, SampleEditPage],
    'utility': [DataPage, CategoryPage, SampleCategoryPage],
}


LAYOUTS = ('panel', 'compact')


MODE_LABELS = [('kit', 'KIT'), ('inst', 'INST'), ('sample', 'SAMPLE'),
               ('utility', 'UTILITY')]

# every page class by name (the inspector builds its sections from these)
PAGE_CLASSES = {c.__name__: c for c in (
    KitTopPage, KitEditPage, PadEditPage, CcPadPage, FootSwPage, PedalPage,
    EqPage, IfxPage, MfxPage, InstBase, InstTopPage, VelocityPage,
    BlockLayoutPage, BlockEditPage, LayerListPage, SampleTopPage,
    SampleEditPage, DataPage, CategoryPage, SampleCategoryPage)}
