# korgmps10
A Python editor for the Korg MPS-10's kits, INSTs and samples. It works
directly on the `.dat` files of an "All User Data" export
(`MPS_10/ALL_DATA2/<name>/`) and writes them back so the device imports them.

![The editor with the library and inspector panels](docs/side_panels.png)

## What it does

- **Looks like the MPS-10.** The pads show what they play, and an LCD shows
  the device's own pages (KIT, PAD EDIT, CC PAD, EQ, Insert/Main FX, INST,
  Velocity, Block Layout, Block Edit, SAMPLE), driven by the KIT / INST /
  SAMPLE / UTILITY buttons and the VALUE knob.
- **Library panel (left).** Kits, INSTs and samples in their own lists.
  Clicking one goes to it, and the current kit's INSTs and samples are listed
  first. Details show where each item is used, and an "unused" filter finds
  leftovers. Right-click to go to, play or delete an item. A FILES tab browses
  WAVs on disk.
- **Inspector panel (bottom).** The selected pad, its INST's velocity
  layers and block layout, and the kit's effects side by side, without
  paging.
- **Layer list** (INST > LIST): every block in one table. Pick several to
  remove, set their level or sample, or add WAVs as round robins or layers.
- **Tables** (View > Tables…, Cmd/Ctrl-T): every kit, INST, sample and the
  current kit's pads in sortable tables with a filter box (`level<50`,
  `name:snare`). Pick many rows, double-click a cell to edit them
  all, right-click to set to default, rename, compare, level-match and more.
- **Connected mode** (Device menu, Cmd/Ctrl-K): with the MPS-10 plugged in
  over USB, picking a kit in the editor switches the device's kit, and kit
  and INST edits play on the device as you make them. Needs
  `pip3 install mido python-rtmidi`.
- **Factory sounds** (library FACTORY tab): the MPS-10's built-in INSTs and
  samples by category, like Korg's web editor. Their names come from the
  device itself: connect it and pick Device > Read factory sounds from the
  MPS-10 once (a minute or two; kept in `factory_catalog.json`). Click one
  to hear it on the MPS-10, drag a factory INST onto a pad, or a factory
  sample onto a LAYOUT block to mix it with your own samples in a user
  INST. The block's sample picker lists them too, and plays whatever you
  move to (your WAVs on the computer, factory samples on the device).
- **Pad trigger settings** (Device > Pad trigger settings): Sensitivity,
  Threshold, Retrigger, XTalk Cancel and the per-pad velocity **Curve**
  (Linear, Exp1, Exp2, Log1, Log2, Spline, Loud1, Loud2), which the MPS-10's
  own screen does not show. Read and send them over USB, or save them into
  a bank's `user_global.dat` for an All Data import. An A/B test puts two
  curves on one pad and shows the velocities your soft hits really produce.
- **Set to default**: right-click any parameter on the screen.
- **Waveform editor** (Samples table > right-click): drag start and loop
  points, fade, normalize, crop, zoom. Every change can be undone.
- **Kit templates, A/B compare, batch rename, velocity curve presets,
  round-robin humanize and layer level-matching.** See the guide.
- **Library view** (View > Library view, Cmd/Ctrl+B): kits, instruments and
  samples as three linked lists, sorted by drum, with one search. Pick a kit
  to see what is in it, or a sample to see what uses it. Levels, velocity
  ranges, pan, effects and the rest are right there to drag or type.
- **Two layouts** (View > Layout): the MPS-10 panel, or a compact one with
  every pad across the top, a larger screen and plain buttons.
- **Resizable window.** Drag the dividers between the panels; the unit
  scrolls when the window is small.
- **Drag and drop.** Drag a sample, WAV file or INST onto a pad, a sample
  onto a layout block, velocity points on the velocity graph, and blocks
  around the layout grid.
- **Hear it.** Click a pad to hear it through the computer's speakers (a
  pad with a factory INST plays on the connected MPS-10). Click a WAV in
  the FILES tab to hear it. STOP ALL (or Space) stops loops, on the device
  too.
- **Build from WAVs.** New INST from 1-16 WAVs (velocity layers and round
  robins detected from file names), import a whole drum library folder into
  INSTs and kits (pads 1-10 first, hi-hats choke each other), or import an
  drum preset: Ableton drum rack (.adg), Logic Sampler (.exs), Logic Drum
  Machine Designer (.patch), Kontakt (.nki) or Battery 4 (.nbkt). Trigger 2
  (.tci) files cannot be read.
