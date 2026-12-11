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
python3 mps10_gui.py            # front-panel editor (optionally: a bank folder)
python3 mps10_gui_classic.py    # the older list/form editor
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

| File | Purpose |
|---|---|
| `mps10_gui.py` | The front-panel editor (§3) |
| `mps10_gui_classic.py` | The original list/form editor (§3b) |
| `mps10_bank.py` | The in-memory bank (load, dirty tracking, save, WAV lookup, import) shared by both editors |
| `mps10_presets.py` | Generated: effect type / parameter names and preset INST names |
| `tools/gen_presets.py` | Regenerates `mps10_presets.py` from the Korg docs |
| `mps10_format.py` | Data model: record layouts, namespaces, enums, typed `get_field`/`set_field`, record-creation helpers (`find_free_slot`, `create_sample_record`, `create_instrument_record`), the `.dat` checksum (`compute_checksum` / `recompute_checksum`) |
| `mps10_checksum.py` | Checks or repairs `.dat` checksums: `python3 mps10_checksum.py check <bank>` (or `fix`) |
| `mps10_backup.py` | Backup layer: snapshot all `.dat` files with a manifest + content hash |
| `backup_bank.py` | Manual backup CLI (`--list`, `--force`) |
| `tests/` | `unittest` suite (`run_all.py`, `helpers.py`, `test_format/bank/checksum/gui/create/gui_workflows.py`) |
| `korgmps10.md` | Technical notes: binary format, the checksum (§7), §14 backups & tests |
| `analyze.py`, `decode_dat.py`, `decode_kit.py` | Reverse-engineering / decoding helpers |
| `checksum_battery.py`, `checksum_solve.py` | Earlier checksum cracking attempts (dead ends; the answer is in §7) |
| `extract_pdfs.py` | Pulls text out of the Korg PDF manuals |
| `mps10_settings.py` | Loads `settings.json` — machine-specific folder paths & names (no personal paths hard-coded) |
| `settings.example.json` | Template for `settings.json`; copy it and set `korgmps10_dir` (`settings.json` itself is gitignored) |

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
`backup_bank.py` (label `manual`). De-duplicated by content hash.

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
| UTILITY | DATA (open, write, save copy, import a folder, revert, backup, open the classic editor) · INST CAT · SAMPLE CAT |

**Mouse and keyboard**

| Do this | To |
|---|---|
| click a pad | select it (in KIT mode it opens PAD EDIT for that pad) |
| double-click a pad | edit the INST that pad plays (INST mode) |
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
  empty cell of a layer that is on to move it there (that layer gains a
  round robin, the other loses one).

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
- **Settings** menu: turn pad sounds on or off, set the click velocity (a
  fixed value, or from where you click: bottom of the pad soft, top loud),
  use the pad's own Fixed Velocity when it has one, cycle round robins, and
  the volume. These are remembered in `settings.json`.
- **File** menu: open, write (Ctrl/Cmd-S), save copy, revert, backup, the
  WAV imports and the classic editor.

### Side panels: library and inspector

![Library and inspector panels](docs/side_panels.png)

**Library (left).** The BROWSE tab shows kits, INSTs and samples, each in
its own list. Click one to go to it: a kit opens on the KIT page, an INST on
the INST page, a sample on SAMPLE EDIT. Whatever the editor shows is selected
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

**Inspector (right).** The selected pad's PAD EDIT values, its INST's
VELOCITY curve and Block LAYOUT, and the kit's effects, all at once with no
EDIT/EXIT paging. They are the same pages as on the LCD, so dragging and
editing work the same.

**View** menu: show or hide either panel (remembered). On a screen narrower
than about 2080 pixels the inspector starts hidden.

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
by `tools/gen_presets.py`.

**Things it does not do (yet):** play sounds, edit preset INSTs (they live in
the device ROM).

## 3b. The classic list editor (`mps10_gui_classic.py`)

The original editor is still there for checking raw values: one tab per record
type, a record list on the left and every field in a form on the right. Open it
from UTILITY / DATA or run `python3 mps10_gui_classic.py`. The rest of this
section and §4-5 describe it.

### The window

