"""The MPS-10 bank editor's window, split by job.

    gui/
      theme.py         colours, fonts, pad geometry of both layouts
      util.py          small helpers (value formats, curves, waveform peaks)
      widgets.py       panel buttons, knob, LCD parameter list, chooser ...
      dialogs.py       quick INST, batch import, Save to USB, batch rename
      pages/           the LCD screens, one module per mode; MODES registry
      panels.py        library (left) and inspector (bottom) panels
      browser.py       Library view: kits, instruments, samples as linked lists
      tables.py        Tables window (a TableSpec strategy per tab), compare
      wave_editor.py   waveform editor window
      connected.py     Connected mode window
      controllers/     what the editor does, one mixin per job: history
                       (undo / redo), files, pads, sound, blocks, clipboard,
                       drag and drop, batch tools, MIDI
      app.py           App: builds the window and combines the controllers

Data handling (formats, bank, import, undo commands ...) stays in
utilities/; nothing in gui/ reads or writes files on its own terms.
"""
import os
import sys

_UTIL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))), 'utilities')
if _UTIL not in sys.path:
    sys.path.insert(0, _UTIL)
