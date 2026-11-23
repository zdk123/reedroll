import math
import unittest

from reedroll.analysis import (
    MODES,
    compute_pitch_roll,
    estimate_tuning,
    format_ascii_roll,
    format_numeric_table,
    midi_to_hz,
    midi_to_name,
    name_to_midi,
)


def _synth_harmonics(midi: int, dur_s: float, sr: int, partials: dict[int, float], a4_hz: float = 440.0):
    f0 = midi_to_hz(midi, a4_hz)
    n = int(sr * dur_s)
    return [
        sum(amp * math.sin(2.0 * math.pi * h * f0 * t / sr) for h, amp in partials.items())
        for t in range(n)
    ]


class TestNoteParsing(unittest.TestCase):
    def test_note_name_roundtrip_and_enharmonics(self):
        self.assertEqual(name_to_midi("A4"), 69)
        self.assertEqual(name_to_midi("F#4"), 66)
        self.assertEqual(name_to_midi("Bb3"), 58)
        self.assertEqual(name_to_midi(" bb3 "), 58)
        self.assertEqual(name_to_midi("Cb4"), 59)
        self.assertEqual(name_to_midi("Fb4"), 64)
        self.assertEqual(name_to_midi("E#4"), 65)
        self.assertEqual(name_to_midi("B#3"), 60)
        self.assertEqual(midi_to_name(66), "F#4")
        self.assertEqual(midi_to_name(60), "C4")

    def test_invalid_note_names(self):
        for bad in ("", "H4", "A##4", "C", "4A", "G10"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    name_to_midi(bad)

    def test_midi_to_hz(self):
        self.assertAlmostEqual(midi_to_hz(69, 440.0), 440.0, places=6)
        self.assertAlmostEqual(midi_to_hz(57, 440.0), 220.0, places=6)
        self.assertAlmostEqual(midi_to_hz(69, 442.0), 442.0, places=6)


class TestPitchRoll(unittest.TestCase):
    def test_magnitude_normalized_across_sr_and_window(self):
        # Unit-ish amplitude 0.5 sine at A4 should give ~0.5 regardless of sr or win_ms
        vals = []
        for sr, win_ms in ((12000, 30.0), (12000, 60.0), (24000, 35.0)):
            mono = _synth_harmonics(69, 0.12, sr, {1: 0.5})
            roll = compute_pitch_roll(mono, sr, notes=[69], win_ms=win_ms, hop_ms=20.0, mode="fundamental")
            vals.append(roll.energies[0][0])
        for v in vals:
            self.assertAlmostEqual(v, 0.5, delta=0.03)

    def test_all_modes_detect_target_note(self):
        sr = 24000
        # Rich reed-like spectrum with harmonics 1..4 on F#4 (66)
        mono = _synth_harmonics(66, 0.15, sr, {1: 0.4, 2: 0.35, 3: 0.25, 4: 0.2})
        notes = [64, 65, 66, 67, 68]
        for mode in MODES:
            with self.subTest(mode=mode):
                roll = compute_pitch_roll(mono, sr, notes=notes, win_ms=35.0, hop_ms=20.0, mode=mode)
                self.assertGreater(len(roll.times), 0)
                peaks = [roll.note_names[row.index(max(row))] for row in roll.energies]
                self.assertTrue(all(p == "F#4" for p in peaks))

    def test_harmonic_safe_suppresses_third_harmonic_ghost(self):
        # F#4 has a strong 3rd harmonic at ~2*f(C#5), which can leak into bright mode on C#5.
        # harmonic_safe requires both 1f and 2f of C#5, suppressing the ghost.
        sr = 24000
        mono = _synth_harmonics(66, 0.12, sr, {1: 0.4, 2: 0.35, 3: 0.35})
        roll = compute_pitch_roll(mono, sr, notes=[66, 73], win_ms=35.0, hop_ms=20.0, mode="harmonic_safe")
        f_sharp = roll.energies[0][0]
        c_sharp = roll.energies[0][1]
        self.assertGreater(f_sharp, 0.3)
        self.assertLess(c_sharp, f_sharp * 0.15)

    def test_pitch_roll_detects_fast_ornament(self):
        sr = 12000
        seq = [(62, 0.06), (64, 0.06), (66, 0.06), (69, 0.06), (66, 0.12)]
        mono = []
        for m, dur in seq:
            mono.extend(_synth_harmonics(m, dur, sr, {1: 0.5, 2: 0.3}))
        roll = compute_pitch_roll(
            mono, sr, notes=[62, 64, 66, 67, 69], win_ms=30, hop_ms=15, mode="harmonic_safe"
        )
        peaks = [roll.note_names[row.index(max(row))] for row in roll.energies]
        for expected in ("D4", "E4", "F#4", "A4"):
            self.assertIn(expected, peaks)
        self.assertNotIn("G4", peaks)
        ascii_out = format_ascii_roll(roll)
        num_out = format_numeric_table(roll)
        self.assertIn("F#4", ascii_out)
        self.assertIn("##", ascii_out)
        self.assertIn("F#4", num_out)

    def test_exact_window_length_produces_single_frame(self):
        sr = 12000
        win = int(sr * 30.0 / 1000.0)
        mono = [0.5 * math.sin(2.0 * math.pi * 440.0 * t / sr) for t in range(win)]
        roll = compute_pitch_roll(mono, sr, notes=[69], win_ms=30.0, hop_ms=15.0, mode="fundamental")
        self.assertEqual(len(roll.times), 1)
        self.assertAlmostEqual(roll.energies[0][0], 0.5, delta=0.03)

    def test_validation_errors(self):
        mono = [0.0] * 1000
        with self.assertRaises(ValueError):
            compute_pitch_roll(mono, 12000, mode="invalid")
        with self.assertRaises(ValueError):
            compute_pitch_roll(mono, 0)
        with self.assertRaises(ValueError):
            compute_pitch_roll(mono, 12000, win_ms=0)
        with self.assertRaises(ValueError):
            compute_pitch_roll(mono, 12000, hop_ms=-5)
        with self.assertRaises(ValueError):
            compute_pitch_roll(mono, 12000, a4_hz=0)
        with self.assertRaises(ValueError):
            compute_pitch_roll(mono, 12000, midi_lo=72, midi_hi=60)

    def test_formatting_skips_quiet_frames(self):
        roll = compute_pitch_roll([0.0] * 1200, 12000, notes=[60, 62], win_ms=30.0, hop_ms=15.0)
        self.assertEqual(len(format_ascii_roll(roll).splitlines()), 1)
        self.assertEqual(len(format_numeric_table(roll).splitlines()), 1)


class TestTuningEstimation(unittest.TestCase):
    def test_detuned_vintage_record_detection(self):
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

    def test_monophonic_detuned_detection(self):
        # Single-note line should not bias toward ±50 cents
        sr = 12000
        a4_true = 440.0 * (2.0 ** (-25.0 / 1200.0))  # -25 cents
        mono = []
        for m in (62, 66, 69):
            mono.extend(_synth_harmonics(m, 0.5, sr, {1: 0.4, 2: 0.25}, a4_hz=a4_true))
        cents, _ = estimate_tuning(mono, sr, cents_range=50, cents_step=5)
        self.assertAlmostEqual(cents, -25.0, delta=5.0)

    def test_tuning_silence_and_short_buffer_fallback(self):
        self.assertEqual(estimate_tuning([0.0] * 4000, 12000), (0.0, 440.0))
        self.assertEqual(estimate_tuning([0.1] * 10, 12000), (0.0, 440.0))


if __name__ == "__main__":
    unittest.main()
