# Dedicated paper/notes lane benchmark

Compare two mixed workers with two audio-only workers plus one paper/notes worker. Unlike [priority borrowing](PRIORITY_BORROW_BENCHMARK.md), the paper/notes worker cannot get stuck running audio. The trial tests whether the added worker can keep every measured paper wait at **2 seconds or less** while retaining **at least 90%** of the two-worker mixed median burst audio throughput on the same cores. These are trial gates, not production SLOs.

## Reproduce

Use the same local PostgreSQL, MinIO, and Vosk setup as the [concurrent lecture pool benchmark](LECTURE_POOL_BENCHMARK.md). Prepare four consecutive 35-second AAC clips from the quiet AMI-derived fixture; use all four in order for each of three overlapping lectures. The harness replays uploads at an accelerated pace, not in real recording time.

```sh
fixtures=$(mktemp -d)
for i in 0 1 2 3; do
  ffmpeg -nostdin -v error -ss "$((i * 35))" -i .benchmark-data/quiet-10m.m4a \
    -t 35 -c:a aac "$fixtures/s$i.m4a"
done
for mode in mixed dedicated dedicated mixed mixed dedicated; do
  systemd-run --user --wait --pipe --working-directory="$PWD" \
    -p MemoryMax=4G -p MemorySwapMax=0 -E S3_PUBLIC_ENDPOINT=localhost:9000 \
    taskset -c 0,2 uv run --offline --env-file .env python -m tests.jobs.benchmark_lecture_pool \
    --mode "$mode" --segment-interval 8 --paper-offsets 3 7 12 19 27 37 48 59 \
    --segments "$fixtures/s0.m4a" "$fixtures/s1.m4a" "$fixtures/s2.m4a" "$fixtures/s3.m4a"
done
```

Run from `python-backend/`. Pick CPUs from distinct physical cores with `lscpu -e=CPU,CORE`. The 4 GiB cap and CPU affinity apply to the benchmark process and its workers, not to PostgreSQL and MinIO in separately launched Docker containers. Keep local services running and do not run two benchmark instances at once. Each trial uses a throwaway database and bucket. Gemini generation and embedding still use the same deterministic 250 ms stubs. The API and worker jobs verify all declared segments and all notes complete, without failures or retries.

The first three waves target 0, 8 and 16 seconds from first upload submission. The simulated recording ends at 24 seconds; the final wave is held for 2 seconds after the finish requests. The first paper is submitted after observing both audio slots busy, and the subsequent offsets are relative to that first probe. JSON records the actual submission times, measured just before confirming the uploads. A probe overlapping notes is counted only if its submission timestamp falls between a notes claim and that job's first observed completion, with 250 ms completion polling.

Burst throughput counts all audio completed from first wave submission through the last observed audio completion. Paced-window throughput counts only audio observed complete before the synthetic recording ends, divided by that roughly 24-second window; it does not establish long-run steady-state capacity. Backlog drain starts at the last audio or paper upload confirmation request, whichever is later. CPU time and peak memory come from each transient systemd service summary and include harness startup and teardown, but exclude the separate database and object store. CPU-seconds per audio hour is a local compute-cost proxy, not a hosting estimate.

## Results

**The dedicated lane passed both gates on two physical cores. Keep it as a deployment candidate, not the default.** Three paired repetitions, alternating order, on a shared Ryzen 7 PRO 2700U host with the 4 GiB cap and swap disabled for the benchmark service. No four-core comparison was needed because the candidate passed the two-core throughput gate. See [per-run results](dedicated-lane-results.json) for each paper wait, actual submissions, fixture hashes, and resource limits.

| Metric | Two mixed workers | Two audio + one paper/notes |
|---|---:|---:|
| Paper waits over 2 seconds | 17/27 | 0/27 |
| Worst paper wait across all runs | 13.37 s | 1.00 s |
| Median burst audio-hours / wall-hour | 7.22 | 8.46 |
| Median paced-window audio-hours / wall-hour | 5.84 | 7.29 |
| Transcript ready after recording, median of run maxima | 34.23 s | 25.66 s |
| Notes ready after recording, median of run maxima | 35.00 s | 27.19 s |
| Notes queue wait, median of run maxima | 0.66 s | 0.93 s |
| Median backlog drain after last upload | 1.07 s | 0.81 s |
| Median CPU-seconds per audio hour | 983 | 919 |
| Median peak benchmark memory | 772 MiB | 869 MiB |

Dedicated retained **117%** of mixed median burst throughput and cost **about 96 MiB** of additional peak benchmark memory. All 72 audio segments, 54 papers, and 18 notes jobs completed across the six measured runs, with zero retries. The late paper probe often outlasted audio, so the all-job backlog drain metric chiefly describes the last probe in this workload; use the transcript row for audio tail latency.

No paper probe landed inside an observed notes claim-to-completion interval. The wait gate therefore demonstrates isolation from **audio** work, not a guarantee when paper and notes compete for their shared worker. Repeat with longer, realistically paced traffic and explicit paper/notes contention (using representative external-call latency) on a quiet host. Agree on a memory and compute budget before recommending even an opt-in deployment policy. [Return to the audio optimization handoff](../AUDIO_OPTIMIZATION.md).
