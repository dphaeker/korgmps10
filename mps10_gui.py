"""
mps10_gui.py — front-panel style editor for a Korg MPS-10 "ALL DATA" bank.

The window is laid out like the MPS-10 itself (owner's manual p.6-7):

* the four thin CC pads (7-10) across the top, pads 3-6 in the middle row and
  pads 1 and 2 at the bottom corners, with the external trigger inputs A-D and
  the pedal next to them. Each pad shows the INST it plays, and its LED shows
  magenta for a one-shot INST, cyan for a repeat INST and green when unassigned;
* the control panel in the middle: an LCD that copies the device's screens
  (KIT, PAD EDIT, CC PAD, EQ, Insert/Main FX, INST, Velocity, Block Layout,
  Block Edit, SAMPLE ...), the MODE buttons (KIT / INST / SAMPLE / UTILITY),
  EDIT / WRITE / EXIT, the KIT +/- buttons, the VALUE knob and the
  METRONOME (page) knob.

How to drive it (mouse or keyboard):
  click a pad .............. select it (KIT mode: opens PAD EDIT for that pad)
  double-click a pad ....... edit the INST that pad plays
  click a parameter ........ move the cursor to it
  double-click / Enter ..... edit it (pick from a list, or type a value)
  VALUE knob, + / - keys,
  mouse wheel on the
  highlighted value ........ change the value (Shift = bigger steps)
  PAGE knob, Left / Right .. switch LCD pages (also: click the tabs at the bottom)
  Up / Down ................ move the cursor
  EXIT / Esc ............... back to the top page
  WRITE / Ctrl-S ........... save the bank (a backup is made first)

The window code lives in gui/ (see gui/__init__.py for the map); data
handling lives in utilities/. This file only starts the editor, and
re-exports the gui names so older scripts and the tests can keep using
``import mps10_gui as G``.
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.join(_HERE, 'utilities')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

if __name__ == '__main__':
    try:
        import tkinter             # noqa: F401
    except ImportError:
        sys.exit('This Python has no Tkinter, which draws the editor\'s '
                 'window.\n'
                 'Mac: install Python from python.org, or "brew install '
                 'python-tk".\n'
                 'Linux: "sudo apt install python3-tk".\n'
                 'Windows: run the Python installer again and tick "tcl/tk '
                 'and IDLE".')

from gui.theme import *            # noqa: E402,F401,F403
from gui.util import *             # noqa: E402,F401,F403
from gui.widgets import *          # noqa: E402,F401,F403
from gui.dialogs import *          # noqa: E402,F401,F403
from gui.pages import *            # noqa: E402,F401,F403
from gui.pages.kit import *        # noqa: E402,F401,F403
from gui.pages.inst import *       # noqa: E402,F401,F403
from gui.pages.sample import *     # noqa: E402,F401,F403
from gui.panels import *           # noqa: E402,F401,F403
from gui.tables import *           # noqa: E402,F401,F403
from gui.wave_editor import *      # noqa: E402,F401,F403
from gui.connected import *        # noqa: E402,F401,F403
from gui.app import App, main      # noqa: E402,F401

import tkinter as tk               # noqa: E402,F401
from tkinter import filedialog, messagebox, simpledialog, ttk  # noqa
import mps10_format as F           # noqa: E402,F401
from mps10_bank import Bank        # noqa: E402,F401
from mps10_usage import Usage      # noqa: E402,F401


if __name__ == '__main__':
    main()
