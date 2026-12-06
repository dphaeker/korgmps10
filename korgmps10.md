# Korg MINIMA PD-10 (MPS-10) — Data Export & Binary Format Notes

> Reverse-engineering notes for the data exported from the Korg MINIMA PD-10 / MPS-10.
> Everything below is derived from the actual exported files; **confirmed** facts and
> **open questions** are marked as such. This file is documentation only — the `.dat`
> files themselves have **not** been modified.

---

## 1. What this is

The export is the PD-10's **"ALL DATA"** backup for one **User** slot (`User01`, `User02`).
It is the device's complete working state: samples, instruments, kits, categories, global
settings, looper data, and startup parameters.

```
KorgMPS10/
├── MPS_10/
│   └── ALL_DATA2/
│       ├── User01/          # another user bank (reference copy)
│       └── User02/          # <-- the bank we're working with
│           ├── LOOPER/
│           │   ├── TRACK/            (empty)
│           │   ├── looprecinf.dat
│           │   └── user_looper.dat
│           ├── SAMPLE/               # 0000.WAV … 0031.WAV (32 samples)
│           ├── startup_param.dat
│           ├── user_global.dat
│           ├── user_instcategory.dat
│           ├── user_instrument.dat
│           ├── user_kit.dat
│           ├── user_recorder.dat
│           ├── user_sample.dat
│           └── user_samplecategory.dat
├── MPS_10_edit/ALL_DATA2/User01/   # a second copy (see §7 — used to test the checksum)
├── LogicExportsWav/CheapTrick/Pure ChimesCheapTrick.wav   # source material
└── MPS-10_*.pdf, system.kpf, MPS10_MIDIimp.txt            # manuals / MIDI spec
```

---

## 2. File inventory & magic bytes

| File | Size (bytes) | Magic | Records | Record size | Purpose |
|---|---:|---|---:|---:|---|
| `user_sample.dat`       | 640,512   | `iSMP` | 10,000 | 64 (0x40) | Sample table (1 WAV ↔ 1 record) |
| `user_instrument.dat`   | 1,088,512 | `iIST` | 2,000  | 544 (0x220) | Instruments (sample→key/EFX mapping) |
| `user_kit.dat`          | 88,512    | `iUKT` | 100    | 880 (0x370) | Kits (32 pads → instruments) |
| `user_instcategory.dat` | 3,840     | `iICT` | 128    | —        | Instrument categories |
| `user_samplecategory.dat` | 3,840   | `iSCT` | —      | —        | Sample categories ("Root", …) |
| `user_global.dat`       | 1,538     | `iGLB` | 1      | —        | Global device settings |
| `startup_param.dat`     | 1,536     | `iSUP` | 1      | —        | Startup / power-on state |
| `user_recorder.dat`     | 536       | `iREC` | 1      | —        | Recorder settings |

Arithmetic checks (all hold):
- instrument: `512 + 2000×544 = 1,088,512` ✓
- kit: `512 + 100×880 = 88,512` ✓
- sample: `512 + 10000×64 = 640,512` ✓

---

## 3. File header (first 512 bytes; only first 20 are meaningful)

| Offset | Size | Meaning | Notes |
|---:|---:|---|---|
| `0x00` | 4 | Magic (`iSMP`, `iIST`, `iUKT`, …) | little-endian ASCII tag |
| `0x04` | 4 | Payload size | usually `filesize − 512`; **sample.dat stores a larger value (0x9C400) that does not match its own file size** — treat as unreliable |
| `0x08` | 4 | Flag | `2` for kit/instrument/global; `0` for sample/instcat/startup/recorder |
| `0x0C` | 4 | Record count | sample=10000, instcat=128, kit=100, instrument=2000, others=1 |
| `0x10` | 4 | **Checksum** (16-bit value) | **algorithm still unknown — see §7** |
| `0x14`–`0x1FF` | 492 | Zero padding | |

---

## 4. The three main formats

### 4.1 Samples — `user_sample.dat` (64-byte records)

Each record describes one WAV. The **first 8 records (`0x200`–`0x3C0`) are the cymbals**
(`JR_SDD3_FAVE_CR_V1…V8`). Their frame counts exactly match the 8 WAVs we measured:

