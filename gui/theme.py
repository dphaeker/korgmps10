"""Colours, fonts and the window / pad geometry of both layouts.
"""


import sys

import mps10_settings as S


DEFAULT_BANK = S.default_bank()


# ---------------------------------------------------------------- theme ----
BODY = '#141416'          # unit body


BODY_EDGE = '#2b2b2f'


PAD_FACE = '#2a2a2e'


PAD_HATCH = '#323237'


PAD_SEL = '#5fd3ff'       # light-blue selection border (as on the LCD)


PANEL = '#1d1d20'


PANEL_EDGE = '#3a3a3f'


BTN = '#2f2f34'


BTN_TEXT = '#d8d8dc'


LED_OFF = '#4a2222'


LED_RED = '#ff3b30'


LED_WHITE = '#f2f2f2'


LCD_BG = '#000000'


LCD_FG = '#f4f6fa'


LCD_DIM = '#7d8594'


LCD_BOX = '#4c5260'


LCD_CURSOR = '#3ee07a'    # green cursor


LCD_CYAN = '#2fd6e8'


LCD_ORANGE = '#ff8c1a'


LCD_PURPLE = '#7b6cff'


LCD_TAB = '#2a2d33'


MAGENTA = '#ff3d9a'


CYAN = '#23d5ec'


GREEN = '#1f9e63'


WARN = '#ffb020'


FONT = 'Helvetica'


F_LCD = (FONT, 12)


F_LCD_B = (FONT, 12, 'bold')


F_LCD_S = (FONT, 10)


F_LCD_TITLE = (FONT, 15, 'bold')


F_LCD_BIG = (FONT, 34, 'bold')


F_LCD_NAME = (FONT, 18, 'bold')


F_PANEL = (FONT, 9, 'bold')


F_PAD_NUM = (FONT, 13, 'bold')


F_PAD_TXT = (FONT, 10)


# ------------------------------------------------------------ pad layout ---
# Pad index (0-14, the kit's pad order) -> label. Positions follow the pad map
# drawn on the device's PAD EDIT screen (owner's manual p.21):
#     [ 7 ][ 8 ][ 9 ][10]      <- CC pads
#     [ 3 ][ 4 ][ 5 ][ 6 ]
#     [ 1 ]  (panel)   [ 2 ]   pedal between them, triggers A-D below
PAD_NAMES = ['%d' % (i + 1) for i in range(10)] + ['A', 'B', 'C', 'D', 'Pedal']


PAD_LONG = ['PAD %d' % (i + 1) for i in range(10)] + \
           ['TRIG A', 'TRIG B', 'TRIG C', 'TRIG D', 'PEDAL']


WIN_W = 1280


SIDE_W = 170                       # width of pads 1 and 2 beside the screen


LCD_H = 400                        # the centre screen (its width fills in)


CC_Y, CC_H = 10, 38                # CC pads 7-10


MID_Y, MID_H = 56, 96              # pads 3-6


EXT_H, PED_H, GAP = 54, 44, 16     # triggers A-D, pedal / STOP ALL


PANEL_X = 12 + SIDE_W + 10


PANEL_W, PANEL_H = WIN_W - 2 * PANEL_X, LCD_H + 78


LCD_W = PANEL_W - 214


PANEL_Y = MID_Y + MID_H + 8


BOT_Y, BOT_H = PANEL_Y, PANEL_H - (GAP + EXT_H + GAP + PED_H)


UNIT_H = PANEL_Y + PANEL_H + 12


WIN_H = UNIT_H + 56


PAD_W = (WIN_W - 24 - 3 * 8) / 4.0


def pad_rects():
    """{pad index: (x0, y0, x1, y1)} on the unit canvas."""
    r = {}
    for k in range(4):                                   # CC pads 7-10
        x = 12 + k * (PAD_W + 8)
        r[6 + k] = (x, CC_Y, x + PAD_W, CC_Y + CC_H)
    for k in range(4):                                   # pads 3-6
        x = 12 + k * (PAD_W + 8)
        r[2 + k] = (x, MID_Y, x + PAD_W, MID_Y + MID_H)
    r[0] = (12, BOT_Y, PANEL_X - 10, BOT_Y + BOT_H)      # pad 1
    r[1] = (PANEL_X + PANEL_W + 10, BOT_Y, WIN_W - 12, BOT_Y + BOT_H)  # pad 2
    # external inputs: A B under pad 1, C D under pad 2, pedal under C/D
    ty = BOT_Y + BOT_H + GAP
    lw = (PANEL_X - 10 - 12 - 8) / 2.0
    r[10] = (12, ty, 12 + lw, ty + EXT_H)
    r[11] = (12 + lw + 8, ty, PANEL_X - 10, ty + EXT_H)
    rx = PANEL_X + PANEL_W + 10
    r[12] = (rx, ty, rx + lw, ty + EXT_H)
    r[13] = (rx + lw + 8, ty, WIN_W - 12, ty + EXT_H)
    py = ty + EXT_H + GAP
    r[14] = (12, py, PANEL_X - 10, py + PED_H)
    return r


# Compact layout: every pad in two rows across the top, a big screen below
# with plain buttons beside it.
C_ROW1_H, C_ROW2_H, C_GAP = 76, 44, 6


C_SIDE_W = 150                     # button column left of the screen


C_LCD_Y = 10 + C_ROW1_H + C_GAP + C_ROW2_H + 12


C_LCD_W = WIN_W - 24 - C_SIDE_W - 12


C_LCD_H = 470


C_UNIT_H = C_LCD_Y + C_LCD_H + 18


def pad_rects_compact():
    """{pad: rect} plus the STOP ALL rect for the compact layout: pads 1-10
    in the first row, A-D and the pedal (then STOP ALL) in the second."""
    r = {}
    w1 = (WIN_W - 24 - 9 * C_GAP) / 10.0
    y = 10
    for i in range(10):
        x = 12 + i * (w1 + C_GAP)
        r[i] = (x, y, x + w1, y + C_ROW1_H)
    w2 = (WIN_W - 24 - 5 * C_GAP) / 6.0
    y = 10 + C_ROW1_H + C_GAP
    for k, p in enumerate((10, 11, 12, 13, 14)):
        x = 12 + k * (w2 + C_GAP)
        r[p] = (x, y, x + w2, y + C_ROW2_H)
    x = 12 + 5 * (w2 + C_GAP)
    stop = (x, y, x + w2, y + C_ROW2_H)
    return r, stop


# ------------------------------------------------------------ side panels --
LIB_W = 310          # left library panel


INSP_W = 492         # width of one inspector section


INSP_H = 300         # default height of the bottom inspector


PANEL_BG = '#101114'


# Right click is Button-2 in Tk on macOS, Button-3 elsewhere; Control-click
# is the one-button Mac habit.
# Shift, Control, or Command (Mod1 on macOS) + click adds to a selection
MULTI_MASK = 0x0001 | 0x0004 | 0x0008


# Alt / Option (Mod1 on X11, Mod2 = 0x10 on macOS) while dropping a pad copies
COPY_MASK = 0x0008 | 0x0010


RIGHT_CLICK = (('<Button-2>', '<Control-Button-1>') if sys.platform ==
               'darwin' else ('<Button-3>',))
