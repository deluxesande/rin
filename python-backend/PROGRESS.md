# Progress

## Done
- Typecheck clean (pyright, 0 errors). Stubs in `services/` raise `NotImplementedError`.
- `POST /upload` (`main.py`): multipart via `python-multipart`, audio-suffix allowlist (400), 50 MB per-segment cap (413), server-generated filenames, disk copy in a worker thread.
- `tests/check_upload.py` passes (`.venv/bin/python -m tests.check_upload`).
- Standing rules saved in `CLAUDE.md` (optimize, `_CODESTYLE`, tests folder).

- Processing steps 1-3 built in `services/audio/chunking.py`: `normalize_audio` (16 kHz mono PCM), `remove_rumble` + `level_audio`, `find_speech` (webrtcvad) + `chunk_audio` (drops dead air, splits at pauses, packs into chunks of at most `chunk_ms`). Checks: `tests/check_{normalize,clean,chunk}.py`.
- Job queue follows the architecture diagram (Obsidian: Rin/Diagrams/Background Processing Pipeline): job triggers go into a Postgres queue, a Python worker's queue poller dispatches by job kind (audio | paper | text). Only the audio job exists so far.
- Layout: `api/` (routers), `services/{audio,jobs,db,ai}/`, `workers/` (one file per job kind), `settings.py` (shared paths and limits), `tests/{api,audio,db,jobs}/`. Rules saved in `CLAUDE.md`.
- Data layer (chosen for scaling and upkeep): SQLAlchemy 2 models in `services/db/models.py`, Alembic migrations in `alembic/versions/`. The queue stays one atomic statement (`FOR UPDATE SKIP LOCKED`) written with SQLAlchemy Core, no ORM sessions on the hot path. Schema changes: edit the model, run `uv run --env-file .env alembic revision --autogenerate -m "what changed"`, review it, then `uv run --env-file .env alembic upgrade head` (a deploy step, not run at app startup). `tests/check_migrations.py` fails if models and migrations drift apart.
- Database: Docker (`compose.yaml`): `pgvector/pgvector:pg17`, bound to 127.0.0.1:5432, tuned for steady p99 (jit off, SSD cost, spread checkpoints, WAL compression). Secrets in `.env` (git-ignored). Start: `docker compose --env-file .env up -d --wait`.
- `/upload` saves the file, queues a job, returns `{"id"}`; `GET /jobs/{id}` gives `{status, chunks}`. `services/jobs/queue.py`: queue functions on SQLAlchemy Core with a pooled engine (`services/db/engine.py`). `workers/` package: one process per core, writes `processed/<id>/NNNN.ogg` (Opus 24 kbps, speech-tuned, about 10x smaller than WAV) and records each chunk's duration and size in the `chunks` table.
- Run: API `uv run --env-file .env fastapi dev main.py`, workers `uv run --env-file .env python -m workers`. Tests: `sh tests/run_all.sh` (each check uses a throwaway database).
- Serving: `GET /jobs/{id}/chunks` (list, only when done, else 409) and `GET /jobs/{id}/chunks/{idx}` (streams the Opus file; only chunks listed in the DB are served).
- Reliability: claims record `claimed_at` and `attempts`; workers run `maintain()` every 60 s: jobs stuck `processing` over 15 min are requeued (failed after 3 attempts), and finished jobs older than 7 days are deleted with their files. The original upload is deleted once processing succeeds (kept for failed jobs until they expire). Checks: `tests/check_{serve,reliability}.py`.
- Audio cleaning (done): ffmpeg decodes, cuts rumble and mains hum (24 dB/octave high-pass), then `afftdn` removes steady noise using a noise floor measured per recording (about 12 dB cut on synthetic hiss; tracking mode was tried and cancelled the effect). Tuned on synthetic audio only.
- Per-chunk data (done): `start_ms` in the original, `pause_before_ms` (silence cut before it), `loudness_db`. `chunk_audio` returns `SpeechChunk` objects.
- Lectures (done): `POST /lectures`, `GET /lectures/{id}` (segments in order with status); `/upload` takes optional `lecture_id` + `seq` (both or neither); resending a segment returns the same job. Migration `35bd77e6b58a`.
- Speed (measured on a synthetic 10 minute segment, one core): about 4.3 s end to end, roughly 140x realtime, 102 MB peak memory. Gains came from encoding chunks by piping PCM into ffmpeg in parallel (5.2 s to 1.8 s) and resampling before filtering (1.7 s to 0.8 s). Remaining time is two ffmpeg decode/denoise passes (about 1.5 s each). Capacity is roughly 90 ten-minute segments per minute on 8 cores.
- Audio step validated on a real 12 s clip (12:31 run on the new code): noise reduction and chunking sound good; saved start 960 ms, 960 ms cut before it, loudness -24.3 dBFS, 34 KB. Audio is considered done for now; retune `VAD_MODE`, `NOISE_REDUCTION_DB` and the Opus bitrate if longer or noisier lectures need it. Note: `python -m workers` does not auto-reload, so restart it after code changes.
- Transcription (done): `services/ai/transcription.py` runs Vosk offline inside the audio worker on each chunk's PCM (model loaded once per process, one recognizer per chunk, one chunk at a time). Text is stored in `chunks.transcript` (NULL = that chunk failed, empty = no speech) and returned by `GET /jobs/{id}/chunks`. Model: `models/vosk-model-small-en-us-0.15` (68 MB, git-ignored; download from https://alphacephei.com/vosk/models, change with `VOSK_MODEL`); workers refuse to start if it is missing. Migration `e297b1dbcfc1`; check `tests/ai/check_transcription.py` (needs the model). Measured on the real 12 s clip: 'the lower class welcome to my youtube channel three welcome to the first class of these in the sun it begin to mechanical totally clinton engineering' (Gemini got it nearly right: weaker on jargon, no punctuation). Each worker process holds the model in RAM (8 workers x small model); a larger model needs far fewer workers.
- Transcript endpoints (done): `GET /jobs/{id}/transcript` (chunk texts joined in order, 409 until done, `failed_chunks` counted) and `GET /lectures/{id}/transcript` (finished segments in seq order plus `segments_done` / `segments_total`). Postman: request 1 and lecture request B save `jobId`, poll until done and fetch the transcript (Console / Visualize); 3 and D read them by hand. Checked end to end on a real speech clip. Restart `python -m workers` after code changes: a worker started before the Vosk swap still runs the old code.
- Added dependencies: `webrtcvad-wheels`, `psycopg[binary,pool]`, `sqlalchemy`, `alembic`.

