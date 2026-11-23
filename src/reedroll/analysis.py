"""Semitone-spaced Goertzel pitch-roll & vintage-record tuning estimator."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_ENHARMONIC = {
    "DB": "C#",
    "EB": "D#",
    "GB": "F#",
    "AB": "G#",
    "BB": "A#",
    "CB": "B",
    "FB": "E",
    "E#": "F",
    "B#": "C",
}
_NOTE_RE = re.compile(r"^([A-Ga-g])([#bB]?)(-?\d)$")

MODES = ("bright", "harmonic_safe", "fundamental", "hps")


def midi_to_name(midi: int) -> str:
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


def name_to_midi(name: str) -> int:
    m = _NOTE_RE.match(name.strip())
    if not m:
        raise ValueError(f"Invalid note name '{name}' (expected e.g. 'F#4', 'Bb3', 'D5')")
    letter, acc, octv = m.group(1).upper(), m.group(2), int(m.group(3))
    key = letter + ("B" if acc.lower() == "b" else acc)
    if key in _ENHARMONIC:
        if key == "CB":
            octv -= 1
        elif key == "B#":
            octv += 1
        key = _ENHARMONIC[key]
    pc = NOTE_NAMES.index(key)
    return (octv + 1) * 12 + pc


def midi_to_hz(midi: float, a4_hz: float = 440.0) -> float:
    return a4_hz * (2.0 ** ((midi - 69.0) / 12.0))


def _goertzel_mag(frame: Sequence[float], coeff: float, scale: float = 1.0) -> float:
    s1 = 0.0
    s2 = 0.0
    for x in frame:
        s0 = x + coeff * s1 - s2
        s2 = s1
        s1 = s0
    return math.sqrt(max(0.0, s1 * s1 + s2 * s2 - coeff * s1 * s2)) * scale


def _goertzel_coeff(hz: float, sr: int) -> float | None:
    if hz <= 0.0 or hz >= sr * 0.48:
        return None
    return 2.0 * math.cos(2.0 * math.pi * hz / sr)


@dataclass
class PitchRoll:
    times: List[float]
    notes: List[int]
    energies: List[List[float]]
    a4_hz: float
    mode: str

    @property
    def note_names(self) -> List[str]:
        return [midi_to_name(m) for m in self.notes]


def estimate_tuning(
    mono: Sequence[float],
    sr: int,
    midi_lo: int = 55,
    midi_hi: int = 79,
    cents_range: int = 50,
    cents_step: int = 5,
    win_ms: float = 80.0,
    max_frames: int = 60,
) -> Tuple[float, float]:
    """Estimate reference tuning (cents offset from A440, equivalent A4 Hz).

    Crucial for vintage vinyl/tape accordion recordings with speed drift or
    non-440Hz reed tuning. Measures total tonal sharpness across evenly spaced frames.
    """
    win = max(64, int(sr * win_ms / 1000.0))
    if len(mono) < win:
        return 0.0, 440.0
    hann = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (win - 1))) for i in range(win)]

    # Sample up to max_frames evenly across the clip (skipping silent frames)
    step = max(win // 2, (len(mono) - win) // max(1, max_frames))
    frames: List[List[float]] = []
    for pos in range(0, len(mono) - win + 1, step):
        fr = [mono[pos + i] * hann[i] for i in range(win)]
        rms = math.sqrt(sum(x * x for x in fr) / win)
        if rms > 0.015:
            frames.append(fr)
        if len(frames) >= max_frames:
            break
    if not frames:
        return 0.0, 440.0

    best_cents = 0
    best_score = -1.0
    notes = list(range(midi_lo, midi_hi + 1))

    for cents in range(-cents_range, cents_range + 1, cents_step):
        a4 = 440.0 * (2.0 ** (cents / 1200.0))
        coeffs = []
        for m in notes:
            c1 = _goertzel_coeff(midi_to_hz(m, a4), sr)
            c2 = _goertzel_coeff(2.0 * midi_to_hz(m, a4), sr)
            coeffs.append((c1, c2))
        total = 0.0
        for fr in frames:
            # Sum squared top-3 peak energies per frame so tonal lock maximizes sharpness
            # (L2 avoids rewarding ±50-cent smearing across two adjacent semitones on solo lines)
            vals = []
            for c1, c2 in coeffs:
                v1 = _goertzel_mag(fr, c1) if c1 is not None else 0.0
                v2 = _goertzel_mag(fr, c2) if c2 is not None else 0.0
                vals.append(v1 + 0.7 * v2)
            vals.sort(reverse=True)
            total += sum(v * v for v in vals[:3])
        if total > best_score:
            best_score = total
            best_cents = cents

    return float(best_cents), 440.0 * (2.0 ** (best_cents / 1200.0))


def compute_pitch_roll(
    mono: Sequence[float],
    sr: int,
    start_s: float = 0.0,
    notes: Sequence[int] | None = None,
    midi_lo: int = 57,
    midi_hi: int = 76,
    win_ms: float = 35.0,
    hop_ms: float = 20.0,
    mode: str = "bright",
    a4_hz: float = 440.0,
) -> PitchRoll:
    """Compute a semitone-spaced Goertzel energy grid for fast ornament analysis.

    Modes:
      - 'bright':        0.6*m(2f) + 0.4*m(4f) — isolates bright RH 4' reed above LH chords.
      - 'harmonic_safe': sqrt(m(1f) * m(2f))   — kills 3rd-harmonic ghosts (e.g. F# -> C#);
                         also great for lofi/old records with rolled-off treble.
      - 'fundamental':   m(1f)                 — pure fundamental (lowest bandwidth / oldest 78s).
      - 'hps':           (m(1f)*m(2f)*m(3f))^(1/3) — strict harmonic product across 3 partials.
    """
    if mode not in MODES:
        raise ValueError(f"Unknown mode '{mode}'. Choose from: {', '.join(MODES)}")
    if sr <= 0:
        raise ValueError("Sample rate must be positive")
    if win_ms <= 0 or hop_ms <= 0:
        raise ValueError("win_ms and hop_ms must be positive")
    if a4_hz <= 0:
        raise ValueError("a4_hz must be positive")
    if notes is None and midi_lo > midi_hi:
        raise ValueError(f"Lowest note ({midi_to_name(midi_lo)}) must not exceed highest note ({midi_to_name(midi_hi)})")

    note_list = list(notes) if notes is not None else list(range(midi_lo, midi_hi + 1))
    win = max(64, int(sr * win_ms / 1000.0))
    hop = max(16, int(sr * hop_ms / 1000.0))
    hann = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (win - 1))) for i in range(win)]
    scale = 2.0 / sum(hann)

    # Precompute needed harmonic coefficients per note
    c_bank: Dict[int, List[float | None]] = {}
    harmonics = {
        "bright": (2, 4),
        "harmonic_safe": (1, 2),
        "fundamental": (1,),
        "hps": (1, 2, 3),
    }[mode]
    for h in harmonics:
        c_bank[h] = [_goertzel_coeff(h * midi_to_hz(m, a4_hz), sr) for m in note_list]

    times: List[float] = []
    energies: List[List[float]] = []

    for pos in range(0, len(mono) - win + 1, hop):
        t = start_s + pos / sr
        fr = [mono[pos + i] * hann[i] for i in range(win)]
        row: List[float] = []
        for idx in range(len(note_list)):
            if mode == "bright":
                m2 = _goertzel_mag(fr, c_bank[2][idx], scale) if c_bank[2][idx] is not None else 0.0
                m4 = _goertzel_mag(fr, c_bank[4][idx], scale) if c_bank[4][idx] is not None else 0.0
                v = 0.6 * m2 + 0.4 * m4
            elif mode == "harmonic_safe":
                m1 = _goertzel_mag(fr, c_bank[1][idx], scale) if c_bank[1][idx] is not None else 0.0
                m2 = _goertzel_mag(fr, c_bank[2][idx], scale) if c_bank[2][idx] is not None else 0.0
                v = math.sqrt(m1 * m2)
            elif mode == "fundamental":
                v = _goertzel_mag(fr, c_bank[1][idx], scale) if c_bank[1][idx] is not None else 0.0
            else:  # hps
                m1 = _goertzel_mag(fr, c_bank[1][idx], scale) if c_bank[1][idx] is not None else 0.0
                m2 = _goertzel_mag(fr, c_bank[2][idx], scale) if c_bank[2][idx] is not None else 0.0
                m3 = _goertzel_mag(fr, c_bank[3][idx], scale) if c_bank[3][idx] is not None else 0.0
                v = (m1 * m2 * m3) ** (1.0 / 3.0)
            row.append(v)
        times.append(t)
        energies.append(row)

    return PitchRoll(times=times, notes=note_list, energies=energies, a4_hz=a4_hz, mode=mode)


def format_ascii_roll(
    roll: PitchRoll,
    min_energy: float = 0.005,
    hi_thresh: float = 0.80,
    mid_thresh: float = 0.55,
    lo_thresh: float = 0.35,
) -> str:
    """Render a compact ASCII piano roll ('##', '++', '..') normalized per frame."""
    header = "  time | " + "".join(f"{n:>3s}" for n in roll.note_names)
    lines = [header]
    for t, vals in zip(roll.times, roll.energies):
        mx = max(vals) if vals else 0.0
        if mx < min_energy:
            continue
        cells = []
        for v in vals:
            r = v / mx
            if r >= hi_thresh:
                cells.append(" ##")
            elif r >= mid_thresh:
                cells.append(" ++")
            elif r >= lo_thresh:
                cells.append(" ..")
            else:
                cells.append("   ")
        lines.append(f"{t:6.2f} | {''.join(cells)}")
    return "\n".join(lines)


def format_numeric_table(
    roll: PitchRoll,
    rel_thresh: float = 0.50,
    min_energy: float = 0.005,
) -> str:
    """Render a high-precision numeric energy table (ideal for verifying disputed semitones)."""
    header = "  time | " + " ".join(f"{n:>5s}" for n in roll.note_names)
    lines = [header]
    for t, vals in zip(roll.times, roll.energies):
        mx = max(vals) if vals else 0.0
        if mx < min_energy:
            continue
        row = " ".join(f"{v:5.3f}" if v >= mx * rel_thresh else "    ." for v in vals)
        lines.append(f"{t:6.3f} | {row}")
    return "\n".join(lines)
