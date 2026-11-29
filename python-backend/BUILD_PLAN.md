# Build plan: auth + AI (2026-11-12)

Read `CLAUDE.md` first and follow it (layout, one file per operation, `{"error": ...}` shape, numbered step comments,
`# Shortcut:` for known limits, `run_in_threadpool` for DB/network in endpoints, pyright 0 errors, one check script
per feature in `tests/<area>/check_*.py`, update `API.md` for every endpoint you add or change). The "audio only / no
API calls" rule is lifted: Gemini is now approved.

## Already done (foundation, do not redo)
- Migration `caac0d197826` (applied): pgvector extension, `papers`, `lecturer_hints`, `questions.{paper_id,number,embedding}`,
  `note_chunks.embedding` (HNSW cosine), `transcripts.{finished_at,title,summary,notes}`, `jobs.paper_id`, unique indexes
  `topics_unit_name (unit_id, lower(name))`, `topic_stats_topic`, `jobs_text_transcript` (one kind='text' job per transcript),
  `jobs_paper`. See `services/db/models.py`. Need another column? Add it to models + a NEW migration in your leg.
- `services/ai/gemini.py`: `generate(prompt, PydanticSchema, system=, model=, pdf=bytes)` -> parsed model;
  `embed(texts, task="RETRIEVAL_DOCUMENT"|"RETRIEVAL_QUERY")` -> 768-dim vectors. Models in `settings.py`
  (`GEMINI_MODEL` flash for papers/answers, `GEMINI_FAST_MODEL` flash-lite for notes). Never call Gemini inside a DB transaction.
- `services/auth/student.py`: `current_student` FastAPI dependency -> `CurrentStudent(id, name)`; 401 otherwise.
  Tests use `AUTH_ALLOW_INSECURE_DEV=true` (set in `.env`) and send `Authorization: Dev <uuid>`.
- `main.py` maps `HTTPException` to `{"error": detail}` and includes the routers below. Stub files exist; fill them:
  `api/me/get.py`, `api/papers/{add,get}.py` (prefix /papers), `api/topics/get.py` (/topics), `api/ask/add.py` (/ask),
  `api/transcripts/notes.py` (/transcripts), `workers/paper.py`, `workers/text.py` (already in HANDLERS).
- Ownership rule: an object owned by another student answers 404 (never 403). Units, papers and topics are shared per unit.

## Leg A: auth (codex) — owns `auth-service/`, `compose.yaml`, `api/me/`, `api/units/`, `api/jobs/`, `api/transcripts/{add,get}.py`, `services/transcripts/`, `services/jobs/get.py`, `tests/api/`
1. `auth-service/`: Bun + Hono + Better Auth (check current docs with Context7 or the web). Email + password, plugins `jwt`
   (JWKS at `/api/auth/jwks`, token at `/api/auth/token`, payload includes `name`, `email`) and `bearer` (Android has no cookies).
   Same Postgres, but its own schema `auth` (search_path in the connection string) so Alembic never sees its tables;
   generate ids as UUIDs (`advanced.database.generateId: "uuid"` or current equivalent). Migrate with the Better Auth CLI in a
   compose one-shot. Compose service `auth` on :3000 (LAN), secrets in `.env` (`BETTER_AUTH_SECRET`, `BETTER_AUTH_URL`).
   Set `AUTH_JWKS_URL=http://auth:3000/api/auth/jwks` for api/workers in compose, `AUTH_ISSUER`/`AUTH_AUDIENCE` = BETTER_AUTH_URL.
   README in `auth-service/` with the 3 calls a client makes (sign-up, sign-in -> bearer token, GET /api/auth/token -> JWT).
2. `GET /me` -> `{id, name}`.
3. Every existing endpoint depends on `current_student`: transcripts are created for and scoped to the caller (remove
   `settings.DEV_STUDENT_ID` use from `services/transcripts/add.py`, keep the setting only for the old seed migration),
   `GET /transcripts` lists the caller's (newest first, `limit` default 50 max 100, `offset`), jobs and chunks of audio jobs
   check the transcript's owner, paper jobs (`kind='paper'`) are visible to any signed-in student. Units: any signed-in student.
4. Update `tests/api/*` and `tests/jobs/*` to send the Dev header; add a check that another student gets 404.
5. Real end-to-end: sign up against the running auth service, call `/me` with the JWT (verify with `docker compose`).

