import tempfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

import main
import settings
from services.jobs.add import add_segment
from services.jobs.update import claim_job, finish_audio_job, mark_uploaded
from services.storage import s3
from services.storage.keys import chunk_key
from services.transcripts.add import add_transcript
from services.units.add import add_unit
from tests.testdb import test_db
from tests.teststorage import test_bucket

with test_db(), test_bucket(), TestClient(main.app, headers={"Authorization": f"Dev {settings.DEV_STUDENT_ID}"}) as client:
    # A finished segment with one chunk in storage
    add_unit(settings.DEV_STUDENT_ID, "CSC 2101", "Data Structures")
    transcript_id = add_transcript("CSC 2101", settings.DEV_STUDENT_ID)
    assert transcript_id is not None
    job = add_segment(transcript_id, 0, ".m4a")
    mark_uploaded(job["id"])
    claim_job()
    chunk = Path(tempfile.mkdtemp()) / "0000.ogg"
    chunk.write_bytes(b"OggS-fake")
    s3.upload(chunk, chunk_key(transcript_id, 0, 0), "audio/ogg")
    row = {"idx": 0, "duration_ms": 1234, "size_bytes": 9, "start_ms": 500, "pause_before_ms": 500,
           "loudness_db": -18.5, "transcript": "hello class"}  # fmt: skip
    finish_audio_job(job["id"], transcript_id, 0, 60_000, [row])

    # 1. Status, chunks and text
    status = {"status": "done", "chunks": 1, "transcript_id": transcript_id, "seq": 0}
    assert client.get(f"/jobs/{job['id']}").json() == status
    assert client.get(f"/jobs/{job['id']}/chunks").json() == [row]
    assert client.get(f"/jobs/{job['id']}/transcript").json() == {"text": "hello class", "failed_chunks": 0}
    assert client.get("/jobs/not-a-uuid").status_code == 404
    assert client.get("/jobs/not-a-uuid/transcript").status_code == 404

    # 2. A chunk is a short-lived link straight to storage, and only for chunks the database lists
    got = client.get(f"/jobs/{job['id']}/chunks/0", follow_redirects=False)
    assert got.status_code == 307
    audio = httpx.get(got.headers["location"])
    assert audio.status_code == 200 and audio.content == b"OggS-fake"
    assert client.get(f"/jobs/{job['id']}/chunks/5", follow_redirects=False).status_code == 404
    assert client.get("/jobs/not-a-uuid/chunks/0", follow_redirects=False).status_code == 404

    # 3. Results are only served once the job is done
    waiting = add_segment(transcript_id, 1, ".m4a")
    for path in ("chunks", "transcript"):
        assert client.get(f"/jobs/{waiting['id']}/{path}").status_code == 409
    assert client.get(f"/jobs/{waiting['id']}/chunks/0", follow_redirects=False).status_code == 404
print("ok")
