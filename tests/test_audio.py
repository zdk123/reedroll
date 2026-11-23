import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from reedroll.audio import _build_atempo_chain, export_clips, load_mono_pcm


def _write_wav(path: Path, samples: list[float], sr: int = 12000, channels: int = 1) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        if channels == 1:
            pcm = [max(-32768, min(32767, int(s * 32767))) for s in samples]
        else:
            pcm = []
            for s in samples:
                val = max(-32768, min(32767, int(s * 32767)))
                pcm.extend([val] * channels)
        wf.writeframes(struct.pack(f"<{len(pcm)}h", *pcm))


class TestAtempoChain(unittest.TestCase):
    def test_atempo_chaining(self):
        self.assertEqual(_build_atempo_chain(1.0), "atempo=1.0000")
        self.assertEqual(_build_atempo_chain(0.5), "atempo=0.5000")
        self.assertEqual(_build_atempo_chain(0.30), "atempo=0.5,atempo=0.6000")
        self.assertEqual(_build_atempo_chain(0.20), "atempo=0.5,atempo=0.5,atempo=0.8000")
        self.assertEqual(_build_atempo_chain(2.0), "atempo=2.0000")
        self.assertEqual(_build_atempo_chain(3.0), "atempo=2.0,atempo=1.5000")

    def test_invalid_speed(self):
        with self.assertRaises(ValueError):
            _build_atempo_chain(0.0)
        with self.assertRaises(ValueError):
            _build_atempo_chain(-0.5)


class TestLoadMonoPcm(unittest.TestCase):
    def test_pure_python_mono_wav_and_slicing(self):
        sr = 12000
        samples = [0.5 * math.sin(2.0 * math.pi * 440.0 * i / sr) for i in range(sr)]
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "tone.wav"
            _write_wav(wav_path, samples, sr=sr, channels=1)

            mono, out_sr = load_mono_pcm(wav_path, start_s=0.25, dur_s=0.5, target_sr=12000)
            self.assertEqual(out_sr, 12000)
            self.assertEqual(len(mono), 6000)
            self.assertAlmostEqual(max(mono), 0.5, delta=0.01)

            empty, _ = load_mono_pcm(wav_path, start_s=5.0, dur_s=0.5, target_sr=12000)
            self.assertEqual(empty, [])

    def test_pure_python_stereo_downsampling(self):
        sr = 24000
        samples = [0.4 * math.sin(2.0 * math.pi * 440.0 * i / sr) for i in range(sr // 2)]
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "stereo.wav"
            _write_wav(wav_path, samples, sr=sr, channels=2)

            mono, out_sr = load_mono_pcm(wav_path, target_sr=12000)
            self.assertEqual(out_sr, 12000)
            self.assertEqual(len(mono), 6000)
            self.assertAlmostEqual(max(mono), 0.4, delta=0.02)

    def test_load_errors(self):
        with self.assertRaises(FileNotFoundError):
            load_mono_pcm("/nonexistent/audio.wav")
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "tiny.wav"
            _write_wav(wav_path, [0.0] * 100, sr=12000)
            with self.assertRaises(ValueError):
                load_mono_pcm(wav_path, dur_s=0)
            with self.assertRaises(ValueError):
                load_mono_pcm(wav_path, target_sr=0)


class TestExportClips(unittest.TestCase):
    def test_export_clips_validation(self):
        with self.assertRaises(FileNotFoundError):
            export_clips("/nonexistent/audio.wav", "out/clip", start_s=0.0, dur_s=1.0)
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "src.wav"
            _write_wav(wav_path, [0.0] * 1200, sr=12000)
            with self.assertRaises(ValueError):
                export_clips(wav_path, Path(tmp) / "out", start_s=0.0, dur_s=0.0)
            with self.assertRaises(ValueError):
                export_clips(wav_path, Path(tmp) / "out", start_s=0.0, dur_s=0.1, speeds=[])
            with self.assertRaises(ValueError):
                export_clips(wav_path, Path(tmp) / "out", start_s=0.0, dur_s=0.1, audio_format="ogg")

    def test_export_clips_ffmpeg_command_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "src.wav"
            _write_wav(wav_path, [0.0] * 1200, sr=12000)
            out_prefix = Path(tmp) / "clips" / "orn"

            with mock.patch("reedroll.audio._require_ffmpeg", return_value="/usr/bin/ffmpeg"), \
                 mock.patch("reedroll.audio.subprocess.run") as run_mock:
                paths = export_clips(
                    wav_path, out_prefix, start_s=1.5, dur_s=0.8,
                    speeds=(1.0, 0.30), lofi_filter=True, audio_format="wav",
                )

            self.assertEqual([p.name for p in paths], ["orn_norm.wav", "orn_x30.wav"])
            self.assertEqual(run_mock.call_count, 2)
            cmd_slow = run_mock.call_args_list[1].args[0]
            # -ss and -t must precede -i
            self.assertLess(cmd_slow.index("-ss"), cmd_slow.index("-i"))
            self.assertLess(cmd_slow.index("-t"), cmd_slow.index("-i"))
            self.assertIn("highpass=f=110,lowpass=f=4800,atempo=0.5,atempo=0.6000", cmd_slow)
            self.assertIn("pcm_s16le", cmd_slow)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_export_clips_real_ffmpeg(self):
        sr = 12000
        samples = [0.4 * math.sin(2.0 * math.pi * 440.0 * i / sr) for i in range(sr)]
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "src.wav"
            _write_wav(wav_path, samples, sr=sr)
            paths = export_clips(
                wav_path, Path(tmp) / "out" / "sample",
                start_s=0.0, dur_s=0.4, speeds=(1.0, 0.5), audio_format="wav",
            )
            self.assertEqual(len(paths), 2)
            for p in paths:
                self.assertTrue(p.exists())
                self.assertGreater(p.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
