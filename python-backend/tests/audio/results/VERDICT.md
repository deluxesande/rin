# Audio optimization experiment verdict — 2026-11-29

## Decision

**Do not replace the production decoder or claim the 2× target is met.** Neither decoder profile meets the latency and transcription non-regression requirements across both screening fixtures. The worker split fixes non-audio responsiveness at the cost of audio queue time and throughput; keep it an explicit experiment until that trade-off is accepted.

All experiments ran with affinity to CPUs 0 and 2 (different physical cores on this host), a 4-GiB cgroup memory cap and no swap. They were sequential, not concurrent with one another. This is a shared host, not a dedicated 2-core machine: unrelated services remained active, and substantial baseline timing variation means speed ratios are screening evidence, not a controlled production guarantee. Git revision: `900544e`; benchmark tooling was uncommitted. Environment and fixture hashes are in `experiment-environment.json`.

## Capped baseline

Three repetitions, Vosk small English 0.15, existing pipeline:

| Fixture | Median pipeline time | WER range |
|---|---:|---:|
| Quiet 10m | 161.33 s | 49.24–49.41% |
| Noisy 10m | 164.93 s | 76.01–76.26% |
| Noisy 29m50s | 621.51 s | 65.62–65.72% |

Peak cgroup memory: **533,184,512 bytes (508.4 MiB)**, no OOM events. The baseline times exclude queue delay, storage, database work, model initialization and reference scoring. Transcription remains dominant. Poor absolute WER is an existing product issue; preserving it is not proof of usable transcription.

The original Python WER scorer made the entire benchmark run much longer than the pipeline timings. The new bit-vector scorer computes the same word-level Levenshtein distance; it passed 300 deterministic randomized comparisons against the original recurrence. Scoring remains outside measured pipeline time. Future runs also checkpoint measurements after each repetition.

## Queue scheduling

Two real 10-minute audio jobs plus one paper and one notes job, with the latter queued once the audio workers were busy. Temporary database and MinIO bucket; real worker handlers. Only Gemini generation/embedding are stubbed (250 ms/call). Queue and completion figures come from one run per topology, not a latency distribution.

| Measurement | Two mixed workers | One audio + one paper/notes worker |
|---|---:|---:|
| Paper queue wait | 150.639 s | 0.114 s |
| Notes queue wait | 151.289 s | 0.708 s |
| First audio completion from queue | 150.882 s | 129.665 s |
| Second audio queue wait | 0.044 s | 129.637 s |
| Both audio jobs complete | 154.156 s | 253.053 s |

The split is a **responsiveness policy**, not a 2× audio optimization. It prevents paper/notes starvation under audio saturation but reduces simultaneous audio capacity. It cannot preempt an audio job already running. Real Gemini delays and production arrival patterns are not represented.

## Decoder screening

A fresh control was run before the variants, with three repetitions per fixture. Variants load the same model assets through a temporary model directory with only beam/max-active changed; the original model config is untouched.

| Decoder | Quiet median / speedup | Noisy median / speedup | Quality result |
|---|---:|---:|---|
| Control: beam 10, max-active 3000 | 126.60 s / 1× | 138.25 s / 1× | Existing accuracy |
| Beam 8, max-active 2000 | 103.01 s / 1.23× | 84.37 s / 1.64× | Quiet and noisy WER exceed control's observed range |
| Beam 6, max-active 1000 | 96.36 s / 1.31× | 68.86 s / 2.01× | Quiet WER worsens to 50.17–50.50% |

Neither variant passes both fixtures. Beam 6's noisy-only 2.01× result is not an overall win. Screening rejects any failed transcript and candidate WER above the control's observed worst WER; this conservative gate is not a formal statistical non-inferiority test. No variant was promoted, and long-recording/listening validation is unnecessary for these already-rejected profiles.

## Next implementation boundary

1. Keep the existing decoder. Do not spend the 2× latency effort on FFmpeg-pass fusion while transcription dominates.
2. If subsecond non-audio queueing is the priority, implement an **opt-in bounded audio/non-audio worker allocation**, including affinity/cgroup-aware counts, startup checks by role and shutdown tests. Do not silently switch all deployments to one audio worker.
3. A credible 2× audio improvement now needs a different transcription strategy/backend or an explicit accuracy/latency trade-off, not these beam reductions. Evaluate any alternative against these same reference fixtures before adopting it. No new model or dependency was installed in this experiment.
4. Before acceptance, repeat on an otherwise quiet representative host, run burst/concurrent-user trials, include storage/database latency, and perform listening review and long-case validation for any surviving candidate.

## Verification

- All **24 backend check scripts pass** with `S3_PUBLIC_ENDPOINT=localhost:9000 sh tests/run_all.sh` (the saved LAN endpoint was unreachable from this host; no `.env` edits).
- Pyright: **0 errors**.
- Production worker and transcription source files unchanged.
- Raw measurements in this directory contain no transcript text or recording data.
