# Audio optimization baseline

**Completed capped baseline, scheduling and decoder experiments:** [results/VERDICT.md](results/VERDICT.md). Measurements are saved under `results/`. Neither decoder variant met the overall 2×/non-regression target; production is unchanged.

Benchmark the existing pipeline before changing it. For live processes, stage timings, and queue waits, see the [benchmark monitor](../BENCHMARK_MONITOR.md). Run from `python-backend/`:

```sh
uv run --offline python -m tests.audio.check_benchmark
uv run --offline python -m tests.audio.prepare_ami  # after downloading the four sources below
taskset -c 0,2 uv run --offline python -m tests.audio.benchmark \
  --manifest .benchmark-data/cases.json --runs 3 --output .benchmark-data/baseline.json
```

Choose CPUs from distinct physical cores (`lscpu -e=CPU,CORE`); on this host CPUs 0 and 1 are siblings, while 0 and 2 are separate cores. Affinity alone is not a memory cap.

The fixture builder expects these four files under `.benchmark-data/` (Git-ignored):

- `ami/ES2004a.Mix-Headset.wav` — `https://huggingface.co/datasets/FluidInference/ami-corpus-mirror/resolve/main/sdm/ES2004a.Mix-Headset.wav`
- `ami/ES2004b.Mix-Headset.wav` — `https://huggingface.co/datasets/FluidInference/ami-corpus-mirror/resolve/main/sdm/ES2004b.Mix-Headset.wav`
- `ami/ami_public_manual_1.6.2.zip` — `https://huggingface.co/datasets/FluidInference/ami-corpus-mirror/resolve/main/annotations/ami_public_manual_1.6.2.zip`
- `musan/noise-free-sound-0842.wav` — `https://huggingface.co/datasets/bilguun/musan-noise/resolve/main/noise/free-sound/noise-free-sound-0842.wav`

AMI's corpus is CC BY 4.0. The selected MUSAN FreeSound recording is marked public domain in the mirror's `noise/free-sound/LICENSE`. `prepare_ami.py` uses the original manual word timestamps across speakers to create matching references, and saves source hashes in `.benchmark-data/provenance.json`. Noise is looped and mixed at FFmpeg `amix` weights `1 0.01` (not an SNR calibration). The resulting `.benchmark-data/cases.json` contains quiet 10m, noisy 10m and noisy 29m50s; the latter leaves room for AAC padding under the 30-minute decoded-audio cap.

Use the same files, model, FFmpeg version, worker count and hardware for before/after runs. Run without other CPU-heavy jobs when comparing pipeline changes; measure mixed audio/paper/notes queue latency separately. Commit the **JSON measurements and fixture recipe** (not the recordings or reference transcripts) before replacing the pipeline, along with the Git revision used for the baseline.

The preliminary baseline in `tests/audio/baseline-2core.json` has **one run per case** on an 8-core/14-GiB host restricted to two CPUs by affinity, not a 4-GiB machine: quiet 10m 121.36 s (WER 0.494), noisy 10m 101.28 s (WER 0.762), noisy 29m50s 382.32 s (WER 0.656). Transcription accounts for over 90% of time. The high noisy WER is not acceptable accuracy for a finished product; use it only as a relative non-regression signal and supplement with listening review. A two-thread Vosk experiment gave 82.37 s quiet and 94.87 s noisy (not 2×, and it occupies both cores), so do not deploy it as a mixed-job optimization without scheduling measurements. Repeat under the actual 4-GiB limit and measure mixed-job queueing before claiming acceptance.

For a local mixed-queue test (requires the test database, MinIO and `.env`), run from `python-backend/` after the standalone baseline completes:

```sh
systemd-run --user --wait --pipe --working-directory="$PWD" \
  -p MemoryMax=4G -p MemorySwapMax=0 \
  taskset -c 0,2 uv run --offline --env-file .env python -m tests.jobs.benchmark_mixed \
  --audio .benchmark-data/quiet-10m.m4a --output .benchmark-data/mixed-queue.json
```

The mixed test creates a temporary database and bucket, starts two ordinary workers, queues two real audio jobs, then queues one paper and one notes job once both audio workers are busy. Paper extraction and notes generation/embedding are stubbed with 250-ms calls, so the report measures **queue delay under audio saturation**, not real Gemini response time or production throughput. Do not run it alongside a standalone baseline; both contend for CPU and memory.

The script preloads Vosk once, then times decode/clean/chunk, both FFmpeg passes, Opus encoding and transcription; it reports median per-segment wall time, CPU seconds/cores used, the Python process's lifetime peak RSS, and the maximum single FFmpeg child's peak RSS. The two RSS numbers are **not additive** and do not measure the entire Compose worker pool or paper/notes jobs. The result contains no transcript text. Word error rate (WER) compares case-folded alphanumeric words to the reference; `failed_transcripts` distinguishes missing chunks from text errors. The existing historical 4.3-second number used synthetic audio without Vosk or storage; it is **not** the baseline for the agreed 2× end-to-end target. This local pipeline benchmark also excludes queue wait, MinIO I/O, database writes and notes jobs, which must be measured in a later end-to-end test.

To repeat the split-worker and decoder screening after a capped baseline/mixed control, use a sequential resource-capped run:

```sh
systemd-run --user --wait --pipe --working-directory="$PWD" \
  -p MemoryMax=4G -p MemorySwapMax=0 \
  taskset -c 0,2 sh tests/audio/run_experiments.sh
```

The runner creates a two-case screening manifest, captures environment/fixture hashes, measures one-audio/one-non-audio worker scheduling, then tests the original decoder and beam 8/2000 and 6/1000 profiles (three runs per case). Temporary model configs leave the real model untouched. `summarize_experiments.py` copies path-sanitized measurements into `tests/audio/results/`; there is no automatic production promotion.

Performance checks alone cannot establish audio-quality parity. Before direct replacement, compare speech retention, chunk time offsets and word error rate against the baseline on every fixture, plus listen to the stored Opus samples for clipped speech and denoising artifacts. Define non-inferiority tolerances from repeated baseline measurements; do not claim the optimization passes without that evidence.
