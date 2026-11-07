import subprocess
import tempfile
from pathlib import Path

from pydub.generators import Sine, WhiteNoise

from services.audio.chunking import cut, normalize_audio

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

# Rumble is cut and the speech band is kept: 60 Hz mains hum loses more than 10 dB, 1 kHz stays within 2 dB
folder = Path(tempfile.mkdtemp())
for name, hz, hum in [("hum", 60, True), ("voice", 1000, False)]:
    tone = Sine(hz).to_audio_segment(duration=2000, volume=-10).set_frame_rate(16_000)
    path = folder / f"{name}.flac"
    tone.export(path, format="flac")
    change = cut(normalize_audio(path), 500, 1500).dBFS - cut(tone, 500, 1500).dBFS
    assert (change < -10) if hum else (abs(change) < 2), (name, change)

# Steady background hiss is reduced while a tone on top of it stays: 6 s of hiss with a tone in the middle
hiss = WhiteNoise(16_000).to_audio_segment(duration=6000, volume=-35)
noisy = hiss.overlay(Sine(1000).to_audio_segment(duration=2000, volume=-12).set_frame_rate(16_000), position=2000)
path = folder / "noisy.flac"
noisy.export(path, format="flac")
cleaned = normalize_audio(path)
assert cut(cleaned, 4200, 5800).dBFS < cut(noisy, 4200, 5800).dBFS - 8  # the hiss-only stretch is at least 8 dB quieter
assert abs(cut(cleaned, 2400, 3600).dBFS - cut(noisy, 2400, 3600).dBFS) < 3  # the tone's level is kept
print("ok")
