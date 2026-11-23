# `reedroll`

A Python library and CLI for transcribing fast musical ornaments. It prints semitone-spaced Goertzel piano rolls, estimates tuning offsets on detuned recordings, and slices pitch-preserved slow clips.

Built for accordion and bayan transcription, though it works well on concertina, harmonica, fiddle, mandolin, and other fast acoustic recordings.

## Demos: resolving fast ornaments vs. direct audio-to-MIDI

Each comparison pairs a clean, openly licensed (`CC0` or `CC BY`) solo folk recording with `reedroll` (`--mode hps --auto-tune`), Spotify's `basic-pitch` (ONNX) on the exact same clip, and 3-part audio playback (original recording → verified MuseScore 4 notation transcribed using `reedroll` → `basic-pitch` direct MIDI).

### Featured: Tatar solo bayan dance ("Әйдәгез биеп алыйк", CC BY)

A 2.8-second solo Tatar bayan *biyü* excerpt ([YouTube, CC BY](https://www.youtube.com/watch?v=r5SRsA4kLnE)), scanned across the right-hand range (`B4–C6`).

![reedroll vs. basic-pitch on CC BY Tatar solo bayan dance](docs/demo_tatar_biyu.gif)

[Watch with 3-part audio (`docs/demo_tatar_biyu.mp4`)](docs/demo_tatar_biyu.mp4)

On the left, `reedroll` separates the Bar 2 `F5–G5–F5` upper mordent and `Eb5` cut (`O1`), the twin Bar 3 `F5–G5–F5` mordent (`O2`), and the `Eb5–C5` descent (`O3`). On the right, `basic-pitch` drops `O1`'s `G5` and `Eb5` completely and smears `F5` across `O2` and `O3`.

### More folk traditions

| Tradition | Instrument | Excerpt & License | What `basic-pitch` drops or smears | 3-part audio video |
| :--- | :--- | :--- | :--- | :--- |
| **Tatar** | Solo bayan | [*"Әйдәгез биеп алыйк"* (CC BY)](https://www.youtube.com/watch?v=r5SRsA4kLnE) | Twin `F5–G5–F5` mordents, `Eb5` cut, `Eb5–C5` descent | [demo_tatar_biyu.mp4](docs/demo_tatar_biyu.mp4) |
| **Swedish** | Solo accordion | [*"Dalapolska"*, Svenskt visarkiv (CC0)](https://commons.wikimedia.org/wiki/File:Dalapolska_-_SMV_-_SVA_BB_3559_08.wav) | 610 ms hole in `O1`, `A4–B4–A4` mordent, `B4–D5–B4` cut | [demo_dalapolska.mp4](docs/demo_dalapolska.mp4) |
| **Serbian** | Solo harmonika | [*"Moravac"*, Stole1963 (CC BY)](https://www.youtube.com/watch?v=dy1fAzwGRrQ) | `E5–F5–E5` semitone *trilers* (310 ms gap + flat `E5`), `G5–F#5` snap | [demo_moravac.mp4](docs/demo_moravac.mp4) |
| **Irish** | Solo fiddle | [*"The Mountain Road"*, Tim Cornell (CC BY)](https://www.youtube.com/watch?v=vFkFuFpyY4I) | `B4` reel cut on `F#4`, passing `G4` and `E4` eighths | [demo_mountain_road.mp4](docs/demo_mountain_road.mp4) |
| **Greek** | Solo Rebetiko accordion | [*"Ap' tin poli enas mortis"*, Z. Vamvakousis (CC BY)](https://www.youtube.com/watch?v=FjVZQhFi7lM) | `A5` pickup (200 ms gap), `[C6]D6` & `[B5]C6` snaps, *hijaz* `G#5` turn | [demo_rebetiko.mp4](docs/demo_rebetiko.mp4) |

<details>
<summary><strong>Swedish solo accordion: "Dalapolska" (CC0, 3/4 polska, -10c)</strong></summary>

![reedroll vs. basic-pitch on CC0 Dalapolska solo accordion](docs/demo_dalapolska.gif)

`reedroll` detects the `-10 cent` tuning offset (`A4 = 437.5 Hz`) and resolves `O1: D5–E5–C5–B4`, `O2: A4–B4–A4` 32nd-note mordent, and `O3: B4–D5–B4` upper cut. `basic-pitch` leaves a 610 ms hole across `O1`, drops the `C5` pickup and `O2` mordent, and misses the `O3` cut. [Watch `docs/demo_dalapolska.mp4`](docs/demo_dalapolska.mp4).

</details>

<details>
<summary><strong>Serbian solo harmonika: "Moravac" (CC BY, 2/4 kolo, -5c)</strong></summary>

![reedroll vs. basic-pitch on CC BY Serbian Moravac harmonika](docs/demo_moravac.gif)

`reedroll` detects the `-5 cent` offset (`A4 = 438.7 Hz`) and separates the chromatic Serbian *trilers* and grace snaps (`O1: E5–F5–E5`, `O2: F#5–E5–F#5`, `O3: G5–F#5`, and `O4: E5–F5–E5`, where `F5` natural cuts against D major) across `B4–A5`. `basic-pitch` leaves a 310 ms gap over `O1`, drops `E5` in `O2`, leaves a 280 ms gap across `O3`, and flattens `O4` into plain `E5`. [Watch `docs/demo_moravac.mp4`](docs/demo_moravac.mp4).

</details>

<details>
<summary><strong>Irish solo fiddle: "The Mountain Road" (CC BY, 4/4 reel)</strong></summary>

![reedroll vs. basic-pitch on CC BY Irish solo fiddle](docs/demo_mountain_road.gif)

On unaccompanied solo fiddle, `reedroll` resolves the Bar 1 grace slides, the `B4` upper reel cut inside the Bar 2 `F#4` roll (`O3`), and passing `G4` (`O1`) and `E4` (`O2`, `O4`) eighths, while `basic-pitch` drops those notes and smears `A4` across Bar 3. [Watch `docs/demo_mountain_road.mp4`](docs/demo_mountain_road.mp4).

</details>

<details>
<summary><strong>Greek Rebetiko solo accordion: "Ap' tin poli enas mortis" (CC BY, 2/4 hasapiko)</strong></summary>

![reedroll vs. basic-pitch on CC BY Greek Rebetiko solo accordion](docs/demo_rebetiko.gif)

Across `C5–E6`, `reedroll` catches the `A5` pickup (`O1`), the staccato repeated-note grace snaps `[C6]D6` (`O2`) and `[B5]C6` (`O3`), and the *hijaz* `A5–G#5–A5` lower mordent (`O4`). `basic-pitch` leaves a 200 ms gap at `O1`, drops both grace snaps, and flattens `O4` into repeated `A5`. [Watch `docs/demo_rebetiko.mp4`](docs/demo_rebetiko.mp4).

</details>

Reproduce any comparison with [examples/build_demo.py](examples/build_demo.py) (`--list` shows all presets and source URLs).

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
