# `reedroll`

Zero-dependency Python library & CLI for inspecting fast accordion/bayan ornaments with semitone-spaced Goertzel piano rolls, vintage-record tuning detection, and pitch-preserved slow-clip slicing.

## Why `reedroll`?

Standard FFTs smear adjacent semitones when windows are short enough (~35 ms) to catch 32nd-note ornaments, and general audio-to-MIDI models get confused by sustained left-hand accordion chords and coupled reeds. `reedroll` evaluates exact 12-TET pitch frequencies (with optional detuning for old records) across selectable harmonic profiles.

## Install / Run

No third-party Python packages are required (only Python 3.9+ and `ffmpeg` on `PATH` for MP3/M4A/FLAC decoding, `--lofi` filtering, and slow clip export).

```bash
# Run directly without installing:
PYTHONPATH=reedroll/src python3 -m reedroll --help

# Or install editable into any virtualenv / uv tool:
pip install -e ./reedroll
```

## Quickstart

### 1. Check tuning on an old or detuned record
```bash
reedroll tune old_record.mp3 --start 5 --dur 30 --lofi
```

### 2. Print a piano roll of a phrase
```bash
reedroll roll source_audio.wav --start 0.95 --dur 4.2 --lo B3 --hi E5 --mode bright
```

### 3. Verify a disputed ornament semitone-by-semitone (15 ms numeric table)
```bash
reedroll roll source_audio.wav --start 0.98 --dur 0.55 \
  --notes D4,E4,F#4,G4,A4,B4 --win 30 --hop 15 --numeric
```

### 4. Slice normal + slowed clips cleanly (supports speeds < 0.5x)
```bash
reedroll clip source_audio.wav --start 0.95 --dur 0.70 \
  --out clips/ornaments/O1_m01 --speeds 1.0,0.5,0.30
```

## Choosing `--mode` for Lofi / Vintage Recordings

| Mode | Formula | Best For |
| :--- | :--- | :--- |
| `bright` (default) | `0.6·m(2f) + 0.4·m(4f)` | Clean modern bayan/accordion recordings where the bright 4' right-hand reed cuts above left-hand chords. |
| `harmonic_safe` | `√(m(1f) · m(2f))` | **Best starting point for lofi/vintage records** (treble rolled off above ~3 kHz) and for killing 3rd-harmonic ghosts (e.g. `F#` bleeding into `C#`). |
| `fundamental` | `m(1f)` | Very muffled 78 rpm / AM / phone recordings with almost no upper harmonics. |
| `hps` | `(m(1f)·m(2f)·m(3f))^(1/3)` | Strict pitch verification on reasonably clean recordings. |

Combine `--lofi` (applies a `110 Hz – 4.8 kHz` bandpass to strip turntable rumble, 50/60 Hz hum, and tape hiss) with `--auto-tune` on old records!
