from functools import reduce
from pathlib import Path
from typing import cast

import webrtcvad
from pydub import AudioSegment
from pydub.effects import high_pass_filter, normalize

SAMPLE_RATE = 16_000
RUMBLE_CUTOFF_HZ = 100
PEAK_HEADROOM_DB = 1.0
FRAME_MS = 30  # webrtcvad accepts 10, 20 or 30 ms frames
VAD_MODE = 2  # 0 keeps the most audio, 3 cuts the most; 2 balances noisy classrooms
MIN_PAUSE_MS = 500  # silence at least this long splits two speech regions
MIN_SPEECH_MS = 300  # shorter bursts are treated as noise, not speech
PAD_MS = 150  # kept around each region so word edges are not clipped


def normalize_audio(path: Path) -> AudioSegment:
    # Decode any format (via ffmpeg) to 16 kHz mono 16-bit PCM
    # Shortcut: loads the whole segment in memory. Fine for 5-10 min uploads (~20 MB); stream if segments get longer.
    audio = AudioSegment.from_file(path)
    return audio.set_frame_rate(SAMPLE_RATE).set_channels(1).set_sample_width(2)


def remove_rumble(audio: AudioSegment) -> AudioSegment:
    # pydub's filter is first-order (6 dB/octave), so apply it twice to get 12 dB/octave
    # Shortcut: gentle slope. Use a Butterworth filter (scipy) if hum at 50/60 Hz still leaks through.
    return high_pass_filter(high_pass_filter(audio, RUMBLE_CUTOFF_HZ), RUMBLE_CUTOFF_HZ)


def level_audio(audio: AudioSegment) -> AudioSegment:
    # Raise the loudest peak to just under full scale
    return normalize(audio, headroom=PEAK_HEADROOM_DB)


def cut(audio: AudioSegment, start: int, end: int) -> AudioSegment:
    # pydub's slice type hints are loose, so pin the type here once
    return cast(AudioSegment, audio[start:end])


def find_speech(audio: AudioSegment) -> list[tuple[int, int]]:
    # Return (start_ms, end_ms) regions of speech, merging gaps shorter than MIN_PAUSE_MS
    vad = webrtcvad.Vad(VAD_MODE)
    frame_bytes = FRAME_MS * SAMPLE_RATE // 1000 * 2
    raw = audio.raw_data or b""
    regions: list[tuple[int, int]] = []
    start: int | None = None
    last = 0
    for i in range(0, len(raw) - frame_bytes + 1, frame_bytes):
        ms = i // frame_bytes * FRAME_MS
        if vad.is_speech(raw[i : i + frame_bytes], SAMPLE_RATE):
            if start is None:
                start = ms
            last = ms + FRAME_MS
        elif start is not None and ms + FRAME_MS - last >= MIN_PAUSE_MS:
            regions.append((start, last))
            start = None
    if start is not None:
        regions.append((start, last))
    return [(a, b) for a, b in regions if b - a >= MIN_SPEECH_MS]


def chunk_audio(path: Path, chunk_ms: int = 30_000) -> list[AudioSegment]:
    # 1. Normalize and cut rumble (levelling waits until after speech detection, or it would boost the noise floor)
    audio = remove_rumble(normalize_audio(path))

    # 2. Cut speech regions, dropping dead air; split any region longer than chunk_ms
    pieces: list[AudioSegment] = []
    for start, end in find_speech(audio):
        region = cut(audio, max(0, start - PAD_MS), end + PAD_MS)
        pieces += [cut(region, i, i + chunk_ms) for i in range(0, len(region), chunk_ms)]

    # 3. Pack consecutive pieces into chunks of at most chunk_ms
    groups: list[list[AudioSegment]] = []
    size = 0
    for piece in pieces:
        if not groups or size + len(piece) > chunk_ms:
            groups.append([])
            size = 0
        groups[-1].append(piece)
        size += len(piece)
    return [level_audio(reduce(lambda a, b: a.append(b, crossfade=0), group)) for group in groups]