- **Save to a USB flash drive** in the folder layout the MPS-10 expects.
- **Undo and redo everything** (Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z), including
  imports and deletes.
- **Safe by default.** A backup of every `.dat` is taken when a bank is
  opened, each save backs up first, and checksums are recomputed so the
  device accepts the files.

## Quick start

New to this? Follow the [step-by-step guide](#step-by-step-from-the-mps-10-to-your-computer-and-back)
below instead. Only the Python standard library is needed (Tkinter included).

```bash
cp settings.example.json settings.json   # then set korgmps10_dir in it
python3 mps10_gui.py                     # open the default bank
python3 mps10_gui.py /path/to/bank       # or a specific ALL_DATA2/<name> folder
```

See [`mps10_gui_guide.md`](mps10_gui_guide.md) for how to drive it, and
[`korgmps10.md`](korgmps10.md) for the file format notes.

## Step-by-step: from the MPS-10 to your computer and back

This walks through the whole trip in plain steps. You need a USB flash drive
and a Mac or Windows computer. Set aside half an hour the first time.

> **Read this first.** Importing on the MPS-10 *replaces all* the kits,
> INSTs and samples on the device. Step 2 makes a full copy of what's on
> your MPS-10 now, so you can always put it back. Never skip it, and keep
> that copy somewhere safe.

### 1. One-time setup on your computer

1. **Install Python.** Go to [python.org/downloads](https://www.python.org/downloads/)
   and click the big yellow Download button. Open the file you downloaded
   and click through the installer.
   - On **Windows**, tick **"Add python.exe to PATH"** on the first screen
     before clicking Install.
2. **Download this editor.** At the top of this page click the green
   **Code** button, then **Download ZIP**. Open the ZIP file (double-click
   it). You get a folder called `korgmps10-main`. Move it somewhere easy to
   find, like your Documents folder.
3. **Open a terminal in that folder.**
   - **Mac:** open the Terminal app (press Cmd+Space, type *Terminal*, press
     Return). Type `cd ` (with a space after it), drag the `korgmps10-main`
     folder onto the Terminal window, and press Return.
   - **Windows:** open the `korgmps10-main` folder in File Explorer, click
     the address bar at the top, type `cmd` and press Enter.
4. **Start the editor** by typing this and pressing Return / Enter:
   - Mac: `python3 mps10_gui.py`
   - Windows: `py mps10_gui.py`

   A window that looks like the MPS-10 opens. You can close it for now.
   Next time, just repeat steps 3 and 4.

### 2. Copy your MPS-10's data onto the USB drive (export)

1. **Prepare the drive (first time only).** Plug the USB flash drive into
   the **TO MEMORY DRIVE** port on the back of the MPS-10. Press
   **UTILITY**, go to **System > USB Memory Format**, press **ENTER**, and
   press **ENTER** again to confirm.
   This erases everything on the drive, so use an empty one or copy its
   files off first.
2. Press **UTILITY** and go to **Data Management > Import & Export > All
   User Data**.
3. Turn the **METRONOME** knob to switch to the **Export** page.
4. Move the cursor to **Name**, press **ENTER**, and give the export a
   name, for example `MYKITS`.
5. Move the cursor to **Execute** and press **ENTER**, then **ENTER**
   again to confirm. Wait until it finishes. This can take a few minutes if
   you have lots of samples.

### 3. Copy it from the drive to your computer

1. Unplug the drive from the MPS-10 and plug it into your computer.
2. Open the drive. Inside you'll find `MPS_10` > `ALL_DATA2` > `MYKITS`
   (the name you chose).
3. Copy the whole `MYKITS` folder onto your computer, for example into
   Documents. Then make **a second copy** and name it something like
   `MYKITS original`. Don't edit the original copy. It's your safety net.

### 4. Edit on the computer

1. Start the editor (step 1.3 and 1.4).
2. Choose **File > Open bank...** and pick your copied `MYKITS` folder (the
   one that has `user_kit.dat` inside).
3. Make your changes:
   - Click a pad to hear it. Click kits, INSTs and samples in the list on
     the left to jump to them.
   - **File > New INST from WAVs...** builds an instrument from your own
     WAV files. **File > Import WAV folder...** turns a whole folder of
     drums into instruments and kits. **File > Import drum preset...**
     reads an Ableton (.adg), Logic Sampler (.exs), Kontakt (.nki) or
     Battery 4 (.nbkt) preset; **File > Import Logic Drum Machine Designer
     .patch...** picks a .patch folder.
     The import dialog's **Balance levels** option (on by default) raises
     quiet drums such as hi-hats, which sample packs record far below the
     kick, with one gain per INST on the imported WAV copies. For kits
     already in the bank use **Edit > Balance levels of this kit** or
     right-click kits in the left-hand list.
   - Right-click something in the left-hand lists to delete it.
4. Press **WRITE** (or Ctrl+S / Cmd+S) to save. The editor makes a backup
   first every time.

### 5. Put the edited data on the USB drive

1. Plug the USB drive into your computer.
2. Choose **File > Save to USB flash drive...**, pick the drive, and give
   it a name, for example `MYKITS2`. Use a new name, so the export from
   step 2 stays on the drive too.
3. **Eject the drive before you unplug it.** On a Mac, click the eject
   arrow next to the drive in Finder. On Windows, right-click the drive in
   File Explorer and choose **Eject**. Pulling it out without ejecting can
   leave half-written files.

### 6. Load it on the MPS-10 (import)

1. Plug the drive into the MPS-10's **TO MEMORY DRIVE** port.
2. Press **UTILITY** and go to **Data Management > Import & Export > All
   User Data**. Stay on the **Import** page.
3. Move the cursor to **Folder**, press **ENTER**, turn the **VALUE** knob
   to pick `MYKITS2`, and press **ENTER**.
4. Move the cursor to **Execute**, press **ENTER**, then **ENTER** again to
   confirm. **Don't press EXIT or switch off while it runs.** Cancelling
   halfway resets the MPS-10 to factory settings.
5. Play your kits.

### If something goes wrong

- **"Import Error" or the kits look wrong:** import your original export
  (`MYKITS` from step 2) the same way as in step 6. That puts everything
  back the way it was.
- **The drive doesn't show up on the MPS-10:** format it on the MPS-10
  (step 2.1). Some drives don't work with the MPS-10, so try another one.
- **"This is not an MPS-10 bank" or "cut short" when opening:** pick the
  folder with your export's name inside `MPS_10/ALL_DATA2` (picking the drive
  itself works when it holds only one bank). "Cut short" means a file was not
  copied completely, so copy the folder from the drive again.
- **A WAV is skipped as "32-bit float":** export it from your music program
  as 24-bit PCM.
- **`settings.json` is not used after you edited it:** there is a typo in it.
  In Windows paths write `/` or `\\` instead of `\`. The editor keeps the
  broken file as `settings.json.bad`.
- **`python3` or `py` is "not found":** Python isn't installed yet, or on
  Windows "Add python.exe to PATH" wasn't ticked. Run the installer again.
- **Undo an edit on the computer:** **File > Revert unsaved edits** throws away unsaved
  changes. Every save and every time a bank is opened, a backup goes into
  the bank's `_mps10_backups` folder.
- More detail on every screen of the editor is in
  [`mps10_gui_guide.md`](mps10_gui_guide.md).

## Repository layout

| Path | What's there |
|---|---|
| `mps10_gui.py` | Starts the editor |
| `gui/` | The editor's window code, split by job: `theme`, `widgets`, `dialogs`, `pages/` (LCD screens per mode), `panels`, `tables`, `wave_editor`, `connected`, `controllers/` (history, files, pads, sound, blocks, clipboard, drag and drop, tools, MIDI) and `app.py`. See `gui/__init__.py` |
| `utilities/` | Everything else: the data model (`mps10_format.py`, `mps10_bank.py`), imports, USB export, deletes, usages, audio, backups, and the command-line tools below |
| `tests/` | The test suite (`python3 tests/run_all.py`; GUI tests skip without Tkinter or a display) |
| `docs/` | Screenshots |
| `mps10_gui_guide.md` | User guide |
| `korgmps10.md` | Format and reverse-engineering notes |

## Command-line tools

Check or repair the 16-bit checksum in each `.dat` header:

```bash
python3 utilities/mps10_checksum.py check /path/to/bank
python3 utilities/mps10_checksum.py fix   /path/to/bank   # backs up each file first
```

See a bank as text (every sample, INST and kit, what links to what, and a
list of problems), or compare two banks field by field:

```bash
python3 utilities/mps10_report.py /path/to/bank [--full] > bank.txt
python3 utilities/mps10_report.py diff /path/to/bankA /path/to/bankB
```

Show or change pad trigger settings in a bank (or a `.syx` Utility dump):

```bash
python3 utilities/mps10_trigger.py show /path/to/bank
python3 utilities/mps10_trigger.py set  /path/to/bank 10 curve=Log2 sens=100 thr=0 xtalk=off
python3 utilities/mps10_trigger.py set  /path/to/bank all xtalk=off
```

List the factory sounds, or read their names from a connected MPS-10
without the editor:

```bash
python3 utilities/mps10_factory.py read
python3 utilities/mps10_factory.py show snare
```

Take or list backups by hand:

```bash
python3 utilities/backup_bank.py [/path/to/bank] [--list] [--force]
```

## MCP server (let Claude read and edit a bank)

`utilities/mps10_mcp.py` is a small MCP server with no dependencies beyond
Python. It keeps token use low: six tools with short schemas, and plain-text
replies with one line per item.

| Tool | What it does |
|---|---|
| `banks` | Bank folder names under `ALL_DATA2` |
| `ls kind [q]` | `i name` per kit, INST or sample (`q` filters names; Init Kits hidden) |
| `get kind i [k] [all]` | Fields as `key=value`, only those changed from the device default unless `all`; `k` is a key prefix such as `pad3_` or `osc1_` |
| `set kind i v` | Sets fields (`{"level": 90, "pad0_inst": "U3"}`) and saves at once with a `.bak` backup; `U3` = user INST 3, `S5` = user sample 5 |
| `uses kind [i]` | Which INSTs and kits use a sample or INST; without `i`, the unused ones |
| `check [fix]` | Problems that would make the device's import fail; `fix` rewrites bad checksums |

Indices are 0-based slots, as in `mps10_report.py`. Each tool takes an
optional `bank` (a folder path or a name under `ALL_DATA2`); without it the
`default_bank` from `settings.json` is used.

Claude Code:

```bash
claude mcp add mps10 -- python3 /path/to/korgmps10/utilities/mps10_mcp.py
```

Claude Desktop (`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{"mcpServers": {"mps10": {"command": "python3",
  "args": ["/path/to/korgmps10/utilities/mps10_mcp.py"]}}}
```

Close the editor (or reload the bank in it) after the server has saved
changes, so neither one writes over the other.


## ⚠️ Disclaimer & Liability

**This software is experimental and has NOT been tested.** It directly edits the
binary `.dat` files of a Korg MPS-10 "ALL DATA" user bank.

**Warning: using this software may brick your Korg MPS-10** or otherwise corrupt
your bank or instrument data. Always keep backups before using it.

It is provided "AS IS", without warranty of any kind, express or implied. **By
using this software you agree that no one can hold the author responsible** for
any claim, damages or other liability — including a bricked MPS-10 or lost data
— arising from, or in connection with, the software or its use.

## Settings

Machine-specific folder locations live in `settings.json` in the top folder
(**gitignored**). Copy `settings.example.json` to it and set `korgmps10_dir`
to your Korg MPS-10 export folder. The default bank, the `SAMPLE/` and
`_mps10_backups/` folder names and the editor's View / Settings choices are
kept there, so no personal paths are hard-coded. See `mps10_gui_guide.md` §1.

## Logs

Each run of the editor writes one log file to `output/` in the top folder
(`output/mps10_YYYYMMDD-HHMMSS.log`, **gitignored**). It lists what you did:
menu picks, opening / saving / importing, page and kit changes, every edit
with the records it changed, undo / redo, sounds played, MIDI events and any
error with its traceback. The newest 10 logs are kept and older ones are
deleted when the editor starts. There is no size limit.

## License

Open source under the **MIT License** — see [LICENSE](LICENSE).

Copyright (c) 2026 davidhaeker. Provided "AS IS", without warranty of any kind —
see the Disclaimer above.
