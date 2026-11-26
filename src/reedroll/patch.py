"""Order-invariant typed mutation / patch engine for reedroll ScoreDrafts."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .analysis import name_to_midi
from .draft import ORNAMENT_KINDS, OrnamentSpan, ScoreDraft, midi_to_spelled_name

PATCH_SCHEMA_VERSION = 1

PHASE0_OPS = ("rewrite_measure",)
PHASE1_OPS = ("delete", "replace", "insert", "mordent", "merge_tie")
PHASE2_OPS = ("grace", "articulate", "tag_ornament")
ALL_OPS = PHASE0_OPS + PHASE1_OPS + PHASE2_OPS

CANONICAL_REASONS = (
    "octave_ghost",
    "lh_bleed",
    "missed_ornament",
    "spurious_split",
    "grid_drift",
    "staccato_truncation",
    "slide_missed",
    "double_stop",
    "wrong_pitch",
    "spurious_note",
    "timing",
    "articulation",
    "other",
)


class PatchValidationError(ValueError):
    """Raised when a patch file has invalid schema, off-grid coordinates, or failed preconditions."""


class PatchConflictError(ValueError):
    """Raised when two patch mutations overlap or conflict, violating order-invariance."""


def _parse_pitch(val: Any) -> int:
    if isinstance(val, int) and not isinstance(val, bool):
        if 0 <= val <= 127:
            return val
        raise PatchValidationError(f"MIDI pitch out of range: {val}")
    if isinstance(val, str):
        try:
            return name_to_midi(val)
        except ValueError as exc:
            raise PatchValidationError(str(exc)) from exc
    raise PatchValidationError(f"Invalid pitch value: {val!r}")


def _beat_to_global_slot(draft: ScoreDraft, measure: int, beat: float) -> int:
    if not isinstance(measure, int) or isinstance(measure, bool) or not (1 <= measure <= draft.n_measures):
        raise PatchValidationError(
            f"Measure {measure!r} out of range (expected 1..{draft.n_measures})"
        )
    if not isinstance(beat, (int, float)) or isinstance(beat, bool):
        raise PatchValidationError(f"Invalid beat {beat!r}")
    spb = draft.slots_per_beat
    raw = (float(beat) - 1.0) * spb
    slot_in_bar = int(round(raw))
    if abs(raw - slot_in_bar) > 1e-4:
        raise PatchValidationError(
            f"Beat {beat} in measure {measure} does not align to 1/{spb}-beat grid"
        )
    if not (0 <= slot_in_bar < draft.slots_per_bar):
        raise PatchValidationError(
            f"Beat {beat} out of range for measure {measure} ({draft.time_sig[0]}/{draft.time_sig[1]})"
        )
    return (measure - 1) * draft.slots_per_bar + slot_in_bar


def _dur_to_slots(draft: ScoreDraft, dur_beats: float) -> int:
    if not isinstance(dur_beats, (int, float)) or isinstance(dur_beats, bool) or dur_beats <= 0:
        raise PatchValidationError(f"Invalid dur_beats {dur_beats!r} (must be positive)")
    spb = draft.slots_per_beat
    raw = float(dur_beats) * spb
    n_slots = int(round(raw))
    if abs(raw - n_slots) > 1e-4 or n_slots < 1:
        raise PatchValidationError(
            f"dur_beats={dur_beats} does not align to 1/{spb}-beat grid"
        )
    return n_slots


def _slot_to_measure_beat(draft: ScoreDraft, g_slot: int) -> Tuple[int, float]:
    measure = (g_slot // draft.slots_per_bar) + 1
    in_bar = g_slot % draft.slots_per_bar
    beat = 1.0 + in_bar / float(draft.slots_per_beat)
    return measure, round(beat, 6)


def _check_expect(draft: ScoreDraft, g0: int, g1: int, expect: Any, op_desc: str) -> Optional[str]:
    """Validate optional 'expect' pitch assertion against draft span; return warning if mismatch."""
    if expect is None:
        return None
    if isinstance(expect, (str, int)):
        exp_midis = [_parse_pitch(expect)]
    elif isinstance(expect, list):
        exp_midis = [_parse_pitch(x) for x in expect]
    else:
        raise PatchValidationError(f"{op_desc}: invalid 'expect' value {expect!r}")
    actual = [draft.slots[s][0] for s in range(g0, g1) if draft.slots[s][0] is not None]
    actual_unique = list(dict.fromkeys(actual))
    if not set(exp_midis).issubset(set(actual_unique)):
        exp_names = [midi_to_spelled_name(m, draft.key_fifths) for m in exp_midis]
        act_names = [midi_to_spelled_name(m, draft.key_fifths) for m in actual_unique]
        return f"{op_desc}: expected {exp_names} in draft, found {act_names or ['rest']}"
    return None


def validate_patch(
    draft: ScoreDraft,
    patch: Dict[str, Any],
    *,
    strict_hash: bool = False,
) -> List[str]:
    """Validate patch schema, grid alignment, and strict order-invariance disjointness.

    Raises PatchValidationError or PatchConflictError on invalid/conflicting patches.
    Returns a list of non-fatal warnings (e.g. hash mismatch or unmet 'expect' hint).
    """
    if not isinstance(patch, dict):
        raise PatchValidationError("Patch must be a JSON object")
    schema_v = patch.get("schema_version", PATCH_SCHEMA_VERSION)
    if schema_v != PATCH_SCHEMA_VERSION:
        raise PatchValidationError(
            f"Unsupported patch schema_version {schema_v!r} (expected {PATCH_SCHEMA_VERSION})"
        )
    mutations = patch.get("mutations")
    if not isinstance(mutations, list):
        raise PatchValidationError("Patch must contain a 'mutations' list")

    warnings: List[str] = []
    expected_hash = patch.get("draft_sha256")
    if expected_hash:
        actual_hash = draft.sha256()
        if expected_hash != actual_hash:
            msg = f"Draft SHA-256 mismatch (patch expects {expected_hash[:12]}, got {actual_hash[:12]})"
            if strict_hash:
                raise PatchValidationError(msg)
            warnings.append(msg)

    if "bar_starts_s" in patch and patch["bar_starts_s"] is not None:
        p_bars = [round(float(x), 4) for x in patch["bar_starts_s"]]
        d_bars = [round(float(x), 4) for x in draft.bar_starts_s[: len(p_bars)]]
        if p_bars != d_bars:
            warnings.append(
                "Patch specifies bar_starts_s that differ from draft.bar_starts_s "
                "(re-run reedroll draft with --bar-starts for full alignment)"
            )

    rewritten_measures: Set[int] = set()
    p1_spans: List[Tuple[int, int, str]] = []
    p2_keys: Set[Tuple[int, str]] = set()
    tag_spans: List[Tuple[int, int, str]] = []
    all_op_measures: List[Tuple[int, str]] = []

    for idx, mut in enumerate(mutations):
        if not isinstance(mut, dict):
            raise PatchValidationError(f"Mutation #{idx} must be an object")
        op = mut.get("op")
        if op not in ALL_OPS:
            raise PatchValidationError(f"Mutation #{idx}: unknown op {op!r} (valid: {', '.join(ALL_OPS)})")
        reason = mut.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise PatchValidationError(f"Mutation #{idx} ({op}): non-empty 'reason' string is required")

        desc = f"Mutation #{idx} ({op})"

        if op == "rewrite_measure":
            m = mut.get("measure")
            if not isinstance(m, int) or isinstance(m, bool) or not (1 <= m <= draft.n_measures):
                raise PatchValidationError(f"{desc}: measure {m!r} out of range")
            if m in rewritten_measures:
                raise PatchConflictError(f"{desc}: duplicate rewrite_measure on measure {m}")
            rewritten_measures.add(m)
            events = mut.get("events")
            if not isinstance(events, list):
                raise PatchValidationError(f"{desc}: 'events' must be a list")
            m_end = m * draft.slots_per_bar
            local_spans: List[Tuple[int, int]] = []
            for e_idx, ev in enumerate(events):
                g0 = _beat_to_global_slot(draft, m, ev.get("beat"))
                span = _dur_to_slots(draft, ev.get("dur_beats"))
                g1 = g0 + span
                if g1 > m_end:
                    raise PatchValidationError(f"{desc} event #{e_idx}: extends past end of measure {m}")
                for a0, a1 in local_spans:
                    if max(a0, g0) < min(a1, g1):
                        raise PatchConflictError(f"{desc} event #{e_idx}: overlaps another event in measure {m}")
                local_spans.append((g0, g1))
                if ev.get("pitch") is not None:
                    _parse_pitch(ev["pitch"])
                if "graces" in ev and ev["graces"] is not None:
                    for gp in ev["graces"]:
                        _parse_pitch(gp)

        elif op in PHASE1_OPS:
            g0 = _beat_to_global_slot(draft, mut.get("measure"), mut.get("beat"))
            span = _dur_to_slots(draft, mut.get("dur_beats"))
            g1 = g0 + span
            if g1 > draft.total_slots:
                raise PatchValidationError(f"{desc}: span [{g0}, {g1}) exceeds score length {draft.total_slots}")
            m0 = (g0 // draft.slots_per_bar) + 1
            m1 = ((g1 - 1) // draft.slots_per_bar) + 1
            for m in range(m0, m1 + 1):
                all_op_measures.append((m, desc))

            for a0, a1, other_desc in p1_spans:
                if max(a0, g0) < min(a1, g1):
                    raise PatchConflictError(
                        f"{desc} span [{g0}, {g1}) overlaps {other_desc} span [{a0}, {a1})"
                    )
            p1_spans.append((g0, g1, desc))

            if op in ("replace", "insert"):
                _parse_pitch(mut.get("pitch"))
                if op == "insert":
                    non_empty = [s for s in range(g0, g1) if draft.slots[s][0] is not None]
                    if non_empty:
                        raise PatchValidationError(
                            f"{desc}: insert target [{g0}, {g1}) is not empty (use 'replace' instead)"
                        )
            elif op == "mordent":
                pitches = mut.get("pitches")
                if not isinstance(pitches, list) or len(pitches) < 2:
                    raise PatchValidationError(f"{desc}: 'pitches' must be a list of >= 2 notes")
                for p in pitches:
                    _parse_pitch(p)
                sub_slots = mut.get("slots")
                if sub_slots is not None:
                    if not isinstance(sub_slots, list) or len(sub_slots) != len(pitches):
                        raise PatchValidationError(f"{desc}: 'slots' length must match 'pitches'")
                    if any(not isinstance(x, int) or x < 1 for x in sub_slots) or sum(sub_slots) != span:
                        raise PatchValidationError(f"{desc}: sum(slots) must equal span ({span})")
                elif span < len(pitches):
                    raise PatchValidationError(
                        f"{desc}: span ({span} slots) too short for {len(pitches)} mordent notes"
                    )
            elif op == "merge_tie":
                if mut.get("pitch") is not None:
                    _parse_pitch(mut["pitch"])
                elif all(draft.slots[s][0] is None for s in range(g0, g1)):
                    raise PatchValidationError(f"{desc}: merge_tie span [{g0}, {g1}) contains only rests")

            w = _check_expect(draft, g0, g1, mut.get("expect"), desc)
            if w:
                warnings.append(w)

        elif op in PHASE2_OPS:
            if op == "tag_ornament":
                oid = mut.get("id")
                if not isinstance(oid, str) or not oid.strip():
                    raise PatchValidationError(f"{desc}: non-empty 'id' string is required (e.g. 'O1')")
                g0 = _beat_to_global_slot(draft, mut.get("measure"), mut.get("beat"))
                span = _dur_to_slots(draft, mut.get("dur_beats"))
                g1 = g0 + span
                if g1 > draft.total_slots:
                    raise PatchValidationError(f"{desc}: span [{g0}, {g1}) exceeds score length {draft.total_slots}")
                kind = mut.get("kind", "mordent")
                if kind not in ORNAMENT_KINDS:
                    raise PatchValidationError(f"{desc}: unknown ornament kind {kind!r} (valid: {', '.join(ORNAMENT_KINDS)})")
                if mut.get("base_pitch") is not None:
                    _parse_pitch(mut["base_pitch"])
                if mut.get("graces") is not None:
                    if not isinstance(mut["graces"], list):
                        raise PatchValidationError(f"{desc}: 'graces' must be a list")
                    for gp in mut["graces"]:
                        _parse_pitch(gp)
                for a0, a1, other_desc in tag_spans:
                    if max(a0, g0) < min(a1, g1):
                        raise PatchConflictError(
                            f"{desc} ornament span [{g0}, {g1}) overlaps {other_desc} span [{a0}, {a1})"
                        )
                tag_spans.append((g0, g1, desc))
                m0 = (g0 // draft.slots_per_bar) + 1
                m1 = ((g1 - 1) // draft.slots_per_bar) + 1
                for m in range(m0, m1 + 1):
                    all_op_measures.append((m, desc))
                continue

            g0 = _beat_to_global_slot(draft, mut.get("measure"), mut.get("beat"))
            m = (g0 // draft.slots_per_bar) + 1
            all_op_measures.append((m, desc))
            key = (g0, op)
            if key in p2_keys:
                raise PatchConflictError(f"{desc}: duplicate '{op}' decoration at measure {m} beat {mut.get('beat')}")
            p2_keys.add(key)
            if op == "grace":
                pitches = mut.get("pitches")
                if not isinstance(pitches, list):
                    raise PatchValidationError(f"{desc}: 'pitches' must be a list (empty list removes graces)")
                for p in pitches:
                    _parse_pitch(p)
            elif op == "articulate":
                if "staccato" not in mut and "slide" not in mut:
                    raise PatchValidationError(f"{desc}: articulate must specify 'staccato' and/or 'slide'")

    # Reject any Phase 1 / Phase 2 op colliding with a rewrite_measure on the same measure
    for m, desc in all_op_measures:
        if m in rewritten_measures:
            raise PatchConflictError(
                f"{desc} touches measure {m}, which is also targeted by rewrite_measure"
            )

    return warnings


def apply_patch(
    draft: ScoreDraft,
    patch: Dict[str, Any],
    *,
    strict_hash: bool = False,
) -> Tuple[ScoreDraft, List[str]]:
    """Apply an order-invariant patch to a ScoreDraft, returning (patched_draft, warnings)."""
    warnings = validate_patch(draft, patch, strict_hash=strict_hash)
    out = draft.copy()
    mutations = patch.get("mutations", [])

    # Phase 0: Measure rewrites (sorted by measure for canonical determinism)
    p0 = sorted(
        (m for m in mutations if m["op"] == "rewrite_measure"),
        key=lambda x: int(x["measure"]),
    )
    for mut in p0:
        m = int(mut["measure"])
        m_base = (m - 1) * out.slots_per_bar
        m_end = m * out.slots_per_bar
        for s in range(m_base, m_end):
            out.slots[s] = (None, False)
            out.decorations.pop(s, None)
        for ev in mut["events"]:
            g0 = _beat_to_global_slot(out, m, ev["beat"])
            span = _dur_to_slots(out, ev["dur_beats"])
            pitch = None if ev.get("pitch") is None else _parse_pitch(ev["pitch"])
            if pitch is not None:
                out.slots[g0] = (pitch, True)
                for s in range(g0 + 1, g0 + span):
                    out.slots[s] = (pitch, False)
                dec: Dict[str, Any] = {}
                if ev.get("graces"):
                    dec["graces"] = [_parse_pitch(gp) for gp in ev["graces"]]
                if ev.get("staccato"):
                    dec["staccato"] = True
                if ev.get("slide"):
                    dec["slide"] = True
                if dec:
                    out.decorations[g0] = dec

    # Phase 1: Disjoint span ops (sorted by start slot for deterministic execution)
    p1: List[Tuple[int, int, Dict[str, Any]]] = []
    for mut in mutations:
        if mut["op"] in PHASE1_OPS:
            g0 = _beat_to_global_slot(out, mut["measure"], mut["beat"])
            span = _dur_to_slots(out, mut["dur_beats"])
            p1.append((g0, g0 + span, mut))
    p1.sort(key=lambda item: item[0])

    touched_slots: Set[int] = set()
    for g0, g1, mut in p1:
        op = mut["op"]
        touched_slots.update(range(g0, g1))

        if op == "delete":
            for s in range(g0, g1):
                out.slots[s] = (None, False)
                out.decorations.pop(s, None)

        elif op in ("replace", "insert"):
            midi = _parse_pitch(mut["pitch"])
            out.slots[g0] = (midi, True)
            for s in range(g0 + 1, g1):
                out.slots[s] = (midi, False)
                out.decorations.pop(s, None)
            if "staccato" in mut:
                dec = out.decorations.setdefault(g0, {})
                if mut["staccato"]:
                    dec["staccato"] = True
                else:
                    dec.pop("staccato", None)
                if not dec:
                    out.decorations.pop(g0, None)

        elif op == "mordent":
            pitches = [_parse_pitch(p) for p in mut["pitches"]]
            span = g1 - g0
            sub_slots = mut.get("slots")
            if sub_slots is None:
                # 1 slot (32nd) for each leading ornament note, remainder on final note
                sub_slots = [1] * (len(pitches) - 1) + [span - (len(pitches) - 1)]
            for s in range(g0 + 1, g1):
                out.decorations.pop(s, None)
            cur = g0
            for pm, sl in zip(pitches, sub_slots):
                out.slots[cur] = (pm, True)
                for s in range(cur + 1, cur + sl):
                    out.slots[s] = (pm, False)
                cur += sl
            if "staccato" in mut:
                dec = out.decorations.setdefault(g0, {})
                if mut["staccato"]:
                    dec["staccato"] = True
                else:
                    dec.pop("staccato", None)
                if not dec:
                    out.decorations.pop(g0, None)

        elif op == "merge_tie":
            if mut.get("pitch") is not None:
                midi = _parse_pitch(mut["pitch"])
            else:
                midi = next(out.slots[s][0] for s in range(g0, g1) if out.slots[s][0] is not None)
            out.slots[g0] = (midi, True)
            for s in range(g0 + 1, g1):
                out.slots[s] = (midi, False)
                out.decorations.pop(s, None)

    # Normalize continuation flags deterministically after Phase 1:
    # 1. Any untouched slot immediately following a Phase 1 span end becomes an onset.
    # 2. Any non-rest slot whose predecessor has a different pitch (or is rest) must be an onset.
    end_boundaries = {g1 for _, g1, _ in p1 if g1 < out.total_slots and g1 not in touched_slots}
    for s in end_boundaries:
        m, _ = out.slots[s]
        if m is not None:
            out.slots[s] = (m, True)
    for s in range(out.total_slots):
        m, is_on = out.slots[s]
        if m is None:
            out.slots[s] = (None, False)
            out.decorations.pop(s, None)
        elif not is_on and (s == 0 or out.slots[s - 1][0] != m):
            out.slots[s] = (m, True)

    # Phase 2: Point decorations (sorted by (slot, op) for deterministic execution)
    p2: List[Tuple[int, str, Dict[str, Any]]] = []
    for mut in mutations:
        if mut["op"] in PHASE2_OPS:
            g0 = _beat_to_global_slot(out, mut["measure"], mut["beat"])
            p2.append((g0, mut["op"], mut))
    p2.sort(key=lambda item: (item[0], item[1]))

    for g0, op, mut in p2:
        if op == "tag_ornament":
            span = _dur_to_slots(out, mut["dur_beats"])
            g1 = g0 + span
            base_m = _parse_pitch(mut["base_pitch"]) if mut.get("base_pitch") is not None else None
            if base_m is None:
                base_m = next((out.slots[s][0] for s in range(g0, g1) if out.slots[s][0] is not None), None)
            graces = [_parse_pitch(gp) for gp in mut.get("graces", [])]
            new_orn = OrnamentSpan(
                id=str(mut["id"]).strip(),
                start_slot=g0,
                end_slot=g1,
                kind=str(mut.get("kind", "mordent")),
                label=str(mut.get("label", "")).strip(),
                base_midi=base_m,
                graces=graces,
                note=str(mut.get("note", "")).strip(),
            )
            # Replace any existing span with the same id; reject overlap with other existing spans
            remaining: List[OrnamentSpan] = []
            for ex in out.ornaments:
                if ex.id == new_orn.id:
                    continue
                if max(ex.start_slot, g0) < min(ex.end_slot, g1):
                    raise PatchConflictError(
                        f"Ornament '{new_orn.id}' [{g0}, {g1}) overlaps existing ornament '{ex.id}' [{ex.start_slot}, {ex.end_slot})"
                    )
                remaining.append(ex)
            remaining.append(new_orn)
            remaining.sort(key=lambda o: (o.start_slot, o.end_slot, o.id))
            out.ornaments = remaining
            continue

        m, is_on = out.slots[g0]
        if m is None or not is_on:
            meas, beat = _slot_to_measure_beat(out, g0)
            raise PatchConflictError(
                f"Decoration '{op}' at measure {meas} beat {beat} does not land on a note onset"
            )
        dec = out.decorations.setdefault(g0, {})
        if op == "grace":
            pitches = [_parse_pitch(p) for p in mut["pitches"]]
            if pitches:
                dec["graces"] = pitches
            else:
                dec.pop("graces", None)
                dec.pop("slide", None)
            if "slide" in mut:
                if mut["slide"]:
                    dec["slide"] = True
                else:
                    dec.pop("slide", None)
        elif op == "articulate":
            if "staccato" in mut:
                if mut["staccato"]:
                    dec["staccato"] = True
                else:
                    dec.pop("staccato", None)
            if "slide" in mut:
                if mut["slide"]:
                    dec["slide"] = True
                else:
                    dec.pop("slide", None)
        if not dec:
            out.decorations.pop(g0, None)

    return out, warnings


# ---------------------------------------------------------------------------
# Draft diffing (minimal canonical patch + objective accuracy metrics)
# ---------------------------------------------------------------------------

def _extract_grid_spans(draft: ScoreDraft) -> List[Tuple[int, int, Optional[int]]]:
    """Extract contiguous (g0, g1, midi_or_None) spans from a ScoreDraft's slot grid."""
    spans: List[Tuple[int, int, Optional[int]]] = []
    n = draft.total_slots
    i = 0
    while i < n:
        m, _ = draft.slots[i]
        j = i + 1
        if m is None:
            while j < n and draft.slots[j][0] is None:
                j += 1
        else:
            while j < n and draft.slots[j][0] == m and not draft.slots[j][1]:
                j += 1
        spans.append((i, j, m))
        i = j
    return spans


