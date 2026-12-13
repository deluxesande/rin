# Rin python-backend

For the backend contract and audio pipeline, read [API.md](API.md). Project diagrams: Obsidian vault `coding/Projects/Rin/Diagrams`.

## Running it (LAN dev)
- [Start the local stack](../README.md#getting-started). The API reloads and the workers restart on code changes. Logs: `docker compose logs -f workers`. MinIO console: http://localhost:9001.
- Tests run on the host against the Compose Postgres and MinIO (throwaway database and bucket per check).
- Backend CI runs type checks and `tests/run_all.sh` against the Compose stack. See [the workflow](../.github/workflows/backend.yml).

## Standing rule: optimize everything
- Follow the backend [agent instructions](AGENTS.md) before changing audio or worker behavior.
- Handle concurrent requests: never block the event loop. CPU/disk-heavy work (pydub, ffmpeg, big writes) goes through `run_in_threadpool` / `asyncio.to_thread` or a worker.
- Load heavy resources once per process (the Vosk `Model`, cached in `services/ai/transcription.py`); create one `KaldiRecognizer` per chunk.
- Stream, don't buffer: bounded memory per request regardless of lecture length.
- Keep audio transfers direct to storage and generate object keys server-side (`services/storage/keys.py`).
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
- Keep all project work in `deluxesande/rin`. Do not create mirrors or change repository visibility without an explicit request.
- `API.md` documents every endpoint in detail. Update it in the same change whenever an endpoint's inputs, checks, errors or response change.
