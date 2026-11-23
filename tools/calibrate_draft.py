"""Stdlib-only benchmark & Leave-One-Tune-Out (LOOCV) parameter calibrator for reedroll draft.

Usage:
    PYTHONPATH=src python3 tools/calibrate_draft.py benchmark manifest.json
    PYTHONPATH=src python3 tools/calibrate_draft.py loocv manifest.json --profile accordion
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from reedroll import (
    DraftParams,
    ScoreDraft,
    apply_patch,
    diff_drafts,
    draft_from_pcm,
    estimate_tuning,
    load_mono_pcm,
    load_patch_file,
    name_to_midi,
    parse_key_signature,
    parse_time_signature,
    resolve_params,
)


def _load_cases(manifest_path: Path) -> List[Dict[str, Any]]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases = data["cases"] if isinstance(data, dict) else data
    loaded: List[Dict[str, Any]] = []
    for c in cases:
        audio_p = Path(c["audio"])
        if not audio_p.is_absolute():
            audio_p = (manifest_path.parent / audio_p).resolve()
        st = float(c["start_s"])
        dur = float(c["dur_s"])
        tm, tsr = load_mono_pcm(audio_p, start_s=max(0.0, st - 5.0), dur_s=20.0, target_sr=12000)
        _, a4 = estimate_tuning(tm, tsr)
        mono, sr = load_mono_pcm(audio_p, start_s=st, dur_s=dur, target_sr=24000)

        beats, beat_type = parse_time_signature(c["time_sig"])
        fifths = parse_key_signature(c["key"])
        profile = c.get("profile", "default")
        lo = name_to_midi(c["lo"])
        hi = name_to_midi(c["hi"])

        if "target_json" in c:
            tgt_p = Path(c["target_json"])
            if not tgt_p.is_absolute():
                tgt_p = (manifest_path.parent / tgt_p).resolve()
            target = ScoreDraft.from_dict(json.loads(tgt_p.read_text(encoding="utf-8")))
        elif "patch_json" in c:
            patch_p = Path(c["patch_json"])
            if not patch_p.is_absolute():
                patch_p = (manifest_path.parent / patch_p).resolve()
            patch = load_patch_file(patch_p)
            base_draft = draft_from_pcm(
                mono, sr, audio_file=audio_p.name, start_s=st, dur_s=dur,
                bpm=float(c["bpm"]), key_fifths=fifths, beats=beats, beat_type=beat_type,
                n_measures=int(c["n_measures"]), a4_hz=a4, midi_lo=lo, midi_hi=hi,
                profile=profile, bar_starts_s=patch.get("bar_starts_s"),
                phase_offset_s=patch.get("phase_offset_s"),
            )
            target, _ = apply_patch(base_draft, patch)
        else:
            raise ValueError(f"Case {c.get('tune')} must specify 'target_json' or 'patch_json'")

        loaded.append({
            "tune": c["tune"],
            "profile": profile,
            "mono": mono,
            "sr": sr,
            "audio_name": audio_p.name,
            "start_s": st,
            "dur_s": dur,
            "bpm": float(c["bpm"]),
            "fifths": fifths,
            "beats": beats,
            "beat_type": beat_type,
            "n_measures": int(c["n_measures"]),
            "a4": a4,
            "lo": lo,
            "hi": hi,
            "target": target,
        })
    return loaded


def _eval_case(case: Dict[str, Any], params: DraftParams) -> Dict[str, Any]:
    d = draft_from_pcm(
        case["mono"], case["sr"],
        audio_file=case["audio_name"],
        start_s=case["start_s"],
        dur_s=case["dur_s"],
        bpm=case["bpm"],
        key_fifths=case["fifths"],
        beats=case["beats"],
        beat_type=case["beat_type"],
        n_measures=case["n_measures"],
        a4_hz=case["a4"],
        midi_lo=case["lo"],
        midi_hi=case["hi"],
        profile=case["profile"],
        params=params,
    )
    return diff_drafts(d, case["target"])


def cmd_benchmark(args) -> int:
    cases = _load_cases(Path(args.manifest))
    tot_edits = 0
    f1s: List[float] = []
    for c in cases:
        p = resolve_params(c["profile"])
        res = _eval_case(c, p)
        tot_edits += res["edit_count"]
        f1s.append(res["f1"])
        print(
            f"{c['tune']:<16s} [{c['profile']:<9s}] | "
            f"draft={res['draft_notes']:2d} gt={res['target_notes']:2d} | "
            f"P={res['precision']:.2f} R={res['recall']:.2f} F1={res['f1']:.2f} | "
            f"exact={res['exact_matches']:2d}/{res['target_notes']:2d} | edits={res['edit_count']:2d}"
        )
    avg_f1 = sum(f1s) / len(f1s) if f1s else 0.0
    print(f"\nAverage F1: {avg_f1:.3f} | Total patch edits: {tot_edits}")
    return 0


_SEARCH_GRID: List[Tuple[str, Sequence[float]]] = [
    ("switch_pen", (0.18, 0.22, 0.26, 0.30)),
    ("onset_thresh_ratio", (0.20, 0.24, 0.28, 0.32)),
    ("octave_ghost_ratio", (1.40, 1.55, 1.75, 2.00)),
    ("dip_split_ratio", (0.24, 0.30, 0.36)),
    ("staccato_gap_beats", (0.28, 0.38, 0.48)),
]


def _coordinate_search(train_cases: Sequence[Dict[str, Any]], base: DraftParams) -> DraftParams:
    best = DraftParams(**base.to_dict())

    def score(p: DraftParams) -> Tuple[int, float]:
        edits = 0
        f1_sum = 0.0
        for c in train_cases:
            r = _eval_case(c, p)
            edits += r["edit_count"]
            f1_sum += r["f1"]
        return edits, -f1_sum

    best_sc = score(best)
    for field_name, vals in _SEARCH_GRID:
        cur_best_val = getattr(best, field_name)
        for v in vals:
            cand = DraftParams(**best.to_dict())
            setattr(cand, field_name, v)
            sc = score(cand)
            if sc < best_sc:
                best_sc = sc
                cur_best_val = v
        setattr(best, field_name, cur_best_val)
    return best


def cmd_loocv(args) -> int:
    all_cases = _load_cases(Path(args.manifest))
    cases = [c for c in all_cases if not args.profile or c["profile"] == args.profile]
    if len(cases) < 2:
        print("Need at least 2 matching cases for leave-one-tune-out cross-validation.", file=sys.stderr)
        return 1

    base_params = resolve_params(args.profile or "default")
    base_tot = 0
    loocv_tot = 0
    for i, held in enumerate(cases):
        train = [c for j, c in enumerate(cases) if j != i]
        base_r = _eval_case(held, base_params)
        tuned_p = _coordinate_search(train, base_params)
        tuned_r = _eval_case(held, tuned_p)
        base_tot += base_r["edit_count"]
        loocv_tot += tuned_r["edit_count"]
        print(
            f"Held-out {held['tune']:<16s} | "
            f"base: F1={base_r['f1']:.2f} edits={base_r['edit_count']:2d} -> "
            f"LOOCV: F1={tuned_r['f1']:.2f} edits={tuned_r['edit_count']:2d}"
        )

    print(f"\nHeld-out total edits: {base_tot} -> {loocv_tot} (delta={loocv_tot - base_tot:+d})")
    if loocv_tot < base_tot:
        final_p = _coordinate_search(cases, base_params)
        print("\nRecommended calibrated params (fit on all matching tunes):")
        print(json.dumps(final_p.to_dict(), indent=2))
    else:
        print("\nDefault params already generalize as well as or better than coordinate search.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Benchmark & LOOCV calibrate reedroll draft parameters.")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("benchmark", help="Evaluate reedroll draft against manifest targets.")
    pb.add_argument("manifest", help="Path to benchmark manifest JSON.")
    pb.set_defaults(func=cmd_benchmark)

    pl = sub.add_parser("loocv", help="Run Leave-One-Tune-Out parameter calibration.")
    pl.add_argument("manifest", help="Path to benchmark manifest JSON.")
    pl.add_argument("--profile", default=None, help="Filter manifest cases to one profile (e.g. accordion).")
    pl.set_defaults(func=cmd_loocv)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
