"""Self-contained zero-dependency demo of reedroll on synthetic accordion audio.

Run directly from the repository root:
    PYTHONPATH=src python3 examples/demo_ornament.py
"""

from __future__ import annotations

import math
import random
from typing import List, Sequence, Tuple

from reedroll import (
    compute_pitch_roll,
    estimate_tuning,
    format_ascii_roll,
    format_numeric_table,
    midi_to_hz,
    name_to_midi,
)


def synthesize_accordion_phrase(
    melody: Sequence[Tuple[str, float]],
    lh_chord: Sequence[str],
    sr: int = 24000,
    a4_hz: float = 440.0,
    vintage_noise: bool = False,
) -> List[float]:
    """Synthesize a bright RH reed melody over a warm sustained LH chord."""
    rng = random.Random(42)
    lh_freqs = [midi_to_hz(name_to_midi(n), a4_hz) for n in lh_chord]
    samples: List[float] = []
    t_idx = 0

    for note_name, dur_s in melody:
        f_rh = midi_to_hz(name_to_midi(note_name), a4_hz)
        n_samp = int(sr * dur_s)
        for i in range(n_samp):
            t = t_idx / sr
            # Short attack/release envelope for crisp reed articulation
            env = min(1.0, i / max(1, int(0.004 * sr)), (n_samp - i) / max(1, int(0.004 * sr)))
            # Right-hand melody: rich 1f, 2f, 3f, 4f reed spectrum
            if vintage_noise:
                rh = env * (
                    0.35 * math.sin(2 * math.pi * f_rh * t)
                    + 0.28 * math.sin(4 * math.pi * f_rh * t)
                )
            else:
                rh = env * (
                    0.28 * math.sin(2 * math.pi * f_rh * t)
                    + 0.30 * math.sin(4 * math.pi * f_rh * t)
                    + 0.16 * math.sin(6 * math.pi * f_rh * t)
                    + 0.22 * math.sin(8 * math.pi * f_rh * t)
                )
            # Left-hand accompaniment chord: warm low fundamentals
            lh = sum(0.07 * math.sin(2 * math.pi * f * t) for f in lh_freqs)
            val = rh + lh
            if vintage_noise:
                # 60 Hz hum + light surface hiss
                val += 0.05 * math.sin(2 * math.pi * 60.0 * t) + rng.uniform(-0.04, 0.04)
            samples.append(val)
            t_idx += 1

    return samples


def main() -> None:
    # 1. Fast 32nd-note turn/ornament: D4 -> E4 -> F#4 -> A4 -> F#4 -> E4 -> D4
    melody = [
        ("D4", 0.08),
        ("E4", 0.05),
        ("F#4", 0.05),
        ("A4", 0.06),
        ("F#4", 0.05),
        ("E4", 0.05),
        ("D4", 0.10),
    ]
    sr = 24000
    clean = synthesize_accordion_phrase(melody, lh_chord=("D3", "F#3", "A3"), sr=sr)

    print("=== 1. Fast Bayan/Accordion Ornament (mode='bright') ===")
    roll = compute_pitch_roll(
        clean,
        sr,
        midi_lo=name_to_midi("C4"),
        midi_hi=name_to_midi("B4"),
        win_ms=30.0,
        hop_ms=15.0,
        mode="bright",
    )
    print(format_ascii_roll(roll))
    print()

    print("=== 2. Disputed Semitone Zoom (numeric table, 15 ms hop) ===")
    zoom_notes = [name_to_midi(n) for n in ("D4", "E4", "F#4", "G4", "A4")]
    zoom_roll = compute_pitch_roll(
        clean, sr, notes=zoom_notes, win_ms=30.0, hop_ms=15.0, mode="bright"
    )
    print(format_numeric_table(zoom_roll, rel_thresh=0.50))
    print()

    # 2. Detuned vintage recording (+35 cents, 60 Hz hum, rolled-off treble)
    a4_vintage = 440.0 * (2.0 ** (35.0 / 1200.0))
    vintage_melody = [("D4", 0.40), ("F#4", 0.40), ("A4", 0.40), ("F#4", 0.40)]
    vintage = synthesize_accordion_phrase(
        vintage_melody,
        lh_chord=("D3", "F#3", "A3"),
        sr=12000,
        a4_hz=a4_vintage,
        vintage_noise=True,
    )
    cents, a4_est = estimate_tuning(vintage, 12000)
    print("=== 3. Detuned Vintage Recording (+35 cents + hum/hiss) ===")
    print(f"Estimated tuning offset: {cents:+.1f} cents  (A4 = {a4_est:.2f} Hz)")
    v_roll = compute_pitch_roll(
        vintage,
        12000,
        notes=[name_to_midi(n) for n in ("D4", "E4", "F#4", "G4", "A4")],
        win_ms=40.0,
        hop_ms=40.0,
        mode="harmonic_safe",
        a4_hz=a4_est,
    )
    print(format_ascii_roll(v_roll))


if __name__ == "__main__":
    main()