```
┌───────────────────────────────────────────────────────────────────┐
│ Bank folder: [________________________] [Browse…][Load][Save]      │
│                              [Save Copy…][Revert]                  │
├───────────────────────────────────────────────────────────────────┤
│  Samples │ Instruments │ Kits │ Categories        (tabs)          │
├───────────────────────────────────────────────────────────────────┤
│ Filter:[____] ☐ show empty slots                       123 shown  │
│ ┌──────────────┐  ┌────────────────────────────────────────────┐  │
│ │   4  JR3 Kit │  │  General                                    │  │
│ │  17  USER KIT│  │    INST Name [________]  INST Level [__]    │  │
│ │   ...        │  │  OSC 1 — Velocity Layers                    │  │
│ │  (record list)│  │    Layer1 Velocity Bottom [__]  ...        │  │
│ │              │  │  OSC 1 — Sample Blocks A–H                  │  │
│ │              │  │    Block A Sample Number [__]  ...  (form)  │  │
│ └──────────────┘  └────────────────────────────────────────────┘  │
│ ┌──────────────────────────────────────────────────────────────┐  │
│ │ OSC1 sample blocks:  Block A: #0x2400 JR_SDD3… -> 0000.WAV  │  │
│ │ (live reference readout)                                       │  │
│ └──────────────────────────────────────────────────────────────┘  │
├───────────────────────────────────────────────────────────────────┤
│ Bank loaded — no unsaved changes. | restore point: 2026…_manual   │
└───────────────────────────────────────────────────────────────────┘
```

- **Toolbar** — bank-folder path + `Browse…`, `Load`, `Save`, `Save Copy…`,
  `Revert`. `Ctrl/Cmd-S` saves.
- **Tabs** — Samples, Instruments, Kits, and Categories (instrument + sample
  categories side by side).
- **Record list (left)** — every valid slot as `index  name`; the filter box
  matches name *or* index; "show empty slots" reveals invalid (`[empty]`)
  records.
- **Import / create** — the Samples tab adds an **Import WAV…** button and the
  Instruments tab a **New Instrument…** button to the filter row (§4.1).
- **Block Layout grid (Instruments tab)** — a graphical velocity × round-robin
  view of the sample blocks, labelled by sample **name**; click a cell to edit
  that block (§4.2).
- **Edit form (right)** — data-driven, grouped into **collapsible** labelled
  sections (below) with `- Collapse all` / `+ Expand all` buttons; click a
  section header (▼/▶) to fold it. Scrollable. Widgets are typed (spinbox /
  entry / combobox) and write straight into the in-memory bank.
- **Live reference readout (bottom)** — cross-references for the selected record.
- **Status bar** — unsaved-changes summary + the active restore point; flags
  any `.dat` on disk whose checksum is wrong (Save fixes it).

### Form sections by record type

- **Kit** — General · Continuous Control · Assignable Switch · Assignable Pedal ·
  Kit EQ · Insert Effects · Master Effects · Pads
- **Instrument** — General · OSC 1 (Basics & Velocity Response / Velocity Layers /
  Sample Blocks A–H / Block DISP) · OSC 2 (same four)
- **Sample** — Sample
- **Category** — Category

---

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

Enums are stored as single bytes; BPM uses a ×100 scale spinbox.

### 4.1 Creating samples & instruments

- **Import WAV…** (Samples tab) — pick a WAV; it is copied into `SAMPLE/00NN.WAV`
  (NN aligned with the first free sample slot) and a sample record is created for
  it (`Start=0`, `End=frames-1`, `Loop=0/Off`, sensible Beat/Measure/BPM/Category
  defaults). The new sample appears in the list and is selected. **The WAV audio
  is never modified.** If the WAV is not 48 kHz / 2 ch / 3-byte you'll get a
  warning (the device may play it back differently).
- **New Instrument…** (Instruments tab) — prompts for a name and creates a minimal
  valid instrument record (name, INST Level, Category, valid Flag) in the first
  free slot, ready to edit.
- Both run after the load-time restore point, and neither overwrites an existing
  WAV or record.

### 4.2 Block Layout grid (Instruments tab)

