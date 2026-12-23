# MPS-10 Bank Editor — GUI Guide

A Tkinter editor for the Korg MPS-10 **"ALL DATA" user bank**, laid out like
the instrument's own front panel,
exposing every documented editable parameter for **Samples, Instruments, Kits
and Categories**. This guide explains the GUI, where the files live, and what
we have reverse-engineered so far. For the full binary-format reference see
[`korgmps10.md`](korgmps10.md).

---

## 1. Quick start

```bash
# One-time: point the tools at your bank export, then edit korgmps10_dir inside
cp settings.example.json settings.json

cd /path/to/korgmps10        # this project's folder
python3 mps10_gui.py            # the editor (optionally: a bank folder)
```

No third-party packages — only the Python standard library (tkinter, struct,
wave). On launch the editor **takes a backup of the bank before anything else**,
so a restore point always exists on disk prior to any edit.

Run the test suite any time:

```bash
python3 tests/run_all.py        # GUI tests skip without tkinter / a display
```

---

## 2. Where everything lives

### Project code — this folder

| Path | Purpose |
|---|---|
| `mps10_gui.py` | Starts the editor (§3). The only program in the top folder |
| `gui/` | The editor's window code. `app.py` builds the window and combines the controllers in `controllers/` (one mixin per job: undo history, files, pads, sound, blocks, clipboard, drag and drop, batch tools, MIDI). LCD screens are in `pages/` (one module per mode, with the `MODES` registry). Shared widgets, dialogs, panels, tables, the wave editor and the Connected mode window each have their own module, and `theme.py` holds colours, fonts and geometry |
| `utilities/` | Everything that is not GUI: the data model, import/export, command-line tools and research scripts (below) |
| `tests/` | `unittest` suite: `python3 tests/run_all.py` |
| `docs/` | Screenshots used by the README and this guide |
| `korgmps10.md` | Technical notes: binary format, the checksum (§7), §14 backups & tests |
| `settings.example.json` | Template for `settings.json` (top folder, gitignored); copy it and set `korgmps10_dir` |

In `utilities/`:

| File | Purpose |
|---|---|
| `mps10_format.py` | Data model: record layouts, namespaces, enums, typed `get_field`/`set_field`, record creation, the `.dat` checksum |
| `mps10_bank.py` | The in-memory bank (load, dirty tracking, save, WAV lookup) |
| `mps10_import.py` | WAV import: INSTs from files, folders into INSTs and kits |
| `mps10_preset.py` | Ableton drum rack (.adg) preset import |
| `mps10_usage.py` | Who uses what (samples → INSTs → kit pads), for the library panel |
| `mps10_browse.py` | What the Library view lists: drum types, takes of one drum, velocity ranges, links, sizes, problems |
| `mps10_delete.py` | Deleting kits, INSTs and samples the way the device leaves empty slots |
| `mps10_undo.py` | Undo / redo: command history of byte changes and file moves |
| `mps10_usb.py` | Save to a USB flash drive in the device's folder layout |
| `mps10_audio.py` | Pad audition through the computer's audio player |
| `mps10_backup.py` | Snapshots of every `.dat` with a manifest and content hash |
| `mps10_settings.py` | Loads `settings.json` from the top folder |
| `mps10_presets.py` | Generated: effect names and preset INST names (`gen_presets.py` rebuilds it from the Korg docs) |
| `mps10_checksum.py` | CLI: `python3 utilities/mps10_checksum.py check <bank>` (or `fix`) |
| `mps10_report.py` | CLI: a bank as text, or a diff of two banks |
| `backup_bank.py` | CLI: manual backup (`--list`, `--force`) |
| `analyze.py`, `decode_dat.py`, `decode_kit.py` | Reverse-engineering / decoding helpers |
| `checksum_battery.py`, `checksum_solve.py` | Earlier checksum cracking attempts (the answer is in `korgmps10.md` §7) |
| `extract_pdfs.py` | Pulls text out of the Korg PDF manuals |

### Your bank (the data) — read-only until you edit

The folder is whatever `korgmps10_dir` resolves to in `settings.json` (§1):

```
<korgmps10_dir>/MPS_10/ALL_DATA2/User02/
```

- **`.dat` files the GUI edits (5):** `user_sample.dat`, `user_instrument.dat`,
  `user_kit.dat`, `user_instcategory.dat`, `user_samplecategory.dat`
- **Other `.dat` files (backed up, not edited):** `startup_param.dat`,
  `user_global.dat`, `user_recorder.dat`
- **`SAMPLE/`** — 32 WAV files `0000.WAV` … `0031.WAV`. The cymbal sources are
  `0000.WAV`–`0007.WAV`.
- **`LOPER/`**, **`_mps10_backups/`** — looper data and the backup snapshots.

