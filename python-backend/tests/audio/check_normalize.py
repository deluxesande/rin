import subprocess
import tempfile
from pathlib import Path

from services.audio.chunking import normalize_audio

src = Path(tempfile.mkdtemp()) / "tone.m4a"
# 2 s stereo 44.1 kHz AAC tone, the shape of a typical phone recording
subprocess.run(
    ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=44100",
     "-ac", "2", "-c:a", "aac", str(src)],
    check=True,
)

audio = normalize_audio(src)
assert audio.frame_rate == 16_000
assert audio.channels == 1
assert audio.sample_width == 2
assert 1900 <= len(audio) <= 2200  # duration kept (AAC adds a little padding)
assert audio.max > 0  # not silent
print("ok")
