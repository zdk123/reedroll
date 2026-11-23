"""Render a compact reedroll + MuseScore 4 visual/audio review MP4 for fast transcription auditing.

Layout (1280x720):
  - Top panel:    reedroll Goertzel pitch roll (--mode hps) with moving playhead
  - Bottom panel: MuseScore 4 engraved notation (draft or patched) with moving amber bar
  - 2-part audio: AUDIO 1/2 Original Recording -> AUDIO 2/2 Transcription (MuseScore 4)

Run with uv (keeps reedroll itself zero-dependency):
    PYTHONPATH=src uv run --no-project --offline --python 3.11 --with pillow \
        python3 tools/render_review.py --audio clip.mp3 --draft draft.json --out review.mp4
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFont

from reedroll import (
    ScoreDraft,
    compute_pitch_roll,
    draft_to_musicxml,
    load_mono_pcm,
    midi_to_spelled_name,
)


def _find_musescore() -> str:
    for c in (
        "/Applications/MuseScore 4.app/Contents/MacOS/mscore",
        "/Applications/MuseScore 3.app/Contents/MacOS/mscore",
        shutil.which("mscore"),
        shutil.which("musescore"),
    ):
        if c and Path(c).exists():
            return str(c)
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


def _engrave_and_synthesize(mscore: str, xml_str: str, tmp_dir: Path) -> Tuple[Image.Image, Path]:
    xml_p = tmp_dir / "score.musicxml"
    png_base = tmp_dir / "score.png"
    wav_p = tmp_dir / "score.wav"
    xml_p.write_text(xml_str, encoding="utf-8")
    subprocess.run([mscore, "-r", "240", "-T", "8", "-o", str(png_base), str(xml_p)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([mscore, "-o", str(wav_p), str(xml_p)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    png_p = sorted(tmp_dir.glob("score*.png"))[0]
    im = Image.open(png_p).convert("RGBA")
    bg = Image.new("RGBA", im.size, (250, 250, 249, 255))
    bg.alpha_composite(im)
    rgb = bg.convert("RGB")
    # Tight crop around non-background ink
    px = rgb.load()
    w, h = rgb.size
    x0, y0, x1, y1 = w, h, 0, 0
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if r < 235 or g < 235 or b < 235:
                if x < x0:
                    x0 = x
                if x > x1:
                    x1 = x
                if y < y0:
                    y0 = y
                if y > y1:
                    y1 = y
    if x1 <= x0:
        return rgb, wav_p
    pad = 18
    cropped = rgb.crop((max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)))
    return cropped, wav_p


def render_review_video(
    audio_path: Path,
    draft: ScoreDraft,
    out_mp4: Path,
    *,
    title: str = "",
    subtitle: str = "",
    instrument_name: str = "Accordion",
    midi_program: int = 22,
    fps: int = 24,
) -> None:
    mscore = _find_musescore()
    W, H = 1280, 720
    BG = (15, 23, 42)
    PANEL_BG = (22, 33, 55)
    BORDER = (51, 65, 85)
    TEXT = (241, 245, 249)
    MUTED = (148, 163, 184)
    AMBER = (251, 191, 36)
    CYAN = (56, 189, 248)
    STAFF_BG = (250, 250, 249)

    f_title = _load_font(22, "sans")
    f_sub = _load_font(14, "sans")
    f_mono = _load_font(13, "mono")
    f_mono_xs = _load_font(11, "mono")

    # 1. Compute HPS pitch roll across the draft's exact range & tuning
    mono, sr = load_mono_pcm(audio_path, start_s=draft.start_s, dur_s=draft.dur_s, target_sr=24000)
    roll = compute_pitch_roll(
        mono, sr, start_s=draft.start_s,
        midi_lo=draft.midi_lo, midi_hi=draft.midi_hi,
        win_ms=20.0, hop_ms=12.0, mode="hps", a4_hz=draft.a4_hz,
    )

    # Scale page width generously for dense 4/4 or 6/8 excerpts so MuseScore never wraps onto 2 systems
    pw = 2200 if draft.total_slots >= 96 else 1600
    smm = 6.2 if draft.total_slots >= 96 else 7.4
    xml_str = draft_to_musicxml(
        draft, instrument_name=instrument_name, midi_program=midi_program,
        page_width=pw, scaling_mm=smm,
    )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        orig_wav = tmp_dir / "orig.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-ss", f"{draft.start_s:.4f}", "-t", f"{draft.dur_s:.4f}",
                "-i", str(audio_path), "-ac", "1", "-ar", "44100", str(orig_wav),
            ],
            check=True,
        )
        score_img, synth_wav = _engrave_and_synthesize(mscore, xml_str, tmp_dir)

        # Layout
        pad = 18
        hdr_h = 60
        top_y = hdr_h + 6
        panel_w = W - 2 * pad
        roll_h = 340
        staff_y = top_y + roll_h + 12
        staff_h = H - staff_y - 14

        base = Image.new("RGB", (W, H), BG)
        draw = ImageDraw.Draw(base)

        ttl = title or f"{draft.audio_file} ({draft.start_s:.2f}-{draft.start_s + draft.dur_s:.2f}s)"
        sub = subtitle or (
            f"{draft.time_sig[0]}/{draft.time_sig[1]} | {draft.bpm:.1f} BPM | "
            f"key_fifths={draft.key_fifths:+d} | A4={draft.a4_hz:.1f}Hz | "
            f"range={midi_to_spelled_name(draft.midi_lo, draft.key_fifths)}-{midi_to_spelled_name(draft.midi_hi, draft.key_fifths)} | "
            f"profile={draft.profile}"
        )
        draw.text((pad, 10), ttl, fill=TEXT, font=f_title)
        draw.text((pad, 38), sub, fill=MUTED, font=f_sub)

        # Top panel: reedroll pitch roll
        draw.rounded_rectangle([pad, top_y, pad + panel_w, top_y + roll_h], radius=10, fill=PANEL_BG, outline=BORDER, width=2)
        plot_l = pad + 56
        plot_r = pad + panel_w - 18
        plot_t = top_y + 24
        plot_b = top_y + roll_h - 24
        plot_w = plot_r - plot_l
        plot_h = plot_b - plot_t

        notes = roll.notes
        n_rows = max(1, len(notes))
        row_h = plot_h / n_rows
        for idx, m in enumerate(notes):
            y_mid = plot_b - (idx + 0.5) * row_h
            y0 = plot_b - (idx + 1) * row_h
            y1 = plot_b - idx * row_h
            is_black = (m % 12) in (1, 3, 6, 8, 10)
            if is_black:
                draw.rectangle([plot_l, y0, plot_r, y1], fill=(17, 26, 44))
            draw.line([(plot_l, y0), (plot_r, y0)], fill=(30, 41, 59), width=1)
            lbl = midi_to_spelled_name(m, draft.key_fifths)
            draw.text((pad + 10, y_mid - 6), lbl, fill=MUTED if is_black else TEXT, font=f_mono_xs)

        # Bar lines on pitch roll
        for bi, bt_rel in enumerate(draft.bar_starts_s):
            if 0.0 <= bt_rel <= draft.dur_s:
                bx = plot_l + (bt_rel / max(draft.dur_s, 1e-6)) * plot_w
                draw.line([(bx, plot_t), (bx, plot_b)], fill=(71, 85, 105), width=1)
                if bi < draft.n_measures:
                    draw.text((bx + 4, top_y + 6), f"m{bi + 1}", fill=AMBER, font=f_mono_xs)

        # Draw Goertzel heatmap cells
        t_start = draft.start_s
        t_dur = max(draft.dur_s, 1e-6)
        hop_s = (roll.times[1] - roll.times[0]) if len(roll.times) >= 2 else 0.012
        cell_w = max(2.0, (hop_s / t_dur) * plot_w)
        all_peaks = [max(row) for row in roll.energies if row]
        global_pk = max(all_peaks) if all_peaks else 1.0
        min_e = max(0.004, 0.08 * global_pk)

        for t, row in zip(roll.times, roll.energies):
            mx = max(row) if row else 0.0
            if mx < min_e:
                continue
            rel_t = t - t_start
            if rel_t < 0 or rel_t > t_dur:
                continue
            x0 = plot_l + (rel_t / t_dur) * plot_w
            x1 = min(plot_r, x0 + cell_w)
            for idx, v in enumerate(row):
                r = v / mx
                if r < 0.45:
                    continue
                y0 = plot_b - (idx + 0.88) * row_h
                y1 = plot_b - (idx + 0.12) * row_h
                if r >= 0.80:
                    col = (251, 191, 36)  # bright amber
                elif r >= 0.62:
                    col = (217, 119, 6)   # deep orange
                else:
                    col = (120, 75, 25)   # dim amber
                draw.rectangle([x0, y0, x1, y1], fill=col)

        # Bottom panel: MuseScore 4 engraved staff
        draw.rounded_rectangle([pad, staff_y, pad + panel_w, staff_y + staff_h], radius=10, fill=STAFF_BG, outline=BORDER, width=2)
        avail_w = panel_w - 28
        avail_h = staff_h - 32
        scale = min(avail_w / score_img.width, avail_h / score_img.height)
        nw = max(1, int(score_img.width * scale))
        nh = max(1, int(score_img.height * scale))
        resized = score_img.resize((nw, nh), Image.Resampling.LANCZOS)
        sx = pad + (panel_w - nw) // 2
        sy = staff_y + (staff_h - nh) // 2
        base.paste(resized, (sx, sy))

        # Approximate playable note x-span on the staff (skip clef/key/time prefix ~11%)
        staff_x0 = sx + int(nw * 0.11)
        staff_x1 = sx + int(nw * 0.98)
        staff_y0 = sy + 6
        staff_y1 = sy + nh - 6

        # Build 2-part loudness-normalized audio (Original -> Transcription)
        gap_s = 0.45
        p1_wav = tmp_dir / "p1.wav"
        p2_wav = tmp_dir / "p2.wav"
        gap_wav = tmp_dir / "gap.wav"
        full_wav = tmp_dir / "full.wav"

        for src_w, dst_w in ((orig_wav, p1_wav), (synth_wav, p2_wav)):
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", str(src_w),
                    "-t", f"{draft.dur_s:.4f}",
                    "-af", f"apad=whole_dur={draft.dur_s:.4f},loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=out:st={max(0.0, draft.dur_s - 0.06):.3f}:d=0.06",
                    "-ac", "1", "-ar", "44100", str(dst_w),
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
                "-i", str(p1_wav), "-i", str(gap_wav), "-i", str(p2_wav),
                "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[out]",
                "-map", "[out]", str(full_wav),
            ],
            check=True,
        )

        # Render MP4
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        n_seg = max(1, int(round(draft.dur_s * fps)))
        n_gap = max(1, int(round(gap_s * fps)))
        ff_cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-i", str(full_wav),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "22", "-preset", "fast",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            str(out_mp4),
        ]
        proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        segments = [
            ("orig", "AUDIO 1/2: Original Recording", CYAN, (12, 74, 110)),
            ("draft", "AUDIO 2/2: Transcription (MuseScore 4)", AMBER, (120, 53, 15)),
        ]

        def render_frame(banner: str, b_fg: Tuple[int, int, int], b_bg: Tuple[int, int, int], frac: float | None) -> bytes:
            frame = base.copy().convert("RGBA")
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            if frac is not None:
                # Pitch roll playhead
                rx = plot_l + frac * plot_w
                od.line([(rx, plot_t), (rx, plot_b)], fill=(56, 189, 248, 240), width=2)
                # Staff playhead
                px = staff_x0 + frac * (staff_x1 - staff_x0)
                od.rectangle([px - 9, staff_y0, px + 9, staff_y1], fill=(251, 191, 36, 56))
                od.line([(px, staff_y0), (px, staff_y1)], fill=(234, 88, 12, 235), width=2)
            frame.alpha_composite(ov)
            rgb = frame.convert("RGB")
            d = ImageDraw.Draw(rgb)
            bw = 360
            bx = W - pad - bw
            d.rounded_rectangle([bx, 12, bx + bw, 44], radius=7, fill=b_bg, outline=b_fg, width=2)
            d.text((bx + 12, 20), banner, fill=b_fg, font=f_mono)
            return rgb.tobytes()

        for s_idx, (_, banner, fg, bg) in enumerate(segments):
            for fi in range(n_seg):
                proc.stdin.write(render_frame(banner, fg, bg, fi / n_seg))
            if s_idx == 0:
                gap_b = render_frame(segments[1][1], segments[1][2], segments[1][3], None)
                for _ in range(n_gap):
                    proc.stdin.write(gap_b)

        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg encoding failed")


def main() -> int:
    p = argparse.ArgumentParser(description="Render a reedroll + MuseScore 4 side-by-side review MP4.")
    p.add_argument("--audio", required=True)
    p.add_argument("--draft", required=True, help="ScoreDraft JSON (untouched draft or patched JSON).")
    p.add_argument("--out", required=True, help="Output MP4 path.")
    p.add_argument("--title", default="")
    p.add_argument("--subtitle", default="")
    p.add_argument("--instrument", default="Accordion")
    p.add_argument("--midi-program", type=int, default=22)
    p.add_argument("--fps", type=int, default=24)
    args = p.parse_args()

    draft = ScoreDraft.from_dict(json.loads(Path(args.draft).read_text(encoding="utf-8")))
    render_review_video(
        Path(args.audio), draft, Path(args.out),
        title=args.title, subtitle=args.subtitle,
        instrument_name=args.instrument, midi_program=args.midi_program,
        fps=args.fps,
    )
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
