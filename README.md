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
- **Inspector panel (right).** The selected pad, its INST's velocity layers
  and block layout, and the kit's effects together, without paging.
- **Drag and drop.** Drag a sample, WAV file or INST onto a pad, a sample
  onto a layout block, velocity points on the velocity graph, and blocks
  around the layout grid.
- **Hear it.** Click a pad to hear it through the computer's speakers.
  STOP ALL (or Space) stops loops.
- **Build from WAVs.** New INST from 1-16 WAVs (velocity layers and round
  robins detected from file names), import a whole drum library folder into
  INSTs and kits (pads 1-10 first, hi-hats choke each other), or import an
  Ableton drum rack preset (.adg).
- **Save to a USB flash drive** in the folder layout the MPS-10 expects.
- **Safe by default.** A backup of every `.dat` is taken when a bank is
  opened, each save backs up first, and checksums are recomputed so the
  device accepts the files.

## Quick start

Only the Python standard library is needed (Tkinter included).

```bash
cp settings.example.json settings.json   # then set korgmps10_dir in it
python3 mps10_gui.py                     # open the default bank
python3 mps10_gui.py /path/to/bank       # or a specific ALL_DATA2/<name> folder
```

See [`mps10_gui_guide.md`](mps10_gui_guide.md) for how to drive it, and
[`korgmps10.md`](korgmps10.md) for the file format notes.

## Repository layout

| Path | What's there |
|---|---|
| `mps10_gui.py` | The editor |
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

Take or list backups by hand:

```bash
python3 utilities/backup_bank.py [/path/to/bank] [--list] [--force]
```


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

## License

Open source under the **MIT License** — see [LICENSE](LICENSE).

Copyright (c) 2026 davidhaeker. Provided "AS IS", without warranty of any kind —
see the Disclaimer above.