Other bank copies on disk: `MPS_10/ALL_DATA2/User01` (a second export) and
`MPS_10_edit/ALL_DATA2/User01` (an edited test copy used during the checksum
investigation).

### Backups — `<bank>/_mps10_backups/`

Each snapshot is a timestamped folder (`<timestamp>_<label>/`) holding copies of
**every `.dat`** plus a `manifest.json` (SHA-256 content hash, bank path, file
list). Created automatically on every GUI load (label `load`) and on demand via
`utilities/backup_bank.py` (label `manual`). De-duplicated by content hash.

### Spec & reference — `…/KorgMPS10/`

`MPS10_MIDIimp.txt` (the binary-format legend, "Parameter No." == byte offset),
`MPS-10_OM_E3.pdf/.txt` (owner's manual), `MPS-10_MIDI_Chart_E1.pdf/.txt`.

---

## 3. The front-panel editor (`mps10_gui.py`)

![PAD EDIT](docs/editor_pad_edit.png)

The window is laid out like the MPS-10 itself (owner's manual p.6-7 and the
PAD EDIT screen on p.21):

- **Pads.** The four thin CC pads (7-10) run across the top, pads 3-6 fill the
  middle row and pads 1 and 2 sit in the bottom corners. The external trigger
  inputs A-D and the pedal are next to them. Each pad shows the name of the
  INST it plays. Its LED works like the device's: **magenta** = one-shot INST,
  **cyan** = repeat INST, **green** = nothing assigned. The selected pad has a
  light-blue border.
- **LCD.** The screen in the middle copies the device's pages. The tabs along
  its bottom are the pages of the current mode.
- **MODE buttons** (KIT / INST / SAMPLE / UTILITY) switch mode; the lit one is
  active.
- **EDIT / EXIT** go into the edit pages and back to the top page. **WRITE**
  saves (its LED lights when there are unsaved edits).
- **KIT + / -** step through kits (in INST / SAMPLE mode: instruments /
  samples).
- **VALUE knob** changes the highlighted parameter; clicking it is ENTER.
  **METRONOME knob** turns pages, as on the device. Drag a knob up/down or use
  the mouse wheel over it.

| Mode | Pages |
|---|---|
| KIT | TOP (kit list) · KIT (name, level, BPM base pad) · PAD (PAD EDIT: INST, level, pan, mode, pitch offset, IFX assign, plus decay / outputs / fixed velocity) · CC (transpose, note delay, CC effect, filter, which pads the CC pads control) · F.SW · PEDAL · EQ · IFX · MFX |
| INST | INST (pad, INST, level, transpose, BPM refer, OSC2, category, OSC1/OSC2 level/tune/trigger/mono-poly) · VELOCITY (with the curve drawn) · LAYOUT (Block Layout grid) · BLOCK (Block Edit A-H) |
| SAMPLE | SAMPLE (sample list, Import WAV, New INST from WAVs) · EDIT (waveform with Start / Loop / End markers, name, BPM, beat, measure, category) |
| UTILITY | DATA (open, write, save copy, import a folder, revert, backup) · INST CAT · SAMPLE CAT |

**Mouse and keyboard**

| Do this | To |
|---|---|
| click a pad | select and play it; the page you are on stays. Where you click sets the velocity (bottom soft, top loud), so with layers spread evenly the bottom of the pad plays the softest layer |
| click quickly again | play it again (open its INST from the right-click menu) |
| click a row on the LIST page | play that block |
| Shift / Cmd-click samples in the library, then right-click | put them on the picked blocks in order, add them as round robins or layers, make a new INST, copy, or delete them all |
| right-click a pad (Ctrl-click on a Mac) | turn it ON / OFF, choose its INST, edit the pad or its INST |
| `O` | turn the selected pad ON / OFF |
| click a parameter | move the green cursor to it |
| double-click it / Enter / click VALUE | edit it: pick from a searchable list, toggle, or type a value |
| VALUE knob, `+` / `-`, wheel over the highlighted value | change it (Shift = bigger steps) |
| METRONOME knob, Left / Right, the tabs | change page |
| Up / Down | move the cursor |
| Page Up / Page Down | KIT - / KIT + |
| Esc | EXIT |
| Ctrl-S (Cmd-S on a Mac) | WRITE |

### Importing a drum preset

**File > Import drum preset (Ableton .adg)…** (also on the INST page) reads an
Ableton Live Drum Rack preset, such as `_PRESETS/Ableton/SDD 1 Kit.adg` in the
Super Dead Drums pack. An `.adg` is gzipped XML, so it is plain text: each pad
gives its name, its sample zones with velocity ranges, its choke group,
volume, pan and transpose. Every pad becomes an INST that keeps the preset's
velocity ranges (18 zones are thinned to 8, or 16 with the OSC2 option), and
a kit is made from them. Choke groups become Pad Mode **Exclusive1 /
Exclusive2**, so the closed hi-hat cuts off the open one. The WAVs are found
next to the preset (its relative paths), or by name in the pack. Logic,
Kontakt, Battery and Trigger presets are binary and not read.

### Kits, hi-hats and dragging

- Kits made by an import fill pads 1-10 first; triggers A-D and the pedal
  are used only when the pads are full.
- Hi-hats of the same set (open, closed, foot, half open) are put in Pad Mode
  Exclusive1 (a second set in Exclusive2): on the MPS-10, the pad you strike
  mutes the others in its group (manual p.21, Pad Mode). Pad clicks in the
  editor do the same.
- **VELOCITY page:** drag the three points of the curve. A point can't pass
  its neighbours.
- **LAYOUT page:** drag a block onto another block to swap them, or onto an
  empty square of a layer that is on to make it a round robin there (that
  layer gains a round robin, the other loses one). While you drag, the
  square where the block will land lights up green and the line under the
  grid says what will happen; orange means it can't go there. If the block
  was the only one in its layer, that layer goes away and the layers below
  move up (so 8 single-block layers can become round robins one by one).
  Hover over a block to see its sample's full name under the grid. Dragging
  a sample from the library lights up the block it will land on too.

### Editing many blocks quickly: LIST page, multi-select, several WAVs

![Layer list](docs/layer_list.png)

The INST pages have a fifth tab, **LIST**. It shows every block of the
OSC as one row: layer, velocity range, round robin number, block letter,
sample, level and transpose.

- **Pick several blocks:** Shift-click (or Cmd-click on a Mac) rows on the
  LIST page or squares on the LAYOUT grid. The picked squares get a yellow
  frame.
- **Remove blocks:** press Delete or Backspace, click **Remove**, or
  right-click and choose **Remove this block** or **Remove layer n**. A
  layer that loses all its blocks goes away and the layers below move up.
  The last layer always starts at velocity 1. One block has to stay.
- **Change several at once:** **Level...** sets the level of every picked
  block. **Sample...** gives them all the same sample.
- **Add WAVs:** **+ Round robins...** adds the files you pick as round
  robins of the selected layer. **+ Layers...** adds them as new velocity
  layers. **Spread velocity** splits 1-127 evenly over the layers (8 layers
  give 113, 97, ... 17, 1, like the device).
- **Drop several at once:** Shift- or Cmd-click several samples or WAV
  files in the library, then drag them. Dropped on a block, the first
  replaces it and the rest become round robins of that layer. Dropped on an
  empty square, they become round robins there, or new velocity layers
  below the last layer. Dropped on the LIST, they become round robins of
  the selected layer. Dropped on a pad, they make a new INST with one layer
  of round robins.
- Double-click a LIST row to open that block on the BLOCK page.

An OSC holds 8 blocks at most. Every change is one undo step.

### Copy and paste, moving pads, editing several pads

**Copy / Paste** (Cmd-C / Cmd-V on a Mac, Ctrl-C / Ctrl-V elsewhere, the
Edit menu, or any right-click menu) work on whatever you clicked last:

| Copy from | Paste onto |
|---|---|
| a pad, or several picked pads | another pad (or the picked pads); several pads go to the same places, e.g. in another kit |
| a kit in the library | another kit in the library (or the current kit) |
| an INST in the library | the INST list: a new copy of the INST · a pad: the pad plays it · LAYOUT / LIST: its layers are added |
| a sample in the library | a pad: a new INST from it · LAYOUT / LIST: the picked blocks play it |
| blocks on LAYOUT / LIST | another INST's LAYOUT / LIST: one layer's blocks become round robins of the current layer, several layers are added as layers · the INST list: a new INST made of them |

**Moving pads.** Drag a pad onto another pad to swap them (INST, level,
pan, mode and everything else). Hold Option (Alt) while you let go to copy
instead.

**Editing several pads.** Shift-click (or Cmd-click) pads to pick several
(yellow frames). PAD EDIT then says "N pads picked" and every change, such
as INST, level, pan or mode, goes to all of them.

**LIST page keys.** Up / Down move, Shift extends the selection, Enter opens
the block, Delete removes. Double-click a Level or Transp. cell to type a
new value (for all picked rows). **From folder...** fills the INST's layers
from a folder of velocity WAVs (V1..V11 folders or names, `_a`/`_b` round
robins), fitted into the 8 blocks.

**Several kits at once.** Shift / Cmd-click kits in the library's KITS
list, then right-click: Copy, Cut (to move them), Paste (into the picked
slot and the ones after it), or Delete (reset to Init Kit). Cmd-C / Cmd-V
work too. A move resets the old slots; each action is one undo step.

### Tables, defaults and batch tools

**Tables** (View > Tables…, Cmd/Ctrl-T) shows four tabs: Kits, INSTs,
Samples and Pads (this kit). Click a heading to sort. Shift/Cmd-click to pick
many rows. Double-click a cell to set that column on every picked row.
Right-click for "Edit N items", "Set to default" and the tab's actions.

The **Filter** box takes plain words (match anywhere) and column filters:
`level<50`, `level>=80`, `name:snare` (contains), `category=Snare`,
`mode!=Normal`. Toggles hide Init Kits, show only unused INSTs, or only the
current kit's INSTs.

**Set to default.** Right-click any parameter row on the screen for Edit…,
Set to default, Copy value and Paste value.

**Waveform editor** (Samples table, right-click > Waveform editor). Drag S
(start) and L (loop). E marks where Crop cuts: a sample's End is tied to its
WAV length, so it only changes by cropping. Fade in/out, Normalize, Zoom
(wheel) and Play. Each WAV change keeps the old file for undo.

**Level-match** (INSTs table or Block Layout right-click) measures each WAV,
evens out round robins within a layer and spaces the layers in even dB
steps. **Humanize round robins** lowers each round robin's level by a random
0..N. **Velocity curve presets** (VELOCITY page > Curve preset, or the INSTs
table): Linear, Natural, Soft touch, Hard touch, Compressed, No dynamics.

**Kit templates.** Kits table > "Save layout as a kit template…" stores which pad each drum
role (kick, snare, hats, toms…) uses. Settings > Kit template for imports
picks the one folder imports use, and "Arrange by kit template" reorders a kit's
pads to match.

**Compare** two kits or two INSTs side by side, with "Only differences", and
copy picked rows A to B or B to A. **Batch rename** (find/replace, regex,
prefix, suffix, case) shows a preview before it changes anything.

**OSC2 on / off.** On the INST pages, the OSC2 ON / OFF switch at the top
right turns the INST's second oscillator on or off in one click. The pad
right-click menu has "Turn its OSC2 off / on" too. Turning it off keeps the
OSC2 blocks, so turning it back on brings them back.

### Connected mode (MPS-10 over USB MIDI)

Plug the MPS-10 into the computer with USB and open **Device > Connected
mode** (Cmd/Ctrl-K), or click "MPS-10 not connected" at the top right. The
first time, install the MIDI packages in Terminal:
`pip3 install mido python-rtmidi`.

Pick the MPS-10's port under Send to / Listen to and press Connect. The
editor only picks MPS-10 ports by itself, and it sends nothing until the
MPS-10 answers ("Connected to the MPS-10 ... system 2.01"). If the MPS-10 is
unplugged or switched off, the editor says so and reconnects when it comes
back. Three
switches decide what follows what:

- **Picking a kit here switches the MPS-10 to that kit.** The editor sends
  Bank Select (user) and Program Change. On the MPS-10, turn on UTILITY >
  MIDI > "Enable Control/Program Change Tx/Rx", and set the MIDI channel in
  the window to the one shown there (10 by default).
- **Live edits.** The editor sends the current kit and the user INSTs on
  its pads to the MPS-10's edit buffer as you change them, so you hear
  edits right away on the device. Only what changed is sent. Live edits
  are not stored on the device until you write them.
- **Changing the kit on the MPS-10 picks it here too.**

**Write INST / Write kit to MPS-10** store the editor's INST or kit in the
device's memory (it asks first). **Get MPS-10's kit** loads the device's
current kit into the editor's current kit slot (Undo puts it back).

Samples (the audio) cannot go over MIDI. The MPS-10 must already have the
bank's samples, so import the bank from a USB flash drive first and keep
editing the same bank.

### Saving to a USB flash drive

**File > Save to USB flash drive…** (also on UTILITY / DATA) writes the bank
the way the MPS-10 reads it:

```
<drive>/MPS_10/ALL_DATA2/<Name>/
    user_*.dat, startup_param.dat, LOOPER/, SAMPLE/0000.WAV ...
```

![Save to USB flash drive](docs/usb_export.png)

- The owner's manual says `ALL_DATA`, but the folders the device itself
  writes with system 2.x are `ALL_DATA2` (and `UTILITY2`), so that is used.
- It writes the editor's current state, unsaved edits included, with fresh
  checksums. The editor's backups and macOS hidden files (`.DS_Store`, `._*`)
  are left out. A folder with the same name is replaced after you confirm.
- Names: letters, numbers, space, `_` and `-`, up to 16 characters.
- Format the drive on the MPS-10 first (UTILITY > Format), as the manual asks.
- On the MPS-10: UTILITY > Import & Export > All User Data > Import > Folder:
  pick the name > Execute. This replaces **all** user data on the device, so
  export the device's own data first if you want to keep it.

### Hearing pads, the menus and STOP ALL

![Settings menu and STOP ALL](docs/sound_menu.png)

Clicking a pad plays it. The editor works out what the MPS-10 would play at
that velocity: the velocity layer, the next round robin, which OSC sounds
(OSC1 / OSC2 velocity levels) and the INST, OSC, block and pad levels. The
status bar shows which block and WAV played. It uses the computer's own
player (`afplay` on macOS, `paplay` / `aplay` on Linux, `winsound` on
Windows), so nothing needs installing. It is a preview: transpose, tune,
envelopes, filters and effects are not applied, and preset INSTs can't be
played because their sounds live inside the MPS-10.

- **Repeat INSTs** (loops) keep playing; click the pad again to stop it.
- **STOP ALL** (lower right, or Space) stops everything. Its LED is lit while
  something plays.
- **Settings** menu: turn pad sounds on or off, set the click velocity
  (from where you click, the default: bottom of the pad soft, top loud; or
  a fixed value),
  use the pad's own Fixed Velocity when it has one, cycle round robins, and
  the volume. These are remembered in `settings.json`.
- **File** menu: open, write (Ctrl/Cmd-S), save copy, revert, backup and the
  imports.
- Menu items and buttons that cannot do anything right now are grey: most of
  File and Edit until a bank is open, Revert with nothing changed, Paste with
  nothing copied, and the Device items until the MPS-10 is connected. Anything
  else that cannot work says why in the status bar at the bottom.

### Side panels: library and inspector

![Library and inspector panels](docs/side_panels.png)

**Library (left).** The BROWSE tab shows kits, INSTs and samples, each in
its own list. Click one to go to it: a kit opens on the KIT page, an INST on
the INST page. A click on a sample selects it and plays it (its details
show below); double-click it to open SAMPLE EDIT. Whatever the editor shows is selected
in the lists (clicking a pad selects its INST and that INST's sample). The
current kit's INSTs and samples are listed first, marked ●. Below the lists,
the details say where the item is used: which INST blocks play a sample and
which kit pads those INSTs are on, or which pads play an INST. Tick
**unused** to list only INSTs on no pad and samples no INST plays (they only
take up memory). The search box filters all lists. The FILES tab browses a
folder of WAVs on your computer.

Drag from any list:
- an INST onto a pad: the pad plays it;
- a sample, or a WAV from FILES, onto a pad: a new INST is made from it and
  put on the pad (a WAV is imported first);
- a sample or WAV onto a block on the LAYOUT page (on the LCD or in the
  inspector): that block plays it.

**Inspector (bottom).** The selected pad's PAD EDIT values, its INST's
VELOCITY curve and Block LAYOUT, and the kit's effects side by side under
the unit, all at once with no EDIT/EXIT paging. They are the same pages as
on the LCD, so dragging and editing work the same. Scroll sideways (scroll
bar, or Shift + mouse wheel) to reach the sections that don't fit.

**Resizing.** The window can be any size. Drag the dark dividers between
the library, the unit and the inspector to give each more or less room.
When the unit doesn't fit, it scrolls (mouse wheel, or Shift + wheel
sideways). Scroll bars stay hidden until they're used: they appear while
the pointer is over something that can scroll, and fade out again after a
moment.

**View** menu: show or hide either panel (remembered).

### Turning pads on and off

A pad is OFF when it plays no INST. To turn one on or off:

- right-click it (Ctrl-click on a Mac) and pick **Turn PAD n ON / OFF** or
  **Choose INST for PAD n...**;
- or select it and press `O`;
- or click the **Pad On/Off** switch on PAD EDIT (it is in the inspector
  too).

Turning a pad back ON gives it the INST it had before it was turned off. If
it never had one, it gets the INST you are editing, and if there is none
the editor asks which INST to use. In INST mode, an OFF pad's page also
offers **Put INST on PAD n**. Every change can be undone.

### Two layouts

**View > Layout** switches between two looks (the choice is remembered):

- **MPS-10 panel** (default): pads arranged like the device, the screen in
  the middle with knobs and hardware-style buttons.
- **Compact**: pads 1-10 in one row across the top, A-D, the pedal and
  STOP ALL in a second row, and a larger screen below with a column of
  plain buttons (MODE, PAGE ◀ ▶, VALUE − + and Enter, Edit / Exit, record
  Prev / Next, Write).

![Compact layout](docs/layout_compact.png)

The library and inspector panels, drag and drop, and undo work the same in
both.

### Library view

**View > Library view** (Cmd+B, or Ctrl+B) replaces the device's screen and
pads with three lists side by side: **Kits**, **Instruments** and
**Samples**. The same shortcut goes back. The choice is remembered.

![Library view](docs/library_view.png)

- **The lists are linked.** Pick a kit and the other two show what is in it.
  Pick an instrument and the samples list shows its layers from hard to soft
  hits, with the velocity range of each. Pick a sample and everything that
  uses it stays bright while the rest fades. **Show everything** (or Esc)
  clears that.
- **Sorted by drum.** Kicks, snares, toms, hi-hats and so on each have a
  colour, guessed from the name. Takes of one drum (`SNARE_V1`, `SNARE_V2`
  ...) fold into one line. The small button above a list sorts it by name,
  number or size instead.
- **The coloured bar** on an instrument is its velocity layers, soft on the
  left and hard on the right. Rows inside it are round robins.
- **Search** (Cmd+F) looks in all three lists. A kit is also found by the
  instruments on it. **In use / Not used** means reachable from a kit.
  **Needs attention** lists instruments without samples or silent on soft
  hits, samples without a WAV, and kits that play a deleted instrument.
- **Click** an instrument or sample to hear it, Space to stop or play again.
  Arrow keys move through a list, Left / Right go to the next one.
- **Change values where you see them.** Drag a bar sideways, or click it and
  type (Up / Down step, Tab goes to the next number, Esc cancels). Click a
  choice to switch or pick it. Right-click a value to set it to its default.
  Every change is one undo step.
  - Kits and instruments have their **Level** in the list.
  - The layers of an instrument have the velocity they start **from**, their
    **Level**, **⇄** to use another sample and **✕** to take it out (the
    sample stays in the bank). A right-click can add another take.
- **Drag a sample** onto a layer to replace that sample, or onto an
  instrument to add it as a new softest layer. Drag one layer onto another
  and they trade places.
- **At the bottom left** is where each instrument sits in the open kit, with
  its level, pan, choke mode and pitch. Drag an instrument or sample there to
  put it in that place, or drag one place onto another to swap them. Several
  samples become one instrument, the first one loudest.
- **At the bottom right** are the name and all the settings of what you
  picked: a kit with its effects; an instrument with what the open kit does
  to it; a sample with its layer. With several picked, a change goes to all
  of them, and – means they differ. Drag an edge in the big velocity bar to
  move it, or click the bar to hear that velocity. Drag the start (or loop)
  line in a waveform. An instrument that is not in the open kit shows a
  button for each place, so one click puts it there.
- **More** (or a right-click) has copy, paste, duplicate, batch rename,
  delete and the rest of the Tables actions. Drag the line above the bottom
  part to give it more or less room.
- A double-click opens the item with all its settings in the full editor.

### Undo and redo

Every change can be undone: **Edit > Undo** (Ctrl+Z, or Cmd+Z on a Mac),
**Edit > Redo** (Ctrl+Shift+Z / Cmd+Shift+Z, or Ctrl+Y), or the **Undo** /
**Redo** buttons at the top right. The menu says what will be undone, for
example "Undo Change PAD Level" or "Undo Delete INST U0003".

- It covers value changes, names, dragging velocity points and blocks,
  drag and drop from the library, pasting pads, new INSTs, every import,
  and deletes. Turning a knob or dragging counts as one step.
- Undo jumps back to the kit, pad and page where the change was made.
- An import's WAV files are put aside on undo (in
  `_mps10_backups/undo_trash/`) and put back on redo, so sample numbers stay
  gap-free.
