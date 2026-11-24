from __future__ import annotations

import math
import unittest
import xml.etree.ElementTree as ET

from reedroll.analysis import midi_to_hz
from reedroll.draft import (
    PROFILES,
    DraftParams,
    NoteEvent,
    ScoreDraft,
    align_beat_grid,
    draft_from_pcm,
    draft_to_musicxml,
    estimate_bpm,
    extract_notes,
    midi_to_spelled_name,
    parse_key_signature,
    parse_time_signature,
    quantize_to_draft,
)


def _synth_note(
    midi: int,
    dur_s: float,
    sr: int,
    partials: dict[int, float] | None = None,
    amp: float = 1.0,
    a4_hz: float = 440.0,
) -> list[float]:
    if partials is None:
        partials = {1: 0.45, 2: 0.30, 3: 0.20}
    f0 = midi_to_hz(midi, a4_hz)
    n = int(round(sr * dur_s))
    out: list[float] = []
    for t in range(n):
        # Smooth 4 ms attack/release envelope to avoid artificial click bursts
        env = 1.0
        fade = max(1, int(sr * 0.004))
        if t < fade:
            env = t / fade
        elif t >= n - fade:
            env = (n - 1 - t) / fade
        val = sum(a * math.sin(2.0 * math.pi * h * f0 * t / sr) for h, a in partials.items())
        out.append(amp * env * val)
    return out


def _synth_silence(dur_s: float, sr: int) -> list[float]:
    return [0.0] * int(round(sr * dur_s))


def _synth_slide(
    midi_from: float,
    midi_to: float,
    slide_s: float,
    hold_s: float,
    sr: int,
    a4_hz: float = 440.0,
) -> list[float]:
    """Synthesize a continuous pitch glide followed by a steady note."""
    n_slide = int(round(sr * slide_s))
    n_hold = int(round(sr * hold_s))
    out: list[float] = []
    phase = 0.0
    for i in range(n_slide + n_hold):
        frac = min(1.0, i / max(1, n_slide))
        m = midi_from + (midi_to - midi_from) * frac
        f = midi_to_hz(m, a4_hz)
        phase += 2.0 * math.pi * f / sr
        val = 0.45 * math.sin(phase) + 0.30 * math.sin(2.0 * phase) + 0.20 * math.sin(3.0 * phase)
        out.append(val)
    return out


class TestParsingAndSpelling(unittest.TestCase):
    def test_key_and_time_parsers(self):
        self.assertEqual(parse_key_signature("C"), 0)
        self.assertEqual(parse_key_signature("D"), 2)
        self.assertEqual(parse_key_signature("Bb"), -2)
        self.assertEqual(parse_key_signature("Am"), 0)
        self.assertEqual(parse_key_signature("Gm"), -2)
        self.assertEqual(parse_key_signature("-3"), -3)
        self.assertEqual(parse_time_signature("2/4"), (2, 4))
        self.assertEqual(parse_time_signature("6/8"), (6, 8))
        self.assertEqual(midi_to_spelled_name(82, -2), "Bb5")
        self.assertEqual(midi_to_spelled_name(82, 2), "A#5")

        with self.assertRaises(ValueError):
            parse_key_signature("H#")
        with self.assertRaises(ValueError):
            parse_time_signature("3/5")


