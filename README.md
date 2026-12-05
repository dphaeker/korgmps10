# korgmps10
Python GUI to edit the Kit, Inst, Samples of a Korg MPS-10 user export by directly editing the .dat files. 

## Settings

Machine-specific folder locations live in `settings.json` (**gitignored**) — copy
`settings.example.json` to it and set `korgmps10_dir` to your Korg MPS-10 export
folder. `DEFAULT_BANK` and the `SAMPLE/` / `_mps10_backups/` folder names are read
from there, so no personal paths are hard-coded in the scripts. See
`mps10_gui_guide.md` §1.
