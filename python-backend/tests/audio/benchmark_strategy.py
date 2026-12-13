"""Screen transcription backends, recognition windows and simulated incremental uploads.

Public fixture transcripts exist only in memory / temporary files, never in the report.
"""

import argparse
import hashlib
import json
import resource
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from pydub import AudioSegment

import settings
from workers.config import cpu_limit
from services.ai import transcription
from services.audio import chunking
from services.audio.encoding import encode_all
from tests.audio.benchmark import load_cases, word_error_rate
from tests.benchmark_events import emit, phase


def recognition_windows(chunks: list[AudioSegment], window_ms: int) -> list[AudioSegment]:
    windows: list[AudioSegment] = []
    for chunk in chunks:
        if windows and len(windows[-1]) + len(chunk) <= window_ms:
            windows[-1] = windows[-1].append(chunk, crossfade=0)
        else:
            windows.append(chunk)
    return windows


def replay_queue(durations_ms: list[int], processing_seconds: list[float], workers: int) -> dict:
    if len(durations_ms) != len(processing_seconds) or not durations_ms or workers < 1:
        raise ValueError("Queue replay requires matching nonempty measurements and positive workers")
    free = [0.0] * workers
    arrival = 0.0
    completions = []
    waits = []
    for duration, processing in zip(durations_ms, processing_seconds):
        arrival += duration / 1000
        slot = min(range(workers), key=lambda i: free[i])
        start = max(arrival, free[slot])
        waits.append(start - arrival)
        free[slot] = start + processing
        completions.append(free[slot])
    return {"workers": workers, "first_result_seconds": round(min(completions), 3),
        "post_recording_wait_seconds": round(max(0, max(completions) - arrival), 3),
        "max_audio_queue_seconds": round(max(waits), 3)}


def whisper_transcribe(chunks: list[AudioSegment], binary: Path, model: Path, threads: int) -> list[str]:
    if not chunks:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        command = [str(binary), "-m", str(model), "-t", str(threads), "-p", "1", "-l", "en",
            "-ng", "-nt", "-oj", "-bs", "5", "-bo", "5"]
        for i, chunk in enumerate(chunks):
            source = folder / f"{i}.wav"
            chunk.export(source, format="wav")
            command.extend(["-f", str(source), "-of", str(folder / str(i))])
        # Capture library logs/results so no transcript reaches the terminal or tracked output.
        subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=1800)
        return [" ".join(row["text"] for row in json.loads((folder / f"{i}.json").read_text())["transcription"])
            for i in range(len(chunks))]


