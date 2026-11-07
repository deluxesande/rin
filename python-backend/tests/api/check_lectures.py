import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

import main
import settings
from services.jobs import queue as jobs
from tests.testdb import test_db

settings.UPLOAD_DIR = Path(tempfile.mkdtemp()) / "uploads"


def upload(client, name="a.m4a", **fields):
    return client.post("/upload", files={"file": (name, b"x" * 100)}, data=fields)


with test_db(), TestClient(main.app) as client:
    created = client.post("/lectures")
    assert created.status_code == 201
    lecture = created.json()["id"]
    assert client.get(f"/lectures/{lecture}").json() == {"id": lecture, "segments": []}
    assert client.get("/lectures/nope").status_code == 404

    # Segments arrive out of order and come back in order
    third = upload(client, lecture_id=lecture, seq="2")
    first = upload(client, lecture_id=lecture, seq="0")
    second = upload(client, lecture_id=lecture, seq="1")
    assert all(r.status_code == 200 for r in (first, second, third))
    segments = client.get(f"/lectures/{lecture}").json()["segments"]
    assert [s["seq"] for s in segments] == [0, 1, 2]
    assert segments[0]["job_id"] == first.json()["id"] and segments[0]["status"] == "queued"

    # A retry of segment 1 gets the same job back and saves nothing new
    saved = len(list(settings.UPLOAD_DIR.iterdir()))
    again = upload(client, lecture_id=lecture, seq="1")
    assert again.json() == second.json()
    assert len(list(settings.UPLOAD_DIR.iterdir())) == saved
    assert len(client.get(f"/lectures/{lecture}").json()["segments"]) == 3

    # Bad input is refused and nothing is saved
    refused = [
        upload(client, lecture_id=lecture),  # seq missing
        upload(client, seq="0"),  # lecture_id missing
        upload(client, lecture_id=lecture, seq="-1"),
        upload(client, lecture_id=lecture, seq=str(settings.MAX_SEGMENTS)),
    ]
    assert [r.status_code for r in refused] == [400, 400, 400, 400]
    assert upload(client, lecture_id="00000000-0000-0000-0000-000000000000", seq="0").status_code == 404
    assert upload(client, lecture_id="nope", seq="0").status_code == 404
    assert len(list(settings.UPLOAD_DIR.iterdir())) == saved

    # A standalone recording still works, and the segment jobs are claimed oldest first
    assert upload(client).status_code == 200
    claimed = jobs.claim_job()
    assert claimed is not None and claimed[0] == third.json()["id"]  # first one uploaded

    # The lecture transcript joins finished segments in seq order and says how many are still missing
    assert client.get(f"/lectures/{lecture}/transcript").json() == {
        "text": "", "failed_chunks": 0, "segments_done": 0, "segments_total": 3,
    }  # fmt: skip
    chunk = {"duration_ms": 1, "size_bytes": 1}
    jobs.add_chunks(second.json()["id"], [{"idx": 0, "transcript": "beta", **chunk}, {"idx": 1, "transcript": None, **chunk}])
    jobs.add_chunks(first.json()["id"], [{"idx": 0, "transcript": "alpha", **chunk}])
    jobs.finish_job(second.json()["id"], 2)
    jobs.finish_job(first.json()["id"], 1)
    assert client.get(f"/lectures/{lecture}/transcript").json() == {
        "text": "alpha beta", "failed_chunks": 1, "segments_done": 2, "segments_total": 3,
    }  # fmt: skip
    assert client.get("/lectures/nope/transcript").status_code == 404
print("ok")