| Rec | Sample name (in file) | Frames (rec) | Frames (WAV) | Match |
|---:|---|---:|---:|:--:|
| 0 | `JR_SDD3_FAVE_CR_V4` | 712,833 | 712,834 (`0000.WAV`) | ✓ |
| 1 | `JR_SDD3_FAVE_CR_V5` | 782,299 | 782,300 (`0001.WAV`) | ✓ |
| 2 | `JR_SDD3_FAVE_CR_V7` | 732,746 | 732,747 (`0002.WAV`) | ✓ |
| 3 | `JR_SDD3_FAVE_CR_V6` | 773,206 | 773,207 (`0003.WAV`) | ✓ |
| 4 | `JR_SDD3_FAVE_CR_V2` | 721,431 | 721,432 (`0004.WAV`) | ✓ |
| 5 | `JR_SDD3_FAVE_CR_V3` | 790,435 | 790,436 (`0005.WAV`) | ✓ |
| 6 | `JR_SDD3_FAVE_CR_V1` | 565,831 | 565,832 (`0006.WAV`) | ✓ |
| 7 | `JR_SDD3_FAVE_CR_V8` | 441,893 | 441,894 (`0007.WAV`) | ✓ |

Fields observed per record (relative to record base):

| Rel. | Meaning |
|---:|---|
| `+0x00` | 16–20-byte ASCII name |
| `+0x10` | name continuation **or** a value (`0x64`=100) — not a clean field |
| `+0x1C` | frame count (`frames − 1`) |
| `+0x24`–`+0x2C` | flags (`0x1B`, `0xFF`, `0x80`, …) |
| `+0x30` | gain/level (`0x64` = 100) |

Records continue with `JR_SDD3_SNARE_A_V1…V8`, then `JR_SDD3_KICK_V1…V8`, etc.

### 4.2 Instruments — `user_instrument.dat` (544-byte records)

2,000 slots. The first four are the user's:

| Index | Name |
|---:|---|
| 0 | `2TOM` |
| 1 | `IR_SDD3_SNARE_A_V1_d` |
| 2 | `JR_SDD3_HH` |
| 3 | `IR_SDD3_BASS` |
| 4…1999 | `Instrument 3004` … (auto-named, empty defaults) |

**Key insight:** the `SNARE` instrument is a *multi-sample* block. It is **not** one WAV —
it references **8 sample IDs** (`0x2408`–`0x240F`, i.e. 9224–9231) laid out with an 8-point
velocity curve. That is the model to replicate for the cymbals.

Annotated layout of the 544-byte record (from `SNARE` / `2TOM` vs. an empty slot):

| Rel. | Meaning |
|---:|---|
| `+0x000` | ASCII name |
| `+0x018` | low byte `0x64` (100); **high byte `+0x1B` = used flag (1 = in use)** |
| `+0x01C` | `0x80` when used, `0xFF` when empty |
| `+0x020`–`+0x02C` | params (`0x64` at `+0x22`; `01 01 7F 7F` at `+0x24`) |
| `+0x034` | 8-point curve / velocity-zone array (SNARE: `113,97,81,65,49,33,17,1`) |
| `+0x074` | primary sample ID (SNARE `0x240F`, 2TOM `0x397`) |
| `+0x084`–`+0x0E4` | repeating 16-byte blocks: `[u32 sampleID][u32=0x64][u32=0x26400]` |
| `+0x0F4` | `03 02 01 00` / `+0x0F8` `07 06 05 04` (a 0–7 mapping table) |
| `+0x120`–`+0x1F8` | a **second section mirroring the first** (same shape) |

**RESOLVED (via `MPS10_MIDIimp.txt`):** those IDs are *sample numbers*, a device-wide
namespace. User samples occupy `0x2400`–`0x4B0F`, so **sample number = `0x2400` + record
index**. The cymbals (records 0–7) are therefore sample numbers `0x2400`–`0x2407`; the
SNARE's blocks point at `0x2408`–`0x240F` (= records 8–15, `SNARE_A_V1…V8`). See §12.

### 4.3 Kits — `user_kit.dat` (880-byte records)

100 kits:

| Index | Name |
|---:|---|
| 0 | `TomTom` |
| 1 | `DanceTheNight` |
| 2 | `test` |
| 3–99 | `Init Kit` (empty defaults) |