- Deleting a sample saves the bank straight away, so undoing or redoing it
  saves again too.
- Undo works on unsaved and saved changes alike; after undoing past a save,
  press WRITE to save the result. Opening another bank or **Revert** clears
  the history.

How it works: each action is a command (`utilities/mps10_undo.py`) holding
exactly the bytes it changed in the .dat buffers, plus any file moves.

### Deleting kits, INSTs and samples

Right-click a kit, INST or sample in the library (Control-click works on a
Mac too) for **Go to**, **Play** and **Delete**. Each delete first says what
else will change:

- **Kit:** the kit is reset to an empty "Init Kit". The MPS-10 always has 100
  user kits, so the slot stays. Saved when you press WRITE.
- **INST:** the slot is emptied the way the device leaves an unused INST, and
  every kit pad that played it is switched OFF. Its samples stay. Saved when
  you press WRITE.
- **Sample:** the samples after it move down one number (record and
  `SAMPLE/NNNN.WAV` together) so the numbering stays without gaps, like the
  device writes it. INST blocks that used a moved sample are renumbered, and
  blocks that played the deleted one are left empty. WAV files are renamed,
  so the bank is **saved straight away**, together with any other unsaved
  edits. A snapshot of every .dat is taken first, and the deleted WAV is
  kept in `_mps10_backups/deleted_samples/`.

