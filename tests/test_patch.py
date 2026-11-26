from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path

from reedroll.draft import DRAFT_VERSION, ScoreDraft, draft_to_musicxml
from reedroll.patch import (
    PATCH_SCHEMA_VERSION,
    PatchConflictError,
    PatchValidationError,
    apply_patch,
    diff_drafts,
    format_patch_stats,
    summarize_patches,
)


def _make_draft(n_measures: int = 2, beats: int = 2, beat_type: int = 4, key_fifths: int = -2) -> ScoreDraft:
    slots_per_bar = beats * (32 // beat_type)
    total = n_measures * slots_per_bar
    slots: list[tuple[int | None, bool]] = [(None, False)] * total
    # Bar 1: F5 (77) quarter [0..8), G5 (79) eighth [8..12), A#5/Bb5 (82) ghost [12..16)
    slots[0] = (77, True)
    for s in range(1, 8):
        slots[s] = (77, False)
    slots[8] = (79, True)
    for s in range(9, 12):
        slots[s] = (79, False)
    slots[12] = (82, True)
    for s in range(13, 16):
        slots[s] = (82, False)
    # Bar 2: shattered F5 (77) [16..20) + F5 [20..24), rest [24..32)
    slots[16] = (77, True)
    for s in range(17, 20):
        slots[s] = (77, False)
    slots[20] = (77, True)
    for s in range(21, 24):
        slots[s] = (77, False)

    return ScoreDraft(
        draft_version=DRAFT_VERSION,
        audio_file="test.wav",
        start_s=0.0,
        dur_s=2.0,
        bpm=120.0,
        time_sig=(beats, beat_type),
        key_fifths=key_fifths,
        n_measures=n_measures,
        a4_hz=440.0,
        midi_lo=70,
        midi_hi=84,
        profile="accordion",
        params={},
        bar_starts_s=[0.0, 1.0, 2.0],
        divisions=8,
        slots=slots,
        decorations={},
    )


class TestPatchEngine(unittest.TestCase):
    def test_all_typed_ops_and_order_invariance(self):
        draft = _make_draft()
        mutations = [
            # Phase 1: mordent on m1 beat 1.0..1.5 (slots 0..4) -> F5-G5-F5 (1, 1, 2)
            {"op": "mordent", "measure": 1, "beat": 1.0, "dur_beats": 0.5, "pitches": ["F5", "G5", "F5"], "reason": "missed_ornament"},
            # Phase 1: replace m1 beat 2.0 (slots 8..12) G5 -> Eb5
            {"op": "replace", "measure": 1, "beat": 2.0, "dur_beats": 0.5, "pitch": "Eb5", "expect": "G5", "reason": "wrong_pitch"},
            # Phase 1: delete phantom Bb5 at m1 beat 2.5..3.0 (slots 12..16)
            {"op": "delete", "measure": 1, "beat": 2.5, "dur_beats": 0.5, "expect": "Bb5", "reason": "octave_ghost"},
            # Phase 1: merge_tie shattered F5 in m2 beat 1.0..2.0 (slots 16..24)
            {"op": "merge_tie", "measure": 2, "beat": 1.0, "dur_beats": 1.0, "reason": "spurious_split"},
            # Phase 1: insert D5 into rest m2 beat 2.0..2.5 (slots 24..28)
            {"op": "insert", "measure": 2, "beat": 2.0, "dur_beats": 0.5, "pitch": "D5", "reason": "missed_ornament"},
            # Phase 2: grace on m1 beat 2.0 (lands on replaced Eb5)
            {"op": "grace", "measure": 1, "beat": 2.0, "pitches": ["F5"], "reason": "missed_ornament"},
            # Phase 2: staccato on m2 beat 2.0 (lands on inserted D5)
            {"op": "articulate", "measure": 2, "beat": 2.0, "staccato": True, "reason": "articulation"},
        ]

        base_patch = {
            "schema_version": PATCH_SCHEMA_VERSION,
            "draft_version": draft.draft_version,
            "draft_sha256": draft.sha256(),
            "mutations": mutations,
        }
        ref_draft, warnings = apply_patch(draft, base_patch, strict_hash=True)
        self.assertEqual(warnings, [])
        ref_hash = ref_draft.sha256()
        ref_xml = draft_to_musicxml(ref_draft)

        # Verify expected musical state
        self.assertEqual(ref_draft.slots[0], (77, True))   # F5 32nd
        self.assertEqual(ref_draft.slots[1], (79, True))   # G5 32nd
        self.assertEqual(ref_draft.slots[2], (77, True))   # F5 16th
        self.assertEqual(ref_draft.slots[4], (77, True))   # continuation promoted to onset cleanly
        self.assertEqual(ref_draft.slots[8], (75, True))   # Eb5
        self.assertEqual(ref_draft.slots[12], (None, False))  # deleted Bb5
        self.assertEqual(ref_draft.slots[16], (77, True))  # merged F5
        self.assertEqual(ref_draft.slots[20], (77, False))  # no internal split
        self.assertEqual(ref_draft.slots[24], (74, True))  # inserted D5
        self.assertEqual(ref_draft.decorations[8]["graces"], [77])
        self.assertTrue(ref_draft.decorations[24]["staccato"])

        # Strict order-invariance: 25 random permutations must yield identical sha256 & MusicXML
        rng = random.Random(42)
        for _ in range(25):
            shuffled = list(mutations)
            rng.shuffle(shuffled)
            p = dict(base_patch, mutations=shuffled)
            out_draft, _ = apply_patch(draft, p, strict_hash=True)
            self.assertEqual(out_draft.sha256(), ref_hash)
            self.assertEqual(draft_to_musicxml(out_draft), ref_xml)

    def test_rewrite_measure(self):
        draft = _make_draft()
        patch = {
            "schema_version": PATCH_SCHEMA_VERSION,
            "mutations": [
                {
                    "op": "rewrite_measure",
                    "measure": 2,
                    "events": [
                        {"beat": 1.0, "dur_beats": 1.0, "pitch": "Bb4", "staccato": True},
                        {"beat": 2.0, "dur_beats": 1.0, "pitch": "C5", "graces": ["B4"], "slide": True},
                    ],
                    "reason": "grid_drift",
                }
            ],
        }
        out, _ = apply_patch(draft, patch)
        self.assertEqual(out.slots[16], (70, True))
        self.assertTrue(out.decorations[16]["staccato"])
        self.assertEqual(out.slots[24], (72, True))
        self.assertEqual(out.decorations[24]["graces"], [71])
        self.assertTrue(out.decorations[24]["slide"])

    def test_conflict_and_validation_errors(self):
        draft = _make_draft()

        # Overlapping Phase 1 spans -> PatchConflictError
        with self.assertRaises(PatchConflictError):
            apply_patch(draft, {
                "schema_version": 1,
                "mutations": [
                    {"op": "delete", "measure": 1, "beat": 1.0, "dur_beats": 1.0, "reason": "x"},
                    {"op": "replace", "measure": 1, "beat": 1.5, "dur_beats": 0.5, "pitch": "D5", "reason": "x"},
                ],
            })

        # rewrite_measure colliding with Phase 2 op in same measure -> PatchConflictError
        with self.assertRaises(PatchConflictError):
            apply_patch(draft, {
                "schema_version": 1,
                "mutations": [
                    {"op": "rewrite_measure", "measure": 1, "events": [], "reason": "x"},
                    {"op": "grace", "measure": 1, "beat": 1.0, "pitches": ["G5"], "reason": "x"},
                ],
            })

        # Duplicate grace on same onset -> PatchConflictError
        with self.assertRaises(PatchConflictError):
            apply_patch(draft, {
                "schema_version": 1,
                "mutations": [
                    {"op": "grace", "measure": 1, "beat": 1.0, "pitches": ["G5"], "reason": "x"},
                    {"op": "grace", "measure": 1, "beat": 1.0, "pitches": ["Eb5"], "reason": "x"},
                ],
            })

        # Decoration landing on rest after delete -> PatchConflictError
        with self.assertRaises(PatchConflictError):
            apply_patch(draft, {
                "schema_version": 1,
                "mutations": [
                    {"op": "delete", "measure": 1, "beat": 2.5, "dur_beats": 0.5, "reason": "octave_ghost"},
                    {"op": "articulate", "measure": 1, "beat": 2.5, "staccato": True, "reason": "articulation"},
                ],
            })

        # Insert onto non-empty slot -> PatchValidationError
        with self.assertRaises(PatchValidationError):
            apply_patch(draft, {
                "schema_version": 1,
                "mutations": [
                    {"op": "insert", "measure": 1, "beat": 1.0, "dur_beats": 0.5, "pitch": "D5", "reason": "x"},
                ],
            })

        # Strict hash mismatch -> PatchValidationError
        with self.assertRaises(PatchValidationError):
            apply_patch(draft, {
                "schema_version": 1,
                "draft_sha256": "0" * 64,
                "mutations": [],
            }, strict_hash=True)

        # Non-strict hash mismatch warns instead of failing
        _, warns = apply_patch(draft, {
            "schema_version": 1,
            "draft_sha256": "0" * 64,
            "mutations": [],
        }, strict_hash=False)
        self.assertEqual(len(warns), 1)

    def test_diff_drafts_exact_roundtrip(self):
        draft = _make_draft()
        # Construct a target by applying a rich set of edits
        hand_patch = {
            "schema_version": 1,
            "mutations": [
                {"op": "mordent", "measure": 1, "beat": 1.0, "dur_beats": 0.5, "pitches": ["F5", "G5", "F5"], "reason": "missed_ornament"},
                {"op": "delete", "measure": 1, "beat": 2.5, "dur_beats": 0.5, "reason": "octave_ghost"},
                {"op": "merge_tie", "measure": 2, "beat": 1.0, "dur_beats": 1.0, "reason": "spurious_split"},
                {"op": "insert", "measure": 2, "beat": 2.0, "dur_beats": 0.5, "pitch": "D5", "reason": "missed_ornament"},
                {"op": "grace", "measure": 1, "beat": 2.0, "pitches": ["F5"], "slide": True, "reason": "slide_missed"},
                {"op": "articulate", "measure": 2, "beat": 2.0, "staccato": True, "reason": "articulation"},
            ],
        }
        target, _ = apply_patch(draft, hand_patch)

        diff = diff_drafts(draft, target, meta={"tune": "unit_test"})
        self.assertGreater(diff["edit_count"], 0)
        reconstructed, warns = apply_patch(draft, diff["patch"], strict_hash=True)
        self.assertEqual(warns, [])
        self.assertEqual(reconstructed.slots, target.slots)
        self.assertEqual(reconstructed.decorations, target.decorations)

    def test_summarize_patches_and_formatting(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "a.patch.json"
            p2 = Path(tmp) / "b.patch.json"
            p1.write_text(json.dumps({
                "schema_version": 1,
                "meta": {"tune": "tatar", "instrument": "accordion", "tradition": "tatar"},
                "mutations": [
                    {"op": "delete", "measure": 1, "beat": 1.0, "dur_beats": 0.5, "reason": "octave_ghost"},
                    {"op": "mordent", "measure": 1, "beat": 2.0, "dur_beats": 0.5, "pitches": ["F5", "G5", "F5"], "reason": "missed_ornament"},
                ],
            }), encoding="utf-8")
            p2.write_text(json.dumps({
                "schema_version": 1,
                "meta": {"tune": "mtn", "instrument": "fiddle", "tradition": "irish"},
                "mutations": [
                    {"op": "grace", "measure": 1, "beat": 1.0, "pitches": ["F4"], "slide": True, "reason": "slide_missed"},
                ],
            }), encoding="utf-8")
            summary = summarize_patches([p1, p2])
            self.assertEqual(summary["files"], 2)
            self.assertEqual(summary["total_edits"], 3)
            self.assertEqual(summary["by_reason"]["octave_ghost"], 1)
            txt = format_patch_stats(summary)
            self.assertIn("octave_ghost", txt)
            self.assertIn("accordion", txt)

    def test_tag_ornament_op_order_invariance_and_diff_roundtrip(self):
        draft = _make_draft()
        mutations = [
            {"op": "mordent", "measure": 1, "beat": 1.0, "dur_beats": 0.5, "pitches": ["F5", "G5", "F5"], "reason": "missed_ornament"},
            {"op": "tag_ornament", "id": "O1", "measure": 1, "beat": 1.0, "dur_beats": 0.5, "kind": "mordent", "label": "O1", "reason": "other"},
            {"op": "tag_ornament", "id": "O2", "measure": 2, "beat": 1.0, "dur_beats": 1.0, "kind": "cadence", "reason": "other"},
            {"op": "merge_tie", "measure": 2, "beat": 1.0, "dur_beats": 1.0, "reason": "spurious_split"},
        ]
        patch = {"schema_version": 1, "mutations": mutations}
        ref, _ = apply_patch(draft, patch)
        self.assertEqual([o.id for o in ref.ornaments], ["O1", "O2"])
        self.assertEqual(ref.ornaments[0].base_midi, 77)

        # Permutations produce identical sha256
        rng = random.Random(7)
        for _ in range(15):
            shuf = list(mutations)
            rng.shuffle(shuf)
            out, _ = apply_patch(draft, {"schema_version": 1, "mutations": shuf})
            self.assertEqual(out.sha256(), ref.sha256())

        # Overlapping tag_ornament ops raise PatchConflictError
        with self.assertRaises(PatchConflictError):
            apply_patch(draft, {
                "schema_version": 1,
                "mutations": [
                    {"op": "tag_ornament", "id": "O1", "measure": 1, "beat": 1.0, "dur_beats": 0.5, "reason": "other"},
                    {"op": "tag_ornament", "id": "O2", "measure": 1, "beat": 1.25, "dur_beats": 0.5, "reason": "other"},
                ],
            })

        # diff_drafts preserves ornament tags cleanly
        diff = diff_drafts(draft, ref)
        rebuilt, _ = apply_patch(draft, diff["patch"], strict_hash=True)
        self.assertEqual([o.to_dict() for o in rebuilt.ornaments], [o.to_dict() for o in ref.ornaments])


if __name__ == "__main__":
    unittest.main()
