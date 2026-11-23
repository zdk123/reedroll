"""reedroll: Goertzel piano-roll & slow-clip toolkit for accordion ornamentation."""

from .analysis import (
    MODES,
    PitchRoll,
    compute_pitch_roll,
    estimate_tuning,
    format_ascii_roll,
    format_numeric_table,
    midi_to_hz,
    midi_to_name,
    name_to_midi,
)
from .audio import CLIP_FORMATS, export_clips, load_mono_pcm

__version__ = "0.1.0"

__all__ = [
    "CLIP_FORMATS",
    "MODES",
    "PitchRoll",
    "__version__",
    "compute_pitch_roll",
    "estimate_tuning",
    "export_clips",
    "format_ascii_roll",
    "format_numeric_table",
    "load_mono_pcm",
    "midi_to_hz",
    "midi_to_name",
    "name_to_midi",
]
