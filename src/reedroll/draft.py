"""Automated pure-Python transcription drafter: pitch-roll -> NoteEvents -> ScoreDraft -> MusicXML."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .analysis import (
    _goertzel_coeff,
    _goertzel_mag,
    compute_pitch_roll,
    midi_to_hz,
    name_to_midi,
)

DRAFT_VERSION = "0.3.0"

_PC_SHARP: Dict[int, Tuple[str, int]] = {
    0: ("C", 0), 1: ("C", 1), 2: ("D", 0), 3: ("D", 1), 4: ("E", 0), 5: ("F", 0),
    6: ("F", 1), 7: ("G", 0), 8: ("G", 1), 9: ("A", 0), 10: ("A", 1), 11: ("B", 0),
}
_PC_FLAT: Dict[int, Tuple[str, int]] = {
    0: ("C", 0), 1: ("D", -1), 2: ("D", 0), 3: ("E", -1), 4: ("E", 0), 5: ("F", 0),
    6: ("G", -1), 7: ("G", 0), 8: ("A", -1), 9: ("A", 0), 10: ("B", -1), 11: ("B", 0),
}

_KEY_TO_FIFTHS: Dict[str, int] = {
    "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
    "F": -1, "BB": -2, "EB": -3, "AB": -4, "DB": -5, "GB": -6, "CB": -7,
    "AM": 0, "EM": 1, "BM": 2, "F#M": 3, "C#M": 4, "G#M": 5, "D#M": 6, "A#M": 7,
    "DM": -1, "GM": -2, "CM": -3, "FM": -4, "BBM": -5, "EBM": -6, "ABM": -7,
}

_NOTE_PC: Dict[str, int] = {
    "C": 0, "B#": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3,
    "E": 4, "FB": 4, "F": 5, "E#": 5, "F#": 6, "GB": 6, "G": 7,
    "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11, "CB": 11,
}

_MAJOR_SCALE_OFFSETS = (0, 2, 4, 5, 7, 9, 11)

SCALES: Dict[str, Tuple[int, ...]] = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "ionian": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "natural_minor": (0, 2, 3, 5, 7, 8, 10),
    "aeolian": (0, 2, 3, 5, 7, 8, 10),
    "harmonic_minor": (0, 2, 3, 5, 7, 8, 11),
    "melodic_minor": (0, 2, 3, 5, 7, 9, 11),
    "minor_pentatonic": (0, 3, 5, 7, 10),
    "major_pentatonic": (0, 2, 4, 7, 9),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "hijaz": (0, 1, 4, 5, 7, 8, 10),
    "phrygian_dominant": (0, 1, 4, 5, 7, 8, 10),
    "hijaz_kar": (0, 1, 4, 5, 7, 8, 11),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "chromatic": (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11),
}

ORNAMENT_KINDS: Tuple[str, ...] = (
    "mordent",
    "lower_mordent",
    "trill",
    "turn",
    "grace_sweep",
    "cadence",
    "slide",
    "other",
)


def parse_key_tonic(key: str | int) -> Tuple[int, int]:
    """Parse a key signature into (key_fifths, tonic_pc) where tonic_pc is in 0..11.

    For example: 'Bm' -> (2, 11), 'D' -> (2, 2), 'Gm' -> (-2, 7), 'Bb' -> (-2, 10).
    """
    if isinstance(key, int):
        if -7 <= key <= 7:
            return key, (key * 7) % 12
        raise ValueError(f"Key fifths out of range: {key}")
    tok = key.strip()
    if tok and (tok.isdigit() or (tok[0] in "+-" and tok[1:].isdigit())):
        val = int(tok)
        if -7 <= val <= 7:
            return val, (val * 7) % 12
        raise ValueError(f"Key fifths out of range: {val}")
    norm = tok.upper().replace("MAJOR", "").replace("MAJ", "").replace("MINOR", "M").replace("MIN", "M").strip()
    if norm in _KEY_TO_FIFTHS:
        fifths = _KEY_TO_FIFTHS[norm]
        root = norm[:-1] if norm.endswith("M") else norm
        return fifths, _NOTE_PC[root]
    raise ValueError(f"Unknown key signature '{key}' (expected e.g. 'C', 'D', 'Bb', 'Am', or -7..7)")


def parse_key_signature(key: str | int) -> int:
    """Parse a key signature name (e.g. 'D', 'Bb', 'Am') or integer fifths (-7..7)."""
    fifths, _ = parse_key_tonic(key)
    return fifths


def parse_scale_spec(
    scale: str,
    *,
    key_fifths: int = 0,
    tonic_pc: Optional[int] = None,
) -> Tuple[str, int, Set[int]]:
    """Parse a scale name or 'TONIC:SCALE' spec (e.g. 'minor_pentatonic', 'B:minor_pentatonic', 'A:hijaz').

    Returns (canonical_scale_name, resolved_tonic_pc, pitch_class_set).
    """
    raw = scale.strip()
    if not raw:
        raise ValueError("Scale specification cannot be empty")
    resolved_tonic = tonic_pc
    scale_part = raw
    if ":" in raw:
        tonic_str, scale_part = raw.split(":", 1)
        t_norm = tonic_str.strip().upper()
        if t_norm.endswith("M") and t_norm[:-1] in _NOTE_PC:
            t_norm = t_norm[:-1]
        if t_norm not in _NOTE_PC:
            raise ValueError(f"Unknown scale tonic '{tonic_str}' in '{scale}'")
        resolved_tonic = _NOTE_PC[t_norm]
    scale_name = scale_part.strip().lower().replace("-", "_").replace(" ", "_")
    if scale_name not in SCALES:
        raise ValueError(f"Unknown scale '{scale_part}'. Choose from: {', '.join(sorted(SCALES))}")
    if resolved_tonic is None:
        resolved_tonic = (key_fifths * 7) % 12
    else:
        resolved_tonic = int(resolved_tonic) % 12
    pcs = {(resolved_tonic + off) % 12 for off in SCALES[scale_name]}
    return scale_name, resolved_tonic, pcs


def scale_pitch_classes(
    scale: str,
    *,
    key_fifths: int = 0,
    tonic_pc: Optional[int] = None,
) -> Set[int]:
    """Return the set of pitch classes (0..11) for a named scale or 'TONIC:SCALE' spec."""
    _, _, pcs = parse_scale_spec(scale, key_fifths=key_fifths, tonic_pc=tonic_pc)
    return pcs


def parse_time_signature(spec: str) -> Tuple[int, int]:
    """Parse a time signature string like '2/4', '3/4', '4/4', '6/8'."""
    parts = spec.strip().split("/")
    if len(parts) != 2:
        raise ValueError(f"Invalid time signature '{spec}' (expected e.g. '2/4', '3/4', '4/4')")
    try:
        beats, beat_type = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValueError(f"Invalid time signature '{spec}'") from exc
    if beats < 1 or beat_type not in (2, 4, 8, 16):
        raise ValueError(f"Unsupported time signature '{spec}' (beat_type must be 2, 4, 8, or 16)")
    return beats, beat_type


def diatonic_pitch_classes(key_fifths: int) -> Set[int]:
    """Return the 7 diatonic pitch classes (0..11) for a major/relative-minor key signature."""
    tonic = (key_fifths * 7) % 12
    return {(tonic + off) % 12 for off in _MAJOR_SCALE_OFFSETS}


def midi_to_spelled(midi: int, key_fifths: int = 0) -> Tuple[str, int, int]:
    """Return (step, alter, octave) spelled according to key_fifths."""
    pc_map = _PC_FLAT if key_fifths < 0 else _PC_SHARP
    step, alter = pc_map[midi % 12]
    octv = midi // 12 - 1
    return step, alter, octv


def midi_to_spelled_name(midi: int, key_fifths: int = 0) -> str:
    """Return human-readable note name (e.g. 'Bb5' in flat keys, 'F#5' in sharp keys)."""
    step, alter, octv = midi_to_spelled(midi, key_fifths)
    acc = "#" if alter == 1 else ("b" if alter == -1 else "")
    return f"{step}{acc}{octv}"


@dataclass
class DraftParams:
    """Tunable scalar DSP and quantization parameters for reedroll draft."""

    win_ms: float = 20.0
    hop_ms: float = 10.0
    variable_q: bool = True
    switch_pen: float = 0.24
    large_leap_pen: float = 0.045
    onset_thresh_ratio: float = 0.25
    sustain_thresh_ratio: float = 0.13
    octave_ghost_ratio: float = 1.70
    twelfth_ghost_ratio: float = 3.20
    double_octave_ghost_ratio: float = 3.60
    skyline_bias: float = 0.0
    dip_split_ratio: float = 0.30
    min_split_ms: float = 90.0
    leap_blip_max_ms: float = 55.0
    lh_bleed_max_ms: float = 65.0
    lh_bleed_peak_ratio: float = 0.34
    lh_bleed_margin_st: int = 3
    staccato_gap_beats: float = 0.38
    staccato_duty_thresh: float = 0.65
    diatonic_bonus: float = 0.03
    micro_ornaments: bool = True
    detect_slides: bool = False
    elastic_grid: bool = True
    elastic_stretch: float = 0.14
    ornament_32nd_max_ms: float = 82.0
    # Optional modal/directional priors & onset-flux chord-bleed suppression (omitted from to_dict when inactive)
    scale: Optional[str] = None
    scale_tonic: Optional[int] = None
    out_of_scale_pen: Optional[float] = None
    downward_out_of_scale_pen: Optional[float] = None
    onset_flux_weight: float = 0.0
    sixth_harmonic_ghost_ratio: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        # Keep v0.3 dict/hash compatibility when optional v0.4 priors/filters are inactive
        for opt_key in ("scale", "scale_tonic", "out_of_scale_pen", "downward_out_of_scale_pen"):
            if d.get(opt_key) is None:
                d.pop(opt_key, None)
        for zero_key in ("onset_flux_weight", "sixth_harmonic_ghost_ratio"):
            if not d.get(zero_key):
                d.pop(zero_key, None)
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DraftParams":
        valid = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)


PROFILES: Dict[str, DraftParams] = {
    "default": DraftParams(),
    "accordion": DraftParams(
        octave_ghost_ratio=1.55,
        onset_thresh_ratio=0.27,
        lh_bleed_peak_ratio=0.36,
        skyline_bias=0.010,
        detect_slides=False,
    ),
    "fiddle": DraftParams(
        octave_ghost_ratio=2.20,
        onset_thresh_ratio=0.22,
        lh_bleed_peak_ratio=0.0,
        skyline_bias=0.0,
        dip_split_ratio=0.34,
        switch_pen=0.22,
        detect_slides=True,
    ),
    "lofi": DraftParams(
        variable_q=False,
        win_ms=28.0,
        onset_thresh_ratio=0.22,
        octave_ghost_ratio=2.00,
        micro_ornaments=False,
    ),
}


def resolve_params(profile: str = "default", overrides: Optional[Dict[str, Any]] = None) -> DraftParams:
    """Resolve DraftParams from a named profile plus optional field overrides."""
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile '{profile}'. Choose from: {', '.join(sorted(PROFILES))}")
    base = DraftParams(**asdict(PROFILES[profile]))
    if overrides:
        for k, v in overrides.items():
            if not hasattr(base, k):
                raise ValueError(f"Unknown DraftParams field '{k}'")
            setattr(base, k, v)
    return base


@dataclass
class NoteEvent:
    """Continuous-time detected note event (relative to clip start_s)."""

    start_s: float
    end_s: float
    midi: int
    peak: float
    slide_from: Optional[int] = None
    grace_prefix: List[int] = field(default_factory=list)

    @property
    def dur_s(self) -> float:
        return self.end_s - self.start_s


@dataclass
class OrnamentSpan:
    """Tagged ornament span on a ScoreDraft grid (e.g. O1..On) for 2-staff compact/written-out export."""

    id: str
    start_slot: int
    end_slot: int
    kind: str = "mordent"
    label: str = ""
    base_midi: Optional[int] = None
    graces: List[int] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "id": self.id,
            "start_slot": int(self.start_slot),
            "end_slot": int(self.end_slot),
            "kind": self.kind,
        }
        if self.label and self.label != self.id:
            d["label"] = self.label
        if self.base_midi is not None:
            d["base_midi"] = int(self.base_midi)
        if self.graces:
            d["graces"] = [int(g) for g in self.graces]
        if self.note:
            d["note"] = self.note
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OrnamentSpan":
        return cls(
            id=str(data["id"]),
            start_slot=int(data["start_slot"]),
            end_slot=int(data["end_slot"]),
            kind=str(data.get("kind", "mordent")),
            label=str(data.get("label", "")),
            base_midi=None if data.get("base_midi") is None else int(data["base_midi"]),
            graces=[int(g) for g in data.get("graces", [])],
            note=str(data.get("note", "")),
        )


@dataclass
class ScoreDraft:
    """Canonical fixed-grid symbolic transcription draft (32nd-note slots by default)."""

    draft_version: str
    audio_file: str
    start_s: float
    dur_s: float
    bpm: float
    time_sig: Tuple[int, int]
    key_fifths: int
    n_measures: int
    a4_hz: float
    midi_lo: int
    midi_hi: int
    profile: str
    params: Dict[str, Any]
    bar_starts_s: List[float]
    divisions: int
    slots: List[Tuple[Optional[int], bool]]
    decorations: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    ornaments: List[OrnamentSpan] = field(default_factory=list)

    @property
    def slots_per_beat(self) -> int:
        # divisions = slots per quarter note (8 => 32nd-note grid)
        return (self.divisions * 4) // self.time_sig[1]

    @property
    def slots_per_bar(self) -> int:
        return self.time_sig[0] * self.slots_per_beat

    @property
    def total_slots(self) -> int:
        return self.n_measures * self.slots_per_bar

    def copy(self) -> "ScoreDraft":
        return ScoreDraft(
            draft_version=self.draft_version,
            audio_file=self.audio_file,
            start_s=self.start_s,
            dur_s=self.dur_s,
            bpm=self.bpm,
            time_sig=(self.time_sig[0], self.time_sig[1]),
            key_fifths=self.key_fifths,
            n_measures=self.n_measures,
            a4_hz=self.a4_hz,
            midi_lo=self.midi_lo,
            midi_hi=self.midi_hi,
            profile=self.profile,
            params=dict(self.params),
            bar_starts_s=list(self.bar_starts_s),
            divisions=self.divisions,
            slots=[(m, o) for m, o in self.slots],
            decorations={
                int(k): {
                    dk: (list(dv) if isinstance(dv, list) else dv)
                    for dk, dv in v.items()
                }
                for k, v in self.decorations.items()
            },
            ornaments=[OrnamentSpan.from_dict(o.to_dict()) for o in self.ornaments],
        )

    def to_dict(self) -> Dict[str, Any]:
        clean_decs: Dict[str, Dict[str, Any]] = {}
        for k in sorted(self.decorations):
            d = {dk: dv for dk, dv in self.decorations[k].items() if dv not in (None, False, [])}
            if d:
                clean_decs[str(k)] = d
        payload: Dict[str, Any] = {
            "draft_version": self.draft_version,
            "audio_file": self.audio_file,
            "start_s": round(self.start_s, 6),
            "dur_s": round(self.dur_s, 6),
            "bpm": round(self.bpm, 4),
            "time_sig": [self.time_sig[0], self.time_sig[1]],
            "key_fifths": self.key_fifths,
            "n_measures": self.n_measures,
            "a4_hz": round(self.a4_hz, 4),
            "midi_lo": self.midi_lo,
            "midi_hi": self.midi_hi,
            "profile": self.profile,
            "params": self.params,
            "bar_starts_s": [round(x, 6) for x in self.bar_starts_s],
            "divisions": self.divisions,
            "slots": [[m, bool(o)] for m, o in self.slots],
            "decorations": clean_decs,
        }
        if self.ornaments:
            payload["ornaments"] = [
                o.to_dict() for o in sorted(self.ornaments, key=lambda x: (x.start_slot, x.end_slot, x.id))
            ]
        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ScoreDraft":
        ts = data["time_sig"]
        slots = [(None if s[0] is None else int(s[0]), bool(s[1])) for s in data["slots"]]
        decs = {int(k): dict(v) for k, v in data.get("decorations", {}).items()}
        orns = [OrnamentSpan.from_dict(o) for o in data.get("ornaments", [])]
        return cls(
            draft_version=str(data.get("draft_version", DRAFT_VERSION)),
            audio_file=str(data.get("audio_file", "")),
            start_s=float(data["start_s"]),
            dur_s=float(data["dur_s"]),
            bpm=float(data["bpm"]),
            time_sig=(int(ts[0]), int(ts[1])),
            key_fifths=int(data["key_fifths"]),
            n_measures=int(data["n_measures"]),
            a4_hz=float(data.get("a4_hz", 440.0)),
            midi_lo=int(data["midi_lo"]),
            midi_hi=int(data["midi_hi"]),
            profile=str(data.get("profile", "default")),
            params=dict(data.get("params", {})),
            bar_starts_s=[float(x) for x in data.get("bar_starts_s", [])],
            divisions=int(data.get("divisions", 8)),
            slots=slots,
            decorations=decs,
            ornaments=orns,
        )

    def sha256(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


# ---------------------------------------------------------------------------
# Internal DSP helpers
# ---------------------------------------------------------------------------

def _compute_adaptive_roll(
    mono: Sequence[float],
    sr: int,
    start_s: float,
    notes: Sequence[int],
    hop_ms: float,
    mode: str,
    a4_hz: float,
    win_ms: float,
    variable_q: bool,
) -> Tuple[List[float], List[List[float]]]:
    """Compute a centered pitch roll, optionally using pitch-adaptive (variable-Q) windows."""
    if not variable_q:
        roll = compute_pitch_roll(
            mono, sr, start_s=start_s, notes=notes,
            win_ms=win_ms, hop_ms=hop_ms, mode=mode, a4_hz=a4_hz,
        )
        # Shift timestamps to frame centers so fixed and variable-Q share the same time reference
        half_win_s = (max(64, int(sr * win_ms / 1000.0)) / 2.0) / sr
        return [t + half_win_s for t in roll.times], roll.energies

    n_samples = len(mono)
    hop = max(16, int(sr * hop_ms / 1000.0))
    if mode == "fundamental":
        min_ms, max_ms, n_cycles = 16.0, 38.0, 16.0
        harmonics = (1,)
    else:  # hps
        min_ms, max_ms, n_cycles = 14.0, 26.0, 12.0
        harmonics = (1, 2, 3)

    note_specs: List[Tuple[int, List[float], float, Dict[int, Optional[float]]]] = []
    max_win = 64
    for m in notes:
        f0 = midi_to_hz(m, a4_hz)
        w_ms = max(min_ms, min(max_ms, (n_cycles / max(f0, 1.0)) * 1000.0))
        w = max(64, int(sr * w_ms / 1000.0))
        if w % 2 == 1:
            w += 1
        max_win = max(max_win, w)
        hann = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (w - 1))) for i in range(w)]
        scale = 2.0 / sum(hann)
        coeffs = {h: _goertzel_coeff(h * f0, sr) for h in harmonics}
        note_specs.append((w, hann, scale, coeffs))

    base_win = max(64, int(sr * win_ms / 1000.0))
    half_base = base_win // 2
    if n_samples < base_win:
        return [], []

    times: List[float] = []
    energies: List[List[float]] = []

    for center in range(half_base, n_samples - half_base + 1, hop):
        times.append(start_s + center / sr)
        row: List[float] = []
        for w, hann, scale, coeffs in note_specs:
            half = w // 2
            p0 = center - half
            p1 = p0 + w
            if p0 < 0:
                p0, p1 = 0, min(w, n_samples)
            elif p1 > n_samples:
                p1 = n_samples
                p0 = max(0, p1 - w)
            seg_len = p1 - p0
            if seg_len < w:
                # Edge padding if very short clip
                fr = [mono[p0 + i] * hann[i] for i in range(seg_len)]
            else:
                fr = [mono[p0 + i] * hann[i] for i in range(w)]
            if mode == "fundamental":
                c1 = coeffs[1]
                v = _goertzel_mag(fr, c1, scale) if c1 is not None else 0.0
            else:
                c1, c2, c3 = coeffs[1], coeffs[2], coeffs[3]
                m1 = _goertzel_mag(fr, c1, scale) if c1 is not None else 0.0
                m2 = _goertzel_mag(fr, c2, scale) if c2 is not None else 0.0
                m3 = _goertzel_mag(fr, c3, scale) if c3 is not None else 0.0
                v = (m1 * m2 * m3) ** (1.0 / 3.0)
            row.append(v)
        energies.append(row)

    return times, energies


def _eval_local_hps_grid(
    mono: Sequence[float],
    sr: int,
    t0_rel: float,
    t1_rel: float,
    notes: Sequence[int],
    a4_hz: float,
    win_ms: float = 14.0,
    hop_ms: float = 5.0,
) -> Tuple[List[float], List[List[float]]]:
    """Fast 5 ms local pitch roll on a tiny time slice for micro-ornament scanning."""
    w = max(64, int(sr * win_ms / 1000.0))
    hop = max(16, int(sr * hop_ms / 1000.0))
    half = w // 2
    n_samples = len(mono)
    c_start = max(half, int(round(t0_rel * sr)))
    c_end = min(n_samples - half, int(round(t1_rel * sr)))
    if c_end <= c_start:
        return [], []
    hann = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (w - 1))) for i in range(w)]
    scale = 2.0 / sum(hann)
    coeffs = [
        (
            _goertzel_coeff(midi_to_hz(m, a4_hz), sr),
            _goertzel_coeff(2.0 * midi_to_hz(m, a4_hz), sr),
            _goertzel_coeff(3.0 * midi_to_hz(m, a4_hz), sr),
        )
        for m in notes
    ]
    times: List[float] = []
    rows: List[List[float]] = []
    for c in range(c_start, c_end + 1, hop):
        p0 = c - half
        fr = [mono[p0 + i] * hann[i] for i in range(w)]
        row: List[float] = []
        for c1, c2, c3 in coeffs:
            m1 = _goertzel_mag(fr, c1, scale) if c1 is not None else 0.0
            m2 = _goertzel_mag(fr, c2, scale) if c2 is not None else 0.0
            m3 = _goertzel_mag(fr, c3, scale) if c3 is not None else 0.0
            # Blend HPS with fundamental so high notes with weak 3rd partial still register
            hps = (m1 * m2 * m3) ** (1.0 / 3.0)
            row.append((hps ** 0.75) * (max(m1, 1e-6) ** 0.25))
        times.append(c / sr)
        rows.append(row)
    return times, rows


def compute_onset_flux(
    scores: Sequence[Sequence[float]],
    lookback: int = 2,
) -> List[List[float]]:
    """Compute normalized positive frame-to-frame onset flux in [0, 1] per (frame, pitch).

    Fresh note/ornament attacks score near 1.0; steady sustained LH drones or stationary
    chord overtones score near 0.0.
    """
    n_frames = len(scores)
    if n_frames == 0:
        return []
    n_notes = len(scores[0])
    lb = max(1, int(lookback))
    flux: List[List[float]] = []
    for fi in range(n_frames):
        cur = scores[fi]
        if fi == 0:
            flux.append([1.0] * n_notes)
            continue
        row: List[float] = []
        lo_k = max(0, fi - lb)
        for ni in range(n_notes):
            v = cur[ni]
            if v <= 1e-9:
                row.append(0.0)
                continue
            prev_base = min(scores[k][ni] for k in range(lo_k, fi))
            pos = max(0.0, v - prev_base)
            row.append(min(1.0, pos / (v + 1e-9)))
        flux.append(row)
    return flux


def _scan_micro_ornaments(
    events: List[NoteEvent],
    mono: Sequence[float],
    sr: int,
    midi_lo: int,
    midi_hi: int,
    a4_hz: float,
    onset_thresh: float,
    *,
    strict_scale_pcs: Optional[Set[int]] = None,
) -> List[NoteEvent]:
    """Targeted 5 ms scan for 12-45 ms grace snaps and intra-note cuts/mordents."""
    if not events:
        return events

    out: List[NoteEvent] = []
    for idx, ev in enumerate(events):
        prev_ev = out[-1] if out else None

        # 1. Pre-onset grace snap scan: [-55 ms, +15 ms] around ev.start_s
        if ev.dur_s >= 0.075 and not ev.grace_prefix and ev.slide_from is None:
            gap_from_prev = (ev.start_s - prev_ev.end_s) if prev_ev is not None else 1.0
            # Check if there is room before this note (or at the start of its attack)
            scan_start = max(0.0, ev.start_s - 0.055)
            if prev_ev is not None and gap_from_prev < 0.06:
                scan_start = max(scan_start, prev_ev.end_s - 0.005)
            scan_end = min(len(mono) / sr, ev.start_s + 0.025)
            cand_notes = [
                m for m in range(ev.midi - 3, ev.midi + 4)
                if midi_lo <= m <= midi_hi
            ]
            if len(cand_notes) >= 2 and (scan_end - scan_start) >= 0.020:
                ts, rows = _eval_local_hps_grid(mono, sr, scan_start, scan_end, cand_notes, a4_hz)
                if len(ts) >= 4:
                    target_col = cand_notes.index(ev.midi)
                    # Look for a 2..7 frame run of an adjacent pitch immediately preceding target dominance
                    best_cols = [r.index(max(r)) for r in rows]
                    best_vals = [max(r) for r in rows]
                    # Find first frame where target dominates
                    settle = next((k for k in range(len(ts)) if best_cols[k] == target_col and best_vals[k] >= onset_thresh), -1)
                    if settle >= 2:
                        # Count contiguous run immediately before settle
                        g_col = best_cols[settle - 1]
                        g_midi = cand_notes[g_col]
                        if g_midi != ev.midi and (prev_ev is None or g_midi != prev_ev.midi or gap_from_prev > 0.04):
                            k = settle - 1
                            run_peaks: List[float] = []
                            while k >= 0 and best_cols[k] == g_col:
                                run_peaks.append(best_vals[k])
                                k -= 1
                            run_len = len(run_peaks)
                            out_of_scale = strict_scale_pcs is not None and (g_midi % 12) not in strict_scale_pcs
                            peak_mult = 0.65 if out_of_scale else 0.45
                            if 2 <= run_len <= 8 and max(run_peaks) >= max(onset_thresh, peak_mult * ev.peak):
                                ev.grace_prefix.append(g_midi)

        # 2. Intra-note upper/lower cut or mordent scan inside sustained notes (>= 140 ms).
        # Skip low notes below C5 (72) where a 14 ms window has <7 cycles and blurs adjacent semitones.
        if ev.dur_s >= 0.14 and ev.midi >= 72:
            cand_notes = [
                m for m in range(ev.midi - 3, ev.midi + 4)
                if midi_lo <= m <= midi_hi
            ]
            ts, rows = _eval_local_hps_grid(
                mono, sr, ev.start_s + 0.015, ev.end_s - 0.015, cand_notes, a4_hz
            )
            if len(ts) >= 8:
                target_col = cand_notes.index(ev.midi)
                best_cols = [r.index(max(r)) for r in rows]
                best_vals = [max(r) for r in rows]
                # Require >= 4 frames (20 ms) and strong contrast (> 1.45x) to avoid reed-beating phantoms
                excursion: Optional[Tuple[int, int, int]] = None
                k = 2
                while k < len(ts) - 2:
                    if best_cols[k] != target_col and best_vals[k] >= max(onset_thresh, 0.55 * ev.peak):
                        j = k + 1
                        while j < len(ts) - 1 and best_cols[j] == best_cols[k]:
                            j += 1
                        run_len = j - k
                        cand_m = cand_notes[best_cols[k]]
                        out_of_scale = strict_scale_pcs is not None and (cand_m % 12) not in strict_scale_pcs
                        contrast_req = 1.75 if out_of_scale else 1.45
                        if (
                            4 <= run_len <= 9
                            and best_cols[k - 1] == target_col
                            and best_cols[j] == target_col
                            and max(rows[x][best_cols[k]] for x in range(k, j))
                            > contrast_req * min(rows[x][target_col] for x in range(k, j))
                        ):
                            excursion = (k, j, cand_m)
                            break
                        k = j
                    else:
                        k += 1

                if excursion is not None:
                    ek, ej, cut_midi = excursion
                    t_cut0 = ts[ek]
                    t_cut1 = ts[ej - 1] + 0.005
                    if t_cut0 - ev.start_s >= 0.020 and ev.end_s - t_cut1 >= 0.025:
                        out.append(NoteEvent(
                            start_s=ev.start_s, end_s=t_cut0, midi=ev.midi, peak=ev.peak,
                            slide_from=ev.slide_from, grace_prefix=list(ev.grace_prefix),
                        ))
                        out.append(NoteEvent(
                            start_s=t_cut0, end_s=t_cut1, midi=cut_midi,
                            peak=max(best_vals[ek:ej]),
                        ))
                        out.append(NoteEvent(
                            start_s=t_cut1, end_s=ev.end_s, midi=ev.midi, peak=ev.peak,
                        ))
                        continue

        out.append(ev)
    return out


def _detect_pitch_slides(
    events: List[NoteEvent],
    mono: Sequence[float],
    sr: int,
    a4_hz: float,
    onset_thresh: float,
) -> List[NoteEvent]:
    """Detect upward semitone bow/reed slides at note onsets using 33-cent Goertzel sub-bins."""
    w = max(64, int(sr * 0.024))
    hop = max(16, int(sr * 0.008))
    half = w // 2
    n_samples = len(mono)
    hann = [0.5 * (1.0 - math.cos(2.0 * math.pi * i / (w - 1))) for i in range(w)]
    scale = 2.0 / sum(hann)
    offsets = (-1.0, -0.67, -0.33, 0.0, 0.33)

    drop_indices: Set[int] = set()
    for idx, ev in enumerate(events):
        if ev.dur_s < 0.075 or ev.grace_prefix:
            continue
        prev_ev = events[idx - 1] if idx > 0 else None
        is_short_prev_slide = (
            prev_ev is not None
            and prev_ev.midi == ev.midi - 1
            and prev_ev.dur_s < 0.068
            and (ev.start_s - prev_ev.end_s) < 0.025
        )
        # Don't flag a normal sustained half-step melody transition as a slide
        if (
            prev_ev is not None
            and prev_ev.midi == ev.midi - 1
            and not is_short_prev_slide
            and (ev.start_s - prev_ev.end_s) < 0.03
        ):
            continue

        t_anchor = prev_ev.start_s if is_short_prev_slide else (ev.start_s - 0.045)
        c_start = max(half, int(round(t_anchor * sr)))
        c_end = min(n_samples - half, int(round((ev.start_s + 0.045) * sr)))
        if c_end - c_start < hop * 3:
            continue

        coeffs = [
            (
                _goertzel_coeff(midi_to_hz(ev.midi + off, a4_hz), sr),
                _goertzel_coeff(2.0 * midi_to_hz(ev.midi + off, a4_hz), sr),
                _goertzel_coeff(3.0 * midi_to_hz(ev.midi + off, a4_hz), sr),
            )
            for off in offsets
        ]
        centroids: List[float] = []
        for c in range(c_start, c_end + 1, hop):
            p0 = c - half
            fr = [mono[p0 + i] * hann[i] for i in range(w)]
            mags: List[float] = []
            for c1, c2, c3 in coeffs:
                v1 = _goertzel_mag(fr, c1, scale) if c1 is not None else 0.0
                v2 = _goertzel_mag(fr, c2, scale) if c2 is not None else 0.0
                v3 = _goertzel_mag(fr, c3, scale) if c3 is not None else 0.0
                mags.append(((v1 * v2 * v3) ** (1.0 / 3.0)) if (v1 > 0 and v2 > 0 and v3 > 0) else math.sqrt(v1 * v2))
            pk = max(mags)
            if pk < max(onset_thresh * 0.5, 0.20 * ev.peak):
                continue
            num = 0.0
            den = 0.0
            for off, m in zip(offsets, mags):
                if m >= 0.72 * pk:
                    num += off * m
                    den += m
            if den > 0:
                centroids.append(num / den)

        # Look for a clear upward trajectory starting <= -0.45 st and settling near >= -0.15 st
        if len(centroids) >= 4:
            first_min = min(centroids[: min(5, len(centroids) - 2)])
            settled = max(centroids[-2:])
            if first_min <= -0.45 and settled >= -0.15 and (settled - first_min) >= 0.45:
                i_min = centroids.index(first_min)
                sub = centroids[i_min:]
                rises = sum(1 for a, b in zip(sub, sub[1:]) if b >= a - 0.08)
                if rises >= max(2, len(sub) - 2):
                    ev.slide_from = ev.midi - 1
                    if is_short_prev_slide:
                        drop_indices.add(idx - 1)

    if drop_indices:
        return [e for i, e in enumerate(events) if i not in drop_indices]
    return events


def _prune_blips(
    events: List[NoteEvent],
    midi_lo: int,
    ref_peak: float,
    params: DraftParams,
) -> List[NoteEvent]:
    """Remove isolated wide-leap micro-blips and quiet low-register LH bleed blips."""
    if not events:
        return events

    leap_max_s = params.leap_blip_max_ms / 1000.0
    lh_max_s = params.lh_bleed_max_ms / 1000.0
    lh_thresh = params.lh_bleed_peak_ratio * ref_peak

    kept: List[NoteEvent] = []
    n = len(events)
    for i, ev in enumerate(events):
        prev_ev = kept[-1] if kept else None
        next_ev = events[i + 1] if i + 1 < n else None

        # 1. Wide-leap micro-blip (>7 semitones away from both neighbors)
        if ev.dur_s < leap_max_s:
            far_prev = prev_ev is None or abs(ev.midi - prev_ev.midi) > 7
            far_next = next_ev is None or abs(ev.midi - next_ev.midi) > 7
            if far_prev and far_next and (prev_ev is not None or next_ev is not None):
                continue

        # 2. Quiet low-register LH accompaniment bleed blip
        if (
            params.lh_bleed_peak_ratio > 0.0
            and ev.dur_s < lh_max_s
            and ev.peak < lh_thresh
            and ev.midi <= midi_lo + params.lh_bleed_margin_st
        ):
            iso_prev = prev_ev is None or (ev.start_s - prev_ev.end_s) > 0.03 or abs(ev.midi - prev_ev.midi) > 5
            iso_next = next_ev is None or (next_ev.start_s - ev.end_s) > 0.03 or abs(ev.midi - next_ev.midi) > 5
            if iso_prev and iso_next:
                continue

        kept.append(ev)
    return kept


def extract_notes(
    mono: Sequence[float],
    sr: int,
    start_s: float,
    midi_lo: int,
    midi_hi: int,
    *,
    a4_hz: float = 440.0,
    key_fifths: Optional[int] = None,
    profile: str = "default",
    params: Optional[DraftParams] = None,
) -> List[NoteEvent]:
    """Extract monophonic melody and ornament NoteEvents from mono PCM (zero dependencies)."""
    p = params if params is not None else resolve_params(profile)
    target_notes = list(range(midi_lo, midi_hi + 1))
    if not target_notes:
        raise ValueError("midi_lo must not exceed midi_hi")

    times_hps, e_hps = _compute_adaptive_roll(
        mono, sr, start_s, target_notes, p.hop_ms, "hps", a4_hz, p.win_ms, p.variable_q,
    )
    if not times_hps:
        return []

    fund_lo = max(24, midi_lo - 31) if p.sixth_harmonic_ghost_ratio > 0.0 else max(36, midi_lo - 24)
    fund_notes = list(range(fund_lo, midi_hi + 1))
    _, e_fund = _compute_adaptive_roll(
        mono, sr, start_s, fund_notes, p.hop_ms, "fundamental", a4_hz, p.win_ms, p.variable_q,
    )

    n_frames = min(len(times_hps), len(e_fund))
    n_notes = len(target_notes)
    offset = midi_lo - fund_lo

    explicit_scale = p.scale is not None
    if explicit_scale:
        assert p.scale is not None
        _, _, scale_pcs = parse_scale_spec(
            p.scale, key_fifths=(key_fifths if key_fifths is not None else 0), tonic_pc=p.scale_tonic
        )
    else:
        scale_pcs = diatonic_pitch_classes(key_fifths) if key_fifths is not None else set()

    out_of_scale_pen = (
        float(p.out_of_scale_pen)
        if p.out_of_scale_pen is not None
        else (0.10 if explicit_scale else 0.0)
    )
    downward_pen = (
        float(p.downward_out_of_scale_pen)
        if p.downward_out_of_scale_pen is not None
        else (0.12 if explicit_scale else 0.0)
    )

    # Per-frame score matrix with 2nd (-12), 3rd (-19), 4th (-24), and optional 6th (-31) harmonic ghost attenuation
    scores: List[List[float]] = []
    frame_peaks: List[float] = []
    for fi in range(n_frames):
        hps_row = e_hps[fi]
        f_row = e_fund[fi]
        s_row: List[float] = []
        for ni in range(n_notes):
            h_val = hps_row[ni]
            f_idx = ni + offset
            f_val = f_row[f_idx]

            val = (h_val ** 0.75) * (max(f_val, 1e-6) ** 0.25)

            # 2nd-harmonic (octave) ghost suppression
            if f_idx >= 12:
                f_sub = f_row[f_idx - 12]
                if f_sub > p.octave_ghost_ratio * f_val + 1e-6:
                    excess = f_sub / max(p.octave_ghost_ratio * f_val, 1e-6)
                    val *= 0.18 / (excess ** 2)

            # 3rd-harmonic (octave + fifth) ghost suppression
            if f_idx >= 19:
                f_sub19 = f_row[f_idx - 19]
                if f_sub19 > p.twelfth_ghost_ratio * f_val + 1e-6:
                    excess19 = f_sub19 / max(p.twelfth_ghost_ratio * f_val, 1e-6)
                    val *= 0.30 / (excess19 ** 1.5)

            # 4th-harmonic (two octaves below, common on accordion LH bass reeds)
            if f_idx >= 24:
                f_sub24 = f_row[f_idx - 24]
                if f_sub24 > p.double_octave_ghost_ratio * f_val + 1e-6:
                    excess24 = f_sub24 / max(p.double_octave_ghost_ratio * f_val, 1e-6)
                    val *= 0.35 / (excess24 ** 1.5)

            # 6th-harmonic (two octaves + fifth below, Stradella 3f+6f chord bleed)
            if p.sixth_harmonic_ghost_ratio > 0.0 and f_idx >= 31:
                f_sub31 = f_row[f_idx - 31]
                if f_sub31 > p.sixth_harmonic_ghost_ratio * f_val + 1e-6:
                    excess31 = f_sub31 / max(p.sixth_harmonic_ghost_ratio * f_val, 1e-6)
                    val *= 0.35 / (excess31 ** 1.5)

            s_row.append(val)
        scores.append(s_row)
        frame_peaks.append(max(s_row) if s_row else 0.0)

    # Optional positive onset-flux & stationary 3f+6f Stradella chord-bleed dampener
    use_flux = p.onset_flux_weight > 0.0 or p.sixth_harmonic_ghost_ratio > 0.0
    flux_ratios: Optional[List[List[float]]] = compute_onset_flux(scores, lookback=2) if use_flux else None
    if flux_ratios is not None and p.sixth_harmonic_ghost_ratio > 0.0:
        # When an LH Stradella root at -19 st (3f+6f) or -31 st (6f) is loud AND the upper bin
        # has near-zero positive onset flux (steady drone rather than a new attack), attenuate it.
        for fi in range(1, n_frames):
            f_row = e_fund[fi]
            for ni in range(n_notes):
                fr = flux_ratios[fi][ni]
                if fr >= 0.30:
                    continue
                f_idx = ni + offset
                f_val = f_row[f_idx]
                sub19 = f_row[f_idx - 19] if f_idx >= 19 else 0.0
                sub31 = f_row[f_idx - 31] if f_idx >= 31 else 0.0
                if sub19 > 1.50 * f_val + 1e-6 or sub31 > 2.0 * f_val + 1e-6:
                    stationarity = (0.30 - fr) / 0.30
                    scores[fi][ni] *= max(0.12, 1.0 - 0.88 * stationarity)
            frame_peaks[fi] = max(scores[fi]) if scores[fi] else 0.0

    nz = sorted(pk for pk in frame_peaks if pk > 0.002)
    if not nz:
        return []
    ref_peak = nz[int(0.85 * (len(nz) - 1))]
    sustain_thresh = max(0.003, p.sustain_thresh_ratio * ref_peak)
    onset_thresh = max(sustain_thresh * 1.4, p.onset_thresh_ratio * ref_peak)

    # Hysteresis Viterbi decoding: states 0..n_notes-1 = pitches, state SIL = silence
    SIL = n_notes
    n_states = n_notes + 1
    hop_s = p.hop_ms / 1000.0
    in_scale_flags = [(not scale_pcs) or ((m % 12) in scale_pcs) for m in target_notes]
    dp = [[-1e9] * n_states for _ in range(n_frames)]
    back = [[0] * n_states for _ in range(n_frames)]

    for fi in range(n_frames):
        pk = frame_peaks[fi]
        norm = [v / (pk + 1e-9) for v in scores[fi]]
        active = pk >= sustain_thresh
        # Scale pitch emission down inside hysteresis band [sustain_thresh, onset_thresh)
        # so an already-sounding note can sustain, while weak bleed cannot start a new note.
        gain = 1.0 if pk >= onset_thresh else max(0.0, pk / max(onset_thresh, 1e-9))
        emit: List[float] = []
        for ni in range(n_notes):
            if not active:
                emit.append(0.0)
            else:
                if scale_pcs:
                    scale_adj = p.diatonic_bonus if in_scale_flags[ni] else -out_of_scale_pen
                else:
                    scale_adj = 0.0
                # Mild upper-voice tie-breaker when a higher reed competes strongly (>= 0.72 of peak)
                sky = (p.skyline_bias * ni) if (p.skyline_bias > 0.0 and norm[ni] >= 0.72) else 0.0
                emit.append(gain * norm[ni] + scale_adj + sky)
        # Silence emission competes strongly when frame energy is below onset_thresh
        if not active:
            emit.append(0.98)
        elif pk < onset_thresh:
            frac = (onset_thresh - pk) / max(onset_thresh - sustain_thresh, 1e-9)
            emit.append(0.70 + 0.26 * frac)
        else:
            emit.append(0.0)

        if fi == 0:
            dp[0] = list(emit)
            continue

        prev = dp[fi - 1]
        best_prev_val = max(prev)
        best_prev_idx = prev.index(best_prev_val)
        new_note_extra = 0.55 if pk < onset_thresh else 0.0
        flux_row = flux_ratios[fi] if (flux_ratios is not None and p.onset_flux_weight > 0.0) else None

        for st in range(n_states):
            best_v = prev[st]
            best_p = st

            if st == SIL:
                if best_prev_idx != SIL:
                    cand = best_prev_val - p.switch_pen
                    if cand > best_v:
                        best_v = cand
                        best_p = best_prev_idx
            else:
                # Penalize switching onto a stationary low-flux bin (LH chord drone/overtone)
                # while keeping zero penalty when sustaining an already-active melody note (ps == st).
                flux_pen = (p.onset_flux_weight * (1.0 - flux_row[st])) if flux_row is not None else 0.0
                is_oos = bool(scale_pcs) and not in_scale_flags[st]

                for ps in range(n_notes):
                    if ps == st:
                        continue
                    dist = abs(st - ps)
                    extra_leap = ((dist - 5) * p.large_leap_pen) if dist > 5 else 0.0
                    dir_pen = downward_pen if (is_oos and st < ps) else 0.0
                    cand = prev[ps] - (p.switch_pen + new_note_extra + extra_leap + dir_pen + flux_pen)
                    if cand > best_v:
                        best_v = cand
                        best_p = ps

                # Explicit SIL -> st transition with hysteresis + flux cost
                cand_sil = prev[SIL] - (p.switch_pen + new_note_extra + flux_pen)
                if cand_sil > best_v:
                    best_v = cand_sil
                    best_p = SIL

            dp[fi][st] = best_v + emit[st]
            back[fi][st] = best_p

    path = [0] * n_frames
    path[-1] = dp[-1].index(max(dp[-1]))
    for fi in range(n_frames - 2, -1, -1):
        path[fi] = back[fi + 1][path[fi + 1]]

    # Group runs into NoteEvents + conservative re-articulation splitting on deep energy dips
    min_split_frames = max(4, int(round(p.min_split_ms / p.hop_ms)))
    raw_events: List[NoteEvent] = []
    fi = 0
    while fi < n_frames:
        st = path[fi]
        if st == SIL:
            fi += 1
            continue
        fj = fi + 1
        while fj < n_frames and path[fj] == st:
            fj += 1

        midi = target_notes[st]
        run_e = [scores[k][st] for k in range(fi, fj)]
        splits = [0]
        if len(run_e) >= max(12, min_split_frames + 4):
            k = 3
            while k < len(run_e) - 3:
                if (k - splits[-1]) >= min_split_frames and run_e[k] == min(run_e[k - 2 : k + 3]):
                    l_pk = max(run_e[max(0, k - 8) : k])
                    r_pk = max(run_e[k + 1 : min(len(run_e), k + 9)])
                    if run_e[k] < p.dip_split_ratio * min(l_pk, r_pk):
                        splits.append(k)
                        k += min_split_frames
                        continue
                k += 1
        splits.append(len(run_e))

        for a, b in zip(splits, splits[1:]):
            dur = (b - a) * hop_s
            pk = max(run_e[a:b])
            if dur >= 0.018 and pk >= sustain_thresh:
                t0 = max(0.0, times_hps[fi + a] - start_s - 0.5 * hop_s)
                t1 = times_hps[fi + b - 1] - start_s + 0.5 * hop_s
                raw_events.append(NoteEvent(start_s=t0, end_s=t1, midi=midi, peak=pk))
        fi = fj

    # Prune obvious noise blips before slide and micro-ornament passes
    events = _prune_blips(raw_events, midi_lo, ref_peak, p)

    if p.detect_slides:
        events = _detect_pitch_slides(events, mono, sr, a4_hz, onset_thresh)

    if p.micro_ornaments:
        events = _scan_micro_ornaments(
            events, mono, sr, midi_lo, midi_hi, a4_hz, onset_thresh,
            strict_scale_pcs=scale_pcs if explicit_scale else None,
        )

    return events


# ---------------------------------------------------------------------------
# Tempo, beat-grid alignment, and quantization
# ---------------------------------------------------------------------------

def estimate_bpm(
    events: Sequence[NoteEvent],
    bpm_min: float = 75.0,
    bpm_max: float = 220.0,
) -> float:
    """Estimate tempo in BPM from NoteEvent inter-onset intervals (IOI histogram)."""
    if len(events) < 3:
        return 120.0
    onsets = [e.start_s for e in events if e.dur_s >= 0.045]
    if len(onsets) < 3:
        onsets = [e.start_s for e in events]
    iois: List[float] = []
    for i in range(len(onsets)):
        for j in range(i + 1, min(len(onsets), i + 5)):
            dt = onsets[j] - onsets[i]
            if 0.12 <= dt <= 1.60:
                iois.append(dt)
    if not iois:
        return 120.0

    best_bpm = 120.0
    best_score = -1.0
    bpm = bpm_min
    while bpm <= bpm_max:
        beat_s = 60.0 / bpm
        score = 0.0
        for dt in iois:
            # Check alignment to 0.5, 1.0, 1.5, 2.0 beats
            ratio = dt / (0.5 * beat_s)
            err = abs(ratio - round(ratio))
            if err < 0.14:
                weight = 1.4 if (round(ratio) % 2 == 0) else 0.9
                score += weight * (1.0 - err / 0.14)
        # Mild preference toward mid-range folk tempos (105..175 BPM)
        if 105.0 <= bpm <= 175.0:
            score *= 1.05
        if score > best_score:
            best_score = score
            best_bpm = bpm
        bpm += 1.0
    return round(best_bpm, 1)


def align_beat_grid(
    events: Sequence[NoteEvent],
    dur_s: float,
    bpm: float,
    beats: int,
    beat_type: int,
    n_measures: int,
    *,
    elastic: bool = True,
    elastic_stretch: float = 0.14,
    phase_offset_s: Optional[float] = None,
    bar_starts_s: Optional[Sequence[float]] = None,
) -> Tuple[float, List[float]]:
    """Estimate (phase_offset_s, bar_boundaries_s) aligning events to measure boundaries.

    Returns bar_boundaries_s of length n_measures + 1 (start of bar 1 .. end of last bar).
    """
    if bar_starts_s is not None and len(bar_starts_s) > 0:
        b_list = [float(x) for x in bar_starts_s]
        if len(b_list) == n_measures:
            b_list.append(dur_s)
        if len(b_list) != n_measures + 1:
            raise ValueError(
                f"bar_starts_s must have length {n_measures} or {n_measures + 1}, got {len(bar_starts_s)}"
            )
        return b_list[0], b_list

    nom_bar_dur = dur_s / max(1, n_measures)
    sub_beat = nom_bar_dur / max(1, beats * 2)  # 8th-note subdivision in this meter

    # Weighted onsets for alignment (ignore ultra-short ornaments)
    anchors: List[Tuple[float, float]] = [
        (ev.start_s, ev.peak * math.sqrt(max(ev.dur_s, 0.03)))
        for ev in events
        if ev.dur_s >= 0.04
    ]
    if not anchors:
        return 0.0, [m * nom_bar_dur for m in range(n_measures + 1)]

    # 1. Global phase offset search in [-0.18 * beat, +0.18 * beat] (clamped to +/- 65 ms
    #    so it fixes slight clip-start offsets without ever jumping onto an off-beat)
    beat_dur = nom_bar_dur / max(1, beats)
    if phase_offset_s is None:
        max_shift = min(0.18 * beat_dur, 0.065)
        best_delta = 0.0
        best_obj = -1e9
        steps = max(1, int(round((2.0 * max_shift) / 0.002)))
        for si in range(steps + 1):
            delta = -max_shift + (2.0 * max_shift) * (si / steps)
            obj = 0.0
            for t, w in anchors:
                pos = (t - delta) / sub_beat
                nearest = round(pos)
                err = abs(pos - nearest)
                # Prefer strong beats (quarter/downbeat) slightly over off-beat 8ths
                if nearest % (beats * 2) == 0:
                    mult = 1.45
                elif nearest % 2 == 0:
                    mult = 1.20
                else:
                    mult = 0.90
                obj += w * mult * math.exp(-((err / 0.22) ** 2))
            # Mild prior keeping delta near 0 when ties occur
            obj -= 0.12 * ((delta / max(beat_dur, 1e-6)) ** 2) * sum(w for _, w in anchors)
            if obj > best_obj:
                best_obj = obj
                best_delta = delta
        delta_t = best_delta
    else:
        delta_t = float(phase_offset_s)

    if not elastic or n_measures < 2:
        bounds = [delta_t + m * nom_bar_dur for m in range(n_measures + 1)]
        return delta_t, bounds

    # 2. Bar-level 1D DP allowing +/- elastic_stretch local bar duration warp
    grid_step = 0.010  # 10 ms candidate resolution
    max_dev = max(0.04, elastic_stretch * nom_bar_dur)

    def _bar_align_score(b0: float, b1: float) -> float:
        bd = b1 - b0
        if bd <= 0.1:
            return -1e9
        sb = bd / (beats * 2)
        sc = 0.0
        for t, w in anchors:
            if b0 - 0.5 * sb <= t < b1 - 0.5 * sb:
                pos = (t - b0) / sb
                nearest = round(pos)
                err = abs(pos - nearest)
                mult = 1.45 if (nearest % (beats * 2) == 0) else (1.15 if nearest % 2 == 0 else 0.90)
                sc += w * mult * math.exp(-((err / 0.20) ** 2))
        return sc

    total_w = sum(w for _, w in anchors) or 1.0
    reg_weight = 1.6 * (total_w / n_measures)

    # Candidate positions for each boundary m = 0..n_measures
    cands: List[List[float]] = []
    for m in range(n_measures + 1):
        nom = delta_t + m * nom_bar_dur
        if m == 0:
            cands.append([delta_t])
        elif m == n_measures:
            cands.append([max(dur_s, delta_t + n_measures * nom_bar_dur)])
        else:
            lo = max(0.05, nom - max_dev)
            hi = min(dur_s - 0.05, nom + max_dev)
            n_c = max(1, int(round((hi - lo) / grid_step)))
            cands.append([lo + (hi - lo) * (i / n_c) for i in range(n_c + 1)])

    dp_sc: List[List[float]] = [[0.0]]
    dp_prev: List[List[int]] = [[0]]
    min_bar = nom_bar_dur * (1.0 - elastic_stretch)
    max_bar = nom_bar_dur * (1.0 + elastic_stretch)

    for m in range(1, n_measures + 1):
        cur_sc: List[float] = []
        cur_pr: List[int] = []
        for b1 in cands[m]:
            best_v = -1e18
            best_pi = 0
            for pi, b0 in enumerate(cands[m - 1]):
                bd = b1 - b0
                if bd < min_bar or bd > max_bar:
                    continue
                stretch_err = (bd - nom_bar_dur) / nom_bar_dur
                sc = dp_sc[m - 1][pi] + _bar_align_score(b0, b1) - reg_weight * (stretch_err ** 2)
                if sc > best_v:
                    best_v = sc
                    best_pi = pi
            cur_sc.append(best_v)
            cur_pr.append(best_pi)
        dp_sc.append(cur_sc)
        dp_prev.append(cur_pr)

    # Backtrack best bar boundaries
    bounds = [0.0] * (n_measures + 1)
    idx = dp_sc[-1].index(max(dp_sc[-1]))
    for m in range(n_measures, -1, -1):
        bounds[m] = cands[m][idx]
        if m > 0:
            idx = dp_prev[m][idx]
    return delta_t, bounds


def _map_time_to_slot_float(t_s: float, bar_bounds: Sequence[float], slots_per_bar: int) -> float:
    """Piecewise-linearly map clip-relative time t_s onto continuous slot coordinates."""
    n_bars = len(bar_bounds) - 1
    if n_bars <= 0:
        return 0.0
    if t_s <= bar_bounds[0]:
        bd = max(bar_bounds[1] - bar_bounds[0], 1e-6)
        return ((t_s - bar_bounds[0]) / bd) * slots_per_bar
    for m in range(n_bars):
        b0, b1 = bar_bounds[m], bar_bounds[m + 1]
        if t_s <= b1 or m == n_bars - 1:
            bd = max(b1 - b0, 1e-6)
            return (m + (t_s - b0) / bd) * slots_per_bar
    return float(n_bars * slots_per_bar)


def quantize_to_draft(
    events: Sequence[NoteEvent],
    *,
    audio_file: str = "",
    start_s: float = 0.0,
    dur_s: float,
    bpm: float,
    key_fifths: int,
    beats: int,
    beat_type: int,
    n_measures: int,
    a4_hz: float = 440.0,
    midi_lo: int = 57,
    midi_hi: int = 76,
    profile: str = "default",
    params: Optional[DraftParams] = None,
    phase_offset_s: Optional[float] = None,
    bar_starts_s: Optional[Sequence[float]] = None,
    divisions: int = 8,
) -> ScoreDraft:
    """Quantize continuous NoteEvents onto a canonical fixed-grid ScoreDraft."""
    p = params if params is not None else resolve_params(profile)
    # bpm is always quarter-notes per minute (matching MusicXML <sound tempo>);
    # unit_beat_dur is the duration of one time-signature beat (e.g. eighth in 6/8).
    beat_dur = (60.0 / bpm) * (4.0 / beat_type)

    # Separate very short leading notes into grace decorations (unless middle of A-B-A mordent)
    grace_for: Dict[int, List[int]] = {}
    slide_for: Set[int] = set()
    main_events: List[NoteEvent] = []
    ev_list = list(events)
    i = 0
    while i < len(ev_list):
        ev = ev_list[i]
        if (
            ev.dur_s < min(0.068, 0.24 * beat_dur)
            and i + 1 < len(ev_list)
            and ev_list[i + 1].midi != ev.midi
            and (ev_list[i + 1].start_s - ev.end_s) < 0.05
            and ev_list[i + 1].dur_s >= 0.075
            and abs(ev_list[i + 1].midi - ev.midi) <= 4
        ):
            is_mordent_mid = (
                len(main_events) > 0
                and main_events[-1].midi == ev_list[i + 1].midi
                and (ev.start_s - main_events[-1].end_s) < 0.04
                and abs(ev.midi - main_events[-1].midi) <= 3
            )
            if not is_mordent_mid:
                grace_for.setdefault(len(main_events), []).append(ev.midi)
                i += 1
                continue
        cur_idx = len(main_events)
        if ev.grace_prefix:
            grace_for.setdefault(cur_idx, []).extend(ev.grace_prefix)
        if ev.slide_from is not None:
            grace_for.setdefault(cur_idx, []).append(ev.slide_from)
            slide_for.add(cur_idx)
        main_events.append(ev)
        i += 1

    slots_per_beat = (divisions * 4) // beat_type
    slots_per_bar = beats * slots_per_beat
    total_slots = n_measures * slots_per_bar

    _, bar_bounds = align_beat_grid(
        main_events, dur_s, bpm, beats, beat_type, n_measures,
        elastic=p.elastic_grid, elastic_stretch=p.elastic_stretch,
        phase_offset_s=phase_offset_s, bar_starts_s=bar_starts_s,
    )

    # Pass 1: Quantize all onsets first.
    # Snap normal notes (>= ornament_32nd_max_ms) onto the 16th-note grid (even slots)
    # so swung 8ths don't turn into tied 32nd-note jitter, while reserving 32nd slots
    # strictly for genuine fast ornaments (< ornament_32nd_max_ms).
    orn_32_max_s = min(p.ornament_32nd_max_ms / 1000.0, 0.28 * beat_dur)
    onsets_i0: List[int] = []
    for idx, ev in enumerate(main_events):
        sf = _map_time_to_slot_float(ev.start_s, bar_bounds, slots_per_bar)
        prev_was_orn = idx > 0 and main_events[idx - 1].dur_s < orn_32_max_s
        is_orn = ev.dur_s < orn_32_max_s or prev_was_orn
        if is_orn or divisions < 8:
            i0 = max(0, min(total_slots - 1, int(round(sf))))
        else:
            i0 = max(0, min(total_slots - 2, int(round(sf / 2.0)) * 2))
        if onsets_i0 and i0 <= onsets_i0[-1]:
            i0 = min(total_slots - 1, onsets_i0[-1] + 1)
        onsets_i0.append(i0)

    # Pass 2: Infer onset-first legato/staccato spans
    slots: List[Tuple[Optional[int], bool]] = [(None, False)] * total_slots
    decorations: Dict[int, Dict[str, Any]] = {}

    for idx, ev in enumerate(main_events):
        i0 = onsets_i0[idx]
        next_i0 = onsets_i0[idx + 1] if idx + 1 < len(main_events) else total_slots
        if next_i0 <= i0:
            # Extremely dense collision at clip tail: skip duplicate slot
            continue

        next_start_s = main_events[idx + 1].start_s if idx + 1 < len(main_events) else bar_bounds[-1]
        ioi_s = max(next_start_s - ev.start_s, 1e-4)
        gap_s = max(0.0, next_start_s - ev.end_s)
        gap_beats = gap_s / beat_dur
        duty = ev.dur_s / ioi_s

        # Decide between legato/staccato extension to next onset vs. explicit rest
        is_staccato = False
        if idx + 1 < len(main_events) and (gap_beats < p.staccato_gap_beats or gap_s < 0.45 * ioi_s):
            i1 = next_i0
            if duty < p.staccato_duty_thresh and (i1 - i0) >= 2:
                is_staccato = True
        else:
            ef = _map_time_to_slot_float(ev.end_s, bar_bounds, slots_per_bar)
            i1 = max(i0 + 1, min(next_i0, int(round(ef))))
            # Avoid leaving a tiny 1-slot (32nd) orphan rest before the next note
            if next_i0 - i1 == 1 and idx + 1 < len(main_events):
                i1 = next_i0

        slots[i0] = (ev.midi, True)
        for s in range(i0 + 1, i1):
            slots[s] = (ev.midi, False)

        dec: Dict[str, Any] = {}
        if idx in grace_for:
            dec["graces"] = list(grace_for[idx])
        if idx in slide_for:
            dec["slide"] = True
        if is_staccato:
            dec["staccato"] = True
        if dec:
            decorations[i0] = dec

    return ScoreDraft(
        draft_version=DRAFT_VERSION,
        audio_file=audio_file,
        start_s=start_s,
        dur_s=dur_s,
        bpm=bpm,
        time_sig=(beats, beat_type),
        key_fifths=key_fifths,
        n_measures=n_measures,
        a4_hz=a4_hz,
        midi_lo=midi_lo,
        midi_hi=midi_hi,
        profile=profile,
        params=p.to_dict(),
        bar_starts_s=bar_bounds,
        divisions=divisions,
        slots=slots,
        decorations=decorations,
    )


def draft_from_pcm(
    mono: Sequence[float],
    sr: int,
    *,
    audio_file: str = "",
    start_s: float = 0.0,
    dur_s: Optional[float] = None,
    bpm: Optional[float] = None,
    key_fifths: int = 0,
    beats: int = 2,
    beat_type: int = 4,
    n_measures: Optional[int] = None,
    a4_hz: float = 440.0,
    midi_lo: int = 57,
    midi_hi: int = 76,
    profile: str = "default",
    params: Optional[DraftParams] = None,
    phase_offset_s: Optional[float] = None,
    bar_starts_s: Optional[Sequence[float]] = None,
) -> ScoreDraft:
    """End-to-end helper: mono PCM -> extract_notes -> quantize_to_draft."""
    actual_dur = dur_s if dur_s is not None else len(mono) / float(sr)
    events = extract_notes(
        mono, sr, start_s, midi_lo, midi_hi,
        a4_hz=a4_hz, key_fifths=key_fifths, profile=profile, params=params,
    )
    resolved_bpm = bpm if bpm is not None else estimate_bpm(events)
    if n_measures is None:
        bar_dur = (60.0 / resolved_bpm) * beats * (4.0 / beat_type)
        n_measures = max(1, int(round(actual_dur / max(bar_dur, 0.1))))
    return quantize_to_draft(
        events,
        audio_file=audio_file,
        start_s=start_s,
        dur_s=actual_dur,
        bpm=resolved_bpm,
        key_fifths=key_fifths,
        beats=beats,
        beat_type=beat_type,
        n_measures=n_measures,
        a4_hz=a4_hz,
        midi_lo=midi_lo,
        midi_hi=midi_hi,
        profile=profile,
        params=params,
        phase_offset_s=phase_offset_s,
        bar_starts_s=bar_starts_s,
    )


# ---------------------------------------------------------------------------
# Ornament-span tagging & MusicXML 4.0 rendering (1-staff and 2-staff)
# ---------------------------------------------------------------------------

def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def tag_ornament_span(
    draft: ScoreDraft,
    *,
    ornament_id: str,
    measure: int,
    beat: float,
    dur_beats: float,
    kind: str = "mordent",
    label: str = "",
    base_pitch: Optional[str | int] = None,
    graces: Optional[Sequence[str | int]] = None,
    note: str = "",
) -> ScoreDraft:
    """Attach a validated OrnamentSpan (e.g. O1..On) to a copy of ScoreDraft."""
    if not ornament_id.strip():
        raise ValueError("ornament_id must be a non-empty string")
    if kind not in ORNAMENT_KINDS:
        raise ValueError(f"Unknown ornament kind '{kind}' (valid: {', '.join(ORNAMENT_KINDS)})")
    if not (1 <= measure <= draft.n_measures):
        raise ValueError(f"Measure {measure} out of range (1..{draft.n_measures})")

    spb = draft.slots_per_beat
    raw_in_bar = (float(beat) - 1.0) * spb
    slot_in_bar = int(round(raw_in_bar))
    if abs(raw_in_bar - slot_in_bar) > 1e-4 or not (0 <= slot_in_bar < draft.slots_per_bar):
        raise ValueError(f"Beat {beat} in measure {measure} does not align to 1/{spb}-beat grid")
    raw_len = float(dur_beats) * spb
    n_slots = int(round(raw_len))
    if abs(raw_len - n_slots) > 1e-4 or n_slots < 1:
        raise ValueError(f"dur_beats={dur_beats} does not align to 1/{spb}-beat grid")

    g0 = (measure - 1) * draft.slots_per_bar + slot_in_bar
    g1 = g0 + n_slots
    if g1 > draft.total_slots:
        raise ValueError(f"Ornament span [{g0}, {g1}) exceeds score length {draft.total_slots}")

    for existing in draft.ornaments:
        if max(existing.start_slot, g0) < min(existing.end_slot, g1):
            raise ValueError(
                f"Ornament '{ornament_id}' [{g0}, {g1}) overlaps existing ornament '{existing.id}' "
                f"[{existing.start_slot}, {existing.end_slot})"
            )

    def _to_midi(val: str | int) -> int:
        if isinstance(val, int) and not isinstance(val, bool):
            return val
        return name_to_midi(str(val))

    resolved_base = _to_midi(base_pitch) if base_pitch is not None else None
    if resolved_base is None:
        resolved_base = next((draft.slots[s][0] for s in range(g0, g1) if draft.slots[s][0] is not None), None)
    resolved_graces = [_to_midi(g) for g in (graces or [])]

    out = draft.copy()
    out.ornaments.append(
        OrnamentSpan(
            id=ornament_id.strip(),
            start_slot=g0,
            end_slot=g1,
            kind=kind,
            label=label.strip(),
            base_midi=resolved_base,
            graces=resolved_graces,
            note=note.strip(),
        )
    )
    out.ornaments.sort(key=lambda o: (o.start_slot, o.end_slot, o.id))
    return out


def auto_detect_ornament_spans(draft: ScoreDraft) -> List[OrnamentSpan]:
    """Heuristically detect rapid mordents, trills, turns, and grace sweeps as O1..On spans."""
    # Build contiguous note spans: (g0, g1, midi)
    note_spans: List[Tuple[int, int, int]] = []
    n = draft.total_slots
    i = 0
    while i < n:
        m, _ = draft.slots[i]
        if m is None:
            i += 1
            continue
        j = i + 1
        while j < n and draft.slots[j][0] == m and not draft.slots[j][1]:
            j += 1
        note_spans.append((i, j, m))
        i = j

    detected: List[OrnamentSpan] = []
    idx = 0
    oid = 1
    while idx < len(note_spans):
        g0, g1, m0 = note_spans[idx]
        bar0 = g0 // draft.slots_per_bar

        # 1. 5-note alternating double-mordent / short trill: A - B - A - B - A within one bar
        if idx + 4 < len(note_spans):
            s1, s2, s3, s4 = note_spans[idx + 1], note_spans[idx + 2], note_spans[idx + 3], note_spans[idx + 4]
            if (
                s1[0] == g1 and s2[0] == s1[1] and s3[0] == s2[1] and s4[0] == s3[1]
                and (s4[1] - 1) // draft.slots_per_bar == bar0
                and s2[2] == m0 and s4[2] == m0 and s1[2] == s3[2] and s1[2] != m0
                and abs(s1[2] - m0) <= 3
                and (g1 - g0) <= 2 and (s1[1] - s1[0]) <= 2 and (s2[1] - s2[0]) <= 2 and (s3[1] - s3[0]) <= 2
            ):
                detected.append(OrnamentSpan(
                    id=f"O{oid}", start_slot=g0, end_slot=s4[1], kind="trill", base_midi=m0,
                ))
                oid += 1
                idx += 5
                continue

        # 2. 3-note upper/lower mordent: A (<=2 slots) - B (<=2 slots) - A within one bar
        if idx + 2 < len(note_spans):
            s1, s2 = note_spans[idx + 1], note_spans[idx + 2]
            if (
                s1[0] == g1 and s2[0] == s1[1]
                and (s2[1] - 1) // draft.slots_per_bar == bar0
                and s2[2] == m0 and s1[2] != m0
                and 1 <= abs(s1[2] - m0) <= 4
                and (g1 - g0) <= 2 and (s1[1] - s1[0]) <= 2
            ):
                kind = "mordent" if s1[2] > m0 else "lower_mordent"
                detected.append(OrnamentSpan(
                    id=f"O{oid}", start_slot=g0, end_slot=s2[1], kind=kind, base_midi=m0,
                ))
                oid += 1
                idx += 3
                continue

        # 3. Grace-decorated onset (grace sweep or slide)
        dec = draft.decorations.get(g0, {})
        graces = dec.get("graces", [])
        if graces:
            kind = "slide" if dec.get("slide") else "grace_sweep"
            detected.append(OrnamentSpan(
                id=f"O{oid}", start_slot=g0, end_slot=g1, kind=kind,
                base_midi=m0, graces=[int(g) for g in graces],
            ))
            oid += 1

        idx += 1

    return detected


_DUR_MAP: Dict[int, Tuple[str, int]] = {
    1: ("32nd", 0),
    2: ("16th", 0),
    3: ("16th", 1),
    4: ("eighth", 0),
    6: ("eighth", 1),
    8: ("quarter", 0),
    12: ("quarter", 1),
    16: ("half", 0),
    24: ("half", 1),
    32: ("whole", 0),
}

_COMPACT_GLYPHS: Dict[str, str] = {
    "mordent": "<ornaments><inverted-mordent/></ornaments>",
    "lower_mordent": "<ornaments><mordent/></ornaments>",
    "trill": "<ornaments><trill-mark/></ornaments>",
    "turn": "<ornaments><turn/></ornaments>",
}


def _split_span(span: int) -> List[int]:
    out: List[int] = []
    rem = span
    for d in (32, 24, 16, 12, 8, 6, 4, 3, 2, 1):
        while rem >= d:
            out.append(d)
            rem -= d
    return out


def _render_part_measures(
    draft: ScoreDraft,
    *,
    ornament_spans: Sequence[OrnamentSpan] = (),
    compact: bool = False,
    include_tempo: bool = True,
    italic_labels: bool = False,
) -> List[str]:
    """Render all measures of a ScoreDraft as MusicXML measure contents.

    When compact=True, collapsible OrnamentSpans (mordent, lower_mordent, trill, turn,
    grace_sweep, slide) are rendered as structural notes with ornament glyphs + bold labels.
    """
    beats, beat_type = draft.time_sig
    slots_per_bar = draft.slots_per_bar
    beat_group = draft.divisions  # split ties cleanly on quarter-note beats

    # Build working slots/decorations for this staff + onset-indexed ornament labels/glyphs
    work_slots = list(draft.slots)
    work_decs: Dict[int, Dict[str, Any]] = {
        k: {dk: (list(dv) if isinstance(dv, list) else dv) for dk, dv in v.items()}
        for k, v in draft.decorations.items()
    }
    label_at: Dict[int, str] = {}
    glyph_at: Dict[int, str] = {}

    for orn in sorted(ornament_spans, key=lambda o: o.start_slot):
        if not (0 <= orn.start_slot < orn.end_slot <= draft.total_slots):
            continue
        lbl = orn.label or orn.id
        label_at[orn.start_slot] = lbl
        if not compact:
            continue

        if orn.kind in _COMPACT_GLYPHS:
            base_m = orn.base_midi
            if base_m is None:
                base_m = next(
                    (draft.slots[s][0] for s in range(orn.start_slot, orn.end_slot) if draft.slots[s][0] is not None),
                    None,
                )
            if base_m is not None:
                work_slots[orn.start_slot] = (base_m, True)
                for s in range(orn.start_slot + 1, orn.end_slot):
                    work_slots[s] = (base_m, False)
                    work_decs.pop(s, None)
                if orn.graces:
                    work_decs.setdefault(orn.start_slot, {})["graces"] = list(orn.graces)
                glyph_at[orn.start_slot] = _COMPACT_GLYPHS[orn.kind]
        elif orn.kind in ("grace_sweep", "slide"):
            base_m = orn.base_midi
            if base_m is None:
                base_m = next(
                    (draft.slots[s][0] for s in range(orn.start_slot, orn.end_slot) if draft.slots[s][0] is not None),
                    None,
                )
            if base_m is not None:
                work_slots[orn.start_slot] = (base_m, True)
                for s in range(orn.start_slot + 1, orn.end_slot):
                    work_slots[s] = (base_m, False)
                    work_decs.pop(s, None)
                dec = work_decs.setdefault(orn.start_slot, {})
                if orn.graces:
                    dec["graces"] = list(orn.graces)
                if orn.kind == "slide":
                    dec["slide"] = True

    measures: List[str] = []
    for m_idx in range(draft.n_measures):
        items: List[str] = []
        if m_idx == 0:
            items.append(
                f"<attributes><divisions>{draft.divisions}</divisions>"
                f"<key><fifths>{draft.key_fifths}</fifths></key>"
                f"<time><beats>{beats}</beats><beat-type>{beat_type}</beat-type></time>"
                "<clef><sign>G</sign><line>2</line></clef></attributes>"
            )
            if include_tempo:
                items.append(f'<direction placement="above"><sound tempo="{draft.bpm:.1f}"/></direction>')

        base = m_idx * slots_per_bar
        s_i = 0
        tie_open = False
        while s_i < slots_per_bar:
            gi = base + s_i
            cur_m, _ = work_slots[gi]
            max_step = min(beat_group - (s_i % beat_group), slots_per_bar - s_i)
            span = 1
            while (
                span < max_step
                and work_slots[gi + span][0] == cur_m
                and not work_slots[gi + span][1]
                and (gi + span) not in label_at
            ):
                span += 1
            continues = (
                cur_m is not None
                and (s_i + span) < slots_per_bar
                and work_slots[gi + span][0] == cur_m
                and not work_slots[gi + span][1]
            )
            if gi in label_at:
                style_attr = ' font-style="italic"' if italic_labels else ' font-weight="bold"'
                items.append(
                    f'<direction placement="above"><direction-type>'
                    f'<words{style_attr}>{_xml_escape(label_at[gi])}</words>'
                    f"</direction-type></direction>"
                )
            chunks = _split_span(span)
            dec = work_decs.get(gi, {})
            for c_idx, ch_d in enumerate(chunks):
                ntype, dots = _DUR_MAP[ch_d]
                dot_xml = "<dot/>" * dots
                if cur_m is None:
                    tie_open = False
                    items.append(
                        f"<note><rest/><duration>{ch_d}</duration><type>{ntype}</type>{dot_xml}</note>"
                    )
                else:
                    step, alter, octv = midi_to_spelled(cur_m, draft.key_fifths)
                    is_slide = bool(dec.get("slide"))
                    graces = dec.get("graces", []) if c_idx == 0 else []
                    # Use solid <slide> only across distinct staff positions; slur on same-line chromatic slides
                    use_slide_line = False
                    if graces:
                        for g_idx, gm in enumerate(graces):
                            gs, ga, goct = midi_to_spelled(int(gm), draft.key_fifths)
                            galt = f"<alter>{ga}</alter>" if ga else ""
                            g_nots: List[str] = []
                            if is_slide and g_idx == len(graces) - 1:
                                same_line = (gs == step and goct == octv)
                                if same_line:
                                    g_nots.append('<slur type="start" number="1"/>')
                                else:
                                    use_slide_line = True
                                    g_nots.append('<slide type="start" number="1" line-type="solid"/>')
                            g_not_xml = f"<notations>{''.join(g_nots)}</notations>" if g_nots else ""
                            items.append(
                                f'<note><grace slash="yes"/><pitch><step>{gs}</step>{galt}<octave>{goct}</octave></pitch>'
                                f"<type>eighth</type>{g_not_xml}</note>"
                            )

                    alt = f"<alter>{alter}</alter>" if alter else ""
                    is_start_tie = (c_idx < len(chunks) - 1) or continues
                    is_stop_tie = tie_open or (c_idx > 0)
                    ties = ""
                    nots: List[str] = []
                    if is_stop_tie:
                        ties += '<tie type="stop"/>'
                        nots.append('<tied type="stop"/>')
                    if is_start_tie:
                        ties += '<tie type="start"/>'
                        nots.append('<tied type="start"/>')
                    if c_idx == 0 and graces and is_slide:
                        if use_slide_line:
                            nots.append('<slide type="stop" number="1" line-type="solid"/>')
                        else:
                            nots.append('<slur type="stop" number="1"/>')
                    if c_idx == 0 and dec.get("staccato"):
                        nots.append("<articulations><staccato/></articulations>")
                    if c_idx == 0 and gi in glyph_at:
                        nots.append(glyph_at[gi])
                    not_xml = f"<notations>{''.join(nots)}</notations>" if nots else ""
                    items.append(
                        f"<note><pitch><step>{step}</step>{alt}<octave>{octv}</octave></pitch>"
                        f"<duration>{ch_d}</duration>{ties}<type>{ntype}</type>{dot_xml}{not_xml}</note>"
                    )
            tie_open = continues
            s_i += span
        measures.append("".join(items))
    return measures


def draft_to_musicxml(
    draft: ScoreDraft,
    *,
    instrument_name: str = "Accordion",
    midi_program: int = 22,
    page_width: int = 1260,
    scaling_mm: float = 8.2,
    two_staff: bool = False,
    auto_tag: bool = False,
    mute_compact: bool = True,
) -> str:
    """Render a ScoreDraft to clean MusicXML 4.0 (1-staff or 2-staff Compact + Written-Out)."""
    spans = list(draft.ornaments)
    if auto_tag and not spans:
        spans = auto_detect_ornament_spans(draft)

    inst_esc = _xml_escape(instrument_name)

    if not two_staff:
        measures = _render_part_measures(draft, ornament_spans=spans, compact=False, include_tempo=True)
        body = "".join(f'<measure number="{i + 1}">{m}</measure>' for i, m in enumerate(measures))
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<score-partwise version="4.0">\n'
            "  <defaults>\n"
            f"    <scaling><millimeters>{scaling_mm:.1f}</millimeters><tenths>40</tenths></scaling>\n"
            f"    <page-layout><page-height>420</page-height><page-width>{page_width}</page-width>"
            "<page-margins><left-margin>22</left-margin><right-margin>22</right-margin>"
            "<top-margin>12</top-margin><bottom-margin>12</bottom-margin></page-margins></page-layout>\n"
            "  </defaults>\n"
            f'  <part-list><score-part id="P1"><part-name></part-name>'
            f'<score-instrument id="P1-I1"><instrument-name>{inst_esc}</instrument-name></score-instrument>'
            f'<midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>{midi_program}</midi-program></midi-instrument>'
            f"</score-part></part-list>\n"
            f'  <part id="P1">{body}</part>\n'
            "</score-partwise>\n"
        )

    compact_measures = _render_part_measures(
        draft, ornament_spans=spans, compact=True, include_tempo=True, italic_labels=False,
    )
    written_measures = _render_part_measures(
        draft, ornament_spans=spans, compact=False, include_tempo=False, italic_labels=True,
    )
    compact_body = "".join(f'<measure number="{i + 1}">{m}</measure>' for i, m in enumerate(compact_measures))
    written_body = "".join(f'<measure number="{i + 1}">{m}</measure>' for i, m in enumerate(written_measures))
    compact_vol = "<volume>0</volume>" if mute_compact else "<volume>80</volume>"

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<score-partwise version="4.0">\n'
        "  <defaults>\n"
        f"    <scaling><millimeters>{scaling_mm:.1f}</millimeters><tenths>40</tenths></scaling>\n"
        f"    <page-layout><page-height>640</page-height><page-width>{page_width}</page-width>"
        "<page-margins><left-margin>22</left-margin><right-margin>22</right-margin>"
        "<top-margin>16</top-margin><bottom-margin>16</bottom-margin></page-margins></page-layout>\n"
        "  </defaults>\n"
        "  <part-list>\n"
        '    <part-group type="start" number="1"><group-symbol>bracket</group-symbol><group-barline>yes</group-barline></part-group>\n'
        '    <score-part id="P1"><part-name>Compact</part-name>'
        f'<score-instrument id="P1-I1"><instrument-name>{inst_esc}</instrument-name></score-instrument>'
        f'<midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>{midi_program}</midi-program>{compact_vol}</midi-instrument>'
        "</score-part>\n"
        '    <score-part id="P2"><part-name>Written-Out</part-name>'
        f'<score-instrument id="P2-I1"><instrument-name>{inst_esc}</instrument-name></score-instrument>'
        f'<midi-instrument id="P2-I1"><midi-channel>2</midi-channel><midi-program>{midi_program}</midi-program><volume>80</volume></midi-instrument>'
        "</score-part>\n"
        '    <part-group type="stop" number="1"/>\n'
        "  </part-list>\n"
        f'  <part id="P1">{compact_body}</part>\n'
        f'  <part id="P2">{written_body}</part>\n'
        "</score-partwise>\n"
    )


def draft_to_two_staff_musicxml(
    draft: ScoreDraft,
    *,
    instrument_name: str = "Accordion",
    midi_program: int = 22,
    page_width: int = 1260,
    scaling_mm: float = 8.2,
    auto_tag: bool = False,
    mute_compact: bool = True,
) -> str:
    """Convenience helper emitting the 2-staff Compact Symbols + Written-Out MusicXML 4.0 layout."""
    return draft_to_musicxml(
        draft,
        instrument_name=instrument_name,
        midi_program=midi_program,
        page_width=page_width,
        scaling_mm=scaling_mm,
        two_staff=True,
        auto_tag=auto_tag,
        mute_compact=mute_compact,
    )
