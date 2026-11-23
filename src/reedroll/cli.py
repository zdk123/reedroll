"""Command-line interface for reedroll."""

from __future__ import annotations

import argparse
import subprocess
import sys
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


def _parse_notes_arg(notes_str: str) -> List[int]:
    return [name_to_midi(tok) for tok in notes_str.split(",") if tok.strip()]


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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="reedroll",
        description="Goertzel piano-roll & slow-clip toolkit for accordion/bayan ornament transcription.",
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
    pr.add_argument("--lofi", action="store_true", help="Apply 110Hz–4.8kHz bandpass via ffmpeg (for noisy/old records).")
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
