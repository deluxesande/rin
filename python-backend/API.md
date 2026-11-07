# Rin API reference

What every endpoint does, what it checks, what it changes, and what it returns. Interactive docs are at `/docs` while the API runs; the Postman collection is `postman/Rin.postman_collection.json`.

## The big picture

The client records a lecture as 5-10 minute segments and uploads each one. The API only saves the file and queues a job, then answers right away. A separate worker process (`python -m workers`) does the heavy work. The client checks the job until it is `done`, then reads the transcript.

```
POST /upload ──► file saved to uploads/, job row = queued ──► returns {"id": job_id}
                                  │
                      worker claims the job (processing)
                                  │
   decode + clean ► find speech ► cut into chunks ► Opus files ► Vosk text ► chunk rows saved
                                  │
                          job = done (or failed)
                                  │
GET /jobs/{id} · /chunks · /transcript · /chunks/{idx}       GET /lectures/{id} · /transcript
```

Run it: API `uv run --env-file .env fastapi dev main.py`, workers `uv run --env-file .env python -m workers`. Workers do not reload on code changes; restart them.

## Conventions

- **No auth yet.** Every endpoint is open and nothing is scoped per user (marked `# Shortcut:` in the code). Do not expose the API beyond the dev client.
- **IDs are UUIDs.** A malformed id gets the same 404 as an unknown one.
- **Errors are `{"error": "<sentence>"}`** with a status code. The exception is FastAPI's own validation (a missing `file`, a non-integer `seq` or `idx`), which returns `422` with FastAPI's standard body.
- **Job statuses:** `queued` (waiting for a worker), `processing` (a worker has it), `done`, `failed`.
- **Retention:** finished jobs, their chunk rows and their processed files are deleted 7 days after creation.

## What the worker does to a recording

This is the "processing" behind `/upload`, in order (`services/audio/chunking.py`, `services/audio/encoding.py`, `services/ai/transcription.py`):

1. **Decode and resample.** ffmpeg turns any accepted format into 16 kHz mono 16-bit audio.
2. **Cut rumble and mains hum.** Two 12 dB/octave high-pass filters at 100 Hz (24 dB/octave together).
3. **Reduce steady noise** (fans, projectors, hiss). The worker measures the quietest tenth of the recording to find its noise floor, then removes 12 dB of noise at that level (`afftdn`).
4. **Find speech.** WebRTC voice activity detection (mode 2) scans 30 ms frames. Pauses of 500 ms or more split regions, bursts shorter than 300 ms are dropped as noise, and 150 ms is kept around each region so word edges are not clipped. Everything else is dead air and is thrown away.
5. **Pack into chunks.** Consecutive speech regions are packed into chunks of at most 30 seconds, split at pauses. Each chunk records where it started in the original recording and how much silence was cut before it.
6. **Level.** Each chunk's loudest peak is raised to just under full scale (after speech detection, so the noise floor is not boosted).
7. **Encode.** Each chunk is written as Opus, 24 kbps, speech-tuned (about 10x smaller than WAV) to `processed/<job_id>/0000.ogg`, `0001.ogg`, and so on.
8. **Transcribe.** Vosk (offline, CPU, small English model) turns each chunk's audio into text.
9. **Save.** One row per chunk (timing, loudness, transcript) goes into the database, the job becomes `done`, and the original upload is deleted.

If anything in steps 1-7 or 9 raises, the job becomes `failed` and the original upload is kept until the job expires. A chunk whose transcription alone fails does not fail the job: its transcript is `null`.

---

## `POST /upload`

Upload one audio file (a standalone recording, or one segment of a lecture). It is saved, queued, and answered immediately; processing happens later in a worker.

**Request:** `multipart/form-data`

| Field | Required | Meaning |
|---|---|---|
| `file` | yes | The audio. Allowed suffixes: `.aac .m4a .mp3 .ogg .opus .wav`. Up to 50 MB. |
| `lecture_id` | no | The lecture this segment belongs to (from `POST /lectures`). |
| `seq` | no | The segment's position in the lecture: 0, 1, 2... Must be `0`-`499`. |

`lecture_id` and `seq` go together: send both or neither.

**What it checks, in this order:**

1. File suffix is allowed, else `400 {"error": "Please upload an audio file"}`. Only the suffix is checked, not the content: a renamed non-audio file passes here and fails later in the worker.
2. Size is at most 50 MB, else `413 {"error": "Segment too large. Upload in 5-10 minute segments"}`. The size is known after parsing, before anything is written to the final location.
3. Lecture fields: only one of the two sent gives `400 {"error": "Send both lecture_id and seq, or neither"}`; `seq` out of range gives `400`; an unknown or malformed `lecture_id` gives `404 {"error": "Lecture not found"}`.
4. **Retry safety:** if that lecture already has a job for that `seq`, its id is returned and nothing new is saved. A client can resend a segment after a dropped connection without creating duplicates, and two simultaneous sends of the same segment end with one job (the database enforces one job per lecture and `seq`).