def measure(audio: Path, reference: str | None, upload_seconds: int, recognition_seconds: int,
            backend: str, binary: Path | None, model: Path | None, threads: int) -> dict:
    # Decode a source fixture once to lossless PCM; upload/network behavior is replayed, not live.
    start = time.perf_counter()
    with phase("Decode source"):
        raw = chunking.ffmpeg(["-i", str(audio), "-vn"])
        source = AudioSegment(data=raw, sample_width=2, frame_rate=chunking.SAMPLE_RATE, channels=1)
    source_decode_seconds = time.perf_counter() - start
    segment_ms = upload_seconds * 1000 if upload_seconds else len(source)
    texts: list[str | None] = []
    segments = []
    cpu_start = resource.getrusage(resource.RUSAGE_SELF)
    children_start = resource.getrusage(resource.RUSAGE_CHILDREN)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for offset in range(0, len(source), segment_ms):
            part = chunking.cut(source, offset, offset + segment_ms)
            recording = folder / "segment.wav"
            part.export(recording, format="wav")
            started = time.perf_counter()
            with phase("Chunk and clean"):
                chunks, duration_ms = chunking.chunk_audio(recording)
            with phase("Encode Opus"):
                encode_all([chunk.audio for chunk in chunks], folder)
            with phase("Build recognition windows"):
                windows = recognition_windows([chunk.audio for chunk in chunks], recognition_seconds * 1000)
            transcribe_start = time.perf_counter()
            if backend == "vosk":
                with phase("Transcribe (Vosk)"):
                    result = transcription.transcribe_all(windows)
            else:
                assert binary is not None and model is not None
                with phase("Transcribe (Whisper)"):
                    result = whisper_transcribe(windows, binary, model, threads)
            ended = time.perf_counter()
            texts.extend(result)
            segments.append({"offset_ms": offset, "duration_ms": duration_ms, "storage_chunks": len(chunks),
                "recognition_windows": len(windows), "speech_ms": sum(len(chunk.audio) for chunk in chunks),
                "pipeline_seconds": round(ended - started, 4),
                "transcribe_seconds": round(ended - transcribe_start, 4)})
    cpu_end = resource.getrusage(resource.RUSAGE_SELF)
    children_end = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (cpu_end.ru_utime + cpu_end.ru_stime - cpu_start.ru_utime - cpu_start.ru_stime
        + children_end.ru_utime + children_end.ru_stime - children_start.ru_utime - children_start.ru_stime)
    durations = [segment["duration_ms"] for segment in segments]
    processing = [segment["pipeline_seconds"] for segment in segments]
    report = {"audio": audio.name, "duration_ms": len(source), "segments": segments,
        "total_pipeline_seconds": round(sum(processing), 4), "cpu_seconds": round(cpu, 4),
        "source_decode_seconds": round(source_decode_seconds, 4),
        "failed_transcripts": sum(text is None for text in texts),
        "queue_replays": [replay_queue(durations, processing, count) for count in [1, 2]]}
    if reference is not None:
        with phase("Score transcript"):
            report["word_error_rate"] = round(word_error_rate(reference, " ".join(text or "" for text in texts)), 4)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--backend", choices=["vosk", "whisper"], default="vosk")
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--upload-seconds", type=int, default=0, help="0: whole recording; otherwise simulate shorter uploads")
    parser.add_argument("--recognition-seconds", type=int, choices=[30, 60, 120], default=30)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.runs < 1 or args.upload_seconds < 0 or args.threads < 1:
        parser.error("Runs/threads must be positive; upload seconds must be nonnegative")
    upload = f"{args.upload_seconds}s uploads" if args.upload_seconds else "whole upload"
    label = f"Strategy · {args.backend} · {args.recognition_seconds}s windows · {upload}"
    emit("progress", label=label)
    if args.backend == "whisper":
        if args.threads > cpu_limit():
            parser.error("Whisper threads must not exceed the effective available CPUs")
        if not args.binary or not args.binary.is_file() or not args.model or not args.model.is_file():
            parser.error("Whisper requires existing --binary and --model files")
        args.binary, args.model = args.binary.resolve(), args.model.resolve()
    else:
        with phase("Load Vosk model"):
            transcription.check_config()
    report = {"backend": args.backend, "upload_seconds": args.upload_seconds,
        "recognition_seconds": args.recognition_seconds, "threads": args.threads if args.backend == "whisper" else 1,
        "model": args.model.name if args.model else settings.VOSK_MODEL,
        "model_sha256": hashlib.sha256(args.model.read_bytes()).hexdigest() if args.model else None,
        "whisper_cli_startup_included": args.backend == "whisper", "vosk_preloaded": args.backend == "vosk",
        "queue_replay_is_simulated": True,
        "queue_replay_assumes_contention_free_service_times": True,
        "upload_network_and_database_costs_included": False, "complete": False, "cases": []}
    cases = load_cases(args.manifest)
    for case, (audio, reference) in enumerate(cases, 1):
        runs = []
        for run in range(args.runs):
            emit("progress", label=f"{label} · case {case}/{len(cases)} · run {run + 1}/{args.runs}")
            runs.append(measure(audio, reference, args.upload_seconds, args.recognition_seconds,
                args.backend, args.binary, args.model, args.threads))
            print(f"{audio.name}: {runs[-1]['total_pipeline_seconds']} s, WER {runs[-1].get('word_error_rate')}", flush=True)
            report["cases"].append({"audio": audio.name, "runs": runs.copy(),
                "median_seconds": statistics.median(run["total_pipeline_seconds"] for run in runs)})
            args.output.write_text(json.dumps(report, indent=2) + "\n")
            report["cases"].pop()
        report["cases"].append({"audio": audio.name, "runs": runs,
            "median_seconds": statistics.median(run["total_pipeline_seconds"] for run in runs)})
    report["complete"] = True
    report["peak_python_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report["max_child_rss_kib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
