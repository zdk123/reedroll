import math
import unittest

from reedroll.analysis import (
    compute_pitch_roll,
    estimate_tuning,
    format_ascii_roll,
    format_numeric_table,
    midi_to_hz,
    midi_to_name,
    name_to_midi,
)
from reedroll.audio import _build_atempo_chain


class TestReedRoll(unittest.TestCase):
    def test_note_name_roundtrip(self):
        self.assertEqual(name_to_midi("A4"), 69)
        self.assertEqual(name_to_midi("F#4"), 66)
        self.assertEqual(name_to_midi("Bb3"), 58)
        self.assertEqual(midi_to_name(66), "F#4")

    def test_atempo_chaining(self):
        self.assertEqual(_build_atempo_chain(0.5), "atempo=0.5000")
        self.assertEqual(_build_atempo_chain(0.30), "atempo=0.5,atempo=0.6000")
        self.assertEqual(_build_atempo_chain(0.20), "atempo=0.5,atempo=0.5,atempo=0.8000")

    def test_detuned_vintage_record_detection(self):
        # Synthesize an A4=450 Hz (+39 cents) two-harmonic chord (D4 + F#4 + A4)
        sr = 12000
        a4_true = 440.0 * (2.0 ** (35.0 / 1200.0))  # +35 cents
        freqs = [midi_to_hz(m, a4_true) for m in (62, 66, 69)]
        mono = [
            sum(0.2 * math.sin(2 * math.pi * f * t / sr) + 0.1 * math.sin(4 * math.pi * f * t / sr) for f in freqs)
            for t in range(sr * 2)
        ]
        cents, a4_est = estimate_tuning(mono, sr, cents_range=50, cents_step=5)
        self.assertEqual(cents, 35.0)
        self.assertAlmostEqual(a4_est, a4_true, places=1)

    def test_pitch_roll_detects_fast_ornament(self):
        # 50 ms sequence: D4 -> E4 -> F#4 -> A4 -> F#4
        sr = 12000
        seq = [(62, 0.06), (64, 0.06), (66, 0.06), (69, 0.06), (66, 0.12)]
        mono = []
        for m, dur in seq:
            f = midi_to_hz(m)
            for t in range(int(sr * dur)):
                mono.append(0.5 * math.sin(2 * math.pi * f * t / sr) + 0.3 * math.sin(4 * math.pi * f * t / sr))
        roll = compute_pitch_roll(
            mono, sr, notes=[62, 64, 66, 67, 69], win_ms=30, hop_ms=15, mode="harmonic_safe"
        )
        # Peak note per frame should hit D4, E4, F#4, A4, F#4 and never G4
        peaks = [roll.note_names[row.index(max(row))] for row in roll.energies]
        self.assertIn("D4", peaks)
        self.assertIn("E4", peaks)
        self.assertIn("F#4", peaks)
        self.assertIn("A4", peaks)
        self.assertNotIn("G4", peaks)
        self.assertIn("F#4", format_ascii_roll(roll))
        self.assertIn("F#4", format_numeric_table(roll))


if __name__ == "__main__":
    unittest.main()
