import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydub import AudioSegment

import settings
from services.audio.chunking import SAMPLE_RATE

# Speech-grade Opus: about 10x smaller than 16 kHz WAV, so later AI calls upload and bill less
OPUS_BITRATE = "24k"
ENCODE_THREADS = 4  # each encode is its own ffmpeg process, so threads here only wait on them


def encode_opus(audio: AudioSegment, dest: Path) -> None:
    if audio.duration_seconds > settings.MAX_SEGMENT_SECONDS:
        raise ValueError("Audio exceeds the segment duration limit")
    # Pipe the raw samples straight into ffmpeg: no temp WAV file, no pydub export
    command = [
        "ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0",
        "-c:a", "libopus", "-b:a", OPUS_BITRATE, "-application", "voip", str(dest),
    ]  # fmt: skip
    subprocess.run(command, input=audio.raw_data, capture_output=True, check=True, timeout=120)


def encode_all(chunks: list[AudioSegment], out_dir: Path) -> list[Path]:
    # Files are named 0000.ogg, 0001.ogg... in chunk order
    files = [out_dir / f"{i:04d}.ogg" for i in range(len(chunks))]
    with ThreadPoolExecutor(ENCODE_THREADS) as pool:
        list(pool.map(encode_opus, chunks, files))  # list() so an encode error is raised here
    return files
