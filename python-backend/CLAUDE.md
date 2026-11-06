# Rin python-backend

Student lecture notetaker: Android client records lectures, this FastAPI service ingests audio and transcribes with Vosk.

## Standing rule: optimize everything
- Handle concurrent requests: never block the event loop. CPU/disk-heavy work (Vosk decoding, pydub, big writes) goes through `run_in_threadpool` / `asyncio.to_thread` or a worker.
- Load heavy resources once (Vosk `Model` at startup via lifespan), share them; create one `KaldiRecognizer` per session/connection.
- Stream, don't buffer: bounded memory per request regardless of lecture length.
- Server-generated filenames, enforce size caps (`MAX_UPLOAD_BYTES`), delete partial files on failure.
- Audio target for Vosk: 16 kHz mono 16-bit PCM.
- Check with `uvx pyright --pythonpath .venv/bin/python .` (must stay at 0 errors).

## Standing rule: coding style
- Always invoke the `_CODESTYLE` skill (principal's own style, from opencode) before writing or changing code here. Port the shape of its decisions to Python; its TypeScript/Prisma section is reference only.
- Test scripts live in `tests/<area>/check_*.py` (api, audio, db, jobs); run one with `uv run --env-file .env python -m tests.<area>.check_<name>`, all with `sh tests/run_all.sh`.
- Current phase: non-AI only. Do the cheap work locally (decode, clean, speech detection, statistics) so later AI calls get less, smaller input and cost fewer credits. Do not add AI/ML models or API calls unless asked.
- Database changes go through Alembic migrations (edit `services/models.py`, autogenerate, review, upgrade). Never hand-edit the schema or create tables at app startup.

## Standing rule: layout (keep it maintainable as it grows)
- `api/` one router file per endpoint group; `services/<concern>/` (audio, jobs, db, ai) one folder per concern; `workers/` one file per job kind plus `maintenance.py`; `settings.py` holds shared paths and limits; `tests/<area>/` mirrors the code.
- New endpoint group = new file in `api/` plus `include_router` in `main.py`. New job kind = new file in `workers/` plus one entry in `HANDLERS` (`workers/__main__.py`). Split a file once it holds more than one concern.

## Standing rule: repositories
- `deluxesande/rin` is the single repo for this project (private). Never create another repo for it, public or otherwise (no `-public`, docs-only or mirror repos), and never change its visibility without being asked.
- Manual API testing: import `postman/Rin.postman_collection.json` into Postman or Bruno (or use http://localhost:8000/docs).
