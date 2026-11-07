import tempfile
from pathlib import Path

from pydub.generators import WhiteNoise

from services.audio.chunking import chunk_audio

# Loud white noise stands in for speech: webrtcvad flags it as voiced, and near-silence as not
speech = WhiteNoise(16_000).to_audio_segment(duration=2000, volume=-10)
silence = WhiteNoise(16_000).to_audio_segment(duration=1500, volume=-60)
folder = Path(tempfile.mkdtemp())

# 1. Dead air is dropped, and chunks respect chunk_ms
lecture = folder / "lecture.wav"
(speech + silence + speech + silence + speech).export(lecture, format="wav")  # 9 s
chunks, length_ms = chunk_audio(lecture, chunk_ms=5000)
assert 8900 <= length_ms <= 9100  # the full recording, dead air included
assert len(chunks) == 2
assert all(len(c.audio) <= 5000 for c in chunks)
assert 6000 < sum(len(c.audio) for c in chunks) < 8000  # silence removed
assert all((c.audio.frame_rate, c.audio.channels, c.audio.sample_width) == (16_000, 1, 2) for c in chunks)

# 2. Each chunk knows where it sits and how it sounded
first, second = chunks
assert first.start_ms < 300 and first.pause_before_ms < 300  # speech starts at the very beginning
assert 6500 <= second.start_ms <= 7100  # the third burst starts at 7 s (minus padding)
assert 900 <= second.pause_before_ms <= 1500  # about the 1.5 s of silence cut out before it (minus padding)
assert all(-30 < c.loudness_db < -5 for c in chunks)  # the stand-in speech is around -15 dBFS

# 3. A recording with no speech gives no chunks
empty = folder / "empty.wav"
silence.export(empty, format="wav")
assert chunk_audio(empty)[0] == []
print("ok")