Each kit holds the per-pad state. **A kit has 15 pads** — `PAD1`–`PAD10`, `TRG A`–`TRG D`,
`PEDAL` — *not* 32 (the 32 WAVs are sample slots; a kit places 15 of them on pads).

**RESOLVED (via `MPS10_MIDIimp.txt`):** the pad→instrument link is at record offset
**`640` (`0x280`)**: 15 pads × 16 bytes. Each pad block = `[u16 Instrument Number]`
(range `0000`–`1387`) `+ Level + Pan + Pitch Offset + Effect Assign + Mode + Decay Offset
+ OSC1/OSC2 Routing + Trigger Reserve + Fixed Velocity`. Verified on `TomTom`: PAD1 →
instrument #2294, PAD2 → #2349, etc. (all *preset* instruments — the user's own
`2TOM/SNARE/HH/BASS` are user instruments `0x0BB8`–`0x0BBB`). See §12.

---

## 5. The cymbal WAVs (the source for the new INST)

`SAMPLE/0000.WAV` … `0007.WAV` — all **48 kHz / 24-bit / stereo** PCM:

| File | Duration |
|---|---|
| `0000.WAV` | 14.85 s |
| `0001.WAV` | 16.30 s |
| `0002.WAV` | 15.27 s |
| `0003.WAV` | 16.11 s |
| `0004.WAV` | 15.03 s |
| `0005.WAV` | 16.47 s |
| `0006.WAV` | 11.79 s |
| `0007.WAV` | 9.21 s |

These are the same 8 recordings that already exist as sample records 0–7 in
`user_sample.dat` (see §4.1). A chimes/cymbal source is also present at
`LogicExportsWav/CheapTrick/Pure ChimesCheapTrick.wav`.

---

## 6. Architecture (how it fits together on the device)

```
WAV file ──import──▶ SAMPLE (user_sample.dat)
                         │  referenced by 16-bit sample IDs
                         ▼
                     INSTRUMENT (user_instrument.dat)   ← "snare, hihat, bass" live here
                         │  one instrument = sample(s) + key/EFX zones
                         ▼
                      KIT (user_kit.dat)                ← 15 pads, each pad → an instrument
```

- **Samples** are the raw audio.
- **Instruments** map one or more samples to velocity/note zones with effects — this is the
  thing the user calls an "INST" (the snare/hihat/bass are instruments).
- **Kits** are the 15-pad layouts (`PAD1`–`10`, `TRG A`–`D`, `PEDAL`); each pad is assigned
  an instrument by *instrument number*.

Categories (`user_instcategory.dat` / `user_samplecategory.dat`) organize the lists
("Root" + numbered categories). `user_global.dat`, `startup_param.dat`,
`user_recorder.dat` hold device-wide state. `LOOPER/` holds looper recordings.

---

## 7. The checksum — investigation (UNRESOLVED)

The value at header offset `0x10` is a 16-bit value and is the **main blocker** for
safely hand-editing the files. What we tested and ruled out:

- **Not** a plain byte sum / XOR over any region (`0x200:`, `[0x00:0x10]+[0x14:]`,
  `0x14:`, whole file).
- **Not** a u16 / u32 sum or XOR (LE) over any region.
- **Not** an index-weighted byte sum.
- **Not** any standard CRC16 from the full catalog (ARC, Kermit, X-25, CCITT-FALSE, UMTS,
  DNP, T10-DIF, Maxim, DVB-S2, XMODEM, …) over the tested regions.
- **Not** CRC32 (low or high 16 bits).

Decisive evidence it is *not* a simple sum: the two `User01` kit copies differ in exactly
5 payload bytes, yet the checksum delta (`0x0BDB → 0x02AB`, Δ `0xF6F0`) does **not** match
the byte-sum delta (`0x39`). So the checksum is content-dependent but not a trivial sum —
likely a proprietary/unknown algorithm.

> **Implication:** until this is solved, any hand-edit risks the PD-10 rejecting the file
> on import (or, worse, silently mis-reading it). Do **not** write edited `.dat` files back
> to the device until this is understood and verified.

---

## 8. What's confirmed vs. still open

