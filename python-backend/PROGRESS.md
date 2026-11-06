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
- Added dependencies: `webrtcvad-wheels`, `psycopg[binary,pool]`, `sqlalchemy`, `alembic`.

## Decisions
- Live streaming upload: dropped. Client uploads 5-10 min AAC segments.
- Current phase is non-AI only: do the cheap work locally so later AI calls get less, smaller input and cost fewer credits. The diagram's transcription, hint extraction and pgvector embedding steps are the later AI layer.
- Mesh of phones recording the same lecture: parked, not in scope for now.

## Next (one step at a time, non-AI; audio first, lectures and notes later)
1. Real speech sample: validate speech detection and Opus bitrate on a real lecture clip (needs a clip from you).
2. Noise reduction for poor classroom audio (non-AI, e.g. ffmpeg `afftdn`).
3. Lecture linking: `lecture_id` + segment sequence so 5-10 min pieces can be ordered.
4. Auth / per-user scoping on all endpoints (marked `# Shortcut:`).

## Parked
- Mesh merge of multi-phone recordings (cross-correlation, SNR pick or delay-and-sum; needs numpy/scipy). Not working on it for now.

## Known gaps (marked `# Shortcut:` in code)
- Local `uploads/`/`processed/` assume one machine (or a shared disk); move to object storage to scale across machines.
- Workers poll every second; LISTEN/NOTIFY would cut idle latency.
- No auth or per-user scoping on `/upload`.
- Proxy-level body size cap (`client_max_body_size 50m`) still needed.
- No `lecture_id` / segment sequence linking yet.