## Done: LAN dev setup + ER data model + MinIO (2026-11-07, before the Android client)
Decided with the principal (2026-11-07), Obsidian diagrams in `coding/Projects/Rin/Diagrams`:
- Setup: LAN dev only, everything in Docker Compose (Postgres, MinIO, API, workers), code mounted so it reloads. Phone reaches the laptop over Wi-Fi (laptop 192.168.100.5; ufw is active, ports 8000 and 9000 must be allowed).
- Clients (Android, later Windows and web) call FastAPI directly (no SvelteKit hop for 50 MB uploads). No auth yet: one seeded dev student owns everything.
- Data model: the whole ER diagram (students, course_units, transcripts, note_chunks, topics, questions, topic_stats). A transcript is a lecture (replaces `lectures`); API renamed to `/transcripts`. Unit id is its code (e.g. "CSC 2101") with a name, created via `POST /units`, required on every transcript. Every upload belongs to a transcript (no standalone uploads). Existing dev rows and files are dropped (start clean). Student = id + name.
- Storage: MinIO (S3) now instead of R2. Clients upload with a presigned URL straight to MinIO, then confirm to the API. Processed Opus chunks kept forever in MinIO; originals deleted after processing; `transcripts.audio_file_url` = the transcript's folder in the bucket. Text kept forever.
- Each transcribed chunk is also a `note_chunks` row (source_type transcript, transcript_id added beyond the diagram, start_time = ms into the whole lecture). Segment lengths are measured by the worker; a chunk's start_time stays empty until every earlier segment is processed.
Steps: [x] deps/settings (`minio` added) [x] schema + migration `a1f3c9d2e7b4` (applied to the dev DB) [x] storage (`services/storage/`) [x] API (one folder per resource, one file per operation) [x] worker [x] compose (running: `docker compose --env-file .env up -d --build`; MinIO is `pgsty/minio` because official images stopped; migration applied, bucket created, 10 routes live) [x] end-to-end check (real clip, 2 segments out of order: presigned upload to MinIO at the LAN IP, worker, offsets 960 / 15054 ms, full_text in order, 307 chunk download; test data removed) [x] tests (13 checks; storage checks use a throwaway bucket via `tests/teststorage.py`, so MinIO must be running) [x] docs/Postman (`API.md` rewritten; Postman: Setup 1-3, then 4 register, 5 upload to storage, 6 confirm per segment)
Layout now: `services/<resource>/{get,add,update,delete}.py` (jobs, units, transcripts, notes), `services/storage/{s3,keys}.py`, `api/<resource>/` with the same verb files and an `__init__.py` router. `services/jobs/queue.py`, `api/uploads.py`, `api/lectures.py` removed.