## Leg B: past papers (codex) — owns `services/papers/`, `services/topics/`, `api/papers/`, `api/topics/`, `workers/paper.py`, `tests/papers/`
1. `POST /papers {unit_id, year, filename}` (.pdf only, year 1990..current+1) -> creates `papers` row + job kind `paper`
   (`object_key` from a new `paper_key(job_id)` in `services/storage/keys.py`), returns `{paper_id, job_id, upload}` with a
   presigned POST capped at `settings.MAX_PAPER_BYTES` (add a `max_bytes` param to `presign_upload`, default unchanged).
   The client confirms with the existing `POST /jobs/{id}/uploaded`. `GET /papers?unit_id=` lists papers + job status.
2. `workers/paper.py`: claim kind `paper`, download the PDF, ONE `gemini.generate(..., pdf=...)` call with the unit's existing
   topic names in the prompt (reuse them, add new ones only when needed, short names) -> list of
   `{number, marks, question_type, content, topic}`. Then (after the call) one transaction: upsert topics, delete the paper's
   old questions, insert new ones; then embed questions (`RETRIEVAL_DOCUMENT`) and store; then recompute stats for the unit.
   Keep the PDF (it is the record). Fail the job on errors, like `workers/audio.py`.
3. `services/topics/update.py: recompute_stats(unit_id)`, one SQL upsert into `topic_stats`: `frequency` = distinct papers the
   topic appears in; `lecturer_hint_count` = count of `lecturer_hints` for the topic; `likely_score` in 0..1 = weighted mix of
   share of papers (0.5), recency-weighted appearance (0.3, recent years count more), share of marks (0.1), hints (0.1, capped).
   Leg C calls this too after tagging hints.
4. `GET /topics?unit_id=` ranked by likely_score (name, description, frequency, likely_score, hint count, question count);
   `GET /topics/{id}` with its questions (year, number, marks, type, content) newest first.
5. Check `tests/papers/check_papers.py`: monkeypatch `gemini.generate`/`embed` (no network) and assert the DB result and scores.

## Leg C: lecture notes + ask my notes (opencode) — owns `services/notes/` (new files), `services/ai/notes.py`, `api/transcripts/notes.py`, `api/ask/`, `workers/text.py`, `services/jobs/update.py` (only the hook in `finish_audio_job`), `tests/notes/`
1. `POST /transcripts/{id}/finish` (owner only): sets `finished_at`; if every segment is done, queue the text job.
   In `finish_audio_job`, after `rebuild_transcript`, queue it when `finished_at` is set and all segments are done.
   Queue = upsert job `kind='text', object_key='', transcript_id` on index `jobs_text_transcript`, set status `queued`, attempts 0.
2. `workers/text.py`: claim kind `text`; read the transcript text, chunk list and the unit's topic names; ONE
   `gemini.generate(model=settings.GEMINI_FAST_MODEL)` call (Vosk text has no punctuation and mishears jargon) returning
   `{title, summary, notes_markdown, hints: [{quote, topic, chunk_idx}], chunk_topics: [{seq, idx, topic}]}`. Long lectures:
   if the text is over ~150k chars, split by segments and merge. Then one transaction: write title/summary/notes, replace the
   lecture's hints (start_time from the chunk), set `note_chunks.topic_id` only for existing topic names (case-insensitive).
   Then embed every note chunk of the lecture without an embedding and store. Then `recompute_stats(unit_id)` from Leg B's
   `services/topics/update.py` (if it isn't there yet, import lazily and leave a `# Shortcut:`).
3. `GET /transcripts/{id}/notes` (owner only) -> `{status: none|queued|processing|done|failed, title, summary, notes, hints[]}`.
4. `POST /ask {question, unit_id?, limit?}`: embed the question (`RETRIEVAL_QUERY`), top 8 of the caller's note chunks by
   cosine distance (`embedding.cosine_distance(...)`; filter by unit through transcripts when given) plus top 5 past-paper
   questions of that unit when `unit_id` is given; ONE `gemini.generate(model=GEMINI_MODEL)` -> `{answer, citations}`
   grounded only in those sources (say so when they don't cover it). Return answer + sources (transcript_id, start_time, text).
   Question 1..2000 chars. Never another student's chunks.
5. Check `tests/notes/check_notes.py` with `gemini.generate`/`embed` monkeypatched: finish -> job queued -> worker writes notes,
   hints and embeddings; /ask returns only the caller's chunks.

When done: pyright 0 errors, your checks pass, `API.md` updated, a short entry in `PROGRESS.md`. Don't commit.
