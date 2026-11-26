"""Command-line interface for reedroll."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import List, Sequence

from . import __version__
from .analysis import (
    MODES,
    compute_pitch_roll,
    estimate_tuning,
    format_ascii_roll,
    format_numeric_table,
    name_to_midi,
)
from .audio import CLIP_FORMATS, export_clips, load_mono_pcm
from .draft import (
    PROFILES,
    ScoreDraft,
    draft_from_pcm,
    draft_to_musicxml,
    parse_key_tonic,
    parse_scale_spec,
    parse_time_signature,
    resolve_params,
)
from .patch import (
    apply_patch,
    diff_drafts,
    format_patch_stats,
    load_patch_file,
    summarize_patches,
)


def _parse_notes_arg(notes_str: str) -> List[int]:
    return [name_to_midi(tok) for tok in notes_str.split(",") if tok.strip()]


def _parse_floats_arg(csv_str: str) -> List[float]:
    return [float(tok.strip()) for tok in csv_str.split(",") if tok.strip()]


def _resolve_a4(args, mono, sr) -> float:
    if args.auto_tune:
        # Sample a wider ~15s slice for stable tuning estimation on short ornament clips
        if args.dur < 10.0:
            tune_mono, tune_sr = load_mono_pcm(
                args.audio, start_s=max(0.0, args.start - 2.0), dur_s=15.0,
                target_sr=12000, lofi_filter=args.lofi,
            )
            cents, a4 = estimate_tuning(tune_mono, tune_sr)
        else:
            cents, a4 = estimate_tuning(mono, sr)
        print(f"[reedroll] estimated tuning: {cents:+.0f} cents (A4 = {a4:.2f} Hz)", file=sys.stderr)
        return a4
    return args.a4


def cmd_tune(args) -> int:
    mono, sr = load_mono_pcm(
        args.audio, start_s=args.start, dur_s=args.dur, target_sr=12000, lofi_filter=args.lofi
    )
    cents, a4 = estimate_tuning(
        mono, sr, midi_lo=name_to_midi(args.lo), midi_hi=name_to_midi(args.hi),
        cents_range=args.range, cents_step=args.step,
    )
    print(f"Estimated tuning offset: {cents:+.1f} cents  (A4 = {a4:.2f} Hz)")
    return 0


def cmd_roll(args) -> int:
    target_sr = 24000 if args.mode == "bright" else 12000
    mono, sr = load_mono_pcm(
        args.audio, start_s=args.start, dur_s=args.dur, target_sr=target_sr, lofi_filter=args.lofi
    )
    a4 = _resolve_a4(args, mono, sr)
    notes = _parse_notes_arg(args.notes) if args.notes else None
    roll = compute_pitch_roll(
        mono, sr, start_s=args.start, notes=notes,
        midi_lo=name_to_midi(args.lo), midi_hi=name_to_midi(args.hi),
        win_ms=args.win, hop_ms=args.hop, mode=args.mode, a4_hz=a4,
    )
    if args.numeric:
        print(format_numeric_table(roll, rel_thresh=args.thresh, min_energy=args.min_energy))
    else:
        print(format_ascii_roll(roll, min_energy=args.min_energy))
    return 0


def cmd_clip(args) -> int:
    speeds = [float(s) for s in args.speeds.split(",") if s.strip()]
    paths = export_clips(
        args.audio, args.out, start_s=args.start, dur_s=args.dur,
        speeds=speeds, lofi_filter=args.lofi, audio_format=args.format,
    )
    for p in paths:
        print(p)
    return 0


def cmd_draft(args) -> int:
    mono, sr = load_mono_pcm(
        args.audio, start_s=args.start, dur_s=args.dur, target_sr=24000, lofi_filter=args.lofi
    )
    a4 = _resolve_a4(args, mono, sr)
    beats, beat_type = parse_time_signature(args.time)
    key_fifths, key_tonic = parse_key_tonic(args.key)
    overrides: dict = {}
    if args.rigid_grid:
        overrides["elastic_grid"] = False
    if args.detect_slides:
        overrides["detect_slides"] = True
    if args.scale:
        scale_name, resolved_tonic, _ = parse_scale_spec(args.scale, key_fifths=key_fifths, tonic_pc=key_tonic)
        overrides["scale"] = scale_name
        overrides["scale_tonic"] = resolved_tonic
    if args.scale_penalty is not None:
        overrides["out_of_scale_pen"] = args.scale_penalty
    if args.downward_penalty is not None:
        overrides["downward_out_of_scale_pen"] = args.downward_penalty
    if args.suppress_bleed:
        overrides["onset_flux_weight"] = 0.18
        overrides["sixth_harmonic_ghost_ratio"] = 3.2
    if args.flux_weight is not None:
        overrides["onset_flux_weight"] = args.flux_weight
    params = resolve_params(args.profile, overrides=overrides)
    bar_starts = _parse_floats_arg(args.bar_starts) if args.bar_starts else None

    draft = draft_from_pcm(
        mono, sr,
        audio_file=str(Path(args.audio).name),
        start_s=args.start,
        dur_s=args.dur,
        bpm=args.bpm,
        key_fifths=key_fifths,
        beats=beats,
        beat_type=beat_type,
        n_measures=args.measures,
        a4_hz=a4,
        midi_lo=name_to_midi(args.lo),
        midi_hi=name_to_midi(args.hi),
        profile=args.profile,
        params=params,
        phase_offset_s=args.phase_offset,
        bar_starts_s=bar_starts,
    )
    if args.bpm is None:
        print(f"[reedroll] estimated tempo: {draft.bpm:.1f} BPM", file=sys.stderr)

    payload = json.dumps(draft.to_dict(), indent=2) + "\n"
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload, encoding="utf-8")
        print(f"Wrote draft JSON: {out_p} (sha256={draft.sha256()[:12]})")
    if args.musicxml:
        xml = draft_to_musicxml(
            draft,
            instrument_name=args.instrument,
            midi_program=args.midi_program,
            two_staff=args.two_staff,
            auto_tag=args.auto_tag,
        )
        xml_p = Path(args.musicxml)
        xml_p.parent.mkdir(parents=True, exist_ok=True)
        xml_p.write_text(xml, encoding="utf-8")
        print(f"Wrote MusicXML:   {xml_p}")
    if not args.out and not args.musicxml:
        print(payload, end="")
    return 0


def cmd_patch(args) -> int:
    draft_data = json.loads(Path(args.draft).read_text(encoding="utf-8"))
    draft = ScoreDraft.from_dict(draft_data)
    patch = load_patch_file(args.patch)

    patched, warnings = apply_patch(draft, patch, strict_hash=args.strict_hash)
    for w in warnings:
        print(f"[reedroll] warning: {w}", file=sys.stderr)

    payload = json.dumps(patched.to_dict(), indent=2) + "\n"
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(payload, encoding="utf-8")
        print(f"Wrote patched JSON: {out_p} (sha256={patched.sha256()[:12]})")
    if args.musicxml:
        xml = draft_to_musicxml(
            patched,
            instrument_name=args.instrument,
            midi_program=args.midi_program,
            two_staff=args.two_staff,
            auto_tag=args.auto_tag,
        )
        xml_p = Path(args.musicxml)
        xml_p.parent.mkdir(parents=True, exist_ok=True)
        xml_p.write_text(xml, encoding="utf-8")
        print(f"Wrote MusicXML:     {xml_p}")
    if not args.out and not args.musicxml:
        print(payload, end="")
    return 0


def cmd_export(args) -> int:
    draft = ScoreDraft.from_dict(json.loads(Path(args.score).read_text(encoding="utf-8")))
    xml = draft_to_musicxml(
        draft,
        instrument_name=args.instrument,
        midi_program=args.midi_program,
        two_staff=args.two_staff,
        auto_tag=args.auto_tag,
        mute_compact=not args.no_mute_compact,
    )
    if args.musicxml:
        xml_p = Path(args.musicxml)
        xml_p.parent.mkdir(parents=True, exist_ok=True)
        xml_p.write_text(xml, encoding="utf-8")
        print(f"Wrote MusicXML: {xml_p}")
    else:
        print(xml, end="")
    return 0


def cmd_diff(args) -> int:
    draft = ScoreDraft.from_dict(json.loads(Path(args.draft).read_text(encoding="utf-8")))
    target = ScoreDraft.from_dict(json.loads(Path(args.target).read_text(encoding="utf-8")))
    result = diff_drafts(draft, target)

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(result["patch"], indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps({k: v for k, v in result.items() if k != "patch"}, indent=2))
    else:
        print(
            f"Notes: draft={result['draft_notes']} target={result['target_notes']} | "
            f"P={result['precision']:.3f} R={result['recall']:.3f} F1={result['f1']:.3f} | "
            f"exact={result['exact_matches']}/{result['target_notes']} | "
            f"patch_edits={result['edit_count']}"
        )
        if args.out:
            print(f"Wrote minimal patch: {args.out}")
    return 0


def cmd_stats(args) -> int:
    summary = summarize_patches(args.patches, group_by=args.by)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(format_patch_stats(summary))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="reedroll",
        description="Goertzel piano-roll, slow-clip, and draft/patch toolkit for folk ornament transcription.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    # roll
    pr = sub.add_parser("roll", help="Print a semitone-spaced ASCII piano roll or numeric pitch table.")
    pr.add_argument("audio", help="Path to WAV, MP3, FLAC, M4A, etc.")
    pr.add_argument("--start", type=float, default=0.0, help="Start time in seconds.")
    pr.add_argument("--dur", type=float, default=4.0, help="Duration in seconds.")
    pr.add_argument("--lo", default="A3", help="Lowest note (e.g. A3).")
    pr.add_argument("--hi", default="E5", help="Highest note (e.g. E5).")
    pr.add_argument("--notes", default=None, help="Explicit comma-separated notes (e.g. D4,E4,F#4,G4,A4).")
    pr.add_argument("--mode", choices=MODES, default="bright", help="Harmonic weighting profile.")
    pr.add_argument("--win", type=float, default=35.0, help="Window length in ms (default: 35).")
    pr.add_argument("--hop", type=float, default=20.0, help="Hop step in ms (default: 20).")
    pr.add_argument("--numeric", action="store_true", help="Print numeric energies instead of ##/++/.. heatmap.")
    pr.add_argument("--thresh", type=float, default=0.50, help="Relative threshold for --numeric mode (default: 0.50).")
    pr.add_argument("--min-energy", type=float, default=0.005, help="Skip quiet frames below this peak amplitude (default: 0.005).")
    pr.add_argument("--a4", type=float, default=440.0, help="Reference A4 frequency in Hz (default: 440).")
    pr.add_argument("--auto-tune", action="store_true", help="Auto-estimate tape/record tuning offset before scanning.")
    pr.add_argument("--lofi", action="store_true", help="Apply 110Hz-4.8kHz bandpass via ffmpeg (for noisy/old records).")
    pr.set_defaults(func=cmd_roll)

    # tune
    pt = sub.add_parser("tune", help="Estimate tuning offset (cents / A4 Hz) for vintage or detuned recordings.")
    pt.add_argument("audio", help="Path to audio file.")
    pt.add_argument("--start", type=float, default=0.0)
    pt.add_argument("--dur", type=float, default=25.0)
    pt.add_argument("--lo", default="G3")
    pt.add_argument("--hi", default="G5")
    pt.add_argument("--range", type=int, default=50, help="Max +/- cents to search (default: 50).")
    pt.add_argument("--step", type=int, default=5, help="Search step in cents (default: 5).")
    pt.add_argument("--lofi", action="store_true")
    pt.set_defaults(func=cmd_tune)

    # clip
    pc = sub.add_parser("clip", help="Slice exact audio segments at normal and slowed speeds (pitch-preserved).")
    pc.add_argument("audio", help="Path to audio file.")
    pc.add_argument("--start", type=float, required=True)
    pc.add_argument("--dur", type=float, required=True)
    pc.add_argument("--out", required=True, help="Output path prefix (e.g. clips/orn01 -> clips/orn01_norm.mp3, _x50.mp3).")
    pc.add_argument("--speeds", default="1.0,0.5", help="Comma-separated speeds (e.g. 1.0,0.5,0.35).")
    pc.add_argument("--format", choices=CLIP_FORMATS, default="mp3", help="Output audio format (default: mp3).")
    pc.add_argument("--lofi", action="store_true")
    pc.set_defaults(func=cmd_clip)

    # draft
    pd = sub.add_parser("draft", help="Generate an automated monophonic ScoreDraft JSON and/or MusicXML.")
    pd.add_argument("audio", help="Path to audio file.")
    pd.add_argument("--start", type=float, default=0.0, help="Start time in seconds.")
    pd.add_argument("--dur", type=float, default=4.0, help="Duration in seconds.")
    pd.add_argument("--bpm", type=float, default=None, help="Tempo in BPM (auto-estimated if omitted).")
    pd.add_argument("--time", default="2/4", help="Time signature (e.g. 2/4, 3/4, 4/4, 6/8).")
    pd.add_argument("--key", default="C", help="Key signature (e.g. C, D, Bb, Bm, or fifths -7..7).")
    pd.add_argument(
        "--scale",
        default=None,
        help="Optional modal scale prior (e.g. minor_pentatonic, hijaz, dorian, or TONIC:SCALE like B:minor_pentatonic).",
    )
    pd.add_argument("--scale-penalty", type=float, default=None, help="Soft emission penalty on out-of-scale pitches (default: 0.10 with --scale).")
    pd.add_argument("--downward-penalty", type=float, default=None, help="Extra transition penalty on downward moves into out-of-scale pitches (default: 0.12 with --scale).")
    pd.add_argument("--flux-weight", type=float, default=None, help="Positive onset-flux weight on note transitions to suppress steady LH drones.")
    pd.add_argument("--suppress-bleed", action="store_true", help="Enable onset-flux + 3f/6f Stradella chord-bleed suppression.")
    pd.add_argument("--measures", type=int, default=None, help="Number of measures (inferred from dur/bpm if omitted).")
    pd.add_argument("--lo", default="A3", help="Lowest melody note (e.g. B4).")
    pd.add_argument("--hi", default="E5", help="Highest melody note (e.g. C6).")
    pd.add_argument("--profile", choices=sorted(PROFILES), default="default", help="Instrument DSP profile.")
    pd.add_argument("--a4", type=float, default=440.0, help="Reference A4 frequency in Hz (default: 440).")
    pd.add_argument("--auto-tune", action="store_true", help="Auto-estimate recording tuning offset.")
    pd.add_argument("--lofi", action="store_true", help="Apply 110Hz-4.8kHz bandpass via ffmpeg.")
    pd.add_argument("--rigid-grid", action="store_true", help="Disable elastic bar-level rubato grid alignment.")
    pd.add_argument("--detect-slides", action="store_true", help="Enable upward semitone pitch-glide detection.")
    pd.add_argument("--phase-offset", type=float, default=None, help="Explicit global phase offset in seconds.")
    pd.add_argument("--bar-starts", default=None, help="Comma-separated bar downbeat timestamps (clip-relative seconds).")
    pd.add_argument("--instrument", default="Accordion", help="MusicXML instrument name.")
    pd.add_argument("--midi-program", type=int, default=22, help="MusicXML MIDI program (default: 22 Accordion).")
    pd.add_argument("--two-staff", action="store_true", help="Export 2-staff Compact Symbols + Written-Out MusicXML.")
    pd.add_argument("--auto-tag", action="store_true", help="Auto-detect O1..On ornament spans when exporting MusicXML.")
    pd.add_argument("--out", default=None, help="Output path for ScoreDraft JSON.")
    pd.add_argument("--musicxml", default=None, help="Output path for MusicXML 4.0.")
    pd.set_defaults(func=cmd_draft)

    # patch
    pp = sub.add_parser("patch", help="Apply an order-invariant typed patch JSON to a ScoreDraft JSON.")
    pp.add_argument("draft", help="Path to ScoreDraft JSON.")
    pp.add_argument("patch", help="Path to *.patch.json file.")
    pp.add_argument("--out", default=None, help="Output path for patched ScoreDraft JSON.")
    pp.add_argument("--musicxml", default=None, help="Output path for patched MusicXML 4.0.")
    pp.add_argument("--instrument", default="Accordion", help="MusicXML instrument name.")
    pp.add_argument("--midi-program", type=int, default=22, help="MusicXML MIDI program.")
    pp.add_argument("--two-staff", action="store_true", help="Export 2-staff Compact Symbols + Written-Out MusicXML.")
    pp.add_argument("--auto-tag", action="store_true", help="Auto-detect O1..On ornament spans if none are tagged.")
    pp.add_argument("--strict-hash", action="store_true", help="Fail if draft_sha256 does not match input draft.")
    pp.set_defaults(func=cmd_patch)

    # export
    px = sub.add_parser("export", help="Render a ScoreDraft or verified JSON directly to 1-staff or 2-staff MusicXML 4.0.")
    px.add_argument("score", help="Path to ScoreDraft / verified JSON.")
    px.add_argument("--musicxml", default=None, help="Output path for MusicXML 4.0 (stdout if omitted).")
    px.add_argument("--two-staff", action="store_true", help="Emit 2-staff Compact Symbols + Written-Out layout.")
    px.add_argument("--auto-tag", action="store_true", help="Auto-detect O1..On ornament spans if none are tagged.")
    px.add_argument("--no-mute-compact", action="store_true", help="Keep Compact staff unmuted in 2-staff MIDI playback.")
    px.add_argument("--instrument", default="Accordion", help="MusicXML instrument name.")
    px.add_argument("--midi-program", type=int, default=22, help="MusicXML MIDI program (default: 22 Accordion).")
    px.set_defaults(func=cmd_export)

    # diff
    pdiff = sub.add_parser("diff", help="Measure accuracy and emit a minimal order-invariant patch between two ScoreDrafts.")
    pdiff.add_argument("draft", help="Path to automated ScoreDraft JSON.")
    pdiff.add_argument("target", help="Path to verified target ScoreDraft JSON.")
    pdiff.add_argument("--out", default=None, help="Optional output path for minimal *.patch.json.")
    pdiff.add_argument("--json", action="store_true", help="Print metrics as JSON.")
    pdiff.set_defaults(func=cmd_diff)

    # stats
    ps = sub.add_parser("stats", help="Aggregate edit counts by op, reason, and metadata across patch files.")
    ps.add_argument("patches", nargs="+", help="One or more *.patch.json files.")
    ps.add_argument("--by", default="instrument", help="Metadata field to group by (e.g. instrument, accompaniment, tradition, tempo_feel).")
    ps.add_argument("--json", action="store_true", help="Print stats as JSON.")
    ps.set_defaults(func=cmd_stats)

    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"reedroll: error: {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"reedroll: error: ffmpeg exited with status {exc.returncode}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
