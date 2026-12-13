import json
from pathlib import Path
from unittest.mock import patch

from pydub import AudioSegment

from tests.audio.benchmark_strategy import recognition_windows, replay_queue, whisper_transcribe

chunks = [AudioSegment.silent(duration=30_000, frame_rate=16_000) for _ in range(5)]
assert [len(window) for window in recognition_windows(chunks, 120_000)] == [120_000, 30_000]
assert [len(window) for window in recognition_windows(chunks, 30_000)] == [30_000] * 5
assert len(chunks) == 5  # Recognition grouping never changes storage chunks.
assert recognition_windows([], 120_000) == []

whole = replay_queue([180_000], [30], 1)
streamed = replay_queue([60_000] * 3, [10] * 3, 1)
assert whole["post_recording_wait_seconds"] == 30
assert streamed["post_recording_wait_seconds"] == 10
assert streamed["first_result_seconds"] == 70
assert replay_queue([60_000, 60_000], [100, 100], 1)["max_audio_queue_seconds"] == 40
assert replay_queue([60_000, 60_000], [100, 100], 2)["max_audio_queue_seconds"] == 0


def run_cli(command, **kwargs):
    assert command[:3] == ["/fake/whisper-cli", "-m", "/fake/model.bin"]
    assert command.count("-f") == command.count("-of") == 2
    assert "-ng" in command and kwargs["timeout"] == 1800
    for i, arg in enumerate(command):
        if arg == "-of":
            Path(command[i + 1] + ".json").write_text(json.dumps({"transcription": [{"text": "test words"}]}))


with patch("tests.audio.benchmark_strategy.subprocess.run", side_effect=run_cli):
    assert whisper_transcribe(chunks[:2], Path("/fake/whisper-cli"), Path("/fake/model.bin"), 2) == ["test words"] * 2
assert whisper_transcribe([], Path("unused"), Path("unused"), 2) == []
print("ok")