### Building INSTs and kits from WAV files

**New INST from WAVs…** (INST page, SAMPLE page) — pick 1-16 WAVs. A preview
shows where each file lands before anything is written:

![New INST from WAV files](docs/import_quick.png)

- *Files are* — **auto-detect** reads velocity tags from the names (`_V3`, or a
  folder called `… V3`) and treats `_a`/`_b`/`_c` tails as round robins;
  untagged files become one velocity layer each, softest first in name order.
  **velocity layers** / **round robins** force one or the other.
- Each OSC has 8 blocks (A-H). Layer 1 is the loudest, as in the device's own
  INSTs (layer 1 from velocity 113, layer 8 from 1). Blocks left over after
  one per layer become extra round robins, loudest layers first.
- **Use OSC2 for more than 8 files** (*experimental*) puts the soft layers on
  OSC2 and the loud ones on OSC1, and uses the OSCs' velocity levels so only
  one sounds at a time. Not yet confirmed on the device: untick it for a
  plain 8-block INST.
- The WAVs are copied into `SAMPLE/NNNN.WAV` (number = sample index), sample
  records are made, and the INST and samples go into the chosen category
  (created if needed). Samples already in the bank with the same name and
  length are reused. *Assign to PAD n* puts the INST on the selected pad.

**Import a folder…** (INST page, UTILITY / DATA) — pick a folder such as a
drum library. Every instrument folder becomes one INST:

