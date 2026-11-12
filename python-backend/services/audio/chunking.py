import audioop
import math
import subprocess
from dataclasses import dataclass
from functools import reduce
from pathlib import Path
from typing import cast

import webrtcvad
from pydub import AudioSegment
from pydub.effects import normalize

import settings

SAMPLE_RATE = 16_000
# Resample to 16 kHz first (so the filters process 2.75x fewer samples than at 44.1 kHz), then two 12 dB/octave
# high-passes (24 dB/octave) cut rumble and 50/60 Hz mains hum
RUMBLE_FILTER = f"aresample={SAMPLE_RATE},highpass=f=100,highpass=f=100"
# afftdn then cuts steady background noise (fans, projectors, hiss). Its nf setting is the room's noise level and must
# sit at or just above the real floor, so it is measured per recording (see estimate_noise_floor_db). Tracking (tn=1)
# was tried and cancelled the effect.
# Shortcut: NOISE_REDUCTION_DB, the margin and the cap are tuned on synthetic audio only. Retune on real lectures:
# raise nr for noisy rooms, lower it if speech sounds watery.
NOISE_REDUCTION_DB = 12
NOISE_FLOOR_MARGIN_DB = 5
NOISE_FLOOR_CAP_DB = -30  # a recording with no quiet moments would read speech as noise; never assume louder than this
PEAK_HEADROOM_DB = 1.0
FRAME_MS = 30  # webrtcvad accepts 10, 20 or 30 ms frames
VAD_MODE = 2  # 0 keeps the most audio, 3 cuts the most; 2 balances noisy classrooms
MIN_PAUSE_MS = 500  # silence at least this long splits two speech regions
MIN_SPEECH_MS = 300  # shorter bursts are treated as noise, not speech
PAD_MS = 150  # kept around each region so word edges are not clipped


@dataclass
class Piece:
    audio: AudioSegment
    start_ms: int  # position in the original recording
    end_ms: int


@dataclass
class SpeechChunk:
    audio: AudioSegment
    start_ms: int  # where it begins in the original recording
    pause_before_ms: int  # silence cut out between the previous chunk and this one
    loudness_db: float  # average level before levelling, so quiet and loud passages stay comparable


def ffmpeg(args: list[str], data: bytes | None = None) -> bytes:
    # Run ffmpeg, raw 16-bit PCM out on stdout (pydub's own decode can't be used for filters: it puts extra
    # ffmpeg options after the output file, where they are ignored)
    # Decode one extra second so overflow is rejected instead of silently truncated.
    command = ["ffmpeg", "-v", "error", *args, "-t", str(settings.MAX_SEGMENT_SECONDS + 1),
               "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"]
    raw = subprocess.run(command, input=data, capture_output=True, check=True, timeout=300).stdout
    if len(raw) > settings.MAX_SEGMENT_SECONDS * SAMPLE_RATE * 2:
        raise ValueError("Audio exceeds the segment duration limit")
    return raw


def estimate_noise_floor_db(raw: bytes) -> float:
    # The level of the quietest tenth of the recording (the pauses between words) in dBFS
    frame_bytes = FRAME_MS * SAMPLE_RATE // 1000 * 2
    levels = sorted(audioop.rms(raw[i : i + frame_bytes], 2) for i in range(0, len(raw) - frame_bytes + 1, frame_bytes))
    quietest = max(levels[len(levels) // 10], 1) if levels else 1  # 1 stands in for digital silence
    return 20 * math.log10(quietest / 32768)


def normalize_audio(path: Path) -> AudioSegment:
    # Decode any format to 16 kHz mono 16-bit PCM, cutting rumble and steady background noise on the way
    # Shortcut: buffers at most the duration cap plus one second, stream if the cap grows.
    # 1. Decode, resample and cut rumble
    raw = ffmpeg(["-i", str(path), "-vn", "-af", RUMBLE_FILTER, "-ar", str(SAMPLE_RATE)])

    # 2. Measure this recording's noise floor, then cut that much steady noise
    floor = min(estimate_noise_floor_db(raw) + NOISE_FLOOR_MARGIN_DB, NOISE_FLOOR_CAP_DB)
    denoise = f"afftdn=nr={NOISE_REDUCTION_DB}:nf={max(floor, -80):.0f}"
    raw = ffmpeg(["-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "pipe:0", "-af", denoise], raw)
    return AudioSegment(data=raw, sample_width=2, frame_rate=SAMPLE_RATE, channels=1)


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


def chunk_audio(path: Path, chunk_ms: int = 30_000) -> tuple[list[SpeechChunk], int]:
    # Returns the chunks and the recording's full length in ms (later segments' positions in the lecture depend on it)
    # 1. Decode and clean (levelling waits until after speech detection, or it would boost the noise floor)
    audio = normalize_audio(path)

    # 2. Cut speech regions, dropping dead air; split any region longer than chunk_ms
    pieces: list[Piece] = []
    for start, end in find_speech(audio):
        begin = max(0, start - PAD_MS)
        region = cut(audio, begin, end + PAD_MS)
        for i in range(0, len(region), chunk_ms):
            part = cut(region, i, i + chunk_ms)
            pieces.append(Piece(part, begin + i, begin + i + len(part)))

    # 3. Pack consecutive pieces into groups of at most chunk_ms
    groups: list[list[Piece]] = []
    size = 0
    for piece in pieces:
        if not groups or size + len(piece.audio) > chunk_ms:
            groups.append([])
            size = 0
        groups[-1].append(piece)
        size += len(piece.audio)

    # 4. Join each group, and record where it sits and how it sounded
    chunks: list[SpeechChunk] = []
    previous_end = 0
    for group in groups:
        joined = reduce(lambda a, b: a.append(b, crossfade=0), [p.audio for p in group])
        start = group[0].start_ms
        chunks.append(SpeechChunk(level_audio(joined), start, start - previous_end, round(joined.dBFS, 1)))
        previous_end = group[-1].end_ms
    return chunks, len(audio)
