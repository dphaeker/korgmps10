# korgmps10
Python GUI to edit the Kit, Inst, Samples of a Korg MPS-10 user export by directly editing the .dat files.

The editor looks and works like the MPS-10's own front panel: the pads show
what they play, and an LCD with the device's pages (KIT, PAD EDIT, CC PAD, EQ,
Insert/Main FX, INST, Velocity, Block Layout, Block Edit, SAMPLE) is driven by
the KIT / INST / SAMPLE / UTILITY buttons, EDIT / WRITE / EXIT and the VALUE
knob.

![Front-panel editor](docs/editor_pad_edit.png)

Click a pad to hear it (user INSTs, through the computer's own audio
player); STOP ALL at the lower right stops loops. It can also build INSTs
and kits straight from WAV files: **New INST from
WAVs…** turns 1-16 files into one INST (velocity layers and round robins
detected from the names), and **Import a folder…** turns a whole drum library
into INSTs and kits laid out like the preset kits. See the guide.

```bash
python3 mps10_gui.py                 # front-panel editor
python3 mps10_gui.py /path/to/bank   # open a specific ALL_DATA2/<name> folder
python3 mps10_gui_classic.py         # the older list/form editor
```

Saving recomputes the 16-bit checksum in each `.dat` header, so the MPS-10
accepts edited files. To check or repair the checksums of a bank by hand:

```bash
python3 mps10_checksum.py check /path/to/bank
python3 mps10_checksum.py fix   /path/to/bank   # backs up each file first
```

To see a bank as text (every sample, INST and kit, what links to what, and
a list of problems), or compare two banks field by field:

```bash
python3 mps10_report.py /path/to/bank [--full] > bank.txt
python3 mps10_report.py diff /path/to/bankA /path/to/bankB
```

Only the Python standard library is needed (Tkinter included). See
[`mps10_gui_guide.md`](mps10_gui_guide.md) for how to drive it.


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

Machine-specific folder locations live in `settings.json` (**gitignored**) — copy
`settings.example.json` to it and set `korgmps10_dir` to your Korg MPS-10 export
folder. `DEFAULT_BANK` and the `SAMPLE/` / `_mps10_backups/` folder names are read
from there, so no personal paths are hard-coded in the scripts. See
`mps10_gui_guide.md` §1.

## License

Open source under the **MIT License** — see [LICENSE](LICENSE).

Copyright (c) 2026 davidhaeker. Provided "AS IS", without warranty of any kind —
see the Disclaimer above.
