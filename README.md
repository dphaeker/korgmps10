# korgmps10
Python GUI to edit the Kit, Inst, Samples of a Korg MPS-10 user export by directly editing the .dat files. 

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