![Import a folder of WAVs](docs/import_batch.png)

- a folder of velocity sub-folders (`KICK/KICK V1 … KICK V11`) = one INST;
- a folder of WAVs = one INST; loop folders (`LOOP` in the path, or names
  with `_86_BPM`) give one Repeat INST per loop, unticked to start with.
- Rename an INST by clicking its name; untick what you don't want.
- **Make kits named …** lays the drums out like the preset kits: pad 1 snare,
  2 rim, 3 kick (doubled on trigger A), 4-6 toms, 7 crash, 8 ride, 9 open hat,
  10 closed hat, pedal hi-hat foot; the rest fill B-D and any free pads. The
  *Kit pad* column shows where each will go (`K2 7` = pad 7 of the second
  kit). Kits go into empty kit slots (an untouched "Init Kit" counts as
  empty).

![The imported kit](docs/import_kit_after.png)

Nothing is written until **WRITE**. **Revert** also deletes the WAVs the
import copied. WRITE and **Save copy** both recompute the `.dat` checksums
(§7). **Save copy** is still the safest first test: it writes a complete bank folder (the `.dat` files plus `SAMPLE/` and the
rest), which you can put on the device under `MPS_10/ALL_DATA2/` as a new
bank to load.

**Names that come from the Korg docs.** Effect types and the names of their
parameters (Insert FX / Main FX pages) come from `MPS10_MIDIFXimp.txt`. Preset
INST names on the pads come from the preset-list PDF, in printed order; that
order is *assumed* to be the INST number and is shown with a trailing `?`
until it is confirmed on the device. Both are generated into `mps10_presets.py`
by `utilities/gen_presets.py`.