**Confirmed**
- Full folder/file layout and the role of each `.dat`.
- Magic tags, record counts, and record sizes (arithmetic verified).
- The 8 cymbal WAVs map to sample records 0–7 (frame counts match exactly).
- `SNARE` is a multi-sample instrument referencing 8 sample IDs with an 8-point velocity curve.
- The checksum is **not** a standard CRC16/CRC32/sum/XOR.
- **NEW:** complete binary layouts of sample/instrument/kit decoded via `MPS10_MIDIimp.txt`
  (parameter No. = byte offset); number namespaces; pad→instrument link; valid/invalid flags.

**Still open**
- The checksum algorithm at `0x10` — now the **only** remaining blocker for hand-editing `.dat`.
- How "new" instruments are meant to be created (partly answered: use an empty slot, Flag=`FF`→`00`).

---

## 9. The goal & the two paths forward

**Goal:** build a new **INST** from the 8 cymbal WAVs and place it in a kit so it plays
"just like the snare, hi-hat and bass."

**Path A — on the device (recommended, safe):** import the 8 WAVs as samples, create a
cymbal instrument across 8 notes, assign it to kit pads. This is exactly how the
snare/hihat/bass were made, needs no binary edits, and cannot corrupt the bank.

**Path B — edit the `.dat` files:** clone a used instrument slot, point its sample IDs at
the cymbals, assign kit pads, then recompute the `0x10` checksum. **Blocked on solving the
checksum**; a wrong checksum or structure risks the device rejecting the file or the bank
mis-loading. A full backup exists (see §10) so nothing is ever lost.

---

## 10. Artifacts created during this investigation

- `User02_backup_20261204_213524/` — full copy of the `User02` bank (safe, on Desktop).
- `analyze.py` — the reverse-engineering / checksum test script (scratch; safe to delete).

> **Status: the `.dat` files are untouched.** This document is the deliverable.

---

## 11. Reference materials available

- `MPS-10_OM_E3.pdf` — Operation Manual (English)
- `MPS-10_Preset_List_EFGSCJ1.pdf` — preset list
- `MPS-10_MIDI_Chart_E1.pdf` — MIDI chart
- `MPS-10_System_V2_1/MPS-10_UPDATE_EN.pdf` / `_JP.pdf` — update notes
- `MPS-10_System_V2_1/system.kpf` — system/preset package
- `MPS10_MIDIimp.txt` — MIDI implementation notes

---

## 12. `MPS10_MIDIimp.txt` — the binary format legend

The Korg **MIDI Implementation** doc (v2.0, Sep 2024) is effectively the *spec* for the `.dat`
binary format. Its parameter tables use a **"No." column that is the byte offset** within each
record and give the name, value range, and meaning of every field. That turns the opaque `.dat`
records into documented structures. Verified by decoding User02 (`decode_dat.py`).

### 12.1 Number namespaces (note *8)

| Object | Preset | **User** | Expansion |
|---|---|---|---|
| Sample | `0x0000`–`0x23FF` | **`0x2400`–`0x4B0F`** | `0x4B10`–`0x721F` |
| Instrument | `0x0000`–`0x0BB7` | **`0x0BB8`–`0x1387`** | `0x1388`–`0x1B57` |
| Kit | `0x000`–`0x063` | **`0x064`–`0x0C7`** | `0x0C8`–`0x12B` |

So for a record inside the user file: **number = base + record index**.
- Cymbals (sample records 0–7) = sample numbers `0x2400`–`0x2407`.
- User instruments `2TOM/SNARE/HH/BASS` (records 0–3) = `0x0BB8`–`0x0BBB`.
- Kits `TomTom/DanceTheNight/test` (records 0–2) = `0x064`–`0x066`.

### 12.2 Sample record (64 B) — TABLE 3

| Offset | Field | Range |
|---:|---|---|
| `0x00` | Name | 24 bytes |
| `0x18` | Start Point | u32 |
| `0x1C` | End Point | u32 (= frames − 1) |
| `0x20` | Loop Point | u32 |
| `0x24` | Loop On/Off | 00/01 |
| `0x25` | Beat | 00–77 |
| `0x26` | Measure | u16 |
| `0x2A` | BPM | u16 (30.00–300.00) |
| `0x2C` | Category | 00–FF |
| `0x2D` | **Flag** | **00 = valid, FF = invalid** |

### 12.3 Instrument record (544 B) — TABLE 2

