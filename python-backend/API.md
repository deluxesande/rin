# Rin API reference

What every endpoint does, what it checks, what it changes, and what it returns. Interactive docs are at `/docs` while the API runs; the Postman collection is `postman/Rin.postman_collection.json`.

## The big picture

A student records a lecture on a client (Android now; Windows and web later). The lecture is one **transcript**, uploaded as 5-10 minute **segments**. The audio never passes through the API: the client asks the API where to upload a segment, sends the file straight to storage (MinIO, S3-compatible), then tells the API it is there. A worker process cleans the audio, cuts it into speech chunks, transcribes them offline with Vosk, and stores the chunks and the text.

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

Run it: `docker compose --env-file .env up -d --build` starts Postgres, MinIO, the API (port 8000) and the workers. The API reloads on code changes and the workers restart on code changes.

## Conventions

- **No auth yet.** Every endpoint is open, and every transcript belongs to one seeded dev student (marked `# Shortcut:` in the code). LAN only.
- **IDs:** transcripts and jobs are UUIDs; a malformed id gets the same 404 as an unknown one. Units are identified by their code (e.g. `CSC 2101`), stored in one spelling: upper case, single spaces. `csc  2101` and `CSC 2101` are the same unit everywhere.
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

## Units

### `POST /units`

Add a course unit. Every transcript must belong to one.

**Body (JSON):** `{"id": "CSC 2101", "name": "Data Structures"}`. `id` is the unit code.

**Checks, in order:** the code (after normalizing to upper case and single spaces) must be 1-20 characters, else `400 {"error": "Unit code must be 1-20 characters"}`; the name (trimmed) 1-200 characters, else `400`. A code that already exists gives `409 {"error": "That unit code already exists"}`; the database decides, so two simultaneous requests can't both create it.

**Response `201`:** the stored unit, normalized: `{"id": "CSC 2101", "name": "Data Structures"}`.

### `GET /units`

**Response `200`:** every unit, sorted by code: `[{"id": "BIO 1001", "name": "Biology"}, ...]`. Not paginated yet (marked `# Shortcut:`).

---

## Transcripts (lectures)

### `POST /transcripts`

Start a lecture.

**Body (JSON):** `{"unit_id": "CSC 2101"}` (any spelling of the code).

**Checks:** the unit must exist, else `404 {"error": "Unit not found"}`.

**What it changes:** inserts a transcript owned by the dev student, with an empty `full_text` and `audio_file_url` set to its folder in storage (`s3://rin/transcripts/<id>/`).

**Response `201`:** `{"id": "<transcript_id>"}`.

### `POST /transcripts/{transcript_id}/segments`

Register one segment of the lecture and get the form to upload it straight to storage.

**Body (JSON):** `{"seq": 0, "filename": "lecture-part-1.m4a"}`. `seq` is the segment's position (0, 1, 2...); only the filename's suffix is used, to check the file type.

**Checks, in order:**

1. Suffix must be `.aac .m4a .mp3 .ogg .opus .wav`, else `400 {"error": "Please upload an audio file"}`.
2. `seq` must be `0`-`499`, else `400`.
3. The transcript must exist, else `404 {"error": "Transcript not found"}`.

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
