from functools import partial

import httpx
from fastapi.testclient import TestClient

import api.transcripts.add as transcript_api
import main
import settings
from tests.testdb import test_db
from tests.teststorage import test_bucket

with test_db(), test_bucket(), TestClient(main.app, headers={"Authorization": f"Dev {settings.DEV_STUDENT_ID}"}) as client:
    client.post("/units", json={"id": "CSC 2101", "name": "Data Structures"})

    # 1. A transcript needs a known unit (the code is matched in any spelling)
    assert client.post("/transcripts", json={"unit_id": "NOPE 0000"}).status_code == 404
    created = client.post("/transcripts", json={"unit_id": "csc 2101"})
    assert created.status_code == 201
    transcript_id = created.json()["id"]
    detail = client.get(f"/transcripts/{transcript_id}").json()
    assert detail["unit_id"] == "CSC 2101" and detail["student_id"] == settings.DEV_STUDENT_ID
    assert (detail["full_text"], detail["segments"]) == ("", [])
    assert client.get("/transcripts/nope").status_code == 404
    assert client.get(f"/transcripts/{transcript_id}/chunks").json() == []

    # 2. Registering a segment checks the file type, the position and the transcript
    def segment(seq: int = 0, filename: str = "a.m4a", tid: str = transcript_id):
        return client.post(f"/transcripts/{tid}/segments", json={"seq": seq, "filename": filename})

    assert segment(filename="a.exe").status_code == 400
    assert segment(seq=-1).status_code == 400 and segment(seq=settings.MAX_SEGMENTS).status_code == 400
    assert segment(tid="00000000-0000-0000-0000-000000000000").status_code == 404
    first = segment().json()
    assert first["status"] == "uploading" and first["upload"]["fields"]["key"] == f"uploads/{first['job_id']}.m4a"
    assert settings.S3_PUBLIC_ENDPOINT in first["upload"]["url"]  # signed for the address phones use
    assert segment().json()["job_id"] == first["job_id"]  # a retry gets the same job

    # 3. Confirming before uploading is refused; the upload goes straight to storage, then the job is queued
    confirm = f"/jobs/{first['job_id']}/uploaded"
    assert client.post(confirm).status_code == 400
    upload = first["upload"]
    sent = httpx.post(upload["url"], data=upload["fields"], files={"file": ("a.m4a", b"x" * 100)})
    assert sent.status_code == 204
    assert client.post(confirm).json() == {"status": "queued"}
    assert client.post(confirm).json() == {"status": "queued"}  # a retried confirm is fine
    assert segment().json()["upload"] is None  # already uploaded: no new upload URL

    # 4. Storage itself refuses a file over the cap
    transcript_api.presign_upload = partial(transcript_api.presign_upload, max_bytes=50)
    big = segment(seq=1).json()["upload"]
    assert httpx.post(big["url"], data=big["fields"], files={"file": ("a.m4a", b"x" * 100)}).status_code == 400
    assert [s["seq"] for s in client.get(f"/transcripts/{transcript_id}").json()["segments"]] == [0, 1]
print("ok")