| Offset | Field |
|---:|---|
| `0x00` | Name (24 B) |
| `0x18` | INST Level (0–100) |
| `0x19` | Transpose (−24–+12) |
| `0x1B` | OSC2 On/Off |
| `0x1C` | Category |
| `0x1D` | **Flag (00 = valid, FF = invalid)** |
| `0x20`–`0x11F` | **OSC1**: trigger/mono-poly, velocity response, **8 velocity layers** (`0x34`+8·i = Velocity Bottom), **8 sample blocks A–H** (`0x74`+16·i = Sample Number), block DISP (`0xF4`) |
| `0x120`–`0x21F` | **OSC2** (same layout) |

Each sample block (16 B): `[u16 Sample Number][reserved][Level][Transpose][Tune][Env][Attack][Decay][Curve][reserved]`.
`SNARE` verified: 8 layers `[113,97,81,65,49,33,17,1]`, blocks → sample numbers `0x2408`–`0x240F`.

**Block layout — how layers consume blocks.** Velocity layers and sample blocks
fill **sequentially**: a layer whose *Num Of Round Robin* is `N` occupies `N+1`
consecutive blocks (the layer itself plus `N` round-robin alternates), and the
next layer begins where the previous ended. `SNARE` / `HH` / `BASS` each run
8 layers × 1 set (one block per layer); **`2TOM` runs a single velocity layer
with two populated blocks** — an arrangement the editor's grid renders honestly
but whose on-device behaviour is **not yet verified**. Modelled by
`mps10_format.osc_block_layout()` / `osc_velocity_layers()`.

### 12.4 Kit record (880 B) — TABLE 1

| Offset | Field |
|---:|---|
| `0x00` | Name (24 B) |
| `0x18` | KIT Level |
| `0x19` | BPM Base PAD Number |
| `0x1A` | **Type (00 = valid, FF = invalid)** |
| `0x2A`–`0x133` | CC pad / filter / effect / transition / transpose / note delay |
| `0x134`–`0x17F` | Assignable switch / pedal |
| `0x184`–`0x27F` | Kit EQ, Insert Effect 1 & 2, Master Effect (reverb/filter) |
| **`0x280`** | **PAD INSTRUMENT PARAMETERS — 15 pads × 16 B** |

Each pad block (16 B): `[u16 Instrument Number][reserved][Level][Pan][Pitch Offset u16][Effect Assign][Mode][Decay Offset][OSC1 Routing][OSC2 Routing][Trigger Reserve][Fixed Velocity][reserved]`.
`TomTom` verified: PAD1 → instrument #2294, PAD2 → #2349 (preset).

### 12.5 Header `0x08` = object version

The flag at header offset `0x08` is the **object version** (note *13): `0x00` = SAMPLE,
`0x02` = INSTRUMENT / KIT / UTILITY. Matches every file.

### 12.6 What this unlocks

- **Decode any `.dat` record** fully (name + value range for every byte).
- **Tell used vs. empty slots** apart (Flag/Type: `00` = valid, `FF` = invalid).
- **Build the cymbal INST**: take an empty user instrument slot (Flag=`FF`), set Flag=`00`,
  name it, set 8 velocity layers, point the 8 sample blocks at `0x2400`–`0x2407`, then assign
  it to a kit pad by instrument number. Exactly how `SNARE/HH/BASS` are wired.
- **Safer alternative — SysEx editor protocol**: the device accepts `PARAMETER DUMP REQUEST`
  (func `72`) / `PARAMETER DUMP` (`73`) and `OBJECT WRITE REQUEST` (`77`) over USB MIDI, so
  objects can be read/modified/written programmatically without touching the `.dat` checksum.

### 12.7 What it does NOT solve

The file-level **checksum at `0x10`** is not part of the MIDI dump and isn't documented here.
It remains the only blocker for hand-editing the `.dat` (§7). The SysEx route (§12.6) sidesteps it.

---

## 13. The bank editor GUI (`mps10_gui.py`)

A Tkinter desktop editor for browsing and editing an exported user bank. Two new modules:

| File | Role |
|---|---|
| `mps10_format.py` | Pure data model: record layouts (TABLE 1–4) as field descriptors, number namespaces, typed `get_field`/`set_field` over a `bytearray`, and the pluggable `recompute_checksum` hook. No GUI. |
| `mps10_gui.py` | The editor: `Bank` (load/save/backup/dirty), `FormBuilder` (widgets generated from the field tables), `EditorPanel` (record list + form + live reference readout), `App` (tabs, toolbar, status). |

