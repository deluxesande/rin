# Paper queue wait during active lecture notes

The [dedicated lane trial](DEDICATED_LANE_BENCHMARK.md) isolated paper from audio, but none of its paper probes overlapped notes. This follow-up isolates that missing case. It holds the worker layout fixed at two audio workers plus one shared paper/notes worker and varies only the stubbed notes generation delay.

## Reproduce

Prepare the AAC fixtures and local Vosk/PostgreSQL/MinIO setup from the [dedicated lane recipe](DEDICATED_LANE_BENCHMARK.md#reproduce). Run from `python-backend/`:

```sh
for delay in 0.25 3 3 0.25 0.25 3; do
  systemd-run --user --wait --pipe --working-directory="$PWD" \
    -p MemoryMax=4G -p MemorySwapMax=0 -E S3_PUBLIC_ENDPOINT=localhost:9000 \
    taskset -c 0,2 uv run --offline --env-file .env python -m tests.jobs.benchmark_lecture_pool \
    --mode dedicated --note-probe --notes-stub-seconds "$delay" \
    --segment-interval 8 --paper-offsets 3 7 12 \
    --segments "$fixtures/s0.m4a" "$fixtures/s1.m4a" "$fixtures/s2.m4a"
done
```

Run sequentially on two distinct physical cores with the database and object store outside the benchmark service's limits. Each run uses three concurrent lectures and three 35-second speech segments per lecture. The harness accelerates arrival pacing to eight seconds per wave and holds the final wave for two seconds after the simulated recording end. Paper extraction and all embedding calls still use the 250 ms stub. The 3-second notes stub is a sensitivity test, not a measurement or forecast of Gemini latency.

The harness sends four background paper probes during the lecture upload waves. For the targeted probe, it polls PostgreSQL every 50 ms after the tail upload for a committed notes claim, then sends one paper through the real upload and confirmation path. It records the notes claim age immediately before paper upload confirmation and re-reads the notes status after the paper is accepted. Count a run as confirmed overlap only if the same notes job still reads `processing` at that point. Measure paper wait from just before upload confirmation to committed paper claim, with the same two-second trial gate. The targeted probe deliberately arrives near the start of notes processing; these are not randomly sampled arrivals.

## Results

**The shared worker misses the two-second gate when notes generation is slow.** Three paired repetitions on two physical cores, alternating run order. All six targeted papers were accepted while the corresponding notes job was still `processing`, 56–191 ms after the notes claim (measured before upload confirmation).

| Notes generation stub | Targeted paper waits | Median | Over 2 seconds |
|---|---|---:|---:|
| 250 ms | 0.535, 0.599, 0.593 s | 0.593 s | 0/3 |
| 3 seconds | 3.259, 3.260, 3.380 s | 3.260 s | 3/3 |

All 24 background paper probes stayed within two seconds. All 54 audio segments, 30 papers, and 18 notes jobs completed without retries. See [per-run results](notes-contention-results.json) for arrival times, fixture hashes, and overlap evidence.

The worker checks for another paper only after the current notes job returns. It isolates papers from audio work, but paper priority alone cannot interrupt notes already running. Keep production unchanged. If the two-second target must hold under notes load, compare an independent paper lane against the shared lane on a longer, realistically paced workload and measure the additional resource cost. This trial does not establish real Gemini latency or how often contention occurs in production.

[Return to the audio optimization handoff](../AUDIO_OPTIMIZATION.md).