## Decisions
- Live streaming upload: dropped. Client uploads 5-10 min AAC segments.
- Transcription: offline Vosk on CPU, no API. Gemini was tried first and removed (more accurate, but needs a key and the internet). Cheap work stays local. Hint extraction and pgvector embedding are still later.
- Mesh of phones recording the same lecture: parked, not in scope for now.

## Next (one step at a time)
1. Android client (Kotlin): record 5-10 min AAC segments, then per segment: POST /transcripts/{id}/segments, multipart POST to the upload URL (fields first, file last), POST /jobs/{id}/uploaded, poll. Phone must reach 192.168.100.5:8000 and :9000 (Docker publishes ports itself, so ufw may not block them; check from the phone).
2. Accuracy: bigger Vosk model or a cheap text-only cleanup pass; retry pass for chunks with NULL transcripts.
3. Topic scoring from past papers (the diagram's paper job): tables `topics`, `questions`, `topic_stats` now exist, empty.
4. Auth / per-student scoping (dev student shortcut in `settings.DEV_STUDENT_ID`).

## Parked
- Mesh merge of multi-phone recordings (cross-correlation, SNR pick or delay-and-sum; needs numpy/scipy). Not working on it for now.

## Known gaps (marked `# Shortcut:` in code)
- No auth: one dev student owns everything; anyone on the LAN can add units.
- MinIO runs the Pigsty community image (official images stopped); swap for R2 or managed S3 in production (only `S3_*` settings change).
- Workers poll every second; LISTEN/NOTIFY would cut idle latency.
- `GET /units` is not paginated.
- `S3_PUBLIC_ENDPOINT` is the laptop's Wi-Fi IP; update `.env` if it changes.

## 2026-11-12 — Leg B: past papers
- Added authenticated paper registration/listing, PDF upload policies, paper extraction/embeddings worker, and ranked topic list/detail endpoints.
- Added `services/topics/update.py:recompute_stats(unit_id)` for both paper processing and Leg C hint updates; one SQL upsert with per-unit serialization, distinct-paper frequency, recency, marks and capped hints.
- Shared additive edits: `paper_key`, optional `presign_upload(max_bytes=...)`, and `claim_job` returning `paper_id`. Excluded paper jobs from expiration so failed PDFs remain records; no schema/dependency/env changes or commits.
- Checks: `tests.papers.check_papers`, `tests.jobs.check_jobs`, `tests.jobs.check_reliability` passed against migrated throwaway databases. Paper check mocks Gemini/storage and covers auth, validation, limits, retries, embeddings, exact scores and retained PDFs. API.md updated.
- Live Gemini extraction and real PDF uploads were not exercised; failed/abandoned paper records intentionally need manual cleanup.
- Final verification: `uvx pyright --pythonpath .venv/bin/python .` reports 0 errors, 0 warnings; scoped `git diff --check` passes.

## 2026-11-12 — Leg C: lecture notes + ask my notes
- Added owner-only finish/notes endpoints, audio-completion queue hook, retryable text worker, Gemini notes/hints/topic tagging, batched embeddings, and topic-stat recomputation. Repeated finish calls preserve active/completed jobs.
- Added `/ask` with owner-scoped cosine retrieval, optional unit/past-paper sources, bounded inputs, checked citation IDs, and generic provider errors. Updated API.md with endpoint contracts and the requirement to register every segment before finish.
- `tests.notes.check_notes` passes with mocked Gemini against a migrated throwaway PostgreSQL database: ownership, queue gating, persisted notes/hints/embeddings/stats, retry/failure, source isolation, validation and long-lecture splitting. `tests.transcripts.check_rebuild` also passes.
- No commits or .env changes. Live Gemini output quality and production deployment were not tested; clients must not register new segments after finish.
- Final verification: repository-wide pyright reports 0 errors and 0 warnings; scoped whitespace checks pass.

## 2026-11-12 — Leg A auth
- Added Bun/Hono/Better Auth (email/password, bearer sessions, 15-minute JWTs with name/email, UUID IDs); Compose auth + repeatable CLI migration in isolated `auth` schema. New secret/URL keys appended only when missing.
- Added `/me`, caller-owned transcript creation/list pagination, and owner checks on transcript/segment/job/chunk/upload endpoints; paper jobs and units remain shared for signed-in students.
- Updated API documentation and auth client README. Existing direct test fixtures now supply explicit owners; added ownership/401/shared-paper checks and a live signup/signin/JWT check. Added a Docker ignore for nested node_modules.
- Verified: Python type check 0 errors, Bun TypeScript check, eight affected API/jobs/transcripts checks; repeat auth migration reports no migrations needed. Host storage tests used a process-only localhost override because the configured LAN address is unreachable.
- Live Compose JWT verification: pending backend image rebuild. Existing Dev bypass configuration and HTTP LAN deployment remain development-only.
