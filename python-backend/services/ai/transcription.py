import json
import traceback
from functools import cache
from typing import cast

from pydub import AudioSegment
from vosk import KaldiRecognizer, Model, SetLogLevel

import settings
from services.audio.chunking import SAMPLE_RATE

SetLogLevel(-1)  # Kaldi logs a lot to stderr otherwise
FEED_BYTES = SAMPLE_RATE * 2  # one second of 16-bit mono audio per call


def check_config() -> None:
    # Fail at worker start, not on the first lecture
    model()


@cache
def model() -> Model:
    # Loaded once per process and shared by every chunk (each worker process holds its own copy in RAM)
    path = settings.MODEL_DIR / settings.VOSK_MODEL
    if not path.is_dir():
        raise RuntimeError(f"Vosk model not found at {path}. Download it from https://alphacephei.com/vosk/models")
    return Model(str(path))


def transcribe(chunk: AudioSegment) -> str:
    # The chunk is already 16 kHz mono PCM, so its raw bytes go straight in; one recognizer per chunk
    recognizer = KaldiRecognizer(model(), SAMPLE_RATE)
    raw = cast(bytes, chunk.set_sample_width(2).raw_data)  # Vosk reads 16-bit samples only; a no-op for pipeline chunks
    texts: list[str] = []
    for start in range(0, len(raw), FEED_BYTES):
        if recognizer.AcceptWaveform(raw[start : start + FEED_BYTES]):
            texts.append(json.loads(cast(str, recognizer.Result()))["text"])
    texts.append(json.loads(cast(str, recognizer.FinalResult()))["text"])
    return " ".join(text for text in texts if text)


def transcribe_all(chunks: list[AudioSegment]) -> list[str | None]:
    # In chunk order. A chunk that fails gets None, so one bad chunk never fails the job.
    # Shortcut: one chunk at a time. Workers already run one per core; add a retry pass for None transcripts later.
    texts: list[str | None] = []
    for chunk in chunks:
        try:
            texts.append(transcribe(chunk))
        except Exception:
            traceback.print_exc()
            texts.append(None)
    return texts
