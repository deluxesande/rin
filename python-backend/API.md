# Rin API reference

Endpoint contracts and processing behavior. For manual requests, use the [Postman collection](postman/Rin.postman_collection.json).

## The big picture

A lecture is one **transcript**, with audio uploaded in **segments**. Audio files go directly to S3-compatible storage (MinIO), not through the API.

```
POST /units                          (once per course unit)
POST /transcripts                    → transcript id (one per lecture)
for each segment (seq 0, 1, 2...):
  POST /transcripts/{id}/segments    → job id + upload form       job = uploading
  POST <upload url> (to MinIO)       → 204, file stored
  POST /jobs/{job_id}/uploaded       → queued                     job = queued
                                         worker: download ► clean ► chunks ► Opus to storage ► Vosk text
                                                                  job = done (or failed)
GET /transcripts/{id}                → full text so far, progress
GET /transcripts/{id}/chunks         → text chunk by chunk with its time in the whole lecture
GET /jobs/{job_id}/...               → one segment: status, chunks, text, audio
```

See [Getting started](../README.md#getting-started) to run the backend locally. For hosted HTTPS behind Caddy (`https://<RIN_DOMAIN>` for API + `/api/auth/*`, and `https://<S3_DOMAIN>` for MinIO presigned uploads/downloads), run `docker compose -f compose.yaml -f compose.caddy.yaml --env-file .env up -d --build` with `RIN_DOMAIN`, `S3_DOMAIN`, `ACME_EMAIL`, and `TRUSTED_PROXY_SECRET` set in `.env`.

## Conventions

- **Authentication:** all resource endpoints require `Authorization: Bearer <JWT>` from Better Auth (port 3000). Missing, expired or invalid credentials return `401 {"error": "..."}`. Dev headers (`Authorization: Dev <UUID>`) work only with explicit `AUTH_ALLOW_INSECURE_DEV=true`; never enable this on an untrusted network.
- **Ownership:** units belong to individual students. Unit-scoped requests resolve the code against the caller's own units. Topic detail checks the parent unit's owner. Transcript access and transcript jobs require ownership of the transcript; paper job lookup and upload confirmation require authentication but do not check paper ownership. On ownership-checked endpoints, unknown and foreign objects are indistinguishable.
- **IDs:** transcripts and jobs use UUIDs. Units use the student's code, never the internal ID. Codes are normalized to uppercase and single spaces, so `csc  2101` and `CSC 2101` identify the same unit for one student. Different students can use the same code independently.
- **Errors** are `{"error": "<sentence>"}` with a status code. FastAPI's own validation (a missing or wrongly typed JSON field) returns `422` with FastAPI's standard body.
- **Job statuses:** `uploading` (registered, file not confirmed yet), `queued`, `processing`, `done`, `failed`.
- **Retention:** transcripts, their text and their processed audio chunks are kept forever. Original uploads are deleted once processed. Failed jobs are deleted after 7 days, and segments registered but never uploaded after 24 hours, with their files.

## What the worker does to a segment

In order (`workers/audio.py`, `services/audio/`, `services/ai/transcription.py`):

1. **Download** the original from storage into a temporary folder.
2. **Decode and resample** to 16 kHz mono 16-bit audio, and **measure its full length** (later segments' positions in the lecture depend on it).
3. **Cut rumble and mains hum:** two 12 dB/octave high-pass filters at 100 Hz.
4. **Reduce steady noise** (fans, projectors, hiss): measure the quietest tenth of the recording as its noise floor, then remove 12 dB of noise at that level.
5. **Find speech:** WebRTC voice activity detection (mode 2) over 30 ms frames. Pauses of 500 ms or more split regions, bursts under 300 ms are dropped as noise, and 150 ms is kept around each region. Everything else is dead air and is thrown away.
6. **Pack into chunks** of at most 30 seconds, split at pauses, each recording where it started in the segment and how much silence was cut before it.
7. **Level** each chunk's loudest peak to just under full scale.
8. **Encode** each chunk as Opus, 24 kbps, speech-tuned (about 10x smaller than WAV).
9. **Transcribe** each chunk with Vosk (offline, CPU, small English model: lowercase, no punctuation, weak on jargon).
10. **Store:** chunks go to storage at `transcripts/<transcript_id>/<seq>/<idx>.ogg`. Then, in one database transaction: chunk rows, one **note chunk** per chunk that has text, the job marked `done` with its measured length, and the transcript rebuilt (every chunk's position in the whole lecture, and its full text).
11. **Delete the original** from storage.

If any step fails, the job becomes `failed` and the original stays in storage until the job expires. A chunk whose transcription alone fails does not fail the job: its text is `null` and it is counted in `failed_chunks`.

---

## Corrections

Each student has one personal spelling-correction dictionary, applied to their own transcripts and notes only (not past papers). A correction is applied at **read time**: adding one instantly fixes every past lecture and note it matches, and stored text is never rewritten. Deleting a correction instantly stops that fix on the next read, including for lectures where it previously applied.

### Matching rules (deterministic, no ML)

A correction's `wrong` text matches an occurrence in served text when, after case-folding and whitespace/punctuation normalization, they are:

1. **Exactly equal**, case-insensitively. Always applies, at any length: this is exactly what the student highlighted.
2. **The same word in the other number form** (singular↔plural), using a small suffix ruleset (`-s`/`-es`/`-ies`). Pluralizing `wrong` (so its plural occurrence is also caught) applies from 4 characters up; singularizing `wrong` (so its singular occurrence is also caught) needs 7+ characters — stripping a plural suffix tends to land on a shorter, more generic root word (e.g. "childs" → "child") that's more likely to appear elsewhere unrelated. `right` is pluralized/singularized the same way the match was found, so number agreement is kept ("eigenvalues" → "eigenvectors", not "eigenvector").
3. **The same phrase once spacing, hyphens and punctuation are removed**, so "data base", "data-base" and "database" all match each other. The same number rule from (2) applies to the whole phrase, treated as one long word.
4. **One character different** (inserted, deleted or substituted) from `wrong`, for a single word of 6+ characters only, at its exact form (not its plural sibling). Shorter words are skipped: common short words have too many close neighbours for a one-edit match to stay safe.

Matching is case-insensitive; the replacement keeps the matched text's capitalization style (ALL-CAPS, Capitalized, or as typed) rather than always using `right` verbatim.

New notes also get the dictionary passed into the generation prompt as a spelling preference, so freshly generated text is more likely to use the right spelling directly; this is in addition to, not instead of, the read-time matching above.

### `GET /corrections`

**Response `200`:** every correction for the caller, sorted by normalized `wrong` text: `[{"id": "...", "wrong": "recieve", "right": "receive", "created_at": "..."}, ...]`.

### `POST /corrections`

Add or update a correction. **Upsert by `wrong` text** (case/whitespace-normalized): resubmitting the same `wrong` updates `right` on the existing row (same `id` and `created_at`) instead of creating a duplicate.

**Body (JSON):** `{"wrong": "recieve", "right": "receive"}`. Both 1-100 characters.

**Checks:** empty (after trimming) or over-length fields, NUL characters, or `wrong` and `right` normalizing to the same text all give `400 {"error": "..."}`.

**Response `200`:** the stored correction: `{"id": "...", "wrong": "recieve", "right": "receive", "created_at": "..."}`.

### `DELETE /corrections/{correction_id}`

**Response `204`** if the caller owned that correction (now deleted); `404` if it doesn't exist or belongs to another student.

---

## Units

### `POST /units`

Add a course unit, personal to the authenticated student. Every transcript must belong to one.

**Body (JSON):** `{"id": "CSC 2101", "name": "Data Structures"}`. `id` is the unit code.

**Checks, in order:** the code (after normalizing to upper case and single spaces) must be 1-20 characters, else `400 {"error": "Unit code must be 1-20 characters"}`; the name (trimmed) 1-200 characters, else `400`. A code this student already has gives `409 {"error": "You already have a unit with that code"}`; the database decides per student, so two simultaneous requests can't both create it, but another student can freely use the same code.

**Response `201`:** the stored unit, normalized: `{"id": "CSC 2101", "name": "Data Structures"}`.

### `GET /units`

**Response `200`:** only the caller's own units, sorted by code: `[{"id": "BIO 1001", "name": "Biology"}, ...]`. Not paginated yet (marked `# Shortcut:`).

### `DELETE /units/{unit_id}`

Deletes a unit the caller owns, and everything under it: its transcripts (through the same bulk-delete path as `POST /transcripts/bulk-delete`, including asynchronous storage cleanup), topics, papers, questions and topic stats.

**Response `204`:** deleted. **`404`**: not this student's unit (unknown code, or someone else's — indistinguishable). **`409`**: a transcript in this unit is busy (a job still processing); nothing was deleted, retry later.

---

## Transcripts (lectures)

### `POST /transcripts/bulk-delete`

Send `{ "transcript_ids": ["<uuid>", "..."] }` with 1–100 IDs. Authentication is required. `204 No Content` means all matching transcripts owned by the student were deleted, including associated notes, hints, jobs and chunk rows. Missing, already-deleted, duplicate and foreign IDs do not change the response.

`409` means the batch was not applied because one of the owned transcripts is busy; keep local files and retry later. Invalid IDs and out-of-range batches return `422`. Clients should only delete local files once every batch is accepted.

Audio cleanup runs asynchronously and retries on storage failures. Where an upload was registered, cleanup waits for signed upload policies to expire (currently 15 minutes plus one minute of grace).

### `GET /transcripts`

Each row includes a `status` and a `preview` of up to 500 characters (or `null`). Use the notes endpoint for the full document.

Lists only the caller's transcripts, newest `created_at` first (id breaks ties).
Query: `limit` defaults to 50, range 1–100; `offset` defaults to 0, minimum 0. Invalid pagination returns 422.
Response `200`: `[{"id":"<UUID>","unit_id":"CSC 2101","title":null,"created_at":"<ISO timestamp>","finished_at":null}]`.
An empty page returns `[]`. Text-job status is excluded from audio segment progress in transcript detail.

### `POST /transcripts`

Start a lecture.

**Body (JSON):** `{"unit_id": "CSC 2101"}` (any spelling of the code).

**Checks:** the unit must exist, else `404 {"error": "Unit not found"}`.

**What it changes:** inserts a transcript owned by the authenticated student, with an empty `full_text` and `audio_file_url` set to its folder in storage (`s3://rin/transcripts/<id>/`).

**Response `201`:** `{"id": "<transcript_id>"}`.

### `POST /transcripts/{transcript_id}/segments`

Register one segment of the lecture and get the form to upload it straight to storage.

**Body (JSON):** `{"seq": 0, "filename": "lecture-part-1.m4a"}`. `seq` is the segment's position (0, 1, 2...); only the filename's suffix is used, to check the file type.

**Checks, in order:**

1. Suffix must be `.aac .m4a .mp3 .ogg .opus .wav`, else `400 {"error": "Please upload an audio file"}`.
2. `seq` must be `0`-`499`, else `400`.
3. The transcript must exist and belong to the caller, else `404 {"error": "Transcript not found"}`.
4. After finish, new segments must have `seq < expected_segments`, else `409`. Retries of existing segments still return the same job.

**What it changes:** creates a job with status `uploading` and an upload key `uploads/<job_id><suffix>`. If this transcript already has a job for that `seq`, that job is returned instead; the database enforces one job per transcript and seq, so a client can safely retry.

**Response `200`:**

```json
{
  "job_id": "<job_id>",
  "status": "uploading",
  "upload": {
    "url": "http://192.168.100.5:9000/rin",
    "fields": {"key": "uploads/<job_id>.m4a", "x-amz-algorithm": "...", "x-amz-credential": "...",
               "x-amz-date": "...", "policy": "...", "x-amz-signature": "..."}
  }
}
```

**Uploading the file:** send a `multipart/form-data` POST to `upload.url` with every entry of `upload.fields` as a text field, then the audio as a last field named `file` (S3 requires the file last). Storage answers `204` when stored. The form is valid for 30 minutes and only for that key; storage itself refuses a file over 50 MB (`400 EntityTooLarge`), so the API never receives the bytes. The URL uses `S3_PUBLIC_ENDPOINT` (the laptop's LAN IP), which is what a phone can reach.

**Audio duration:** each segment may contain at most 30 minutes of decoded audio (`MAX_SEGMENT_SECONDS = 1800`); 5-10 minute segments remain recommended. The worker rejects longer recordings with job status `failed`, never truncates them into successful partial lectures, and retains the original under the failed-job retention policy. Each FFmpeg decode/filter call has a 300-second timeout and each chunk encode a 120-second timeout; a timeout also fails the job. Duration validation happens after upload, during worker processing.

If the job is past `uploading` (already confirmed), `upload` is `null`: nothing needs sending again. If it is still `uploading`, every call returns a fresh form.

### `GET /transcripts/{transcript_id}`

The lecture so far.

**Errors:** `404 {"error": "Transcript not found"}`.

**Response `200`:**

```json
{
  "id": "<transcript_id>",
  "unit_id": "CSC 2101",
  "student_id": "00000000-0000-0000-0000-000000000001",
  "audio_file_url": "s3://rin/transcripts/<transcript_id>/",
  "full_text": "the lower class welcome to my youtube channel ...",
  "failed_chunks": 0,
  "segments_done": 2,
  "segments_total": 3,
  "segments": [
    {"seq": 0, "job_id": "<id>", "status": "done"},
    {"seq": 1, "job_id": "<id>", "status": "done"},
    {"seq": 2, "job_id": "<id>", "status": "uploading"}
  ]
}
```

- `full_text`: the text of every processed segment in lecture order (segment, then chunk), joined with single spaces. Rebuilt each time a segment finishes, so it can be read while later segments are still processing.
- `segments_done` / `segments_total`: finished versus registered segments. A segment never registered isn't counted, so equal numbers don't by themselves mean the lecture is complete.
- `failed_chunks`: chunks whose transcription failed; their text is missing from `full_text`.
- `segments` are always sorted by `seq`, whatever order they arrived in.

### `GET /transcripts/{transcript_id}/chunks`

The lecture's text chunk by chunk (its note chunks), with timing.

**Errors:** `404 {"error": "Transcript not found"}`.

**Response `200`:** in lecture order.

```json
[
  {"seq": 0, "idx": 0, "start_time": 960, "content": "the lower class welcome to my youtube channel ..."},
  {"seq": 1, "idx": 0, "start_time": 15054, "content": "..."}
]
```

- `start_time`: milliseconds from the start of the **whole lecture** (segment 0's start). Each segment begins where the earlier segments end, using their measured lengths. It is `null` while any earlier segment is missing or not processed yet, and filled in automatically once they are, so segments can be uploaded in any order.
- Chunks with no recognized speech, and chunks whose transcription failed, have no note chunk.

---

## Jobs (one segment each)

### `POST /jobs/{job_id}/uploaded`

Confirm the file is in storage, so the segment is queued for processing.

**Checks, in order:**

1. The job must exist, else `404 {"error": "Job not found"}`.
2. If it is already past `uploading`, the answer is its current status (`{"status": "queued"}`, `"done"`...). A retried confirm is harmless.
3. The file must be in storage under the job's key, else `400 {"error": "Upload not found. Send the file to the upload URL first"}`.

**What it changes:** `uploading` → `queued`, exactly once even if two confirms race.

**Response `200`:** `{"status": "queued"}`.

### `GET /jobs/{job_id}`

**Response `200`:** `{"status": "...", "chunks": <int>, "transcript_id": "<id>", "seq": <int>}`. `chunks` is `0` until `done`.

**Errors:** `404 {"error": "Job not found"}`.

**How statuses move:** `uploading` → (client confirms) `queued` → (a worker claims it, stamping the time) `processing` → `done` or `failed`. Every 60 seconds each worker also runs maintenance: a job stuck `processing` for over 15 minutes (its worker died) goes back to `queued`, or to `failed` after 3 tries. A `failed` job's reason is in the worker log (`docker compose logs workers`), not in the API.

### `GET /jobs/{job_id}/chunks`

One segment's chunks with timing and text. Only once the job is `done`.

**Errors:** `404` unknown job; `409 {"error": "Job is not finished yet"}` otherwise.

**Response `200`:**

```json
[
  {"idx": 0, "duration_ms": 12300, "size_bytes": 34000, "start_ms": 960, "pause_before_ms": 960,
   "loudness_db": -24.3, "transcript": "the lower class welcome ..."}
]
```

| Field | Meaning |
|---|---|
| `idx` | Position in the segment, from 0. Matches `/chunks/{idx}`. |
| `duration_ms` | Length of the chunk's audio after silence was cut. |
| `size_bytes` | Size of the Opus file. |
| `start_ms` | Where the chunk's first speech begins in **this segment's** original recording (for the whole lecture, use `start_time` from `/transcripts/{id}/chunks`). |
| `pause_before_ms` | Silence cut out between the previous chunk and this one. |
| `loudness_db` | Average level in dBFS before levelling (negative; closer to 0 is louder). |
| `transcript` | The chunk's text. `""` means no speech was recognized; `null` means transcription failed. |

### `GET /jobs/{job_id}/transcript`

One segment's text in one string. **Errors:** `404`; `409` until `done`.

**Response `200`:** `{"text": "...", "failed_chunks": 0}`: the chunk texts in order, joined with single spaces; failed chunks are skipped and counted.

### `GET /jobs/{job_id}/chunks/{idx}`

Download one processed chunk.

**Response `307`:** a redirect to a short-lived (60 minute) storage link for `transcripts/<transcript_id>/<seq>/<idx>.ogg`; the audio comes from storage, not through the API. Most HTTP clients follow it automatically and get `audio/ogg` (Opus, 24 kbps, 16 kHz mono).

**Errors:** `404 {"error": "Chunk not found"}` if the job doesn't exist or has no such chunk (including before `done`). A non-integer `idx` gives `422`.

## Past papers and topics

Paper and topic lists are scoped to the caller's unit. Unknown unit codes return `404` for these lists and for paper registration.

### `POST /papers`

JSON: `{"unit_id":"CSC 2101","year":2025,"filename":"exam.pdf"}`.
Unit codes are normalized; filenames must end in `.pdf` (case-insensitive), be 1–255 characters and contain no NUL.
Year must be 1990 through the current UTC year plus one. `unit_id` must be 1–100 characters.
Returns `201 {"paper_id":"<uuid>","job_id":"<uuid>","upload":{"url":"...","fields":{...}}}`.
Send all signed fields, then the PDF as the final multipart `file` field to the upload URL.
The policy allows 1 byte through `MAX_PAPER_BYTES` (20 MiB); its expiry is 30 minutes.
Keys are server-generated as `papers/<job_id>.pdf`; the supplied filename is only the paper title.
Then call the existing `POST /jobs/{job_id}/uploaded`, which queues the paper job. Poll `GET /jobs/{job_id}`.
The worker checks size and PDF signature, extracts questions and topics, embeds questions and refreshes topic statistics.
Errors: `400` for a non-PDF filename or out-of-range year. Worker errors set job status to `failed`.
Each POST creates a new paper; clients should retain the returned IDs instead of repeating registration.
PDFs and paper jobs are retained, including failures; failed-paper cleanup is not automatic.

### `GET /papers?unit_id=CSC%202101`

Returns an array of `{id, year, title, created_at, job_id, status, preview, can_retry}`, newest year first, then newest upload. `preview` is up to 280 characters of plain text from the first numbered extracted question on that paper, or `null` when no extracted question text is available. `can_retry` is true only for the uploader and a failed or unfinished job.
`limit` defaults to 50 (1–100); `offset` defaults to 0 (nonnegative).
Status is `uploading`, `queued`, `processing`, `done` or `failed` (null only if the paper has no job).

### `GET /papers/{paper_id}/questions`

Returns `{id, unit_id, title, year, status, questions}` for one ready paper. `questions` uses the topic detail question fields, ordered by printed number and ID. `limit` defaults to 100 (1–100); `offset` defaults to 0.
Access follows the caller's course scope (currently course ownership); unknown or out-of-scope papers return `404`, and papers not ready return `409`.

### `GET /papers/{paper_id}/source-pages/{page}`

For a ready paper in the caller's course scope, renders one original source page as a private, non-cacheable PNG. No PDF or object URL is returned. `page` is one-based (1–100); `X-Source-Page-Count` is the number of pages available for preview (capped at 100). Images fit within 1600 pixels per side. Missing, not-ready, unauthorized or past-end pages return `404`; an unreadable source returns `422`; a busy renderer returns `503`. This endpoint does not infer which page belongs to a question.

`GET /papers/{paper_id}/questions/{question_id}/source-page` uses the same authenticated image response, with `X-Source-Page` identifying the matched page. It returns `204` if a substantial verbatim question quote cannot be matched to exactly one page of the source text layer; offer a generic source-page preview instead. A question outside the selected paper also returns `404`. No crop or page number is guessed.

### `POST /papers/{paper_id}/retry`

Uploader only, within the caller's course scope. Returns `404` for an unknown or unauthorized paper. Does not create a paper or job. Returns `{paper_id, job_id, status}`. If the source PDF is retained, queues the same job; if it needs a file, returns `status: "reselect"` and a fresh `upload` form. Use the same job's upload confirmation after sending that PDF. Already queued, processing, or ready jobs return their current status without starting another run. A concurrent transition that cannot be resolved returns `409`.

Paper deletion is not exposed. Signed POST policies can still write to the paper's key after a database delete; safe deletion needs durable cleanup covering the full upload lease and in-flight uploads, not a one-shot object delete.

### `GET /topics?unit_id=CSC%202101`

Returns an array of `{id, name, description, frequency, likely_score, lecturer_hint_count, question_count}`,
ranked by decreasing score, then name. `limit` defaults to 50 (1–100); `offset` defaults to 0.
`frequency` counts distinct papers containing the topic, not the number of questions.
The score is bounded to 0–1: 50% share of unit papers, 30% recency-weighted share of papers,
10% share of question marks and 10% lecturer hints (saturating at five hints).
A paper's recency weight is `1 / (1 + max(current_year - paper_year, 0))`; denominators include all registered unit papers.
Empty denominators contribute zero. Scores are recomputed after paper extraction or lecture hint changes.
Scores are ranking heuristics, not exam probabilities. Descriptions may be null.

### `GET /topics/{topic_id}`

Returns `{id, unit_id, name, description, questions:[{id, paper_id, year, number, marks, question_type, content}]}`.
Questions are ordered by newest year, then printed number and ID. `limit` (default 50, max 100) and `offset` paginate questions.
Returns `404 {"error":"Topic not found"}` for malformed or unknown topic IDs.
Question content and paper titles are untrusted text; clients must render them as text, not raw HTML.

## Authentication and profile

See the [Better Auth guide](auth-service/README.md) to register, sign in, and exchange the session bearer for the JWT accepted by the Python API.

### `GET /me`

Requires a valid JWT (or explicitly enabled Dev header). Response `200`: `{"id":"<student UUID>","name":"Student"}`.
The first authenticated request upserts the matching local student. Missing/invalid/expired credentials return 401.

## Lecture notes and questions

These endpoints require the same authentication as other Python endpoints. Missing/invalid credentials return 401.
Transcript endpoints return 404 for another student's transcript as well as a missing one. Invalid UUIDs/bodies return 422.
Model-generated Markdown is untrusted: clients must sanitize rendered Markdown and disable raw HTML.

### `POST /transcripts/{transcript_id}/finish`

New clients send `{"expected_segments": 3}` using the final number of locally recorded segments (`0`–`500`, integer).
The server records `finished_at` and the count once; it continues accepting missing declared positions `0` through `count - 1`.
Notes stay `none` until every declared position is processed. The final audio completion queues notes automatically.
A count that excludes a registered segment or differs from the first declaration returns `409`; an invalid count returns `422`.
An empty lecture uses count `0`. Returns `200` with the same body as `GET /transcripts/{transcript_id}/notes`.

Legacy no-body callers must register all segments before finishing. On first finish, the server infers the count from the highest registered sequence, so it cannot detect an unregistered tail. Lectures finished before this contract have no declaration and only allow registration retries of existing jobs.
Repeated finish calls preserve queued, processing and completed note jobs; a failed text job is requeued with attempts reset to zero.
Keep the recording and its sequence in the local upload queue until the server confirms acceptance.

### `GET /transcripts/{transcript_id}/notes`

Response: `{status, title, summary, notes, hints:[{quote, topic, start_time}]}`.
`status` is `none|queued|processing|done|failed`; title, summary and Markdown notes are nullable until generated.
Hint `topic` may be null; `start_time` is milliseconds into the lecture (nullable when unknown).
With fewer than 25 recognized words, the notes return the recognized speech (or a no-speech message) without calling the generation model. Otherwise, generation edits Vosk punctuation and jargon, tags existing unit topics, and extracts explicit exam hints.
Lectures above approximately 150,000 text characters are split at segment/chunk boundaries and merged.
A failed embedding/statistics stage leaves generated fields available, but status remains `failed` until a retry succeeds.

### `POST /ask`

Body: `{question, unit_id?, limit?}`. Question must contain 1–2000 characters and cannot be whitespace-only.
`limit` defaults to 8 and is an integer from 1 to 8; `unit_id` is an optional unit code (1–100 characters).
Retrieves up to `limit` embedded chunks owned by the caller, filtered to the unit when supplied, plus up to five embedded
past-paper questions from that unit. Without `unit_id`, no paper questions are retrieved. Unembedded chunks are unavailable
until their notes job embeds them. Unknown units or empty retrieval return an explicit insufficient-evidence answer.
Response: `{answer, citations:[0], sources:[{id:0, transcript_id, start_time, text}]}`.
Citation integers reference source IDs; invalid model citation IDs are removed. Paper sources additionally contain
`question_id` and `paper_id`, with null `transcript_id` and `start_time`. All retrieved sources are returned.
Answers are instructed to use only these sources and state when coverage is insufficient. Model/provider failures return
`502 {"error":"Could not answer right now; try again"}` without exposing provider details.
