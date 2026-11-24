"""Build side-by-side reedroll vs. basic-pitch comparison videos and GIFs.

Each demo pairs a clean, openly licensed (CC0 / CC BY) solo folk recording with:
  - Top-left:     reedroll Goertzel piano roll (--mode hps --auto-tune)
  - Top-right:    Spotify basic-pitch (ONNX) direct audio-to-MIDI output
  - Bottom-left:  Verified MuseScore 4 notation transcribed using reedroll
  - Bottom-right: Raw basic-pitch MIDI quantized onto the same grid in MuseScore 4
  - 3-part audio: Original recording -> Verified notation -> basic-pitch direct MIDI

Run with uv (keeps reedroll itself zero-dependency):
    uv run --python 3.11 --with "basic-pitch[onnx]" --with onnxruntime \
        --with "setuptools<81" --with librosa --with pillow \
        python3 examples/build_demo.py --demo moravac --audio /path/to/moravac_ccby.mp3
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

warnings.filterwarnings("ignore")

import basic_pitch
from basic_pitch.inference import predict as bp_predict

from reedroll import (
    apply_patch,
    compute_pitch_roll,
    draft_from_pcm,
    draft_to_musicxml,
    estimate_tuning,
    load_mono_pcm,
    load_patch_file,
    midi_to_name,
    name_to_midi,
)

ONNX_MODEL_PATH = Path(basic_pitch.__file__).parent / "saved_models" / "icassp_2022" / "nmp.onnx"
_PC_SHARP = {
    0: ("C", 0), 1: ("C", 1), 2: ("D", 0), 3: ("D", 1), 4: ("E", 0), 5: ("F", 0),
    6: ("F", 1), 7: ("G", 0), 8: ("G", 1), 9: ("A", 0), 10: ("A", 1), 11: ("B", 0),
}
_PC_FLAT = {
    0: ("C", 0), 1: ("D", -1), 2: ("D", 0), 3: ("E", -1), 4: ("E", 0), 5: ("F", 0),
    6: ("G", -1), 7: ("G", 0), 8: ("A", -1), 9: ("A", 0), 10: ("B", -1), 11: ("B", 0),
}


@dataclass(frozen=True)
class OrnZone:
    t0: float
    t1: float
    left_label: str
    right_label: str = "MISSED"
    lane: str = "top"  # "top" or "bot"


@dataclass(frozen=True)
class DemoSpec:
    key: str
    title: str
    source_line: str
    source_url: str
    license_tag: str
    start_s: float
    dur_s: float
    bpm: float
    lo_note: str
    hi_note: str
    key_fifths: int
    beats: int
    beat_type: int
    n_measures: int
    orn_zones: Sequence[OrnZone]
    rr_subtitle: str
    bp_subtitle_suffix: str
    verified_xml: Callable[[float], str]
    tune_start_s: float = 5.0
    tune_dur_s: float = 25.0
    win_ms: float = 20.0
    hop_ms: float = 15.0
    mode: str = "hps"
    min_energy: float = 0.008
    rel_thresh: float = 0.48
    label_all_notes: bool = False
    range_tag: str = ""
    page_width: int = 1260
    preview_frac: float = 0.65
    filter_bp_hi: bool = True
    roll_sr: int = 12000
    instrument_name: str = "Accordion"
    midi_program: int = 22
    draft_profile: str = "accordion"


def _find_musescore() -> str:
    for candidate in (
        "/Applications/MuseScore 4.app/Contents/MacOS/mscore",
        "/Applications/MuseScore 3.app/Contents/MacOS/mscore",
        shutil.which("mscore"),
        shutil.which("musescore"),
    ):
        if candidate and Path(candidate).exists():
            return str(candidate)
    raise RuntimeError("MuseScore CLI ('mscore') not found.")


def _load_font(size: int, kind: str = "sans") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/System/Library/Fonts/SFNSMono.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
        if kind == "mono"
        else [
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/SFNS.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _n_xml(
    step: str,
    octv: int,
    dur: int,
    ntype: str,
    alter: int = 0,
    dots: int = 0,
    grace: bool = False,
    slur: str | None = None,
    staccato: bool = False,
    accidental: str | None = None,
    slide: str | None = None,
) -> str:
    g = '<grace slash="yes"/>' if grace else ""
    alt = f"<alter>{alter}</alter>" if alter else ""
    d = "" if grace else f"<duration>{dur}</duration>"
    dt = "<dot/>" * dots
    acc = f"<accidental>{accidental}</accidental>" if accidental else ""
    nots: List[str] = []
    if slur:
        nots.append(f'<slur type="{slur}" number="1"/>')
    if slide:
        nots.append(f'<slide type="{slide}" number="1" line-type="solid"/>')
    if staccato:
        nots.append("<articulations><staccato/></articulations>")
    not_xml = f"<notations>{''.join(nots)}</notations>" if nots else ""
    return f"<note>{g}<pitch><step>{step}</step>{alt}<octave>{octv}</octave></pitch>{d}<type>{ntype}</type>{dt}{acc}{not_xml}</note>"


def _r_xml(dur: int, ntype: str, dots: int = 0) -> str:
    dt = "<dot/>" * dots
    return f"<note><rest/><duration>{dur}</duration><type>{ntype}</type>{dt}</note>"


def _wrap_musicxml(
    measures: Sequence[str],
    page_width: int = 1260,
    instrument_name: str = "Accordion",
    midi_program: int = 22,
) -> str:
    body = "".join(f'<measure number="{i + 1}">{m}</measure>' for i, m in enumerate(measures))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<score-partwise version="4.0">\n'
        "  <defaults>\n"
        "    <scaling><millimeters>8.2</millimeters><tenths>40</tenths></scaling>\n"
        "    <page-layout>\n"
        "      <page-height>440</page-height>\n"
        f"      <page-width>{page_width}</page-width>\n"
        '      <page-margins type="both">\n'
        "        <left-margin>12</left-margin><right-margin>12</right-margin>\n"
        "        <top-margin>12</top-margin><bottom-margin>12</bottom-margin>\n"
        "      </page-margins>\n"
        "    </page-layout>\n"
        "  </defaults>\n"
        '  <part-list><score-part id="P1"><part-name></part-name>'
        f'<score-instrument id="P1-I1"><instrument-name>{instrument_name}</instrument-name></score-instrument>'
        f'<midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>{midi_program}</midi-program></midi-instrument>'
        "</score-part></part-list>\n"
        f'  <part id="P1">{body}</part>\n'
        "</score-partwise>\n"
    )


def verified_dalapolska_musicxml(bpm: float = 116.0) -> str:
    """Verified 3-measure C-major 3/4 polska phrase transcribed with reedroll (5.00-9.65s)."""
    m1 = (
        "<attributes><divisions>8</divisions><key><fifths>0</fifths></key>"
        "<time><beats>3</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
        f'<direction placement="above"><sound tempo="{bpm:.1f}"/></direction>'
        + _n_xml("G", 5, 4, "eighth")
        + _n_xml("E", 5, 4, "eighth")
        + _n_xml("D", 5, 2, "16th")
        + _n_xml("E", 5, 0, "eighth", grace=True, slur="start")
        + _n_xml("C", 5, 2, "16th", slur="stop")
        + _n_xml("B", 4, 4, "eighth")
        + _n_xml("G", 4, 8, "quarter")
    )
    m2 = (
        _n_xml("G", 4, 2, "16th")
        + _n_xml("C", 5, 0, "eighth", grace=True, slur="start")
        + _n_xml("G", 4, 2, "16th", slur="stop")
        + _n_xml("E", 4, 4, "eighth")
        + _n_xml("C", 5, 4, "eighth")
        + _n_xml("A", 4, 4, "eighth")
        + _n_xml("A", 4, 1, "32nd", slur="start")
        + _n_xml("B", 4, 1, "32nd")
        + _n_xml("A", 4, 2, "16th", slur="stop")
        + _n_xml("F", 4, 4, "eighth")
    )
    m3 = (
        _n_xml("D", 5, 8, "quarter")
        + _n_xml("B", 4, 2, "16th")
        + _n_xml("D", 5, 0, "eighth", grace=True, slur="start")
        + _n_xml("B", 4, 6, "eighth", dots=1, slur="stop")
        + _n_xml("G", 4, 8, "quarter")
    )
    return _wrap_musicxml([m1, m2, m3], page_width=1380)


def verified_moravac_musicxml(bpm: float = 121.2) -> str:
    """Verified 4-measure D-major 2/4 Serbian Moravac phrase transcribed with reedroll (22.48-26.44s)."""
    m1 = (
        "<attributes><divisions>8</divisions><key><fifths>2</fifths></key>"
        "<time><beats>2</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
        f'<direction placement="above"><sound tempo="{bpm:.1f}"/></direction>'
        + _n_xml("D", 5, 8, "quarter")
        + _n_xml("G", 5, 4, "eighth")
        + _n_xml("F", 5, 4, "eighth", alter=1)
    )
    m2 = (
        _n_xml("D", 5, 4, "eighth")
        + _n_xml("G", 5, 0, "eighth", grace=True, slur="start")
        + _n_xml("F", 5, 4, "eighth", alter=1, slur="stop", staccato=True)
        + _n_xml("E", 5, 1, "32nd", slur="start")
        + _n_xml("F", 5, 1, "32nd", alter=0, accidental="natural")
        + _n_xml("E", 5, 2, "16th", slur="stop")
        + _n_xml("E", 5, 2, "16th", staccato=True)
        + _r_xml(2, "16th")
    )
    m3 = (
        _n_xml("G", 5, 2, "16th")
        + _n_xml("F", 5, 1, "32nd", alter=1, slur="start")
        + _n_xml("E", 5, 1, "32nd", slur="stop")
        + _n_xml("F", 5, 4, "eighth", alter=1)
        + _n_xml("D", 5, 4, "eighth")
        + _n_xml("G", 5, 0, "eighth", grace=True, slur="start")
        + _n_xml("F", 5, 4, "eighth", alter=1, slur="stop", staccato=True)
    )
    m4 = (
        _n_xml("E", 5, 1, "32nd", slur="start")
        + _n_xml("F", 5, 1, "32nd", alter=0, accidental="natural")
        + _n_xml("E", 5, 4, "eighth", slur="stop")
        + _n_xml("D", 5, 2, "16th")
        + _n_xml("E", 5, 4, "eighth", staccato=True)
        + _r_xml(4, "eighth")
    )
    return _wrap_musicxml([m1, m2, m3, m4], page_width=1120)


def verified_mountain_road_musicxml(bpm: float = 200.8) -> str:
    """Verified 4-measure D-major 4/4 Irish fiddle reel phrase transcribed with reedroll (3.92-8.70s)."""
    m1 = (
        "<attributes><divisions>8</divisions><key><fifths>2</fifths></key>"
        "<time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
        f'<direction placement="above"><sound tempo="{bpm:.1f}"/></direction>'
        + _n_xml("F", 4, 0, "eighth", alter=0, grace=True, accidental="natural", slur="start")
        + _n_xml("F", 4, 4, "eighth", alter=1, accidental="sharp", slur="stop")
        + _n_xml("G", 4, 0, "eighth", alter=1, grace=True, accidental="sharp", slur="start", slide="start")
        + _n_xml("A", 4, 4, "eighth", slur="stop", slide="stop")
        + _n_xml("F", 4, 4, "eighth", alter=1)
        + _n_xml("F", 4, 0, "eighth", alter=1, grace=True, slur="start", slide="start")
        + _n_xml("G", 4, 4, "eighth", slur="stop", slide="stop")
        + _n_xml("F", 4, 4, "eighth", alter=1)
        + _n_xml("G", 4, 4, "eighth")
        + _n_xml("E", 4, 4, "eighth")
        + _n_xml("F", 4, 4, "eighth", alter=1)
    )
    m2 = (
        _n_xml("D", 4, 6, "eighth", dots=1)
        + _n_xml("E", 4, 2, "16th")
        + _n_xml("F", 4, 8, "quarter", alter=1)
        + _n_xml("A", 4, 4, "eighth")
        + _n_xml("F", 4, 6, "eighth", alter=1, dots=1)
        + _n_xml("B", 4, 0, "eighth", grace=True, slur="start")
        + _n_xml("F", 4, 6, "eighth", alter=1, dots=1, slur="stop")
    )
    m3 = (
        _n_xml("A", 4, 4, "eighth")
        + _n_xml("F", 4, 4, "eighth", alter=1)
        + _n_xml("D", 4, 0, "eighth", grace=True, slur="start")
        + _n_xml("F", 4, 4, "eighth", alter=1, slur="stop")
        + _n_xml("F", 4, 4, "eighth", alter=1)
        + _n_xml("A", 4, 4, "eighth")
        + _n_xml("F", 4, 4, "eighth", alter=1)
        + _n_xml("E", 4, 4, "eighth")
        + _n_xml("F", 4, 4, "eighth", alter=1)
    )
    m4 = (
        _n_xml("D", 4, 8, "quarter")
        + _n_xml("F", 4, 4, "eighth", alter=1)
        + _n_xml("D", 4, 4, "eighth")
        + _n_xml("A", 4, 8, "quarter")
        + _n_xml("B", 4, 4, "eighth")
        + _n_xml("A", 4, 4, "eighth")
    )
    return _wrap_musicxml([m1, m2, m3, m4], page_width=1360, instrument_name="Violin", midi_program=41)


def verified_rebetiko_musicxml(bpm: float = 127.6) -> str:
    """Verified 5-measure 2/4 Greek Rebetiko accordion phrase transcribed with reedroll (10.42-15.12s)."""
    m1 = (
        "<attributes><divisions>8</divisions><key><fifths>0</fifths></key>"
        "<time><beats>2</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
        f'<direction placement="above"><sound tempo="{bpm:.1f}"/></direction>'
        + _n_xml("G", 5, 6, "eighth", alter=1, dots=1, accidental="sharp", staccato=True)
        + _n_xml("A", 5, 2, "16th")
        + _n_xml("B", 5, 4, "eighth", staccato=True)
        + _n_xml("C", 6, 4, "eighth", staccato=True)
    )
    m2 = (
        _n_xml("D", 6, 4, "eighth", staccato=True)
        + _n_xml("C", 6, 0, "eighth", grace=True, slur="start")
        + _n_xml("D", 6, 4, "eighth", slur="stop", staccato=True)
        + _n_xml("B", 5, 4, "eighth", staccato=True)
        + _n_xml("A", 5, 4, "eighth", staccato=True)
    )
    m3 = (
        _n_xml("C", 6, 4, "eighth", staccato=True)
        + _n_xml("B", 5, 0, "eighth", grace=True, slur="start")
        + _n_xml("C", 6, 4, "eighth", slur="stop", staccato=True)
        + _n_xml("A", 5, 4, "eighth", staccato=True)
        + _n_xml("G", 5, 4, "eighth", alter=1, accidental="sharp", staccato=True)
    )
    m4 = (
        _n_xml("A", 5, 3, "16th", dots=1, slur="start")
        + _n_xml("G", 5, 1, "32nd", alter=1, accidental="sharp")
        + _n_xml("A", 5, 4, "eighth", slur="stop", staccato=True)
        + _n_xml("F", 5, 4, "eighth", staccato=True)
        + _n_xml("E", 5, 4, "eighth", staccato=True)
    )
    m5 = (
        _n_xml("D", 5, 8, "quarter", staccato=True)
        + _n_xml("C", 5, 8, "quarter", alter=1, accidental="sharp", staccato=True)
    )
    return _wrap_musicxml([m1, m2, m3, m4, m5], page_width=1260)


def verified_tatar_biyu_musicxml(bpm: float = 171.4) -> str:
    """Verified 4-measure Bb-major 2/4 Tatar dance phrase transcribed with reedroll (11.02-13.82s)."""
    m1 = (
        "<attributes><divisions>8</divisions><key><fifths>-2</fifths></key>"
        "<time><beats>2</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
        f'<direction placement="above"><sound tempo="{bpm:.1f}"/></direction>'
        + _n_xml("E", 5, 4, "eighth", alter=-1)
        + _n_xml("F", 5, 4, "eighth")
        + _n_xml("G", 5, 4, "eighth")
        + _n_xml("B", 5, 4, "eighth", alter=-1)
    )
    m2 = (
        _n_xml("F", 5, 1, "32nd", slur="start")
        + _n_xml("G", 5, 1, "32nd")
        + _n_xml("F", 5, 2, "16th", slur="stop")
        + _n_xml("E", 5, 4, "eighth", alter=-1)
        + _n_xml("F", 5, 4, "eighth")
        + _n_xml("G", 5, 4, "eighth")
    )
    m3 = (
        _n_xml("F", 5, 1, "32nd", slur="start")
        + _n_xml("G", 5, 1, "32nd")
        + _n_xml("F", 5, 2, "16th", slur="stop")
        + _n_xml("E", 5, 4, "eighth", alter=-1)
        + _n_xml("C", 5, 4, "eighth")
        + _n_xml("E", 5, 4, "eighth", alter=-1)
    )
    m4 = (
        _n_xml("G", 5, 4, "eighth")
        + _n_xml("F", 5, 4, "eighth")
        + _n_xml("F", 5, 4, "eighth", staccato=True)
        + _r_xml(4, "eighth")
    )
    return _wrap_musicxml([m1, m2, m3, m4], page_width=1140)


DEMOS: Dict[str, DemoSpec] = {
    "dalapolska": DemoSpec(
        key="dalapolska",
        title='reedroll vs. basic-pitch: "Dalapolska" solo accordion (CC0)',
        source_line="Swedish National Music Archive (96 kHz WAV, CC0)",
        source_url="https://commons.wikimedia.org/wiki/File:Dalapolska_-_SMV_-_SVA_BB_3559_08.wav",
        license_tag="CC0",
        start_s=5.00,
        dur_s=4.65,
        bpm=116.0,
        lo_note="C4",
        hi_note="G5",
        key_fifths=0,
        beats=3,
        beat_type=4,
        n_measures=3,
        orn_zones=[
            OrnZone(5.39, 5.95, "O1: D5-E5-C5-B4", "MISSED", "top"),
            OrnZone(7.72, 7.98, "O2: A4-B4-A4", "MISSED", "top"),
            OrnZone(8.83, 9.22, "O3: B4-D5-B4", "MISSED", "top"),
        ],
        rr_subtitle="MuseScore 4: grace cuts & 32nd mordent resolved via reedroll",
        bp_subtitle_suffix="notes | drops O1 (610 ms), C5, O2 mordent & O3 cut",
        verified_xml=verified_dalapolska_musicxml,
        win_ms=25.0,
        hop_ms=15.0,
        min_energy=0.005,
        rel_thresh=0.42,
        label_all_notes=False,
        page_width=1380,
        preview_frac=0.62,
        filter_bp_hi=False,
    ),
    "moravac": DemoSpec(
        key="moravac",
        title='reedroll vs. basic-pitch: Serbian "Moravac" harmonika (CC BY)',
        source_line="Stole1963 / YouTube (CC BY)",
        source_url="https://www.youtube.com/watch?v=dy1fAzwGRrQ",
        license_tag="CC BY",
        start_s=22.48,
        dur_s=3.96,
        bpm=121.2,
        lo_note="B4",
        hi_note="A5",
        key_fifths=2,
        beats=2,
        beat_type=4,
        n_measures=4,
        orn_zones=[
            OrnZone(23.92, 24.16, "O1: E5-F5-E5", "MISSED", "top"),
            OrnZone(24.70, 24.84, "O2: F#5-E5", "NO E5", "bot"),
            OrnZone(25.13, 25.33, "O3: G5-F#5", "MISSED", "top"),
            OrnZone(25.44, 25.60, "O4: E5-F5-E5", "NO F5", "bot"),
        ],
        rr_subtitle="MuseScore 4: F-natural semitone trilers & G5 snaps resolved",
        bp_subtitle_suffix="RH notes | drops O1 triler, O2 E5, O3 snap & O4 F5",
        verified_xml=verified_moravac_musicxml,
        win_ms=20.0,
        hop_ms=15.0,
        min_energy=0.014,
        rel_thresh=0.55,
        label_all_notes=True,
        range_tag=" (RH B4–A5)",
        page_width=1120,
        preview_frac=0.78,
        filter_bp_hi=True,
    ),
    "mountain_road": DemoSpec(
        key="mountain_road",
        title='reedroll vs. basic-pitch: Irish solo fiddle "The Mountain Road" (CC BY)',
        source_line="Tim Cornell / YouTube (CC BY)",
        source_url="https://www.youtube.com/watch?v=vFkFuFpyY4I",
        license_tag="CC BY",
        start_s=3.92,
        dur_s=4.78,
        bpm=200.8,
        lo_note="C#4",
        hi_note="C5",
        key_fifths=2,
        beats=4,
        beat_type=4,
        n_measures=4,
        orn_zones=[
            OrnZone(4.76, 4.92, "O1: G4", "NO G4", "top"),
            OrnZone(5.39, 5.52, "O2: E4", "NO E4", "bot"),
            OrnZone(6.11, 6.20, "O3: B4 cut", "MISSED", "top"),
            OrnZone(7.24, 7.39, "O4: E4", "NO E4", "bot"),
        ],
        rr_subtitle="MuseScore 4 (Violin): Bar 1 slides, reel cuts & passing notes",
        bp_subtitle_suffix="notes | drops O1 G4, O2 E4, O3 B4 cut & O4 E4",
        verified_xml=verified_mountain_road_musicxml,
        tune_start_s=2.0,
        tune_dur_s=20.0,
        win_ms=20.0,
        hop_ms=15.0,
        min_energy=0.015,
        rel_thresh=0.52,
        label_all_notes=True,
        page_width=1360,
        preview_frac=0.47,
        filter_bp_hi=True,
        roll_sr=24000,
        instrument_name="Violin",
        midi_program=41,
        draft_profile="fiddle",
    ),
    "rebetiko": DemoSpec(
        key="rebetiko",
        title='reedroll vs. basic-pitch: Greek Rebetiko solo accordion (CC BY)',
        source_line="Zacharias Vamvakousis / YouTube (CC BY)",
        source_url="https://www.youtube.com/watch?v=FjVZQhFi7lM",
        license_tag="CC BY",
        start_s=10.42,
        dur_s=4.70,
        bpm=127.6,
        lo_note="C5",
        hi_note="E6",
        key_fifths=0,
        beats=2,
        beat_type=4,
        n_measures=5,
        orn_zones=[
            OrnZone(10.76, 10.90, "O1: A5", "MISSED", "top"),
            OrnZone(11.57, 11.73, "O2: [C6]D6", "NO C6", "bot"),
            OrnZone(12.55, 12.68, "O3: [B5]C6", "NO B5", "top"),
            OrnZone(13.41, 13.54, "O4: A5-G#5", "NO G#5", "bot"),
        ],
        rr_subtitle="MuseScore 4: staccato breaks, [C6]D6, [B5]C6 & G#5 turn",
        bp_subtitle_suffix="RH notes | drops O1 A5, O2-O3 grace snaps & O4 G#5",
        verified_xml=verified_rebetiko_musicxml,
        tune_start_s=6.0,
        tune_dur_s=20.0,
        win_ms=20.0,
        hop_ms=15.0,
        min_energy=0.0025,
        rel_thresh=0.52,
        label_all_notes=False,
        range_tag=" (RH C5–E6)",
        page_width=1260,
        preview_frac=0.65,
        filter_bp_hi=True,
        roll_sr=24000,
    ),
    "tatar_biyu": DemoSpec(
        key="tatar_biyu",
        title='reedroll vs. basic-pitch: Tatar solo bayan dance (CC BY)',
        source_line="Tatar-Bashkir Garmun-Bayan / YouTube (CC BY)",
        source_url="https://www.youtube.com/watch?v=r5SRsA4kLnE",
        license_tag="CC BY",
        start_s=11.02,
        dur_s=2.80,
        bpm=171.4,
        lo_note="B4",
        hi_note="C6",
        key_fifths=-2,
        beats=2,
        beat_type=4,
        n_measures=4,
        orn_zones=[
            OrnZone(11.77, 12.08, "O1: F5-G5-F5-Eb5", "NO G5/Eb5", "top"),
            OrnZone(12.42, 12.64, "O2: F5-G5-F5", "SMEARED", "top"),
            OrnZone(12.66, 12.96, "O3: Eb5-C5", "F5 SMEAR", "bot"),
        ],
        rr_subtitle="MuseScore 4: twin F5-G5-F5 mordents & Eb5 cuts resolved",
        bp_subtitle_suffix="RH notes | drops O1 G5/Eb5 & smears O2-O3 over F5",
        verified_xml=verified_tatar_biyu_musicxml,
        tune_start_s=4.0,
        tune_dur_s=20.0,
        win_ms=16.0,
        hop_ms=10.0,
        min_energy=0.009,
        rel_thresh=0.48,
        label_all_notes=True,
        range_tag=" (RH B4–C6)",
        page_width=1140,
        preview_frac=0.55,
        filter_bp_hi=True,
        roll_sr=24000,
    ),
}


def basic_pitch_events_to_musicxml(
    bp_notes: List[Tuple[float, float, int]], spec: DemoSpec
) -> str:
    """Quantize raw basic-pitch notes directly onto the exact same meter grid (16th-note slots)."""
    slots_per_beat = 16 // spec.beat_type
    slots_per_bar = spec.beats * slots_per_beat
    total_slots = spec.n_measures * slots_per_bar
    slot_dur = spec.dur_s / total_slots
    slot_midi: List[int | None] = [None] * total_slots
    slot_onset: List[bool] = [False] * total_slots

    for s, e, m in sorted(bp_notes, key=lambda x: (x[0], -x[2])):
        i0 = max(0, min(total_slots - 1, int(round(s / slot_dur))))
        i1 = max(i0 + 1, min(total_slots, int(round(e / slot_dur))))
        slot_onset[i0] = True
        for i in range(i0, i1):
            if slot_midi[i] is None or m > slot_midi[i]:
                slot_midi[i] = m

    dur_map = {1: ("16th", False), 2: ("eighth", False), 3: ("eighth", True), 4: ("quarter", False)}
    beat_group = 4 if spec.beat_type == 4 else 6
    measures: List[str] = []
    for m_idx in range(spec.n_measures):
        items: List[str] = []
        if m_idx == 0:
            items.append(
                f"<attributes><divisions>4</divisions><key><fifths>{spec.key_fifths}</fifths></key>"
                f"<time><beats>{spec.beats}</beats><beat-type>{spec.beat_type}</beat-type></time>"
                "<clef><sign>G</sign><line>2</line></clef></attributes>"
                f'<direction placement="above"><sound tempo="{spec.bpm:.1f}"/></direction>'
            )
        base = m_idx * slots_per_bar
        s_i = 0
        tie_open = False
        while s_i < slots_per_bar:
            gi = base + s_i
            cur_m = slot_midi[gi]
            max_step = min(4, beat_group - (s_i % beat_group), slots_per_bar - s_i)
            span = 1
            while span < max_step and slot_midi[gi + span] == cur_m and not slot_onset[gi + span]:
                span += 1
            continues = (
                cur_m is not None
                and (s_i + span) < slots_per_bar
                and slot_midi[gi + span] == cur_m
                and not slot_onset[gi + span]
            )
            ntype, dotted = dur_map[span]
            dot_xml = "<dot/>" * int(dotted)
            if cur_m is None:
                tie_open = False
                items.append(f"<note><rest/><duration>{span}</duration><type>{ntype}</type>{dot_xml}</note>")
            else:
                pc_map = _PC_FLAT if spec.key_fifths < 0 else _PC_SHARP
                step, alter = pc_map[cur_m % 12]
                alt = f"<alter>{alter}</alter>" if alter else ""
                octv = cur_m // 12 - 1
                ties = ""
                nots: List[str] = []
                if tie_open:
                    ties += '<tie type="stop"/>'
                    nots.append('<tied type="stop"/>')
                if continues:
                    ties += '<tie type="start"/>'
                    nots.append('<tied type="start"/>')
                not_xml = f"<notations>{''.join(nots)}</notations>" if nots else ""
                items.append(
                    f"<note><pitch><step>{step}</step>{alt}<octave>{octv}</octave></pitch>"
                    f"<duration>{span}</duration>{ties}<type>{ntype}</type>{dot_xml}{not_xml}</note>"
                )
                tie_open = continues
            s_i += span
        measures.append("".join(items))
    return _wrap_musicxml(
        measures,
        page_width=spec.page_width,
        instrument_name=spec.instrument_name,
        midi_program=spec.midi_program,
    )


def engrave_and_synthesize(
    mscore: str, xml_text: str, tmp_dir: Path, name: str, tint_red: bool = False
) -> Tuple[Image.Image, Path]:
    xml_path = tmp_dir / f"{name}.musicxml"
    png_base = tmp_dir / f"{name}.png"
    wav_path = tmp_dir / f"{name}.wav"
    xml_path.write_text(xml_text, encoding="utf-8")
    subprocess.run(
        [mscore, "-r", "300", "-T", "12", "-o", str(png_base), str(xml_path)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        [mscore, "-o", str(wav_path), str(xml_path)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    img = Image.open(tmp_dir / f"{name}-1.png").convert("RGBA")
    if tint_red:
        arr = np.array(img)
        dark = (arr[:, :, 3] > 20) & (arr[:, :, 0] < 160)
        arr[dark, 0] = 155
        arr[dark, 1] = 28
        arr[dark, 2] = 28
        img = Image.fromarray(arr, mode="RGBA")
    paper = Image.new("RGBA", img.size, (250, 250, 249, 255))
    paper.alpha_composite(img)
    return paper.convert("RGB"), wav_path


def _fit_image(img: Image.Image, max_w: int, max_h: int) -> Image.Image:
    scale = min(max_w / img.width, max_h / img.height)
    return img.resize(
        (max(1, int(round(img.width * scale))), max(1, int(round(img.height * scale)))),
        Image.Resampling.LANCZOS,
    )


def render_demo(
    spec: DemoSpec,
    audio_path: Path,
    out_mp4: Path,
    out_gif: Path | None,
    preview_png: Path | None,
    fps: int = 25,
) -> None:
    mscore = _find_musescore()
    W, H = 1280, 720
    lo_midi = name_to_midi(spec.lo_note)
    hi_midi = name_to_midi(spec.hi_note)

    # 1. Run reedroll tune + roll
    tune_m, tune_sr = load_mono_pcm(
        audio_path, start_s=spec.tune_start_s, dur_s=spec.tune_dur_s, target_sr=12000
    )
    cents, a4_hz = estimate_tuning(tune_m, tune_sr)
    mono, sr = load_mono_pcm(
        audio_path, start_s=spec.start_s, dur_s=spec.dur_s, target_sr=spec.roll_sr
    )
    roll = compute_pitch_roll(
        mono,
        sr,
        start_s=spec.start_s,
        midi_lo=lo_midi,
        midi_hi=hi_midi,
        win_ms=spec.win_ms,
        hop_ms=spec.hop_ms,
        mode=spec.mode,
        a4_hz=a4_hz,
    )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        orig_clip_wav = tmp_dir / "orig_clip.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{spec.start_s:.4f}", "-t", f"{spec.dur_s:.4f}",
                "-i", str(audio_path),
                "-ac", "1", "-ar", "44100",
                str(orig_clip_wav),
            ],
            check=True,
        )

        # 2. Run Spotify basic-pitch ONNX directly on the exact same clip
        _, _, note_events = bp_predict(str(orig_clip_wav), model_or_model_path=ONNX_MODEL_PATH)
        bp_notes = [
            (float(s), float(e), int(m))
            for s, e, m, _, _ in note_events
            if int(m) >= lo_midi and (not spec.filter_bp_hi or int(m) <= hi_midi) and float(s) < spec.dur_s
        ]

        # 3. Engrave & synthesize both MuseScore 4 staves
        patch_path = Path(__file__).parent / "patches" / f"{spec.key}.patch.json"
        if patch_path.exists():
            draft_mono, draft_sr = load_mono_pcm(
                audio_path, start_s=spec.start_s, dur_s=spec.dur_s, target_sr=24000
            )
            auto_draft = draft_from_pcm(
                draft_mono, draft_sr,
                audio_file=audio_path.name,
                start_s=spec.start_s,
                dur_s=spec.dur_s,
                bpm=spec.bpm,
                key_fifths=spec.key_fifths,
                beats=spec.beats,
                beat_type=spec.beat_type,
                n_measures=spec.n_measures,
                a4_hz=a4_hz,
                midi_lo=lo_midi,
                midi_hi=hi_midi,
                profile=spec.draft_profile,
            )
            patched_draft, _ = apply_patch(auto_draft, load_patch_file(patch_path))
            rr_xml = draft_to_musicxml(
                patched_draft,
                instrument_name=spec.instrument_name,
                midi_program=spec.midi_program,
                page_width=spec.page_width,
            )
        else:
            rr_xml = spec.verified_xml(spec.bpm)
        bp_xml = basic_pitch_events_to_musicxml(bp_notes, spec)
        rr_score_img, rr_wav = engrave_and_synthesize(mscore, rr_xml, tmp_dir, "rr_score", tint_red=False)
        bp_score_img, bp_wav = engrave_and_synthesize(mscore, bp_xml, tmp_dir, "bp_score", tint_red=True)

        # Fonts & Palette
        f_title = _load_font(22, "sans")
        f_sub = _load_font(15, "sans")
        f_hdr = _load_font(16, "sans")
        f_st_sub = _load_font(13, "mono")
        f_mono_sm = _load_font(13, "mono")
        f_mono_xs = _load_font(12, "mono")

        BG = (15, 23, 42)
        PANEL_BG = (22, 33, 55)
        BORDER = (51, 65, 85)
        TEXT = (241, 245, 249)
        MUTED = (148, 163, 184)
        AMBER = (251, 191, 36)
        CORAL = (248, 113, 113)
        CYAN = (56, 189, 248)
        STAFF_BG = (250, 250, 249)
        INK = (15, 23, 42)

        pad = 20
        hdr_h = 68
        top_y = hdr_h + 8
        panel_h = 330
        panel_w = (W - pad * 3) // 2
        left_x = pad
        right_x = pad * 2 + panel_w
        staff_y = top_y + panel_h + 14
        staff_h = H - staff_y - 16

        base = Image.new("RGB", (W, H), BG)
        draw = ImageDraw.Draw(base)

        draw.text((pad, 12), spec.title, fill=TEXT, font=f_title)
        draw.text(
            (pad, 42),
            f"{spec.source_line}  |  Auto-tuned: {cents:+.0f}c (A4 = {a4_hz:.1f} Hz)  |  {spec.start_s:.1f}s–{spec.start_s + spec.dur_s:.1f}s{spec.range_tag}",
            fill=MUTED,
            font=f_sub,
        )

        for px, title, accent in (
            (left_x, f"reedroll  (--mode {spec.mode} --auto-tune, {spec.win_ms:.0f} ms / {spec.hop_ms:.0f} ms)", AMBER),
            (right_x, "Comparator: Spotify basic-pitch (ONNX direct audio-to-MIDI)", CORAL),
        ):
            draw.rounded_rectangle([px, top_y, px + panel_w, top_y + panel_h], radius=10, fill=PANEL_BG, outline=BORDER, width=1)
            draw.text((px + 14, top_y + 10), title, fill=accent, font=f_hdr)

        plot_top = top_y + 38
        plot_bot = top_y + panel_h - 28
        plot_h = plot_bot - plot_top
        n_notes = hi_midi - lo_midi + 1
        row_h = plot_h / n_notes

        def time_to_x(t: float, panel_x: int) -> float:
            x0 = panel_x + 44
            x1 = panel_x + panel_w - 14
            return x0 + ((t - spec.start_s) / spec.dur_s) * (x1 - x0)

        def midi_to_y(m: float) -> float:
            frac = (m - lo_midi) / max(1, (hi_midi - lo_midi))
            return plot_bot - row_h * 0.5 - frac * (plot_h - row_h)

        # Gridlines & axis labels
        for px in (left_x, right_x):
            x0 = px + 44
            x1 = px + panel_w - 14
            for m in range(lo_midi, hi_midi + 1):
                y_mid = midi_to_y(m)
                name = midi_to_name(m)
                is_sharp = "#" in name
                draw.line([(x0, y_mid), (x1, y_mid)], fill=(30, 41, 59) if is_sharp else (42, 56, 78), width=1)
                if spec.label_all_notes or not is_sharp:
                    col = (100, 116, 139) if is_sharp else MUTED
                    draw.text((px + 10, y_mid - 7), f"{name:>3s}", fill=col, font=f_mono_xs)
            first_sec = int(np.ceil(spec.start_s))
            last_sec = int(np.floor(spec.start_s + spec.dur_s))
            for t_mark in range(first_sec, last_sec + 1):
                tx = time_to_x(float(t_mark), px)
                draw.line([(tx, plot_top), (tx, plot_bot)], fill=(35, 48, 68), width=1)
                draw.text((tx - 12, plot_bot + 6), f"{t_mark}s", fill=MUTED, font=f_mono_xs)

        # Highlight ornament zones lightly on both top panels
        base_rgba = base.convert("RGBA")
        z_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        zd = ImageDraw.Draw(z_ov)
        for z in spec.orn_zones:
            zd.rectangle([time_to_x(z.t0, left_x), plot_top, time_to_x(z.t1, left_x), plot_bot], fill=(251, 191, 36, 28))
            zd.rectangle([time_to_x(z.t0, right_x), plot_top, time_to_x(z.t1, right_x), plot_bot], fill=(239, 68, 68, 38))
        base_rgba.alpha_composite(z_ov)
        base = base_rgba.convert("RGB")
        draw = ImageDraw.Draw(base)

        # Left panel: reedroll heatmap
        hop_s = roll.times[1] - roll.times[0] if len(roll.times) > 1 else spec.hop_ms / 1000.0
        for t, vals in zip(roll.times, roll.energies):
            mx = max(vals) if vals else 0.0
            if mx < spec.min_energy:
                continue
            x0 = time_to_x(t, left_x)
            x1 = max(x0 + 2, time_to_x(t + hop_s, left_x) - 1)
            for m, v in zip(roll.notes, vals):
                r = v / mx
                if r < spec.rel_thresh:
                    continue
                y_mid = midi_to_y(m)
                col = AMBER if r >= 0.80 else ((217, 119, 6) if r >= 0.64 else (120, 82, 35))
                draw.rectangle([x0, y_mid - row_h * 0.38, x1, y_mid + row_h * 0.38], fill=col)

        # Right panel: basic-pitch MIDI note bars
        for s, e, m in bp_notes:
            if not (lo_midi <= m <= hi_midi):
                continue
            x0 = time_to_x(spec.start_s + s, right_x)
            x1 = max(x0 + 3, time_to_x(spec.start_s + min(spec.dur_s, e), right_x))
            y_mid = midi_to_y(m)
            draw.rounded_rectangle([x0, y_mid - row_h * 0.36, x1, y_mid + row_h * 0.36], radius=3, fill=CORAL)

        # Callout labels with dark backing badges
        base_rgba = base.convert("RGBA")
        lbl_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lbl_ov)
        for z in spec.orn_zones:
            ly = plot_top + 4 if z.lane == "top" else plot_bot - 19
            for px_panel, lbl, fg_col in ((left_x, z.left_label, AMBER), (right_x, z.right_label, (254, 202, 202))):
                tx = time_to_x(z.t0, px_panel) - 2
                bbox = ld.textbbox((tx, ly), lbl, font=f_mono_xs)
                ld.rounded_rectangle(
                    [bbox[0] - 4, bbox[1] - 2, bbox[2] + 4, bbox[3] + 2],
                    radius=4,
                    fill=(15, 23, 42, 215),
                )
                ld.text((tx, ly), lbl, fill=fg_col, font=f_mono_xs)
        base_rgba.alpha_composite(lbl_ov)
        base = base_rgba.convert("RGB")
        draw = ImageDraw.Draw(base)

        # Bottom 2 MuseScore 4 panels
        score_bounds: List[Tuple[int, int, int, int]] = []
        for px, st_title, st_sub, title_col, score_img in (
            (left_x, "Verified notation (transcribed using reedroll)", spec.rr_subtitle, INK, rr_score_img),
            (
                right_x,
                "basic-pitch direct auto-transcription (MuseScore 4)",
                f"{len(bp_notes)} {spec.bp_subtitle_suffix}",
                (153, 27, 27),
                bp_score_img,
            ),
        ):
            draw.rounded_rectangle([px, staff_y, px + panel_w, staff_y + staff_h], radius=10, fill=STAFF_BG, outline=BORDER, width=1)
            draw.text((px + 14, staff_y + 10), st_title, fill=title_col, font=f_hdr)
            draw.text((px + 14, staff_y + 32), st_sub, fill=(100, 116, 139), font=f_st_sub)
            avail_w = panel_w - 28
            avail_h = staff_h - 62
            fitted = _fit_image(score_img, avail_w, avail_h)
            sx = px + (panel_w - fitted.width) // 2
            sy = staff_y + 54 + (avail_h - fitted.height) // 2
            base.paste(fitted, (sx, sy))
            score_bounds.append((sx + int(fitted.width * 0.08), sx + fitted.width - 8, sy, sy + fitted.height))

        # Build 3-part loudness-normalized audio track
        gap_s = 0.40
        p1_wav = tmp_dir / "p1_orig.wav"
        p2_wav = tmp_dir / "p2_rr.wav"
        p3_wav = tmp_dir / "p3_bp.wav"
        gap_wav = tmp_dir / "gap.wav"
        full_wav = tmp_dir / "full.wav"

        for src_w, dst_w in ((orig_clip_wav, p1_wav), (rr_wav, p2_wav), (bp_wav, p3_wav)):
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-i", str(src_w),
                    "-t", f"{spec.dur_s:.4f}",
                    "-af", f"apad=whole_dur={spec.dur_s:.4f},loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=out:st={spec.dur_s - 0.08:.3f}:d=0.08",
                    "-ac", "1", "-ar", "44100",
                    str(dst_w),
                ],
                check=True,
            )
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={gap_s:.4f}", str(gap_wav)],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(p1_wav), "-i", str(gap_wav), "-i", str(p2_wav), "-i", str(gap_wav), "-i", str(p3_wav),
                "-filter_complex", "[0:a][1:a][2:a][3:a][4:a]concat=n=5:v=0:a=1[out]",
                "-map", "[out]", str(full_wav),
            ],
            check=True,
        )

        # Render 3-part synchronized HD MP4
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        n_seg = int(round(spec.dur_s * fps))
        n_gap = int(round(gap_s * fps))
        ff_cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-i", str(full_wav),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            str(out_mp4),
        ]
        proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        segments = [
            ("orig", f"AUDIO 1/3: Original {spec.license_tag} Recording", CYAN, (12, 74, 110)),
            ("rr", "AUDIO 2/3: Verified Notation (reedroll)", AMBER, (120, 53, 15)),
            ("bp", "AUDIO 3/3: basic-pitch Direct MIDI", CORAL, (127, 29, 29)),
        ]

        def render_frame(
            seg_key: str,
            banner_txt: str,
            banner_fg: Tuple[int, int, int],
            banner_bg: Tuple[int, int, int],
            frac: float | None,
        ) -> Image.Image:
            frame = base.copy().convert("RGBA")
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)

            if seg_key == "rr":
                od.rectangle([right_x, top_y, right_x + panel_w, staff_y + staff_h], fill=(15, 23, 42, 135))
                od.rounded_rectangle([left_x, top_y, left_x + panel_w, top_y + panel_h], radius=10, outline=(251, 191, 36, 220), width=3)
                od.rounded_rectangle([left_x, staff_y, left_x + panel_w, staff_y + staff_h], radius=10, outline=(251, 191, 36, 220), width=3)
            elif seg_key == "bp":
                od.rectangle([left_x, top_y, left_x + panel_w, staff_y + staff_h], fill=(15, 23, 42, 135))
                od.rounded_rectangle([right_x, top_y, right_x + panel_w, top_y + panel_h], radius=10, outline=(248, 113, 113, 220), width=3)
                od.rounded_rectangle([right_x, staff_y, right_x + panel_w, staff_y + staff_h], radius=10, outline=(248, 113, 113, 220), width=3)

            if frac is not None:
                if seg_key in ("orig", "rr"):
                    bx0, bx1, by0, by1 = score_bounds[0]
                    px_c = bx0 + frac * (bx1 - bx0)
                    od.rectangle([px_c - 9, by0 - 4, px_c + 9, by1 + 4], fill=(251, 191, 36, 58))
                    od.line([(px_c, by0 - 6), (px_c, by1 + 6)], fill=(234, 88, 12, 235), width=2)
                if seg_key in ("orig", "bp"):
                    bx0, bx1, by0, by1 = score_bounds[1]
                    px_c = bx0 + frac * (bx1 - bx0)
                    od.rectangle([px_c - 9, by0 - 4, px_c + 9, by1 + 4], fill=(248, 113, 113, 52))
                    od.line([(px_c, by0 - 6), (px_c, by1 + 6)], fill=(220, 38, 38, 235), width=2)

            frame.alpha_composite(ov)
            rgb = frame.convert("RGB")
            d = ImageDraw.Draw(rgb)

            bw = 345
            bx = W - pad - bw
            d.rounded_rectangle([bx, 12, bx + bw, 44], radius=7, fill=banner_bg, outline=banner_fg, width=2)
            d.text((bx + 12, 20), banner_txt, fill=banner_fg, font=f_mono_sm)

            if frac is not None:
                t_cur = spec.start_s + frac * spec.dur_s
                if seg_key in ("orig", "rr"):
                    lx = time_to_x(t_cur, left_x)
                    d.line([(lx, plot_top), (lx, plot_bot)], fill=CYAN, width=2)
                if seg_key in ("orig", "bp"):
                    rx = time_to_x(t_cur, right_x)
                    d.line([(rx, plot_top), (rx, plot_bot)], fill=CYAN, width=2)
            return rgb

        for s_idx, (seg_key, banner_txt, banner_fg, banner_bg) in enumerate(segments):
            for fi in range(n_seg):
                frac = fi / n_seg
                rgb = render_frame(seg_key, banner_txt, banner_fg, banner_bg, frac)
                if preview_png is not None and seg_key == "orig" and fi == int(n_seg * spec.preview_frac):
                    preview_png.parent.mkdir(parents=True, exist_ok=True)
                    rgb.save(preview_png)
                proc.stdin.write(rgb.tobytes())
            if s_idx < len(segments) - 1:
                nxt = segments[s_idx + 1]
                gap_b = render_frame(nxt[0], nxt[1], nxt[2], nxt[3], None).tobytes()
                for _ in range(n_gap):
                    proc.stdin.write(gap_b)

        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg video encoding failed")

    if out_gif is not None:
        out_gif.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-t", f"{spec.dur_s:.4f}",
                "-i", str(out_mp4),
                "-vf", "fps=12,scale=960:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer:bayer_scale=3",
                "-loop", "0",
                str(out_gif),
            ],
            check=True,
        )


def main() -> None:
    p = argparse.ArgumentParser(description="Build reedroll vs. basic-pitch comparison demos.")
    p.add_argument("--demo", choices=sorted(DEMOS), help="Demo preset to render.")
    p.add_argument("--audio", help="Path to local source audio file for the selected demo.")
    p.add_argument("--out-mp4", default=None, help="Output MP4 path (default: docs/demo_<key>.mp4).")
    p.add_argument("--out-gif", default=None, help="Output GIF path (default: docs/demo_<key>.gif; pass '' to skip).")
    p.add_argument("--preview-png", default=None, help="Optional single-frame PNG path for inspection.")
    p.add_argument("--fps", type=int, default=25)
    p.add_argument("--list", action="store_true", help="List available demo presets and source URLs.")
    args = p.parse_args()

    if args.list:
        for spec in DEMOS.values():
            print(f"{spec.key:12s} [{spec.license_tag:5s}] {spec.source_url}")
        return

    if not args.demo or not args.audio:
        p.error("--demo and --audio are required (or pass --list)")

    spec = DEMOS[args.demo]
    out_mp4 = Path(args.out_mp4 or f"docs/demo_{spec.key}.mp4")
    out_gif = None if args.out_gif == "" else Path(args.out_gif or f"docs/demo_{spec.key}.gif")
    preview = Path(args.preview_png) if args.preview_png else None
    render_demo(spec, Path(args.audio), out_mp4, out_gif, preview, fps=args.fps)
    print(f"Wrote {out_mp4}" + (f" and {out_gif}" if out_gif else ""))


if __name__ == "__main__":
    main()
