# Transcript rebuild benchmark

For the full reading order and next workload experiment, see the [audio optimization handoff](../AUDIO_OPTIMIZATION.md).

When a missing early segment completes, Rin fills in lecture timestamps for the contiguous segment prefix. The old rebuild issued one database update per segment, including offsets that had not changed. The new rebuild sends one batch update and skips unchanged timestamps.

From `python-backend/`, with the development PostgreSQL service running:

```sh
uv run --offline --env-file .env python -m tests.transcripts.benchmark_rebuild --segments 60
uv run --offline --env-file .env python -m tests.transcripts.benchmark_rebuild --segments 250
```

## Local PostgreSQL measurements

| Segments (4 chunks each) | Previous median | Batched median | SQL statements per rebuild |
|---:|---:|---:|---:|
| 60 | 62.16 ms | 12.78 ms | 62 → 3 |
| 250 | 242.16 ms | 69.83 ms | 252 → 3 |

Paired runs on the same local Compose PostgreSQL instance; baseline revision `083add2`. Each case used one warm-up and nine measured repetitions. The fixture simulates a gap at the beginning closing after all later segments have finished. All chunk offsets start unset; each iteration verifies the final offset and rolls back outside the timed window. Only `rebuild_transcript` is measured: worker locking before this call, job updates, notes scheduling, uploads, transcription and concurrent contention are excluded. These numbers measure database catch-up cost, not total lecture speedup.
