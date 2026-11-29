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

## Current work

1. **Implemented:** bounded, affinity/cgroup-aware worker allocation and opt-in split policy, with startup and shutdown checks. Defaults remain mixed-role, capped at two processes; see `../../WORKERS.md`. All 26 active backend checks pass.
2. **Running:** compare quantized Whisper.cpp tiny/base English models against Vosk under identical resource limits. The local build and pinned model hashes are verified; reproduction and measurement boundaries are in `STRATEGY.md`. Keep alternative models and binaries local and Git-ignored; no production backend switch without evidence.
3. **Running as a backend experiment:** measure 120-second incremental uploads and 120-second recognition windows separately from storage chunking. `android-client/` currently contains only `.gitkeep`; this phase simulates recording arrivals rather than shipping a nonexistent recording app. Network/database costs and timestamp-alignment acceptance remain separate follow-up work.
4. Repeat promising candidates on a quiet representative host with long recordings and listening review before acceptance.

## GitHub update policy

Post to the optimization tracking issue at each measured milestone and whenever an approach is adopted, rejected or deferred. Each update should include the evidence, the trade-off and the next experiment. Commit reviewed source and path-sanitized measurements; never recordings, reference transcripts, models, secrets or generated graph output. Do not merge stacked feature/security branches as part of optimization work.
