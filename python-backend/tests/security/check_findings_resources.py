import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from services.audio.chunking import normalize_audio

ROOT = Path(__file__).resolve().parents[2]


class ResourceFindings(unittest.TestCase):
    def test_s02_decoder_budget(self):
        import subprocess
        import tempfile
        import wave
        from contextlib import redirect_stderr
        from io import StringIO

        from pydub import AudioSegment

        import settings
        from services.audio.chunking import SAMPLE_RATE
        from services.audio.encoding import encode_opus
        from workers import audio as worker

        with patch("services.audio.chunking.subprocess.run", return_value=SimpleNamespace(stdout=b"\x00" * 960)) as run:
            normalize_audio(Path("synthetic-long-input.flac"))
        calls = run.call_args_list
        self.assertEqual(len(calls), 2, "Control: both decoder passes must be inspected")
        for call in calls:
            command = call.args[0]
            self.assertGreater(call.kwargs.get("timeout", 0), 0)
            self.assertGreater(command.index("-t"), command.index("-i"), "Duration must limit output, not input")
            self.assertEqual(float(command[command.index("-t") + 1]), settings.MAX_SEGMENT_SECONDS + 1)
            self.assertEqual(command[-1], "pipe:1")

        # Real FFmpeg: exact boundary succeeds; one extra sample and sentinel overflow fail.
        with tempfile.TemporaryDirectory() as tmp, patch.object(settings, "MAX_SEGMENT_SECONDS", 1):
            source = Path(tmp) / "boundary.wav"
            for frames in (SAMPLE_RATE, SAMPLE_RATE + 1, SAMPLE_RATE * 3):
                with wave.open(str(source), "wb") as output:
                    output.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                    output.writeframes(b"\x00\x00" * frames)
                if frames == SAMPLE_RATE:
                    self.assertEqual(len(normalize_audio(source)), 1000)  # exactly 1 s
                else:
                    with self.assertRaisesRegex(ValueError, "duration limit"):
                        normalize_audio(source)
            audio = AudioSegment(data=b"\x00\x00" * SAMPLE_RATE, sample_width=2, frame_rate=SAMPLE_RATE, channels=1)
            with patch("services.audio.encoding.subprocess.run") as encode:
                encode_opus(audio, Path(tmp) / "chunk.ogg")
                self.assertGreater(encode.call_args.kwargs.get("timeout", 0), 0)
                with self.assertRaisesRegex(ValueError, "duration limit"):
                    encode_opus(audio + audio, Path(tmp) / "overlong.ogg")
                self.assertEqual(encode.call_count, 1)
            with patch("services.audio.encoding.subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 120)):
                with self.assertRaises(subprocess.TimeoutExpired):
                    encode_opus(audio, Path(tmp) / "timeout.ogg")

        with patch("services.audio.chunking.subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 300)):
            with self.assertRaises(subprocess.TimeoutExpired):
                normalize_audio(Path("timeout.wav"))

        # Worker failures retain the original and never publish a partial successful result.
        job = {"id": "test-job", "transcript_id": "test-transcript", "seq": 0, "object_key": "test.wav"}
        for error in (ValueError("Audio exceeds the segment duration limit"), subprocess.TimeoutExpired("ffmpeg", 300)):
            with patch.object(worker, "claim_job", return_value=job), patch.object(worker.s3, "download"), \
                    patch.object(worker, "chunk_audio", side_effect=error), patch.object(worker, "fail_job") as fail, \
                    patch.object(worker, "finish_audio_job") as finish, patch.object(worker.s3, "upload") as upload, \
                    patch.object(worker.s3, "delete") as remove, redirect_stderr(StringIO()):
                self.assertTrue(worker.process_next())
            fail.assert_called_once_with(job["id"])
            finish.assert_not_called()
            upload.assert_not_called()
            remove.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
