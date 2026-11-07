from pydub.generators import WhiteNoise

import settings
from services.ai import transcription
from services.audio.chunking import SAMPLE_RATE

# Needs the model folder from settings (models/vosk-model-small-en-us-0.15): see PROGRESS.md
transcription.check_config()

# Noise has no words: every chunk comes back as an empty string, in order
noise = WhiteNoise(SAMPLE_RATE).to_audio_segment(duration=1500, volume=-20).set_frame_rate(SAMPLE_RATE).set_channels(1)
assert transcription.transcribe_all([noise, noise]) == ["", ""]

# A chunk that fails gives None and the others still get their text
real = transcription.transcribe
calls = []


def flaky(chunk):
    calls.append(chunk)
    if len(calls) == 2:
        raise RuntimeError("boom")
    return real(chunk)


transcription.transcribe = flaky
assert transcription.transcribe_all([noise, noise, noise]) == ["", None, ""]
transcription.transcribe = real

# A missing model fails loudly, with where to get it
transcription.model.cache_clear()
settings.VOSK_MODEL = "does-not-exist"
try:
    transcription.check_config()
    raise AssertionError("expected an error")
except RuntimeError as error:
    assert "alphacephei.com/vosk/models" in str(error)
print("ok")