**Run it:** `python3 mps10_gui.py` (stdlib only — `tkinter`; no pip installs). It defaults to the `User02` bank; use *Browse…* to point at any `ALL_DATA2/UserNN` folder.

### What's editable (every documented parameter)
- **Samples** (TABLE 3): name, **Start/End/Loop Point**, Loop On/Off, Beat, Measure, BPM (×100), Category, Flag. The spec marks Start/End/Loop "cannot be changed" *via the device's own editor*, but this tool writes the bytes directly so they are editable here — noting that End Point is also the key that resolves a sample to its WAV (`End + 1 == frames`), and the device may ignore changes to these.
- **Instruments** (TABLE 2): name, INST Level, Transpose, BPM Base Block, OSC2 On/Off, Category, Flag, plus the **full OSC1 and OSC2** sections — Trigger Type, Mono/Poly, level, velocity response (Velocity1–3 / Level1–3 / Curve A–B), **8 velocity layers** (Velocity Bottom + Round Robin), **8 sample blocks A–H** (Sample Number, Level, Transpose, Tune, Envelope, Attack, Decay, Decay Curve), and **Block DISP**.
- **Kits** (TABLE 1): name, KIT Level, BPM Base PAD, Type, the whole **Continuous Control** block (filter/effect offsets, 15 CC pads, CC transposes, note delay, rhythm patterns), **Assignable Switch 1–2**, **Assignable Pedal**, **Kit EQ →IFX1/IFX2/Main**, **Insert Effect 1–2** and **Master Effect/Reverb/Filter** (incl. their 32-element parameter structures), and the **15 pads** (Instrument Number, Level, Pan, Pitch Offset, Effect Assign, Mode, Decay Offset, OSC1/OSC2 routing, Trigger Reserve, Fixed Velocity).
- **Categories** (TABLE 4): Instrument & Sample category name + Flag.

Field counts: sample 10, instrument 209, kit 439, category 2. The test suite (`test_format.py`) confirms **0 overlaps** — each editable byte belongs to exactly one field.

### Creating samples & instruments; smart-grouped form
- **Import WAV…** (Samples tab) copies a WAV into `SAMPLE/00NN.WAV` (NN aligned with the first free sample slot) and creates a sample record for it (`Start=0`, `End=frames-1`, `Loop=0/Off`, sensible Beat/Measure/BPM/Category defaults). The WAV audio is never modified; a non-standard format (not 48 kHz / 2 ch / 3-byte) raises a warning.
- **New Instrument…** (Instruments tab) creates a minimal valid instrument record (name, INST Level, Category, valid Flag) in the first free slot, ready to edit.
- `mps10_format` exposes the helpers behind these: `find_free_slot(buf, kind)`, `create_sample_record(...)`, `create_instrument_record(...)`.
- The edit form groups fields into **collapsible** sections with `- Collapse all` / `+ Expand all` buttons (click a header ▼/▶ to fold), so the 209-field instrument form is no longer one long list.

### Block Layout grid (Instruments tab)
- A graphical **Block Layout** editor mirroring the device's *INST / Block Layout Edit* screen: **velocity** down the rows (one per layer, labelled with its block letter + Velocity Bottom), **Round Robin** across the columns. Each cell shows the assigned sample's **name** (WAV filename as fallback) rather than a raw sample number; unreachable positions are greyed and inert. **Click a cell** to edit that block (Velocity Bottom, Num Of Round Robin, WAV, Level/Transpose/Tune); radios switch **OSC1 / OSC2**.
- Eight full-width name columns exceed a comfortable window, so the grid lives in a **horizontal-scroll viewport** (scrollbar or mouse wheel) and the window stays a compact **1200 × 780**; the form's *Sample Number* fields are name-picking comboboxes too.
- Backed by `mps10_format.osc_block_layout()` (sequential fill: a layer with `N` round-robins consumes `N+1` consecutive blocks). **2TOM** uses one layer with two populated blocks — rendered honestly, on-device behaviour **not yet verified**.

### Live cross-references (the reverse-engineering payoff)
The bottom readout resolves links on selection: a **sample** shows its WAV file (matched by End-Point frame count); an **instrument** lists each OSC1/OSC2 sample block → sample number → name → WAV; a **kit** lists all 15 pads → instrument number → user/preset → instrument name.