**Things it does not do (yet):** play sounds, edit preset INSTs (they live in
the device ROM).

## 4. What you can edit

- **Samples** — Name, **Start / End / Loop Point**, Loop On/Off, Beat, Measure,
  BPM (×100), Category. *The spec marks Start/End/Loop "cannot be changed" via
  the device's own editor, but this tool writes the bytes directly, so they are
  editable here.* End Point is also the key that resolves a sample to its WAV
  (`End + 1 == frames`), so editing it changes which WAV the sample points at.
- **Instruments** — Name, INST Level, Transpose, BPM Base Block, OSC2 On/Off,
  Category, and every OSC 1 / OSC 2 field: Trigger Type, Mono/Poly, Level,
  Master Tune, Velocity Response, Velocity1-3, Level1-3, Curve A/B, the 8
  velocity layers (Velocity Bottom + Round Robin), the 8 sample blocks A–H
  (Sample Number, Level, Transpose, Tune, Envelope, Attack, Decay, Decay Curve)
  and Block DISP A–H.
- **Kits** — Name, KIT Level, BPM Base PAD, all Continuous-Control (CC) filter /
  effect / transition fields, Assignable Switch 1-2, Assignable Pedal, Kit EQ
  (IFX1 / IFX2 / Main), Insert Effects 1-2, Master Effects (Master / MFX Reverb /
  MFX Filter), and the 15 pads (Instrument Number, Level, Pan, Pitch Offset,
  Effect Assign, Mode, Decay, OSC routing, Fixed Velocity).
