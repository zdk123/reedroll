from __future__ import annotations

import math
import unittest
import xml.etree.ElementTree as ET

from reedroll.analysis import midi_to_hz
from reedroll.draft import (
    PROFILES,
    SCALES,
    DraftParams,
    NoteEvent,
    ScoreDraft,
    align_beat_grid,
    auto_detect_ornament_spans,
    compute_onset_flux,
    draft_from_pcm,
    draft_to_musicxml,
    draft_to_two_staff_musicxml,
    estimate_bpm,
    extract_notes,
    midi_to_spelled_name,
    parse_key_signature,
    parse_key_tonic,
    parse_scale_spec,
    parse_time_signature,
    quantize_to_draft,
    scale_pitch_classes,
    tag_ornament_span,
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

    def test_scale_parsing_and_tonics(self):
        self.assertEqual(parse_key_tonic("Bm"), (2, 11))
        self.assertEqual(parse_key_tonic("D"), (2, 2))
        self.assertEqual(parse_key_tonic("Gm"), (-2, 7))
        self.assertEqual(parse_key_tonic("Bb"), (-2, 10))
        self.assertIn("minor_pentatonic", SCALES)
        self.assertIn("hijaz", SCALES)
        self.assertIn("dorian", SCALES)

        # B minor pentatonic = {B(11), D(2), E(4), F#(6), A(9)} — excludes C#(1) and G(7)
        bm_pent = scale_pitch_classes("minor_pentatonic", key_fifths=2, tonic_pc=11)
        self.assertEqual(bm_pent, {11, 2, 4, 6, 9})
        self.assertNotIn(1, bm_pent)
        self.assertNotIn(7, bm_pent)

        # Explicit TONIC:SCALE overrides key_fifths
        name, tonic, hijaz_a = parse_scale_spec("A:hijaz", key_fifths=0)
        self.assertEqual(name, "hijaz")
        self.assertEqual(tonic, 9)
        self.assertEqual(hijaz_a, {9, 10, 1, 2, 4, 5, 7})

        with self.assertRaises(ValueError):
            parse_scale_spec("not_a_real_scale")

    def test_modal_and_directional_prior_suppresses_downward_overtone_allows_ascent(self):
        sr = 24000
        # Scenario: Bm descending cadence D5 (74) -> brief weak C#5 (73, 3xF# bleed) -> B4 (71),
        # followed by a strong ascending pickup B4 (71) -> C#5 (73) -> D5 (74).
        # During the downward drop, C#5 is slightly louder than B4/D5 gap bleed (mimicking 3xF#),
        # while during the ascending run C#5 is played cleanly at full melody amplitude.
        d5_down = _synth_note(74, 0.24, sr, amp=0.80)
        weak_cs5 = [
            a + b
            for a, b in zip(
                _synth_note(73, 0.08, sr, amp=0.55),
                _synth_note(71, 0.08, sr, amp=0.48),
            )
        ]
        b4_land = _synth_note(71, 0.26, sr, amp=0.80)
        strong_cs5_up = _synth_note(73, 0.16, sr, amp=0.95)
        d5_up = _synth_note(74, 0.22, sr, amp=0.85)
        mono = d5_down + weak_cs5 + b4_land + strong_cs5_up + d5_up

        # With B minor_pentatonic + downward out-of-scale penalty:
        # descending D5 -> B4 skips weak C#5, while strong ascending B4 -> C#5 -> D5 keeps C#5!
        p_modal = DraftParams(
            scale="minor_pentatonic",
            scale_tonic=11,
            out_of_scale_pen=0.12,
            downward_out_of_scale_pen=0.22,
            micro_ornaments=False,
        )
        evs = extract_notes(mono, sr, 0.0, midi_lo=69, midi_hi=78, key_fifths=2, params=p_modal)
        midis = [e.midi for e in evs]
        # First transition must be D5 (74) -> B4 (71) directly (no C#5 on downward drop)
        self.assertGreaterEqual(len(midis), 4)
        self.assertEqual(midis[:2], [74, 71])
        # Ascending segment still recovers genuine strong C#5 (73) -> D5 (74)
        self.assertIn(73, midis[2:])
        self.assertEqual(midis[-1], 74)

    def test_onset_flux_and_3f_6f_stradella_chord_bleed_suppression(self):
        # 1. Pure compute_onset_flux check: fresh attack ~1.0, steady sustain ~0.0 after lookback window
        scores = [
            [0.50, 0.01],
            [0.50, 0.01],
            [0.50, 0.80],
            [0.50, 0.80],
            [0.50, 0.80],
        ]
        flux = compute_onset_flux(scores, lookback=2)
        self.assertLess(flux[2][0], 0.05)     # steady bin 0
        self.assertGreater(flux[2][1], 0.90)  # fresh attack on bin 1
        self.assertLess(flux[4][1], 0.05)     # bin 1 now sustaining steadily

        # 2. Acoustic Stradella bleed test:
        # Continuous steady LH F#3 (54) spraying strong 3f (C#5=73), 6f (C#6=85), and 9f harmonics
        # underneath RH D5 (74) -> 120 ms RH pause -> RH E5 (76).
        sr = 24000
        total_dur = 0.72
        lh_drone = _synth_note(
            54, total_dur, sr,
            partials={1: 0.42, 2: 0.24, 3: 0.22, 6: 0.16, 9: 0.12},
            amp=1.0,
        )
        rh_mel = (
            _synth_note(74, 0.28, sr, amp=0.90)
            + _synth_silence(0.14, sr)
            + _synth_note(76, 0.30, sr, amp=0.90)
        )
        n = min(len(lh_drone), len(rh_mel))
        mono = [lh_drone[i] + rh_mel[i] for i in range(n)]

        p_bleed = DraftParams(
            onset_flux_weight=0.22,
            sixth_harmonic_ghost_ratio=3.2,
            micro_ornaments=False,
        )
        evs = extract_notes(mono, sr, 0.0, midi_lo=71, midi_hi=81, key_fifths=2, params=p_bleed)
        midis = [e.midi for e in evs]
        self.assertEqual(midis, [74, 76])
        self.assertNotIn(73, midis)

    def test_ornament_span_tagging_auto_detect_and_two_staff_musicxml(self):
        # Construct a 2-bar 2/4 draft with:
        # Bar 1 beat 1.0..1.5: written-out upper mordent F5(1)-G5(1)-F5(2) (slots 0..4), then Eb5(4) (4..8),
        # beat 2.0..3.0: F5(8) with grace Eb5 (slots 8..16)
        # Bar 2 beat 1.0..2.0: 5-note double mordent/trill A5(1)-B5(1)-A5(1)-B5(1)-A5(4) (slots 16..24), rest (24..32)
        slots: list[tuple[int | None, bool]] = [(None, False)] * 32
        slots[0] = (77, True)
        slots[1] = (79, True)
        slots[2] = (77, True)
        slots[3] = (77, False)
        slots[4] = (75, True)
        for s in range(5, 8):
            slots[s] = (75, False)
        slots[8] = (77, True)
        for s in range(9, 16):
            slots[s] = (77, False)
        slots[16] = (81, True)
        slots[17] = (83, True)
        slots[18] = (81, True)
        slots[19] = (83, True)
        slots[20] = (81, True)
        for s in range(21, 24):
            slots[s] = (81, False)

        draft = ScoreDraft(
            draft_version="0.3.0", audio_file="orn.wav", start_s=0.0, dur_s=2.0,
            bpm=120.0, time_sig=(2, 4), key_fifths=-2, n_measures=2, a4_hz=440.0,
            midi_lo=70, midi_hi=86, profile="accordion", params={},
            bar_starts_s=[0.0, 1.0, 2.0], divisions=8, slots=slots,
            decorations={8: {"graces": [75]}},
        )
        # Untagged draft must omit "ornaments" key for v0.3 hash compatibility
        self.assertNotIn("ornaments", draft.to_dict())

        # Auto-detect should spot O1 (mordent), O2 (grace_sweep), O3 (trill)
        auto_orns = auto_detect_ornament_spans(draft)
        self.assertEqual([(o.id, o.kind, o.start_slot, o.end_slot) for o in auto_orns], [
            ("O1", "mordent", 0, 4),
            ("O2", "grace_sweep", 8, 16),
            ("O3", "trill", 16, 24),
        ])

        # Manual tagging + JSON round-trip + overlap check
        tagged = tag_ornament_span(
            draft, ornament_id="O1", measure=1, beat=1.0, dur_beats=0.5,
            kind="mordent", label="O1 (pent.)",
        )
        tagged = tag_ornament_span(
            tagged, ornament_id="O2", measure=2, beat=1.0, dur_beats=1.0,
            kind="trill",
        )
        rt = ScoreDraft.from_dict(tagged.to_dict())
        self.assertEqual(len(rt.ornaments), 2)
        self.assertEqual(rt.ornaments[0].label, "O1 (pent.)")
        with self.assertRaises(ValueError):
            tag_ornament_span(tagged, ornament_id="O_DUP", measure=1, beat=1.25, dur_beats=0.25)

        # Two-staff MusicXML export: P1 (Compact) + P2 (Written-Out), exact measure durations!
        xml = draft_to_two_staff_musicxml(tagged)
        root = ET.fromstring(xml)
        parts = root.findall("part")
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[0].attrib["id"], "P1")
        self.assertEqual(parts[1].attrib["id"], "P2")

        # P1 Compact must have inverted-mordent, trill-mark, O1 (pent.) label, and muted volume=0
        self.assertIsNotNone(parts[0].find(".//inverted-mordent"))
        self.assertIsNotNone(parts[0].find(".//trill-mark"))
        p1_words = [w.text for w in parts[0].findall(".//words")]
        self.assertIn("O1 (pent.)", p1_words)
        self.assertIn("O2", p1_words)
        p1_vol = root.find('.//score-part[@id="P1"]//volume')
        p2_vol = root.find('.//score-part[@id="P2"]//volume')
        self.assertEqual(p1_vol.text, "0")
        self.assertEqual(p2_vol.text, "80")

        # P2 Written-Out preserves all 32nd-note written-out pitches (more notes than collapsed P1)
        p1_notes = [n for n in parts[0].findall(".//note") if n.find("rest") is None and n.find("grace") is None]
        p2_notes = [n for n in parts[1].findall(".//note") if n.find("rest") is None and n.find("grace") is None]
        self.assertLess(len(p1_notes), len(p2_notes))

        # Every measure on BOTH staves must sum to exact slots_per_bar (16)
        for part in parts:
            for meas in part.findall("measure"):
                dur_sum = sum(int(d.text) for d in meas.findall("note/duration"))
                self.assertEqual(dur_sum, draft.slots_per_bar)


if __name__ == "__main__":
    unittest.main()
