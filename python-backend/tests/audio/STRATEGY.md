# Backend and incremental-processing screening

**Completed screening results:** [results/strategy/VERDICT.md](results/strategy/VERDICT.md). Tiny is the leading candidate for further validation; no profile meets the full acceptance target.

The confirmed production direction is an offline-resilient recorder with hosted processing; see [DIRECTION.md](DIRECTION.md). Reliable segmented delivery and multi-user throughput take priority. Per-segment processing time (the original 2× target) remains a secondary benchmark alongside post-recording wait and paper/notes queue delay. WER, missing transcripts, memory and listening quality remain gates, not negotiable speed shortcuts. Production transcription remains Vosk.

## Reproduce

Run from `python-backend/`, after preparing the AMI/MUSAN fixtures in `BENCHMARK.md`:

```sh
sh tests/audio/prepare_whisper.sh
systemd-run --user --wait --pipe --working-directory="$PWD" \
  -p MemoryMax=4G -p MemorySwapMax=0 \
  taskset -c 0,2 sh tests/audio/run_strategy_experiments.sh
uv run --offline python -m tests.audio.summarize_strategy
```

Requires a C/C++ compiler, make, curl and uv. The preparation script installs CMake only in `.benchmark-data/whisper/tools`, builds Whisper.cpp v1.9.6 locally and downloads tiny/base English Q5_1 weights from a pinned Hugging Face revision. Source/model hashes are checked; models and tooling stay Git-ignored. The source and models use MIT licenses; see upstream `https://github.com/ggml-org/whisper.cpp/tree/v1.9.6` and `https://huggingface.co/ggerganov/whisper.cpp`. No hosted transcription API is used and no application dependency is added.

Choose CPUs on separate physical cores for your host. The measured configuration is two CPU threads, GPU disabled, beam size/best-of 5, English language. All candidate/control runs are sequential. The environment report records source/model/binary hashes, fixture hashes, affinity, memory/swap caps and Git revision/dirty state.

## Experiment matrix

Single-run screening on quiet and noisy 10-minute fixtures:

- Existing Vosk, whole upload, 30-second recognition windows (control).
- Vosk, whole upload, up-to-120-second recognition windows.
- Vosk, 120-second incremental uploads, original 30-second recognition windows.
- Quantized Whisper tiny/base English, whole upload, 30- and up-to-120-second recognition windows.

Storage chunks remain the existing 30-second chunks. Longer recognition windows join those speech chunks only for inference. They do **not** alter stored audio or provide a production mapping from recognized words back to storage chunks. A production backend/window change would need that alignment for timestamps, lecturer hints and retrieval.

## What is measured vs simulated

Source recordings are decoded once into PCM for consistent, lossless splitting across strategies. That initial source-decode time is reported separately. Each simulated upload is exported to WAV; preprocessing, ordinary storage encoding and recognition are timed. Thus this is a paired strategy comparison, not identical to the earlier AAC pipeline baseline or a real network upload test.

The incremental test does real per-segment processing, then replays a recording timeline: segment N becomes available when recording of that segment ends; service time is its measured pipeline time. It reports time to first result, post-recording wait and queue delay. Upload bandwidth, API/database/storage I/O, Android lifecycle, offline retries and real concurrent workers are excluded. Two-worker replay assumes contention-free service times and must not be claimed as measured throughput, especially with two-thread Whisper inference.

Vosk loads its model once before timing. Whisper loads once per uploaded segment and processes all its recognition windows in one CLI invocation; CLI startup and temporary recognition WAV exports are included. Cold/warm asymmetry is explicit and conservative for Whisper, not a claim of equivalent model lifecycle.

WER is computed across the complete fixture reference; no reference or hypothesis text is saved in tracked output. Boundary-specific word loss, hallucinations, overlapping-speaker quality and audio artifacts still require timestamp-aware checks/listening. Empty recognition output is not counted as an exception; WER captures missing words.

## Acceptance boundary

A promising screen is not deployment approval. Repeat candidates against a fresh repeated control on a quiet representative host, include the 29m50s fixture, measure end-to-end queue/storage/database costs and peak memory, validate a hard 1-GiB worker budget, and perform listening/boundary review. Do not promote a profile that wins noisy speed while regressing quiet accuracy.

`android-client/` currently contains only `.gitkeep`. The API already admits individual segment uploads before lecture finish; implementing a real mobile recorder, background uploader, retry queue and rotation strategy is a separate client milestone. This experiment does not pretend that client implementation exists.

## GitHub checkpoints

Tracking issue: https://github.com/deluxesande/rin/issues/8

Update it after screening completes, after repeated/long-case validation, and whenever a strategy is rejected or the plan changes. Commit the measured evidence before changing the production transcription backend.
