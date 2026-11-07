import subprocess
import tempfile
from pathlib import Path

from pydub.generators import Sine

from services.audio.encoding import encode_all

# Three 2 s tones come out as three Opus files, in order, about 10x smaller than WAV
chunks = [Sine(hz).to_audio_segment(duration=2000, volume=-10).set_frame_rate(16_000).set_channels(1) for hz in (300, 500, 700)]
out = Path(tempfile.mkdtemp())
files = encode_all(chunks, out)
assert [f.name for f in files] == ["0000.ogg", "0001.ogg", "0002.ogg"]

for file in files:
    info = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels", "-of", "csv=p=0", str(file)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    assert info.startswith("opus,"), info
    assert file.stat().st_size < 2000 * 32 / 5  # at least 5x smaller than the 16 kHz WAV
print("ok")