def diff_drafts(
    draft: ScoreDraft,
    target: ScoreDraft,
    *,
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compare a ScoreDraft against a target ScoreDraft, returning metrics and a minimal patch.

    The emitted patch is strictly order-invariant and satisfies:
        apply_patch(draft, result['patch'])[0].slots == target.slots
    and matching decorations.
    """
    if (
        draft.time_sig != target.time_sig
        or draft.n_measures != target.n_measures
        or draft.divisions != target.divisions
    ):
        raise ValueError("Cannot diff drafts with different time signatures, measure counts, or divisions")

    n = draft.total_slots
    spb = float(draft.slots_per_beat)
    draft_spans = _extract_grid_spans(draft)
    target_spans = _extract_grid_spans(target)

    draft_notes = [(g0, g1, m) for g0, g1, m in draft_spans if m is not None]
    target_notes = [(g0, g1, m) for g0, g1, m in target_spans if m is not None]

    # Match notes within +/- 1 slot (32nd-note) onset tolerance with exact pitch match
    used_d: Set[int] = set()
    pitch_onset_matches = 0
    exact_matches = 0
    for tg0, tg1, tm in target_notes:
        best_di = -1
        best_dist = 999
        for di, (dg0, dg1, dm) in enumerate(draft_notes):
            if di in used_d or dm != tm:
                continue
            dist = abs(dg0 - tg0)
            if dist <= 1 and dist < best_dist:
                best_dist = dist
                best_di = di
        if best_di >= 0:
            used_d.add(best_di)
            pitch_onset_matches += 1
            dg0, dg1, _ = draft_notes[best_di]
            if dg0 == tg0 and dg1 == tg1:
                exact_matches += 1

    prec = pitch_onset_matches / len(draft_notes) if draft_notes else (1.0 if not target_notes else 0.0)
    rec = pitch_onset_matches / len(target_notes) if target_notes else (1.0 if not draft_notes else 0.0)
    f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0

    # Build minimal disjoint Phase 1 ops covering every slot where draft.slots != target.slots
    dirty = [draft.slots[s] != target.slots[s] for s in range(n)]
    mutations: List[Dict[str, Any]] = []

    for g0, g1, tm in target_spans:
        if not any(dirty[s] for s in range(g0, g1)):
            continue
        meas, beat = _slot_to_measure_beat(draft, g0)
        dur_beats = round((g1 - g0) / spb, 6)
        if tm is None:
            # Only delete sub-segments where draft actually has non-rests
            s = g0
            while s < g1:
                if draft.slots[s][0] is None:
                    s += 1
                    continue
                e = s + 1
                while e < g1 and draft.slots[e][0] is not None:
                    e += 1
                dm, db = _slot_to_measure_beat(draft, s)
                mutations.append({
                    "op": "delete",
                    "measure": dm,
                    "beat": db,
                    "dur_beats": round((e - s) / spb, 6),
                    "reason": "spurious_note",
                })
                s = e
        else:
            d_midis = [draft.slots[s][0] for s in range(g0, g1)]
            p_name = midi_to_spelled_name(tm, target.key_fifths)
            if all(x is None for x in d_midis):
                mutations.append({
                    "op": "insert",
                    "measure": meas,
                    "beat": beat,
                    "dur_beats": dur_beats,
                    "pitch": p_name,
                    "reason": "missed_ornament" if (g1 - g0) <= 2 else "timing",
                })
            elif all(x == tm for x in d_midis):
                mutations.append({
                    "op": "merge_tie",
                    "measure": meas,
                    "beat": beat,
                    "dur_beats": dur_beats,
                    "reason": "spurious_split",
                })
            else:
                non_none = [x for x in d_midis if x is not None]
                reason = "timing" if (non_none and all(x == tm for x in non_none)) else "wrong_pitch"
                mutations.append({
                    "op": "replace",
                    "measure": meas,
                    "beat": beat,
                    "dur_beats": dur_beats,
                    "pitch": p_name,
                    "reason": reason,
                })

    # Simulate Phase 1 result to compute exact Phase 2 decoration diffs
    p1_patch = {
        "schema_version": PATCH_SCHEMA_VERSION,
        "draft_version": draft.draft_version,
        "draft_sha256": draft.sha256(),
        "mutations": list(mutations),
    }
    mid_draft, _ = apply_patch(draft, p1_patch)

    for g0, _, tm in target_spans:
        if tm is None:
            continue
        meas, beat = _slot_to_measure_beat(draft, g0)
        cur_dec = mid_draft.decorations.get(g0, {})
        tgt_dec = target.decorations.get(g0, {})

        cur_g = [int(x) for x in cur_dec.get("graces", [])]
        tgt_g = [int(x) for x in tgt_dec.get("graces", [])]
        cur_slide = bool(cur_dec.get("slide", False))
        tgt_slide = bool(tgt_dec.get("slide", False))
        cur_stacc = bool(cur_dec.get("staccato", False))
        tgt_stacc = bool(tgt_dec.get("staccato", False))

        if cur_g != tgt_g:
            op_g: Dict[str, Any] = {
                "op": "grace",
                "measure": meas,
                "beat": beat,
                "pitches": [midi_to_spelled_name(x, target.key_fifths) for x in tgt_g],
                "reason": "missed_ornament" if tgt_g else "spurious_note",
            }
            if tgt_slide != cur_slide and tgt_g:
                op_g["slide"] = tgt_slide
                cur_slide = tgt_slide
            mutations.append(op_g)

        if cur_stacc != tgt_stacc or cur_slide != tgt_slide:
            op_a: Dict[str, Any] = {
                "op": "articulate",
                "measure": meas,
                "beat": beat,
                "reason": "slide_missed" if (tgt_slide and not cur_slide) else "articulation",
            }
            if cur_stacc != tgt_stacc:
                op_a["staccato"] = tgt_stacc
            if cur_slide != tgt_slide:
                op_a["slide"] = tgt_slide
            mutations.append(op_a)

    # Preserve ornament span tags present on target that are missing/changed from draft
    mid_orns = {o.id: o.to_dict() for o in mid_draft.ornaments}
    for orn in sorted(target.ornaments, key=lambda o: (o.start_slot, o.end_slot, o.id)):
        if mid_orns.get(orn.id) == orn.to_dict():
            continue
        meas, beat = _slot_to_measure_beat(draft, orn.start_slot)
        op_t: Dict[str, Any] = {
            "op": "tag_ornament",
            "id": orn.id,
            "measure": meas,
            "beat": beat,
            "dur_beats": round((orn.end_slot - orn.start_slot) / spb, 6),
            "kind": orn.kind,
            "reason": "other",
        }
        if orn.label and orn.label != orn.id:
            op_t["label"] = orn.label
        if orn.base_midi is not None:
            op_t["base_pitch"] = midi_to_spelled_name(orn.base_midi, target.key_fifths)
        if orn.graces:
            op_t["graces"] = [midi_to_spelled_name(g, target.key_fifths) for g in orn.graces]
        if orn.note:
            op_t["note"] = orn.note
        mutations.append(op_t)

    patch_doc: Dict[str, Any] = {
        "schema_version": PATCH_SCHEMA_VERSION,
        "draft_version": draft.draft_version,
        "draft_sha256": draft.sha256(),
        "meta": dict(meta or {}),
        "mutations": mutations,
    }

    return {
        "draft_notes": len(draft_notes),
        "target_notes": len(target_notes),
        "pitch_onset_matches": pitch_onset_matches,
        "exact_matches": exact_matches,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "edit_count": len(mutations),
        "patch": patch_doc,
    }


def load_patch_file(path: str | Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def summarize_patches(
    patch_paths: Sequence[str | Path],
    *,
    group_by: str = "instrument",
) -> Dict[str, Any]:
    """Aggregate mutation counts by op, reason, and a metadata field across patch files."""
    by_op: Counter[str] = Counter()
    by_reason: Counter[str] = Counter()
    by_group: Dict[str, Counter[str]] = {}
    by_instrument: Dict[str, Counter[str]] = {}
    by_tradition: Dict[str, Counter[str]] = {}
    per_file: List[Dict[str, Any]] = []
    total_edits = 0

    for p in patch_paths:
        doc = load_patch_file(p)
        muts = doc.get("mutations", [])
        meta = doc.get("meta", {})
        inst = str(meta.get("instrument", "unknown"))
        trad = str(meta.get("tradition", "unknown"))
        grp = str(meta.get(group_by, "unknown"))
        tune = str(meta.get("tune", Path(p).stem))
        f_reasons: Counter[str] = Counter()

        for m in muts:
            op = str(m.get("op", "unknown"))
            reason = str(m.get("reason", "unknown"))
            by_op[op] += 1
            by_reason[reason] += 1
            f_reasons[reason] += 1
            by_group.setdefault(grp, Counter())[reason] += 1
            by_instrument.setdefault(inst, Counter())[reason] += 1
            by_tradition.setdefault(trad, Counter())[reason] += 1

        total_edits += len(muts)
        per_file.append({
            "file": str(p),
            "tune": tune,
            "instrument": inst,
            "tradition": trad,
            "accompaniment": str(meta.get("accompaniment", "unknown")),
            "tempo_feel": str(meta.get("tempo_feel", "unknown")),
            "edits": len(muts),
            "top_reasons": dict(f_reasons.most_common(4)),
        })

    return {
        "files": len(patch_paths),
        "total_edits": total_edits,
        "group_by": group_by,
        "by_op": dict(by_op.most_common()),
        "by_reason": dict(by_reason.most_common()),
        "by_group": {k: dict(v.most_common()) for k, v in sorted(by_group.items())},
        "by_instrument": {k: dict(v.most_common()) for k, v in sorted(by_instrument.items())},
        "by_tradition": {k: dict(v.most_common()) for k, v in sorted(by_tradition.items())},
        "per_file": per_file,
    }


def format_patch_stats(summary: Dict[str, Any]) -> str:
    """Render a compact human-readable report from summarize_patches()."""
    lines = [
        f"Patch summary: {summary['files']} file(s), {summary['total_edits']} total mutation(s)",
        "",
        "By reason:",
    ]
    for reason, cnt in summary["by_reason"].items():
        lines.append(f"  {reason:<22s} {cnt:4d}")
    lines.append("")
    lines.append("By op:")
    for op, cnt in summary["by_op"].items():
        lines.append(f"  {op:<22s} {cnt:4d}")
    group_key = summary.get("group_by", "instrument")
    groups = summary.get("by_group") or summary.get("by_instrument") or {}
    if groups:
        lines.append("")
        lines.append(f"By {group_key}:")
        for grp, counts in groups.items():
            top = ", ".join(f"{r}={c}" for r, c in list(counts.items())[:4])
            lines.append(f"  {grp:<18s} {sum(counts.values()):4d}  ({top})")
    if summary["per_file"]:
        lines.append("")
        lines.append("Per tune:")
        for item in summary["per_file"]:
            lines.append(f"  {item['tune']:<18s} {item['edits']:4d} edits  [{item['instrument']} / {item['tradition']}]")
    return "\n".join(lines)
