import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import main
import settings
from services.jobs import queue as jobs
from tests.testdb import test_db

folder = Path(tempfile.mkdtemp())
settings.UPLOAD_DIR = folder / "uploads"
settings.PROCESSED_DIR = folder / "processed"

with test_db(), TestClient(main.app) as client:
    # A finished job with one chunk on disk
    job_id = jobs.add_job(folder / "a.m4a")
    jobs.claim_job()
    (settings.PROCESSED_DIR / job_id).mkdir(parents=True)
    (settings.PROCESSED_DIR / job_id / "0000.ogg").write_bytes(b"OggS-fake")
    jobs.add_chunks(
        job_id,
        [
            {
                "idx": 0, "duration_ms": 1234, "size_bytes": 9, "start_ms": 500, "pause_before_ms": 500,
                "loudness_db": -18.5, "transcript": "hello class",
            }
        ],
    )  # fmt: skip
    jobs.finish_job(job_id, 1)

    assert client.get(f"/jobs/{job_id}/chunks").json() == [
        {
            "idx": 0, "duration_ms": 1234, "size_bytes": 9, "start_ms": 500, "pause_before_ms": 500,
            "loudness_db": -18.5, "transcript": "hello class",
        }
    ]  # fmt: skip
    got = client.get(f"/jobs/{job_id}/chunks/0")
    assert got.status_code == 200 and got.content == b"OggS-fake" and got.headers["content-type"] == "audio/ogg"
    assert client.get(f"/jobs/{job_id}/chunks/5").status_code == 404  # no such chunk
    assert client.get("/jobs/not-a-uuid/chunks/0").status_code == 404
    assert client.get("/jobs/not-a-uuid/chunks").status_code == 404

    # The transcript is the chunk texts joined in order, and a failed chunk is counted instead of hidden
    assert client.get(f"/jobs/{job_id}/transcript").json() == {"text": "hello class", "failed_chunks": 0}
    assert client.get("/jobs/not-a-uuid/transcript").status_code == 404

    # Results are only served once the job is done
    waiting = jobs.add_job(folder / "b.m4a")
    assert client.get(f"/jobs/{waiting}/chunks").status_code == 409
    assert client.get(f"/jobs/{waiting}/chunks/0").status_code == 404
    assert client.get(f"/jobs/{waiting}/transcript").status_code == 409
print("ok")
