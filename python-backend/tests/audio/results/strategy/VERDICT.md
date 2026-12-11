# Strategy screening verdict — 2026-11-29

## Decision

**Prioritize Whisper tiny plus incremental delivery for further validation; do not switch production transcription yet.** The two-core 2× target is still not met across all fixtures. Bounded worker configuration is implemented separately; mixed handlers remain the default and role splitting is opt-in.

The seven profiles below were measured sequentially with two CPU cores by affinity, a 4-GiB memory cap and no swap. They are **single-run screens on a shared host**, not controlled acceptance measurements. Maximum cgroup memory over the matrix was 573,448,192 bytes (546.9 MiB), with no OOM events. Neither this aggregate high-water mark nor RSS figures establish a hard per-worker memory guarantee under concurrency.

## Backend and recognition windows

Both fixtures contain ten minutes of audio. Each cell shows pipeline seconds / WER. Source-fixture decode is excluded; consistent lossless WAV input is used for segment processing. Vosk is preloaded; Whisper CLI/model startup and temporary recognition WAV export are included.

| Backend / recognition window | Quiet | Noisy |
|---|---:|---:|
| Vosk / 30 s control | 148.73 s / 48.41% | 210.92 s / 75.84% |
| Vosk / 120 s | 129.07 s / 49.08% | 167.54 s / 77.10% |
| Whisper tiny Q5_1 / 30 s | 112.43 s / 32.47% | 82.88 s / 63.67% |
| Whisper tiny Q5_1 / 120 s | 84.79 s / 33.72% | 81.45 s / 68.20% |
| Whisper base Q5_1 / 30 s | 180.94 s / 29.95% | 336.38 s / 54.36% |
| Whisper base Q5_1 / 120 s | 220.42 s / 29.95% | 196.62 s / 58.31% |

### Approach decisions

- **Whisper tiny: continue.** Accuracy improved on both fixtures. With 120-second recognition windows, speedup was 1.75× quiet / 2.59× noisy, still below 2× on quiet. Thirty-second windows retained better noisy accuracy than 120-second windows. Next test greedy/smaller-beam decoding against a fresh repeated control; there is accuracy headroom relative to Vosk, but no permission to sacrifice it blindly.
- **Whisper base: defer for the low-latency path.** It improved accuracy most, but was too slow for this CPU budget. It may be worth an explicit accuracy-first/offline tier later, not an automatic default.
- **Longer Vosk recognition windows: reject as the default.** The modest speed gains came with worse quiet and noisy WER. Storage chunks were unchanged, but timestamp mapping for longer recognition windows would still need production work.
- **No production backend promotion.** Long-case, repeatability, listening, silence/hallucination and per-chunk alignment checks remain outstanding. No profile passed the full acceptance target.

### Latency is not throughput

Whisper used two inference threads; Vosk was serial. Quiet tiny/30 used 215.61 CPU-seconds versus Vosk's 151.39, despite lower wall time. Tiny/120 used 164.10 CPU-seconds quiet and 146.96 noisy. Do not infer concurrent-user capacity or two-worker throughput from these latency ratios. A two-thread recognizer should not simply be multiplied by two audio workers on two CPUs.

## Incremental Vosk processing

Using 120-second uploads and the existing 30-second recognition windows:

| Measurement | Quiet | Noisy |
|---|---:|---:|
| Total measured pipeline work | 146.15 s | 156.59 s |
| Simulated wait after recording ends | 27.32 s | 36.67 s |
| Whole-upload control wait | 148.73 s | 210.92 s |
| Simulated first result from recording start | 151.75 s | 145.25 s |
| WER | 49.50% | 75.34% |

This is promising for **perceived latency**: processing can run during recording instead of beginning after the lecture. However, quiet WER worsened by 1.09 percentage points, so naive segmentation does not pass the quality gate. Investigate boundary retention and per-segment preprocessing differences before adopting it.

Arrival times were replayed using measured segment service times; there was no actual paced Android recording, upload bandwidth, API/database/storage path or concurrent-worker measurement. `android-client/` is only a placeholder. Do not call the simulated 27–37-second waits production performance.

## Implemented vs pending

Implemented and pushed:

- `WORKER_MODE=mixed|split` and bounded `WORKER_PROCESSES`, with affinity/ancestor-cgroup-aware limits.
- Role-specific resource checks and supervised pool/process-group shutdown.
- Reproducible local Whisper preparation, backend/window/upload-strategy measurement and path-safe result preservation.
- All 26 active backend checks pass; Pyright reports zero errors.

Next measured milestone:

1. Test tiny's decoder beam/greedy settings and one-vs-two inference threads; measure queue throughput as well as latency. Repeat surviving candidates on the same quiet host, including the 29m50s case.
2. Design the real recorder/uploader with durable retries and segment closure. Use timestamp-aware overlap/deduplication or boundary-aware rotation only after measuring word retention; do not apply text-only heuristic deduplication.
3. Keep stored chunks separate from recognition windows, with explicit word-to-source-time alignment for hints/retrieval before any production change.
4. Run a real end-to-end burst test under the deployment caps and complete listening/accuracy review before selecting a backend or enabling split workers by default.

Raw measurements, environment/model/source/binary hashes and cgroup events are alongside this report. Tracking and approach changes: https://github.com/deluxesande/rin/issues/8
