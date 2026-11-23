# `reedroll`

A Python library and CLI for transcribing fast musical ornaments. It prints semitone-spaced Goertzel piano rolls, estimates tuning offsets on detuned recordings, and slices pitch-preserved slow clips.

Built for accordion and bayan transcription, though it works well on concertina, harmonica, fiddle, mandolin, and other fast acoustic recordings.

## Why `reedroll`?

Standard FFTs smear adjacent semitones when windows are short enough (~30–35 ms) to catch 32nd-note ornaments. General audio-to-MIDI models also tend to trip over sustained left-hand chords and coupled reeds.

`reedroll` evaluates exact 12-TET pitch frequencies (with optional cents-offset tuning for old records) across selectable harmonic profiles. It uses only the Python standard library.

```text
  time |  C4C#4 D4D#4 E4 F4F#4 G4G#4 A4A#4 B4
  0.00 |        ##                   ..
  0.04 |        ##                   ..
  0.09 |              ##                   ..
  0.14 |                    ##
  0.18 |                             ##
  0.24 |                    ##
  0.30 |              ##                   ..
  0.34 |        ##                   ..
```

## Installation

Requires Python 3.9+. No third-party Python packages are needed. `ffmpeg` on `PATH` is optional and used for MP3/M4A/FLAC decoding, `--lofi` filtering, and `clip` export.

```bash
# Install from PyPI (once published)
pip install reedroll

# Or run without installing
uvx reedroll --help
pipx run reedroll --help

# Or install editable from source
pip install -e .
```

You can run the included synthetic demo without any audio files:

```bash
PYTHONPATH=src python3 examples/demo_ornament.py
```

## Usage

### 1. Inspecting a fast ornament

Start with an ASCII piano roll across a phrase:

```bash
reedroll roll phrase.wav --start 0.95 --dur 4.2 --lo B3 --hi E5 --mode bright
```

For a disputed 32nd-note turn, narrow the note list and switch to a 15 ms hop with numeric output:

```bash
reedroll roll phrase.wav --start 0.98 --dur 0.45 \
  --notes D4,E4,F#4,G4,A4 --win 30 --hop 15 --numeric
```

```text
  time |    D4    E4   F#4    G4    A4
 0.045 | 0.268     .     .     .     .
 0.090 |     . 0.268     .     .     .
 0.135 |     .     . 0.268     .     .
 0.180 |     .     .     .     . 0.267
 0.240 |     .     . 0.267     .     .
 0.300 |     . 0.268     .     .     .
 0.345 | 0.268     .     .     .     .
```

Export normal and slowed clips for listening by ear. Speeds below `0.5x` chain multiple `ffmpeg` `atempo` filters automatically, and output can be `mp3` or `wav`:

```bash
reedroll clip phrase.wav --start 0.95 --dur 0.70 \
  --out clips/orn01 --speeds 1.0,0.5,0.30 --format mp3
```

### 2. Old vinyl and tape recordings

Vintage recordings often drift by 20–50 cents and lose treble above ~3 kHz. Check the tuning offset first:

```bash
reedroll tune old_record.mp3 --start 5 --dur 30 --lofi
# Estimated tuning offset: +35.0 cents  (A4 = 448.99 Hz)
```

Then scan with `--lofi` (a 110 Hz–4.8 kHz bandpass that cuts rumble, 50/60 Hz hum, and hiss), `--auto-tune`, and `--mode harmonic_safe`:

```bash
reedroll roll old_record.mp3 --start 12.0 --dur 3.5 \
  --lo A3 --hi E5 --mode harmonic_safe --lofi --auto-tune
```

### 3. Python API

```python
from reedroll import (
    compute_pitch_roll,
    estimate_tuning,
    format_ascii_roll,
    load_mono_pcm,
    name_to_midi,
)

mono, sr = load_mono_pcm("phrase.wav", start_s=0.95, dur_s=2.0, target_sr=24000)
cents, a4_hz = estimate_tuning(mono, sr)

roll = compute_pitch_roll(
    mono,
    sr,
    start_s=0.95,
    midi_lo=name_to_midi("B3"),
    midi_hi=name_to_midi("E5"),
    win_ms=35.0,
    hop_ms=20.0,
    mode="bright",
    a4_hz=a4_hz,
)
print(format_ascii_roll(roll))
```

## Harmonic modes

| Mode | Formula | Best for |
| :--- | :--- | :--- |
| `bright` (default) | `0.6·m(2f) + 0.4·m(4f)` | Clean modern bayan or accordion recordings where the 4' right-hand reed cuts above left-hand chords. |
| `harmonic_safe` | `√(m(1f) · m(2f))` | Good default for lofi or vintage records (treble rolled off above ~3 kHz) and for suppressing 3rd-harmonic ghosts, such as `F#` bleeding into `C#`. |
| `fundamental` | `m(1f)` | Very muffled 78 rpm, AM, or phone recordings with little upper-harmonic content. |
| `hps` | `(m(1f)·m(2f)·m(3f))^(1/3)` | Strict pitch checks on clean recordings. |

Goertzel magnitudes are normalized by the Hann window sum, so `--min-energy` and numeric values stay comparable if you change the sample rate or window length.

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for commit conventions.

## License

[MIT](LICENSE)
