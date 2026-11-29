# Audio optimization direction

## Goal

Reduce per-segment latency by at least 2× on two CPU cores / 4 GiB, keep a worker within a 1-GiB memory budget, and avoid audio/transcription regression. Track post-recording wait, aggregate audio throughput, non-audio queue delay and WER separately; a gain in one is not acceptance for all.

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
4. Repeat promising candidates on a quiet representative host with long recordings, measured concurrent throughput and listening review before acceptance. Production transcription remains Vosk.

## GitHub update policy

Post to the optimization tracking issue at each measured milestone and whenever an approach is adopted, rejected or deferred. Each update should include the evidence, the trade-off and the next experiment. Commit reviewed source and path-sanitized measurements; never recordings, reference transcripts, models, secrets or generated graph output. Do not merge stacked feature/security branches as part of optimization work.