class TestDraftExtraction(unittest.TestCase):
    def test_clean_melody_and_musicxml_roundtrip(self):
        sr = 24000
        # 2 bars of 2/4 at 120 BPM (0.5s per beat, 2.0s total): D5, E5, F#5, G5
        mono: list[float] = []
        for m in (74, 76, 78, 79):
            mono.extend(_synth_note(m, 0.50, sr))
        draft = draft_from_pcm(
            mono, sr, bpm=120.0, key_fifths=2, beats=2, beat_type=4, n_measures=2,
            midi_lo=71, midi_hi=81, profile="default",
        )
        # Verify serialization + hash determinism
        rt = ScoreDraft.from_dict(draft.to_dict())
        self.assertEqual(draft.sha256(), rt.sha256())

        onsets = [(i, m) for i, (m, is_on) in enumerate(draft.slots) if is_on]
        self.assertEqual([m for _, m in onsets], [74, 76, 78, 79])

        xml = draft_to_musicxml(draft)
        root = ET.fromstring(xml)
        self.assertEqual(root.tag, "score-partwise")
        self.assertEqual(len(root.findall(".//measure")), 2)

    def test_octave_ghost_suppression(self):
        sr = 24000
        # Strong Bb4 (70) with prominent 2nd/4th/6th harmonics mimicking LH accordion reed
        # while scanning RH range B4 (71) .. C6 (84): Bb5 (82) must NOT trigger as a ghost!
        lh_bb4 = _synth_note(70, 0.35, sr, partials={1: 0.65, 2: 0.35, 3: 0.25, 4: 0.22, 6: 0.16})
        rh_f5 = _synth_note(77, 0.35, sr, partials={1: 0.50, 2: 0.35, 3: 0.25})
        mono = rh_f5 + lh_bb4 + rh_f5
        evs = extract_notes(mono, sr, 0.0, midi_lo=71, midi_hi=84, profile="accordion")
        detected = [e.midi for e in evs]
        self.assertIn(77, detected)
        self.assertNotIn(82, detected)

    def test_hysteresis_suppresses_quiet_lh_rest_bleed(self):
        sr = 24000
        # Strong melody E5 (76) -> quiet LH B4 (71) during rest -> strong F#5 (78)
        mono = (
            _synth_note(76, 0.28, sr, amp=1.0)
            + _synth_note(71, 0.20, sr, amp=0.18)
            + _synth_note(78, 0.28, sr, amp=1.0)
        )
        evs = extract_notes(mono, sr, 0.0, midi_lo=71, midi_hi=81, profile="accordion")
        midis = [e.midi for e in evs]
        self.assertEqual(midis, [76, 78])

    def test_micro_ornament_mordent_recovery(self):
        sr = 24000
        # Sustained F5 (77) with a crisp 28 ms upper G5 (79) cut in the middle -> F5-G5-F5
        mono = (
            _synth_note(77, 0.11, sr)
            + _synth_note(79, 0.028, sr)
            + _synth_note(77, 0.16, sr)
        )
        evs = extract_notes(mono, sr, 0.0, midi_lo=71, midi_hi=84, profile="accordion")
        midis = [e.midi for e in evs]
        self.assertIn(79, midis)
        self.assertEqual(midis[0], 77)
        self.assertEqual(midis[-1], 77)

    def test_fiddle_pitch_glide_slide_detection(self):
        sr = 24000
        # Classic Irish fiddle upward semitone slide F4 (65) -> F#4 (66) followed by A4 (69)
        mono = (
            _synth_silence(0.05, sr)
            + _synth_slide(65.0, 66.0, slide_s=0.045, hold_s=0.26, sr=sr)
            + _synth_note(69, 0.28, sr)
        )
        evs = extract_notes(mono, sr, 0.0, midi_lo=61, midi_hi=72, profile="fiddle")
        f_sharp = [e for e in evs if e.midi == 66]
        self.assertTrue(f_sharp, f"Expected F#4 in {evs}")
        self.assertEqual(f_sharp[0].slide_from, 65)

    def test_onset_first_staccato_tagging(self):
        # 2 beats at 120 BPM (0.5s/beat): two crisp staccato quarter notes sounding 50% of beat
        evs = [
            NoteEvent(start_s=0.00, end_s=0.24, midi=76, peak=0.8),
            NoteEvent(start_s=0.50, end_s=0.74, midi=78, peak=0.8),
        ]
        # Set staccato_gap_beats=0.60 so the 0.52-beat gap is merged into staccato quarter
        params = DraftParams(staccato_gap_beats=0.60, elastic_grid=False)
        draft = quantize_to_draft(
            evs, dur_s=1.0, bpm=120.0, key_fifths=2, beats=2, beat_type=4,
            n_measures=1, params=params,
        )
        # First note should span full quarter (slots 0..7) and be tagged staccato
        self.assertEqual(draft.slots[0], (76, True))
        self.assertEqual(draft.slots[7], (76, False))
        self.assertTrue(draft.decorations.get(0, {}).get("staccato"))
        self.assertEqual(draft.slots[8], (78, True))

    def test_global_phase_alignment_fixes_shifted_clip(self):
        # All 4 quarter-note onsets shifted late by +60 ms (like mountain_road)
        evs = [
            NoteEvent(start_s=0.06 + i * 0.50, end_s=0.06 + i * 0.50 + 0.42, midi=74 + i, peak=0.8)
            for i in range(4)
        ]
        delta_t, _ = align_beat_grid(evs, dur_s=2.0, bpm=120.0, beats=2, beat_type=4, n_measures=2, elastic=False)
        self.assertAlmostEqual(delta_t, 0.06, delta=0.015)

        draft = quantize_to_draft(
            evs, dur_s=2.0, bpm=120.0, key_fifths=2, beats=2, beat_type=4, n_measures=2,
            params=DraftParams(elastic_grid=False),
        )
        onset_slots = [i for i, (_, is_on) in enumerate(draft.slots) if is_on]
        self.assertEqual(onset_slots, [0, 8, 16, 24])

    def test_estimate_bpm(self):
        # Regular 8th notes at 150 BPM -> beat=0.4s, eighth=0.2s
        evs = [NoteEvent(start_s=i * 0.20, end_s=i * 0.20 + 0.16, midi=74, peak=0.8) for i in range(10)]
        bpm = estimate_bpm(evs)
        self.assertAlmostEqual(bpm, 150.0, delta=3.0)

    def test_profiles_exist(self):
        for name in ("default", "accordion", "fiddle", "lofi"):
            self.assertIn(name, PROFILES)


if __name__ == "__main__":
    unittest.main()
