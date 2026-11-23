"""Audio loading (WAV or any ffmpeg-supported format) and slow-clip slicing."""

from __future__ import annotations

import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Iterable, List, Tuple


def _require_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg not found on PATH (required for non-WAV input, lofi filtering, and clip export).")
    return path


def load_mono_pcm(
    audio_path: str | Path,
    start_s: float = 0.0,
    dur_s: float | None = None,
    target_sr: int = 24000,
    lofi_filter: bool = False,
) -> Tuple[List[float], int]:
    """Load mono float samples [-1, 1] for a time window.

    Uses pure-Python wave reader for uncompressed 16-bit WAV when no lofi filter
    is requested and target_sr evenly divides the file sample rate; otherwise
    delegates decoding/filtering/resampling to ffmpeg via stdout pipe.
    """
    p = Path(audio_path)
    if not p.exists():
        raise FileNotFoundError(f"Audio file not found: {p}")
    if dur_s is not None and dur_s <= 0:
        raise ValueError("dur_s must be positive")
    if target_sr <= 0:
        raise ValueError("target_sr must be positive")

    if p.suffix.lower() == ".wav" and not lofi_filter:
        try:
            with wave.open(str(p), "rb") as wf:
                sr = wf.getframerate()
                ch = wf.getnchannels()
                sw = wf.getsampwidth()
                nframes = wf.getnframes()
                if sw == 2 and sr >= target_sr and sr % target_sr == 0:
                    ds = sr // target_sr
                    start_f = max(0, int(start_s * sr))
                    count_f = nframes - start_f if dur_s is None else min(nframes - start_f, int(dur_s * sr))
                    if count_f <= 0:
                        return [], target_sr
                    wf.setpos(start_f)
                    raw = wf.readframes(count_f)
                    samples = struct.unpack(f"<{count_f * ch}h", raw)
                    if ch == 1 and ds == 1:
                        mono = [s / 32768.0 for s in samples]
                    else:
                        # Boxcar-average across channels and decimation block to attenuate aliasing
                        step = ch * ds
                        limit = (len(samples) // step) * step
                        inv = 1.0 / (32768.0 * step)
                        mono = [sum(samples[i : i + step]) * inv for i in range(0, limit, step)]
                    return mono, target_sr
        except wave.Error:
            pass

    ffmpeg = _require_ffmpeg()
    cmd = [ffmpeg, "-v", "error"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.4f}"]
    if dur_s is not None:
        cmd += ["-t", f"{dur_s:.4f}"]
    cmd += ["-i", str(p)]
    if lofi_filter:
        # Remove turntable rumble/hum (<110 Hz) and excessive surface hiss (>4.8 kHz)
        cmd += ["-af", "highpass=f=110,lowpass=f=4800"]
    cmd += ["-ac", "1", "-ar", str(target_sr), "-f", "s16le", "-"]
    proc = subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
    raw = proc.stdout
    count = len(raw) // 2
    samples = struct.unpack(f"<{count}h", raw)
    return [s / 32768.0 for s in samples], target_sr


def _build_atempo_chain(speed: float) -> str:
    """Chain ffmpeg atempo filters safely for any speed > 0 (each stage in [0.5, 2.0])."""
    if speed <= 0:
        raise ValueError("speed must be positive")
    stages: List[str] = []
    rem = speed
    while rem < 0.5:
        stages.append("atempo=0.5")
        rem /= 0.5
    while rem > 2.0:
        stages.append("atempo=2.0")
        rem /= 2.0
    if abs(rem - 1.0) > 1e-4 or not stages:
        stages.append(f"atempo={rem:.4f}")
    return ",".join(stages)


CLIP_FORMATS = ("mp3", "wav")


def export_clips(
    audio_path: str | Path,
    out_prefix: str | Path,
    start_s: float,
    dur_s: float,
    speeds: Iterable[float] = (1.0, 0.5),
    lofi_filter: bool = False,
    bitrate: str = "128k",
    audio_format: str = "mp3",
) -> List[Path]:
    """Slice an exact time range and write pitch-preserved clips at one or more speeds.

    Places -ss and -t BEFORE -i so slowed clips preserve the full trimmed duration.
    """
    src = Path(audio_path)
    if not src.exists():
        raise FileNotFoundError(f"Audio file not found: {src}")
    if dur_s <= 0:
        raise ValueError("dur_s must be positive")
    fmt = audio_format.lower().lstrip(".")
    if fmt not in CLIP_FORMATS:
        raise ValueError(f"Unsupported audio_format '{audio_format}'. Choose from: {', '.join(CLIP_FORMATS)}")
    speed_list = list(speeds)
    if not speed_list:
        raise ValueError("speeds must contain at least one positive value")

    ffmpeg = _require_ffmpeg()
    prefix = Path(out_prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    for spd in speed_list:
        tag = "norm" if abs(spd - 1.0) < 1e-3 else f"x{int(round(spd * 100)):02d}"
        out_path = prefix.parent / f"{prefix.name}_{tag}.{fmt}"
        filters: List[str] = []
        if lofi_filter:
            filters.append("highpass=f=110,lowpass=f=4800")
        if abs(spd - 1.0) >= 1e-3:
            filters.append(_build_atempo_chain(spd))
        cmd = [
            ffmpeg, "-y", "-v", "error",
            "-ss", f"{start_s:.4f}",
            "-t", f"{dur_s:.4f}",
            "-i", str(src),
        ]
        if filters:
            cmd += ["-af", ",".join(filters)]
        cmd += ["-ac", "1", "-ar", "44100"]
        if fmt == "mp3":
            cmd += ["-b:a", bitrate]
        else:
            cmd += ["-c:a", "pcm_s16le"]
        cmd.append(str(out_path))
        subprocess.run(cmd, check=True)
        written.append(out_path)

    return written
