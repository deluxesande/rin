# Priority audio borrowing benchmark

**Decision: do not promote priority borrowing.** One worker ran audio only. The other checked paper and notes before audio, and borrowed a single audio job after two seconds without processing work. A running job was never interrupted. Compare against two mixed workers and a static one-audio/one-non-audio split.

Use the [concurrent lecture fixture recipe](LECTURE_POOL_BENCHMARK.md). On the same two physical cores, run the three modes forward and in reverse order with five paper probes: one when the audio lane(s) are busy and four more nominally at +3, +6, +9 and +12 seconds. Keep the delayed audio tails, real PostgreSQL, signed MinIO uploads and Vosk. Gemini is still a 250 ms stub.

```sh
for mode in mixed priority-borrow split split priority-borrow mixed; do
  S3_PUBLIC_ENDPOINT=localhost:9000 taskset -c 0,2 uv run --offline --env-file .env \
    python -m tests.jobs.benchmark_lecture_pool --mode "$mode" --paper-offsets 3 6 9 12 \
    --segments "$fixtures/first.m4a" "$fixtures/tail.m4a"
done
```

The trial target was **all paper waits ≤2 seconds and at least 90% of mixed-mode median burst audio throughput**. This is an experiment threshold, not a production SLO. Two runs per mode. The time rows summarize the median of the worst observations from each run. Raw waits stay in submission order in [the results](priority-borrow-results.json).

| Metric | Mixed | Priority borrow | Static split |
|---|---:|---:|---:|
| Papers over 2 seconds | 10/10 | 6/10 | 0/10 |
| Worst paper wait, median across runs | 12.90 s | 7.47 s | 0.90 s |
| Worst transcript wait after recording, median across runs | 25.34 s | 30.55 s | 45.92 s |
| Burst audio-hours / wall-hour, median | 5.63 | 4.78 | 3.24 |
| Throughput as fraction of mixed | 100% | 85% | 58% |

Priority borrowing picked up the first paper in under a second in both runs and borrowed two audio jobs per run. But papers arriving later still waited as long as 7.60 seconds. Priority only changes which job starts next; once a worker has borrowed a non-preemptible audio job, an arriving paper cannot displace it. The trial did not meet either target. With so few runs the figures show a trade-off, not a reliable production percentile.

Keep mixed as the default and static split as the responsiveness control. Don't try to enforce a hard wait by changing this idle timer. If the wait budget is required, test a non-borrowing lane without removing audio capacity, or smaller independently schedulable audio work that can actually yield in time without breaking accuracy and timestamps.
