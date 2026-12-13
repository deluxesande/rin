# Rin python-backend

Student lecture notetaker: clients (Android now; Windows and web later) record lectures, upload segments straight to MinIO with presigned URLs, and this FastAPI service queues them; workers clean, chunk and transcribe them offline with Vosk (`services/ai/transcription.py`). Project diagrams: Obsidian vault `coding/Projects/Rin/Diagrams`.

## Running it (LAN dev)
- Everything: `docker compose --env-file .env up -d --build` (Postgres, MinIO, a one-shot `setup` that migrates and creates the bucket, the API on :8000, the workers). The API reloads and the workers restart on code changes. Logs: `docker compose logs -f workers`.
- Phones reach the laptop's LAN IP: `S3_PUBLIC_ENDPOINT` in `.env` must be that IP (presigned URLs are signed for it). MinIO console: http://localhost:9001.
- Tests run on the host against the Compose Postgres and MinIO (throwaway database and bucket per check).
- CI/CD: `.github/workflows/backend.yml` runs pyright + auth-service tsc, then the full Compose stack and `tests/run_all.sh` on every PR; pushes to `main` publish `rin-api` and `rin-auth` images to GHCR. Keep `run_all.sh` green, CI runs exactly it.

## Standing rule: optimize everything
- Before changing audio processing, segmented delivery, worker scheduling, or benchmark code, complete the reading list in the [audio optimization handoff](tests/AUDIO_OPTIMIZATION.md).
- Handle concurrent requests: never block the event loop. CPU/disk-heavy work (pydub, ffmpeg, big writes) goes through `run_in_threadpool` / `asyncio.to_thread` or a worker.
- Load heavy resources once per process (the Vosk `Model`, cached in `services/ai/transcription.py`); create one `KaldiRecognizer` per chunk. The model folder lives in `models/` (git-ignored, download from https://alphacephei.com/vosk/models).
- Stream, don't buffer: bounded memory per request regardless of lecture length.
- Audio never passes through the API: clients upload to MinIO with a presigned POST (size capped by the policy) and confirm with `POST /jobs/{id}/uploaded`; chunk downloads are 307 redirects to presigned links. Server-generated object keys only (`services/storage/keys.py`).
- Audio target: 16 kHz mono 16-bit PCM; chunks go to Vosk as raw PCM and are stored as 24 kbps Opus.
- Check with `uvx pyright --pythonpath .venv/bin/python .` (must stay at 0 errors).

## Standing rule: coding style
- Always invoke the `_CODESTYLE` skill (principal's own style, from opencode) before writing or changing code here. Port the shape of its decisions to Python; its TypeScript/Prisma section is reference only.
- Test scripts live in `tests/<area>/check_*.py` (ai, api, audio, db, jobs, transcripts); run one with `uv run --env-file .env python -m tests.<area>.check_<name>`, all with `sh tests/run_all.sh`.
- Launch interactive benchmark work through the [benchmark monitor](tests/BENCHMARK_MONITOR.md) so the operator can follow it from a second terminal.
- Current phase: audio only. Transcription is offline Vosk, no API calls. Do the cheap work locally (decode, clean, speech detection, statistics). Do not add other AI/ML models or API calls unless asked.
- Database changes go through Alembic migrations (edit `services/db/models.py`, autogenerate, review, upgrade). Never hand-edit the schema or create tables at app startup.

## Standing rule: layout (keep it maintainable as it grows)
- No file carries every function of a resource. One folder per resource, one file per operation: `services/<resource>/{get,add,update,delete}.py` (jobs, units, transcripts, notes) and `api/<resource>/{get,add,update}.py` with an `__init__.py` that combines them into one router (prefix set on each include). Non-resource concerns get their own folder: `services/audio/`, `services/ai/`, `services/storage/` (`s3.py` client, `keys.py` object names), `services/db/` (engine, models, ids).
- `workers/` one file per job kind plus `maintenance.py`; `settings.py` holds shared limits and env settings; `docker/` holds the image; `tests/<area>/` mirrors the code.
- New endpoint group = new folder in `api/` plus `include_router` in `main.py`. New job kind = new file in `workers/` plus one entry in `HANDLERS` (`workers/__main__.py`). Split a file once it holds more than one concern.

## Standing rule: repositories
- `deluxesande/rin` is the single repo for this project (private). Never create another repo for it, public or otherwise (no `-public`, docs-only or mirror repos), and never change its visibility without being asked.
- `API.md` documents every endpoint in detail. Update it in the same change whenever an endpoint's inputs, checks, errors or response change.
- Manual API testing: import `postman/Rin.postman_collection.json` into Postman or Bruno (or use http://localhost:8000/docs).
