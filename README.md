# `reedroll`

Zero-dependency Python library & CLI for inspecting fast musical ornaments with semitone-spaced Goertzel piano rolls, vintage-record tuning detection, and pitch-preserved slow-clip slicing.

Built for accordion and bayan transcription — and equally effective on concertina, harmonica, fiddle, mandolin, or any fast acoustic/vintage recording.

## Why `reedroll`?

Standard FFTs smear adjacent semitones when windows are short enough (~30–35 ms) to resolve 32nd-note ornaments, and general audio-to-MIDI models get confused by sustained left-hand chords and coupled reeds.

`reedroll` evaluates exact 12-TET pitch frequencies (with automatic cents-offset tuning for old records) across selectable harmonic weighting profiles — with **zero third-party Python dependencies**.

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

Requires Python 3.9+. No third-party Python packages are needed; `ffmpeg` on `PATH` is optional and used for MP3/M4A/FLAC decoding, `--lofi` filtering, and `clip` export.

```bash
# Install from PyPI (once published)
pip install reedroll

# Or run directly without installing
uvx reedroll --help
pipx run reedroll --help

# Or install editable from source
pip install -e .
```

Try the self-contained zero-dependency demo immediately (no audio files needed):

```bash
PYTHONPATH=src python3 examples/demo_ornament.py
```

## Walkthroughs

### 1. Disambiguate a fast ornament (scan → zoom → slow clip)

Start with a broad ASCII scan across a phrase:

```bash
reedroll roll phrase.wav --start 0.95 --dur 4.2 --lo B3 --hi E5 --mode bright
```

Zoom into a disputed 32nd-note turn with a 15 ms hop and normalized numeric amplitudes:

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

Slice normal and pitch-preserved slowed clips (chains `ffmpeg` `atempo` stages automatically for speeds below `0.5x`, supporting `mp3` and `wav`):

```bash
reedroll clip phrase.wav --start 0.95 --dur 0.70 \
  --out clips/orn01 --speeds 1.0,0.5,0.30 --format mp3
```

### 2. Transcribe a detuned vintage vinyl / 78 rpm recording

Old tape and vinyl recordings often drift by 20–50 cents and roll off treble above ~3 kHz. Measure the tuning offset first:

```bash
reedroll tune old_record.mp3 --start 5 --dur 30 --lofi
# Estimated tuning offset: +35.0 cents  (A4 = 448.99 Hz)
```

Then scan with `--lofi` (110 Hz–4.8 kHz bandpass to remove rumble, 50/60 Hz hum, and hiss), `--auto-tune`, and `--mode harmonic_safe`:

```bash
reedroll roll old_record.mp3 --start 12.0 --dur 3.5 \
  --lo A3 --hi E5 --mode harmonic_safe --lofi --auto-tune
```

### 3. Use as a Python library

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

## Choosing `--mode`

| Mode | Formula | Best For |
| :--- | :--- | :--- |
| `bright` *(default)* | `0.6·m(2f) + 0.4·m(4f)` | Clean modern bayan/accordion recordings where the bright 4' right-hand reed cuts above left-hand chords. |
| `harmonic_safe` | `√(m(1f) · m(2f))` | **Best starting point for lofi/vintage records** (treble rolled off above ~3 kHz) and for suppressing 3rd-harmonic ghosts (e.g., `F#` bleeding into `C#`). |
| `fundamental` | `m(1f)` | Very muffled 78 rpm / AM / phone recordings with minimal upper harmonics. |
| `hps` | `(m(1f)·m(2f)·m(3f))^(1/3)` | Strict harmonic product verification on clean recordings. |

All Goertzel magnitudes are normalized by the Hann window sum, so energy values and `--min-energy` thresholds remain consistent across sample rates and window sizes.

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for commit and contribution guidelines.

## License

MIT — see [LICENSE](LICENSE).
