import io
import math
import struct
import tempfile
import unittest
import wave
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from reedroll import __version__
from reedroll.analysis import midi_to_hz
from reedroll.cli import main


def _write_tone_wav(path: Path, seq: list[tuple[int, float]], sr: int = 12000, a4_hz: float = 440.0) -> None:
    samples = []
    for midi, dur in seq:
        f = midi_to_hz(midi, a4_hz)
        for t in range(int(sr * dur)):
            s = 0.45 * math.sin(2.0 * math.pi * f * t / sr) + 0.25 * math.sin(4.0 * math.pi * f * t / sr)
            samples.append(max(-32768, min(32767, int(s * 32767))))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))


class TestCLI(unittest.TestCase):
    def test_version_flag(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(__version__, buf.getvalue())

    def test_roll_ascii_and_numeric(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "ornament.wav"
            _write_tone_wav(wav_path, [(62, 0.08), (64, 0.08), (66, 0.10)], sr=12000)

            out_ascii = io.StringIO()
            with redirect_stdout(out_ascii):
                rc = main([
                    "roll", str(wav_path), "--dur", "0.26",
                    "--lo", "D4", "--hi", "G4", "--mode", "harmonic_safe",
                ])
            self.assertEqual(rc, 0)
            self.assertIn("F#4", out_ascii.getvalue())
            self.assertIn("##", out_ascii.getvalue())

            out_num = io.StringIO()
            with redirect_stdout(out_num):
                rc = main([
                    "roll", str(wav_path), "--dur", "0.26",
                    "--notes", "D4,E4,F#4,G4", "--mode", "harmonic_safe", "--numeric",
                ])
            self.assertEqual(rc, 0)
            self.assertIn("D4", out_num.getvalue())
            self.assertIn("F#4", out_num.getvalue())

    def test_tune_command(self):
        a4_detuned = 440.0 * (2.0 ** (30.0 / 1200.0))
        sr = 12000
        freqs = [midi_to_hz(m, a4_detuned) for m in (62, 66, 69)]
        samples = [
            max(-32768, min(32767, int(32767 * sum(
                0.2 * math.sin(2.0 * math.pi * f * t / sr) + 0.1 * math.sin(4.0 * math.pi * f * t / sr)
                for f in freqs
            ))))
            for t in range(int(sr * 1.5))
        ]
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "detuned.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))

            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(["tune", str(wav_path), "--dur", "1.5"])
            self.assertEqual(rc, 0)
            self.assertIn("+30.0 cents", out.getvalue())

    def test_clip_command_passes_format(self):
        with mock.patch("reedroll.cli.export_clips", return_value=[Path("x_norm.wav")]) as exp_mock:
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main([
                    "clip", "dummy.wav", "--start", "1.0", "--dur", "0.5",
                    "--out", "out/x", "--speeds", "1.0", "--format", "wav",
                ])
        self.assertEqual(rc, 0)
        self.assertEqual(out.getvalue().strip(), "x_norm.wav")
        self.assertEqual(exp_mock.call_args.kwargs["audio_format"], "wav")

    def test_clean_error_handling(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = main(["roll", "/does/not/exist.wav"])
        self.assertEqual(rc, 1)
        self.assertIn("reedroll: error:", err.getvalue())

        err2 = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "ok.wav"
            _write_tone_wav(wav_path, [(69, 0.1)], sr=12000)
            with redirect_stderr(err2):
                rc = main(["roll", str(wav_path), "--lo", "Z9"])
        self.assertEqual(rc, 1)
        self.assertIn("reedroll: error:", err2.getvalue())

    def test_draft_patch_diff_stats_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            wav_path = tmp_p / "melody.wav"
            _write_tone_wav(wav_path, [(74, 0.5), (76, 0.5), (78, 0.5), (79, 0.5)], sr=24000)

            draft_json = tmp_p / "draft.json"
            draft_xml = tmp_p / "draft.musicxml"
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main([
                    "draft", str(wav_path), "--dur", "2.0", "--bpm", "120",
                    "--time", "2/4", "--key", "D", "--measures", "2",
                    "--lo", "B4", "--hi", "A5", "--profile", "accordion",
                    "--out", str(draft_json), "--musicxml", str(draft_xml),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(draft_json.exists())
            self.assertTrue(draft_xml.exists())

            patch_json = tmp_p / "fix.patch.json"
            patch_json.write_text(
                '{"schema_version":1,"meta":{"tune":"t1","instrument":"accordion","tradition":"test"},'
                '"mutations":[{"op":"articulate","measure":1,"beat":1.0,"staccato":true,"reason":"articulation"}]}',
                encoding="utf-8",
            )
            patched_json = tmp_p / "patched.json"
            patched_xml = tmp_p / "patched.musicxml"
            out2 = io.StringIO()
            with redirect_stdout(out2):
                rc = main([
                    "patch", str(draft_json), str(patch_json),
                    "--out", str(patched_json), "--musicxml", str(patched_xml),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(patched_json.exists())
            self.assertTrue(patched_xml.exists())

            out3 = io.StringIO()
            with redirect_stdout(out3):
                rc = main(["diff", str(draft_json), str(patched_json)])
            self.assertEqual(rc, 0)
            self.assertIn("patch_edits=1", out3.getvalue())

            out4 = io.StringIO()
            with redirect_stdout(out4):
                rc = main(["stats", str(patch_json)])
            self.assertEqual(rc, 0)
            self.assertIn("articulation", out4.getvalue())

            # Test --scale, --suppress-bleed, and 2-staff `export` subcommand
            modal_json = tmp_p / "modal.json"
            two_staff_xml = tmp_p / "two_staff.musicxml"
            out5 = io.StringIO()
            with redirect_stdout(out5):
                rc = main([
                    "draft", str(wav_path), "--dur", "2.0", "--bpm", "120",
                    "--time", "2/4", "--key", "Bm", "--scale", "minor_pentatonic",
                    "--suppress-bleed", "--measures", "2", "--lo", "B4", "--hi", "A5",
                    "--profile", "accordion", "--out", str(modal_json),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(modal_json.exists())

            out6 = io.StringIO()
            with redirect_stdout(out6):
                rc = main([
                    "export", str(modal_json), "--two-staff", "--auto-tag",
                    "--musicxml", str(two_staff_xml),
                ])
            self.assertEqual(rc, 0)
            xml_txt = two_staff_xml.read_text(encoding="utf-8")
            self.assertIn('id="P1"', xml_txt)
            self.assertIn('id="P2"', xml_txt)
            self.assertIn("<part-name>Compact</part-name>", xml_txt)
            self.assertIn("<part-name>Written-Out</part-name>", xml_txt)


if __name__ == "__main__":
    unittest.main()