**What it changes:** saves the file as `uploads/<random hex>.<suffix>` (the client's filename is never used), and inserts a `jobs` row with status `queued`.

**Response `200`:** `{"id": "<job_id>"}`. Keep this id; every other job endpoint uses it.

**Notes:** the body is copied to disk in a worker thread so other requests keep being served. Segments can arrive in any order. Put a proxy limit (`client_max_body_size 50m`) in front too, because the framework spools the whole body before the size check runs.

---

## `GET /jobs/{job_id}`

Where is this job? The client polls it after an upload.

**Response `200`:** `{"status": "queued" | "processing" | "done" | "failed", "chunks": <int>}`. `chunks` is the number of chunks produced and is `0` until the job is `done`.

**Errors:** `404 {"error": "Job not found"}` for an unknown or malformed id.

**How statuses move:** a worker flips `queued` to `processing` and stamps the claim time. When it finishes, the job becomes `done` (or `failed`). Every 60 seconds each worker also runs maintenance: a job stuck in `processing` for more than 15 minutes (its worker died) goes back to `queued`, or to `failed` once it has been tried 3 times.

**Typical use:** poll every couple of seconds until `done` or `failed`. A `failed` job means the file could not be decoded or processed; the reason is in the worker's terminal, not in the API.

---

## `GET /jobs/{job_id}/chunks`

The chunk list with timing and text. Only available once the job is `done`.

**Errors:** `404` unknown job; `409 {"error": "Job is not finished yet"}` while `queued`, `processing` or `failed`.

**Response `200`:** a list in chunk order.

```json
[
  {
    "idx": 0,
    "duration_ms": 12300,
    "size_bytes": 34000,
    "start_ms": 960,
    "pause_before_ms": 960,
    "loudness_db": -24.3,
    "transcript": "the lower class welcome to my youtube channel ..."
  }
]
```

| Field | Meaning |
|---|---|
| `idx` | Position, starting at 0. Matches the file number in `/chunks/{idx}`. |
| `duration_ms` | Length of the chunk's audio after silence was cut. |
| `size_bytes` | Size of the Opus file. |
| `start_ms` | Where the chunk's first speech begins in the **original** recording. Use it to link text back to the original timeline. |
| `pause_before_ms` | Silence that was cut out between the previous chunk and this one (for the first chunk, the silence before the first speech). |
| `loudness_db` | Average level of the chunk in dBFS before levelling (always negative; closer to 0 is louder), so quiet and loud passages stay comparable. |
| `transcript` | The text of this chunk. `""` means no speech was recognized; `null` means transcription of this chunk failed. |

Because dead air is removed, chunk durations do not add up to the original length. The original timeline is `start_ms`, not the sum of durations.

---

## `GET /jobs/{job_id}/transcript`

The whole job's text in one string. This is the endpoint to read the result.

**Errors:** `404` unknown job; `409 {"error": "Job is not finished yet"}` until `done`.

**Response `200`:**

```json
{"text": "the lower class welcome to my youtube channel ...", "failed_chunks": 0}
```

- `text`: every chunk's transcript in order, joined with single spaces. Chunks with no speech add nothing.
- `failed_chunks`: how many chunks had a `null` transcript. They are skipped in `text`, so a non-zero value means the text has gaps (see the worker log for why).

**Text quality:** Vosk's small English model returns lowercase text with no punctuation and is weak on technical vocabulary. A larger Vosk model is more accurate but needs gigabytes of RAM per worker.

---

## `GET /jobs/{job_id}/chunks/{idx}`

Download one processed chunk as audio, so you can listen to what was transcribed.

**Path:** `idx` is the chunk's integer `idx`. A non-integer gives `422`.

**Response `200`:** the Opus file, `Content-Type: audio/ogg` (24 kbps, 16 kHz mono speech).

**Errors:** `404 {"error": "Chunk not found"}` if the job does not exist or has no such chunk. A chunk is served only if the database lists it for that job, and the file path is built from the validated job id and the integer, so no client-supplied text ever reaches the filesystem. Unlike `/chunks`, this does not return 409 for unfinished jobs; before `done` there are simply no chunk rows, so it answers 404.

---

## `POST /lectures`

Create a lecture, the container that ties several uploaded segments together in order.

**Request:** no body.

**Response `201`:** `{"id": "<lecture_id>"}`.

**What it changes:** inserts one `lectures` row. Nothing is processed. The id is then sent as `lecture_id` on each `POST /upload`, together with that segment's `seq`.

---

## `GET /lectures/{lecture_id}`

What has arrived for this lecture, and how far along each segment is.

**Errors:** `404 {"error": "Lecture not found"}` for an unknown or malformed id.

**Response `200`:**

```json
{
  "id": "<lecture_id>",
  "segments": [
    {"seq": 0, "job_id": "<id>", "status": "done"},
    {"seq": 1, "job_id": "<id>", "status": "processing"},
    {"seq": 2, "job_id": "<id>", "status": "queued"}
  ]
}
```

Segments are always sorted by `seq`, whatever order they were uploaded in. A new lecture returns `"segments": []`. A missing `seq` in the list means that segment has not been uploaded yet. Use each `job_id` with the `/jobs/...` endpoints for per-segment detail.

---

## `GET /lectures/{lecture_id}/transcript`

The text of the whole lecture so far, in lecture order, with a progress count.

**Errors:** `404 {"error": "Lecture not found"}`.

**Response `200`:**

```json
{"text": "...", "failed_chunks": 1, "segments_done": 2, "segments_total": 3}
```

- `text`: the transcripts of every **finished** segment, ordered by `seq` and then chunk `idx`, joined with single spaces.
- `segments_done` / `segments_total`: segments finished versus segments uploaded. When they differ, `text` is partial; ask again later. A segment that is not uploaded yet is not counted in the total, so `done == total` does not by itself mean the lecture is complete.
- `failed_chunks`: chunks across the finished segments whose transcription failed.

Unlike `GET /jobs/{id}/transcript`, this never answers 409: it returns whatever is done, which can be an empty `text` with `segments_done: 0`. A `failed` segment counts toward the total but contributes no text.
