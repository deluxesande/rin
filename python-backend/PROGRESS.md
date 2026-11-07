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

## Decisions
- Live streaming upload: dropped. Client uploads 5-10 min AAC segments.
- Transcription: offline Vosk on CPU, no API. Gemini was tried first and removed (more accurate, but needs a key and the internet). Cheap work stays local. Hint extraction and pgvector embedding are still later.
- Mesh of phones recording the same lecture: parked, not in scope for now.

## Next (one step at a time)
0. Try a bigger Vosk model (or a vocabulary list) if lecture jargon needs it, and add a retry pass for chunks with NULL transcripts.
1. Topic scoring from past papers (the diagram's paper job): needs the `topics` / `topic_stats` columns defined.
2. Auth / per-user scoping on all endpoints (marked `# Shortcut:`).
3. Test audio on a longer, noisier lecture, and a lecture-level timeline across segments if needed.

## Parked
- Mesh merge of multi-phone recordings (cross-correlation, SNR pick or delay-and-sum; needs numpy/scipy). Not working on it for now.

## Known gaps (marked `# Shortcut:` in code)
- Local `uploads/`/`processed/` assume one machine (or a shared disk); move to object storage to scale across machines.
- Workers poll every second; LISTEN/NOTIFY would cut idle latency.
- No auth or per-user scoping on `/upload`.
- Proxy-level body size cap (`client_max_body_size 50m`) still needed.
