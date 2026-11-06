from pydub.generators import Sine

from services.audio.chunking import level_audio, remove_rumble

# 1. Rumble is cut, speech band is kept
hum = Sine(60).to_audio_segment(duration=1000, volume=-6).set_frame_rate(16_000)
voice = Sine(1000).to_audio_segment(duration=1000, volume=-6).set_frame_rate(16_000)
assert hum.dBFS - remove_rumble(hum).dBFS > 10  # 60 Hz hum drops by more than 10 dB
assert abs(voice.dBFS - remove_rumble(voice).dBFS) < 1  # 1 kHz is untouched

# 2. Quiet audio is levelled up to just under full scale
quiet = Sine(1000).to_audio_segment(duration=1000, volume=-30).set_frame_rate(16_000)
cleaned = level_audio(quiet)
assert -1.5 <= cleaned.max_dBFS <= -0.5
assert (cleaned.frame_rate, cleaned.channels, cleaned.sample_width) == (16_000, 1, 2)  # format kept
print("ok")