The Instruments tab opens with a graphical **Block Layout** editor that mirrors
the device's *INST / Block Layout Edit* screen: **velocity** down the rows (one
per velocity layer, each labelled with its block letter and Velocity Bottom) and
**Round Robin** across the columns. Every cell shows the **name** of the sample
assigned to that layer/round-robin block — its WAV filename only as a fallback —
so a kit reads at a glance instead of as a wall of sample numbers; positions the
eight blocks do not reach are greyed and inert. **Click any cell** to open its
block editor (Velocity Bottom, Num Of Round Robin, the block's WAV, and
Level / Transpose / Tune), and the **OSC1 / OSC2** radios above the grid switch
oscillator.

Eight full-width name columns are wider than a comfortable window, so the grid
sits in a **horizontal-scroll viewport**: drag the scrollbar beneath it (or use
the mouse wheel) to pan to the columns that do not fit, keeping the window a
compact **1200 × 780**. The form's *Sample Number* fields are name-picking
comboboxes as well.

> **2TOM caveat.** SNARE, HH and BASS each use one velocity layer with a single
> round-robin set, fitting the grid one block per layer exactly. **2TOM** instead
> uses one velocity layer with **two** populated blocks; the grid renders that
> honestly, but how the device behaves for that arrangement is **not yet
> verified**.

---

## 5. Live cross-references

The readout below the form resolves the bank's object graph for the selected
record:

- **Sample** → its WAV file (by End-Point frame count), sample number, End Point.
- **Instrument** → number, and each OSC 1 / OSC 2 sample block → the referenced
  sample's name → its WAV.
- **Kit** → number, and all 15 pads → the referenced instrument's name, flagged
  as *user INST*, *preset*, or *expansion*.
- **Category** → index.

This is the reverse-engineering payoff: you can see exactly which WAV /
instrument each block and pad points at, without leaving the editor.

---

## 6. How editing works (safety model)

The bank is held **in memory as a `bytearray`**. Editing a field writes only the
exact bytes that field owns; reserved regions are **preserved verbatim**. A wrong guess about one field can never corrupt the rest
of the bank.

- **On load** a full `.dat` snapshot is taken (`_mps10_backups/<ts>_load/`).
- **Save** writes in place after a per-file `.bak`.
- **Save Copy…** writes the edited `.dat` files to a folder you choose — use
  this to test an import on the device *before* overwriting the bank.
- **Revert** reloads from disk, discarding unsaved changes.
- **Save** and **Save Copy…** recompute the `0x10` checksum
  (`mps10_format.recompute_checksum`), so the device accepts the files. If a
  file on disk already has a wrong checksum (for example one saved by an older
  version of this editor), the status bar names it and **Save** rewrites it.
  `python3 mps10_checksum.py check <bank>` / `fix <bank>` does the same from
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
kit pad → instrument automatically (the live readout in §5).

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

1. **Launch** `python3 mps10_gui.py` — a restore point is snapshotted
   automatically before anything else.
2. **Pick a tab** (Samples / Instruments / Kits / Categories), filter or scroll
   the record list, and **select a record** — or **create** new content with
   **Import WAV…** / **New Instrument…** (§4.1).
3. **Edit fields** in the form — changes go straight into the in-memory bank and
   the status bar shows what's dirty.
4. **Check the live readout** to confirm which WAV / instrument each block and
   pad references.
5. **Save Copy…** to a folder, copy it to the SD card / device, and **test the
   import** before overwriting your bank.
6. If the device accepts it, **Save** (in place) or copy the edited `.dat` files
   back into the bank.
7. To undo everything, **Revert** (unsaved) or restore from
   `_mps10_backups/<snapshot>/`.

---

## 10. Further reading

- **`korgmps10.md`** — the full technical reference: byte-level format, the
  checksum (§7), the MIDI-implementation legend, and §14
  (backups & tests).
- **`tests/`** — 91 `unittest` tests covering the format model, the Bank
  edit/backup/save behaviour, the checksum, record creation, the GUI
  smoke test, and the import / instrument-creation workflows.
- **`MPS10_MIDIimp.txt`** (`…/KorgMPS10/`) — the authoritative binary-format
  spec the field tables were derived from.
- **`backup_bank.py`** — `--list` to see snapshots, plain run to make one.