### Safety model (because the checksum is still unsolved — §7)
- **A restore point is taken on every load**, before any edit: all `.dat` files are snapshotted to `<bank>/_mps10_backups/<timestamp>_load/` with a `manifest.json` (content hash + file list). De-duplicated by hash, so re-loading an unchanged bank doesn't pile up folders. See `mps10_backup.py` / `backup_bank.py`.
- The bank is edited **in memory as a `bytearray`**; only the exact bytes a field writes are changed. Reserved regions and the `0x10` checksum field are **preserved verbatim**.
- **Save** writes in place after a timestamped per-file backup into `<bank>/_mps10_backups/`.
- **Save Copy…** writes the edited `.dat` files to a folder you choose — use this to test an import on the device *before* overwriting the bank.
- **Revert** discards unsaved changes (reload from disk). `Ctrl/Cmd-S` saves.
- `mps10_format.recompute_checksum(buf)` returns `None` (algorithm unknown), so saves keep the original checksum and the status bar warns about it. **When the algorithm is found, drop it into that one function** and saves become device-valid automatically.

### Verification done
A standard-library `unittest` suite lives in `tests/` (run `python3 tests/run_all.py`): `test_format.py` (namespaces, field tables in range + non-overlapping, accessor round-trips, enum lists), `test_bank.py` (load, load-time backup + de-dup, dirty tracking, `save_copy`/`save_kind` byte-diff + checksum preservation, real-bank read-only integration), `test_checksum.py` (the `None` hook, offset `0x10`, pluggability, verbatim preservation), `test_gui.py` (Tk smoke: tabs, buffers, restore-point status), `test_create.py` (record-creation helpers + editable region fields), `test_gui_workflows.py` (Import WAV / New Instrument flows, collapsible sections), `test_block_layout.py` (velocity × round-robin block-layout model, sample/WAV name resolution, grid + block-edit dialog). **58 tests, all pass.** The suite is hermetic — synthetic banks in a temp dir; the real bank is only ever read and is never written by a test.

### Still open
The `0x10` checksum. Later attempts (`checksum_battery.py`, `checksum_solve.py`) additionally ruled out Fletcher-16, Adler-16, mod-65535 word sums, and every affine weight `w = a·x + b` over the payload. The exact 5-byte `User01`→`User01_edit` kit delta (checksum `0x0BDB→0x02AB`, byte-sum only `+57`) confirms a **diffusion** algorithm (custom CRC/hash), not a linear sum. Until it's solved, prefer **Save Copy…** + on-device import, or the SysEx route (§12.6).

## 14. Backups & tests

### `mps10_backup.py` — the backup layer
`create_backup(bank_dir, label, force)` snapshots **every `*.dat`** in a bank to `<bank>/_mps10_backups/<timestamp>_<label>/` plus a `manifest.json` (SHA-256 content hash, bank path, file list). It de-duplicates by content hash, so re-loading an unchanged bank returns the existing snapshot instead of creating a new folder; `force=True` always makes a fresh one. Helpers: `content_hash`, `latest_backup`, `list_backups`, `dat_files`. The `SAMPLE/*.WAV` audio is *not* copied (large, separate source files) — the `.dat` files are the device state and the restore point.

The GUI calls `create_backup(..., 'load')` inside `Bank.__init__`, so **a restore point exists on disk before any edit**. `Bank.save_kind` additionally writes a per-file `.bak` right before overwriting.

### `backup_bank.py` — manual CLI
```
python3 backup_bank.py                 # back up the default User02 bank
python3 backup_bank.py /path/to/bank   # back up a specific bank
python3 backup_bank.py --list          # list existing snapshots
python3 backup_bank.py --force         # force a new snapshot
```

### Running the tests
```
python3 tests/run_all.py               # verbose; exit code 0 on success
python3 tests/run_all.py -q            # quiet
python3 -m unittest discover -s tests -t .   # equivalent
```
51 standard-library `unittest` tests, no third-party deps. Hermetic by design: synthetic banks are built in a temp dir (`tests/helpers.py`), and the real bank is only read by integration tests that skip cleanly when it is absent. **No test ever writes to the real bank.**