- **Categories** — Name (and the valid/invalid Flag).

Enums are stored as single bytes; BPM is stored ×100.

## 6. How editing works (safety model)

The bank is held **in memory as a `bytearray`**. Editing a field writes only the
exact bytes that field owns; reserved regions are **preserved verbatim**. A wrong guess about one field can never corrupt the rest
of the bank.

- **On load** a full `.dat` snapshot is taken (`_mps10_backups/<ts>_load/`).
- **Save** replaces each file after a per-file `.bak`. If the drive is full or
  unplugged, the old file and your edits are both kept.
- **Save Copy…** writes the edited `.dat` files to a folder you choose — use
  this to test an import on the device *before* overwriting the bank. If
  the folder already holds other files, the copy goes into a new
  `<bank> copy` folder in it; if it holds a bank, you are asked first.
- **Revert** reloads from disk, discarding unsaved changes.
- **Save** and **Save Copy…** recompute the `0x10` checksum
  (`mps10_format.recompute_checksum`), so the device accepts the files. If a
  file on disk already has a wrong checksum (for example one saved by an older
  version of this editor), the status bar names it and **Save** rewrites it.
  `python3 utilities/mps10_checksum.py check <bank>` / `fix <bank>` does the same from
  the command line.

---

## 7. What we know so far

