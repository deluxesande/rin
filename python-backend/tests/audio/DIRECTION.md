# Audio optimization direction

## Goal

Build an offline-resilient desktop recorder backed by hosted processing. Prioritize reliable segmented delivery, multi-user throughput, predictable cost and short end-to-end post-recording waits without audio/transcription regression.

**Confirmed direction change:** the original 2× single-segment latency target is now a secondary benchmark, not the primary production acceptance gate. Two CPU cores / 4 GiB remains a reproducible worker test envelope, not a universal desktop or server specification. Retain the 1-GiB worker memory-budget check; shared services and concurrent workers need separate capacity measurements.

Keep recording, a durable local upload queue and result caching on the client. Keep authentication, private object storage, shared data, transcription and AI notes/papers on the hosted backend. Do not bundle PostgreSQL, MinIO and the full authentication service into each desktop installation. Local transcription is a possible later privacy/offline option, not a second production architecture to build now.

## Completed evidence

See [results/VERDICT.md](results/VERDICT.md) and the raw JSON alongside it.

- Capped baseline completed: 161 s quiet 10m, 165 s noisy 10m, 622 s noisy 29m50s; 508.4 MiB peak cgroup memory.
- Split-worker experiment: paper/notes queue wait fell from ~151 s to <1 s; both audio jobs took 253 s instead of 154 s.
- Decoder beam reductions did not pass the overall speed/accuracy gate.

## Approaches dropped or deferred

| Approach | Decision | Evidence / reason |
|---|---|---|
| FFmpeg-pass fusion as the primary 2× strategy | Deferred | Vosk dominates processing time; FFmpeg alone cannot meet the target |
| Two-thread Vosk as the default | Not adopted | Inconsistent gains below 2×; consumes both CPUs |
| Narrower Vosk decoding beams | Rejected for deployment | Quiet accuracy worsened; no profile passed both fixtures |
| Mandatory one-audio/one-non-audio allocation | Not adopted as a universal policy | Improves responsiveness but reduces audio backlog throughput |
| Longer Vosk recognition windows | Rejected as default | WER worsened on quiet and noisy fixtures |
| Whisper base on the low-latency path | Deferred | Better accuracy, but too slow on two cores |
| Naive 120-second uploads | Not accepted yet | Lower simulated final wait, but quiet WER regressed |

## Current work

1. **Implemented:** bounded, affinity/cgroup-aware worker allocation and opt-in split policy, with startup and shutdown checks. Defaults remain mixed-role, capped at two processes; see `../../WORKERS.md`. All 26 active backend checks pass.
2. **Screened:** quantized Whisper.cpp tiny/base English models, with 30/120-second recognition windows. Tiny improves accuracy and is the next candidate for greedy/beam and one-vs-two-thread tests; base is deferred for low latency. No profile meets 2× across both fixtures. See `results/strategy/VERDICT.md` and `STRATEGY.md`.
3. **Simulated:** 120-second uploads lower estimated post-recording wait to 27–37 s, but quiet WER regressed. `android-client/` is only `.gitkeep`; a real durable recorder/uploader, boundary/preprocessing parity, network/database costs and timestamp alignment remain separate work.
4. Backend selection remains pending production-shaped workload tests. Production transcription remains Vosk; single-job speedups are not evidence of multi-user capacity.

## Next implementation order

1. **Reliable segmented delivery:** establish an executable end-to-end contract before building the UI. Cover interrupted/offline uploads, durable retries, duplicate confirmations, ordering, ownership, lecture closure and restart recovery. Retain local recordings until durable server acceptance is verified. Define finish/admission semantics so delayed retries cannot silently lose segments or leave notes incomplete.
2. **Concurrent hosted workloads:** measure simultaneous lectures and bursts with bounded worker pools while paper/notes jobs compete. Exercise worker termination, stale-job recovery and backlog draining. Include real storage/database costs; stub external AI only when explicitly measuring scheduling rather than cloud latency.
3. **Transcription selection:** compare Vosk and Whisper tiny under that same workload, including one-vs-two inference threads. Choose on accuracy, sustained throughput, CPU-seconds per audio hour and user-visible wait, not isolated wall time. Repeat promising candidates on a quiet representative host with long recordings, listening and timestamp/boundary checks.
4. **Client implementation:** build the recorder and durable upload queue against the verified contract, then run real paced recording/upload acceptance tests. `android-client/` remains a placeholder; the desktop recorder does not exist yet.

## Production acceptance measurements

- End-to-end post-recording wait and paper/notes queue delay, including tail latency.
- Sustained completed audio-hours per wall-clock hour, backlog growth/drain time and supported concurrent recordings.
- CPU-seconds, peak worker/pool memory and storage use per recorded hour; translate to hosting cost only against a stated deployment price.
- Upload/job failure and retry rates, duplicate safety, recording retention, recovery after process/app restart and durable completion.
- WER, missing speech, silence/hallucination behavior and word-to-source-time alignment; no speed gain bypasses quality review.

Numeric production SLOs, expected concurrent-user load and cost limits still need to be agreed from these measurements; do not invent or claim them. Existing single-run strategy results remain screening evidence, not production acceptance.

## GitHub update policy

Post to the optimization tracking issue at each measured milestone and whenever an approach is adopted, rejected or deferred. Each update should include the evidence, the trade-off and the next experiment. Commit reviewed source and path-sanitized measurements; never recordings, reference transcripts, models, secrets or generated graph output. Do not merge stacked feature/security branches as part of optimization work.
