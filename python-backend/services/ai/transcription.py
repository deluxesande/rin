from pathlib import Path

from pydub import AudioSegment
from vosk import KaldiRecognizer, Model


class Transcriber:
    def __init__(self, model_path: Path):
        pass

    def transcribe(self, chunk: AudioSegment) -> str:
        raise NotImplementedError