### File format (confirmed)

- **Header — 512 bytes**, then fixed-size records:
  - `0x00` magic · `0x04` payload size (`count × record size`) · `0x08` object
    version · `0x0C` record count · `0x10` **16-bit checksum** (below).
- **Magics / records:**

  | Kind | File | Magic | Version | Record | Count |
  |---|---|---|---|---|---|
  | Sample | `user_sample.dat` | `iSMP` | 0 | 64 B | 10000 |
  | Instrument | `user_instrument.dat` | `iIST` | 2 | 544 B | 2000 |
  | Kit | `user_kit.dat` | `iUKT` | 2 | 880 B | 100 |
  | Inst category | `user_instcategory.dat` | `iICT` | 0 | 26 B | 128 |
  | Sample category | `user_samplecategory.dat` | `iSCT` | 0 | 26 B | 128 |

- **Namespaces** (MIDI-impl note *8): samples `0x2400–0x4B0F`, instruments
  `0x0BB8–0x1387` (user) / `0x1388–0x1B57` (expansion), kits `0x064–0x0C7`.
- **Field layout** comes from `MPS10_MIDIimp.txt`, where "Parameter No." equals
  the byte offset within a record. Every documented field is mapped in
  `mps10_format.py`; the field tables are verified in-range and non-overlapping
  by the test suite.
- **Record validity** is a single Flag/Type byte (`0x00` valid, `0xFF`
  invalid) at offset 43 (sample), 29 (instrument), 26 (kit), 24 (category).

### Sample → WAV resolution (confirmed)

Each sample's **End Point** (offset 28, a frame count) identifies its WAV. All
32 WAVs in `SAMPLE/` have unique frame counts, so the mapping is unambiguous —
the editor resolves sample → WAV, instrument block → sample → WAV, and
kit pad → instrument automatically (shown in the library panel's details).

### The checksum — solved

The 16-bit value at `0x10` is an **Internet-style checksum** of the payload
(everything after the 512-byte header): add the payload up as little-endian
16-bit words, fold the carry back into the low 16 bits once (not repeatedly,
unlike RFC 1071), invert. A file with the wrong value makes the whole All User
Data import fail with "Import Error". It matches every
device-made `.dat` in the exports (details in `korgmps10.md` §7). The editor
writes it on every save.

---

## 8. Limitations & open questions

- **Start / End / Loop Point edits may be ignored by the device** — the spec marks
  them "cannot be changed" via the device's own editor. This tool writes the bytes
  directly, but the device may still derive or override them; End Point also keys
  the sample→WAV resolution, so changing it repoints the sample.
- **Some enum labels are best-effort** — e.g. the Beat options (five groups of
  24) are a reasonable reading of the spec, not independently verified against
  the device.
- **Backups cover the `.dat` files only** — the `SAMPLE/*.WAV` audio is not
  copied (it's large and separate); the `.dat` files are the device state.

---

## 9. Typical workflow

1. **Launch** `python3 mps10_gui.py`. A restore point is snapshotted
   automatically before anything else.
2. **Pick** a kit, INST or sample in the library on the left, or press a pad.
   Build new content with the WAV, folder or preset imports in the File menu.
3. **Edit** on the LCD pages or in the inspector below the unit. Changes go
   straight into the in-memory bank and the status bar shows what's unsaved.
4. **Check** the library details to see which WAV / INST each block and pad
   uses, and right-click to delete what you no longer need.
5. **Save to USB drive** (or Save copy), load it on the MPS-10, and **test the
   import** before overwriting your bank.
6. If the device accepts it, **WRITE** saves in place.
7. To undo everything, **Revert** (unsaved) or restore from
   `_mps10_backups/<snapshot>/`.

---

## 10. Further reading

- **`korgmps10.md`** — the full technical reference: byte-level format, the
  checksum (§7), the MIDI-implementation legend, and §14
  (backups & tests).
- **`tests/`** — `unittest` tests covering the format model, the Bank
  edit/backup/save behaviour, the checksum, record creation, imports, the
  editor and its side panels, USB export and deletes.
- **`MPS10_MIDIimp.txt`** (`…/KorgMPS10/`) — the authoritative binary-format
  spec the field tables were derived from.
- **`utilities/backup_bank.py`** — `--list` to see snapshots, plain run to make one.
