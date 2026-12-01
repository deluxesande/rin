# Concurrent lecture pool benchmark

Three students send two audio segments each. The harness waits for the audio workers to be busy, uploads a paper, declares each lecture's final segment count, and holds the tail uploads for two seconds. Notes for lectures that finish compete with remaining audio. The run verifies that every lecture and its notes eventually appear complete through the API.

Uses the real FastAPI application in-process (no API socket, synthetic student identities instead of JWT verification), signed **network** uploads to MinIO, a real PostgreSQL queue, and worker processes running FFmpeg and Vosk. Paper and notes generation/embedding use deterministic 250 ms Gemini stubs. Each run creates and drops a throwaway database and bucket. Worker roles use the production worker loop with benchmark-local handler selection; this does not benchmark the production pool supervisor.

## Reproduce

From `python-backend/` on Linux, start local PostgreSQL and MinIO and configure `.env`. Install the Vosk model and use two speech fixtures. To match the measured fixture recipe, use the first 50 seconds of the quiet 10-minute AMI-derived fixture (25 seconds per file):

```sh
fixtures=$(mktemp -d)
ffmpeg -nostdin -v error -ss 0 -i .benchmark-data/quiet-10m.m4a -t 25 -c:a aac "$fixtures/first.m4a"
ffmpeg -nostdin -v error -ss 25 -i .benchmark-data/quiet-10m.m4a -t 25 -c:a aac "$fixtures/tail.m4a"
export S3_PUBLIC_ENDPOINT=localhost:9000
for mode in mixed split split mixed mixed split; do
  taskset -c 0,2 uv run --offline --env-file .env python -m tests.jobs.benchmark_lecture_pool \
    --mode "$mode" --segments "$fixtures/first.m4a" "$fixtures/tail.m4a"
done
```

Pick two CPUs from distinct physical cores on your machine (`lscpu -e=CPU,CORE`), and run the cases sequentially. Progress goes to stderr; JSON measurements go to stdout. Add `--restart` in a **separate** run to kill one worker immediately after a committed audio claim. The harness backdates only that claim, runs the real stale-claim requeue, restarts the worker slot, and requires the original job to complete on attempt two. This proves recovery from the claim checkpoint, not from a kill during output writes, and does not measure the real 15-minute recovery delay.

## Results

Paired runs on two pinned physical cores with local Compose storage/database and no memory cap. Three measured runs per mode; see [per-run samples and fixture hashes](lecture-pool-results.json). For timings with multiple observations, the table takes the median of per-run maxima; with three lectures, an in-run p95 is simply its maximum, not a production percentile estimate.

| Metric | Mixed: 2 general workers | Split: 1 audio + 1 paper/notes |
|---|---:|---:|
| Transcript ready after simulated recording end | 22.35 s | 59.69 s |
| Notes ready after simulated recording end | 23.11 s | 60.78 s |
| Paper queue wait | 7.67 s | 0.43 s |
| Notes queue wait after eligibility | 0.06 s | 0.86 s |
| Backlog drain after last upload | 20.78 s | 57.90 s |
| Burst throughput (audio-hours / elapsed hour) | 6.34 | 2.46 |

The paper was claimed sooner in **every** split run. Split drained more slowly in the median; timings varied substantially on the shared development host. Each mode also passed one separate restart run: all three lectures and their notes completed, with exactly two attempts on the interrupted job. These results do not justify making static split the default for an audio-heavy burst.

The recording-end marker is synthetic, immediately before sending the finish requests. Completion is first observed by polling PostgreSQL (250 ms interval), with an API check at the end; paper wait begins just before upload confirmation, and notes wait begins at the text job's creation. Burst throughput counts completed audio from first upload submission to last observed audio completion; it is **not** sustained throughput. This is one short workload, not a test of WAN latency, JWT costs, real Gemini latency, or production capacity.

**Next experiment:** Keep mixed workers as the control. Repeat with longer paced lectures and a larger, sustained backlog before choosing production scheduling. Use the same workload to test whether a policy that bounds paper wait can retain mixed-mode audio throughput, then compare Vosk and Whisper Tiny without changing the scheduling policy between backends.
