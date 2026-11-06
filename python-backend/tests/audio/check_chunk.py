import tempfile
from pathlib import Path

from pydub import AudioSegment
from pydub.generators import WhiteNoise

from services.audio.chunking import chunk_audio

# Loud white noise stands in for speech: webrtcvad flags it as voiced, and near-silence as not
speech = WhiteNoise(16_000).to_audio_segment(duration=2000, volume=-10)
silence = WhiteNoise(16_000).to_audio_segment(duration=1500, volume=-60)
folder = Path(tempfile.mkdtemp())

# 1. Dead air is dropped, and chunks respect chunk_ms
lecture = folder / "lecture.wav"
(speech + silence + speech + silence + speech).export(lecture, format="wav")  # 9 s
chunks = chunk_audio(lecture, chunk_ms=5000)
assert len(chunks) == 2
assert all(len(c) <= 5000 for c in chunks)
assert 6000 < sum(len(c) for c in chunks) < 8000  # silence removed
assert all((c.frame_rate, c.channels, c.sample_width) == (16_000, 1, 2) for c in chunks)

# 2. A recording with no speech gives no chunks
empty = folder / "empty.wav"
silence.export(empty, format="wav")
assert chunk_audio(empty) == []
print("ok")
