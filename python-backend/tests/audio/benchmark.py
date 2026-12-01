"""Measure Rin's audio pipeline without database or object-storage dependencies.

Run from python-backend: uv run python -m tests.audio.benchmark --manifest path/to/cases.json
"""

import argparse
import json
import re
import resource
import statistics
import tempfile
import time
from pathlib import Path

from services.ai.transcription import check_config, transcribe_all
from services.audio import chunking
from services.audio.encoding import encode_all
from tests.benchmark_events import emit, phase


def word_error_rate(reference: str, hypothesis: str) -> float:
    expected = re.findall(r"[a-z0-9]+", reference.lower())
    actual = re.findall(r"[a-z0-9]+", hypothesis.lower())
    if not expected:
        raise ValueError("Reference transcript must contain words")
    # Myers bit-vector Levenshtein: exact word edits without a quadratic Python loop.
    masks: dict[str, int] = {}
    for i, word in enumerate(expected):
        masks[word] = masks.get(word, 0) | (1 << i)
    positive = (1 << len(expected)) - 1
    negative = 0
    distance = len(expected)
    high_bit = 1 << (len(expected) - 1)
    for word in actual:
        equal = masks.get(word, 0)
        vertical = equal | negative
        horizontal = (((equal & positive) + positive) ^ positive) | equal
        plus = negative | ~(horizontal | positive)
        minus = positive & horizontal
        distance += bool(plus & high_bit) - bool(minus & high_bit)
        plus = (plus << 1) | 1
        minus <<= 1
        positive = minus | ~(vertical | plus)
        negative = plus & vertical
    return distance / len(expected)


def load_cases(manifest: Path) -> list[tuple[Path, str | None]]:
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("Manifest must be a non-empty array")
    cases = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("audio"), str):
            raise ValueError("Each case needs an audio path")
        audio = (manifest.parent / entry["audio"]).resolve()
        if not audio.is_file():
            raise FileNotFoundError(audio)
        reference = entry.get("reference")
        if reference is not None:
            if not isinstance(reference, str):
                raise ValueError("Reference must be a text-file path")
            reference = (manifest.parent / reference).read_text(encoding="utf-8").strip()
            if not reference:
                raise ValueError(f"Empty reference for {audio}")
        cases.append((audio, reference))
    return cases


def measure(audio: Path, reference: str | None) -> dict:
    ffmpeg_seconds: list[float] = []
    original_ffmpeg = chunking.ffmpeg

    def timed_ffmpeg(args: list[str], data: bytes | None = None) -> bytes:
        start = time.perf_counter()
        try:
            return original_ffmpeg(args, data)
        finally:
            ffmpeg_seconds.append(time.perf_counter() - start)

    # Only this single-process benchmark patches the module; production workers are unchanged.
    chunking.ffmpeg = timed_ffmpeg
    cpu_start = resource.getrusage(resource.RUSAGE_SELF)
    children_start = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            start = time.perf_counter()
            with phase("Chunk and clean"):
                chunks, duration_ms = chunking.chunk_audio(audio)
            chunk_seconds = time.perf_counter() - start
            start = time.perf_counter()
            with phase("Encode Opus"):
                files = encode_all([chunk.audio for chunk in chunks], Path(tmp))
            encode_seconds = time.perf_counter() - start
            start = time.perf_counter()
            with phase("Transcribe (Vosk)"):
                texts = transcribe_all([chunk.audio for chunk in chunks])
            transcribe_seconds = time.perf_counter() - start
            output_bytes = sum(file.stat().st_size for file in files)
    finally:
        chunking.ffmpeg = original_ffmpeg

    cpu_end = resource.getrusage(resource.RUSAGE_SELF)
    children_end = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_seconds = (cpu_end.ru_utime + cpu_end.ru_stime - cpu_start.ru_utime - cpu_start.ru_stime
                   + children_end.ru_utime + children_end.ru_stime - children_start.ru_utime - children_start.ru_stime)
    total_seconds = chunk_seconds + encode_seconds + transcribe_seconds
    result = {
        "duration_ms": duration_ms,
        "chunks": len(chunks),
        "speech_ms": sum(len(c.audio) for c in chunks),
        "output_bytes": output_bytes,
        "chunk_seconds": round(chunk_seconds, 4),
        "ffmpeg_pass_seconds": [round(t, 4) for t in ffmpeg_seconds],
        "encode_seconds": round(encode_seconds, 4),
        "transcribe_seconds": round(transcribe_seconds, 4),
        "total_seconds": round(total_seconds, 4),
        "cpu_seconds": round(cpu_seconds, 4),
        "cpu_cores_used": round(cpu_seconds / total_seconds, 2) if total_seconds else 0,
        "failed_transcripts": sum(text is None for text in texts),
    }
    if reference is not None:
        with phase("Score transcript"):
            result["word_error_rate"] = round(word_error_rate(reference, " ".join(t or "" for t in texts)), 4)
    return result


def main(label: str = "Vosk baseline") -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--manifest", type=Path, help="JSON array of {audio, reference?} paths, relative to manifest")
    inputs.add_argument("--audio", type=Path, help="One recording for a smoke benchmark")
    parser.add_argument("--runs", type=int, default=3, help="Measured repetitions per case (default: 3)")
    parser.add_argument("--output", type=Path, help="Write measurements as JSON (never includes transcript text)")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    cases = load_cases(args.manifest) if args.manifest else [(args.audio.resolve(), None)]
    if args.audio and not args.audio.is_file():
        parser.error(f"Recording not found: {args.audio}")

    emit("progress", label=label)
    with phase("Load Vosk model"):  # Excluded from per-segment latency.
        check_config()
    results = []
    for case, (audio, reference) in enumerate(cases, 1):
        runs = []
        for run in range(args.runs):
            emit("progress", label=f"{label} · case {case}/{len(cases)} · run {run + 1}/{args.runs}")
            runs.append(measure(audio, reference))
            print(f"{audio.name}: run {run + 1}/{args.runs}: {runs[-1]['total_seconds']} s", flush=True)
            if args.output:
                checkpoint = {"complete": False, "runs_per_case": args.runs, "cases": results,
                    "in_progress": {"audio": str(audio), "runs": runs}}
                args.output.with_suffix(".partial.json").write_text(json.dumps(checkpoint, indent=2) + "\n")
        results.append({"audio": str(audio), "runs": runs,
                        "median_seconds": round(statistics.median(r["total_seconds"] for r in runs), 4)})
        print(f"{audio}: {results[-1]['median_seconds']} s median / {runs[0]['duration_ms'] / 1000:.1f} s audio")

    # ru_maxrss is a process-lifetime high-water mark, not per-case RSS; FFmpeg is a separate child.
    usage = resource.getrusage(resource.RUSAGE_SELF)
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    report = {"complete": True, "model": "offline Vosk", "runs_per_case": args.runs,
              "peak_python_rss_kib": usage.ru_maxrss,
              "max_ffmpeg_child_rss_kib": child.ru_maxrss,
              "cases": results}
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Results: {args.output}")
    else:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
