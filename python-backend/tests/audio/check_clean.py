from pydub.generators import Sine

from services.audio.chunking import level_audio

# Quiet audio is levelled up to just under full scale, and its format is kept
quiet = Sine(1000).to_audio_segment(duration=1000, volume=-30).set_frame_rate(16_000)
levelled = level_audio(quiet)
assert -1.5 <= levelled.max_dBFS <= -0.5
assert (levelled.frame_rate, levelled.channels, levelled.sample_width) == (16_000, 1, 2)
print("ok")
