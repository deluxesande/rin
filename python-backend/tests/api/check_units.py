from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update

import main
import settings
from services.db.engine import connection
from services.db.models import Job
from services.jobs.add import add_segment
from services.jobs.update import finish_audio_job
from tests.testdb import test_db

with test_db(), TestClient(main.app, headers={"Authorization": f"Dev {settings.DEV_STUDENT_ID}"}) as client:
    # 1. A unit is stored under one spelling of its code
    created = client.post("/units", json={"id": "  csc   2101 ", "name": " Data Structures "})
    assert created.status_code == 201 and created.json() == {"id": "CSC 2101", "name": "Data Structures"}
    assert client.post("/units", json={"id": "CSC 2101", "name": "Again"}).status_code == 409

    # 2. Bad input is refused
    assert client.post("/units", json={"id": " ", "name": "x"}).status_code == 400
    assert client.post("/units", json={"id": "X" * 21, "name": "x"}).status_code == 400
    assert client.post("/units", json={"id": "MAT 1101", "name": ""}).status_code == 400
    assert client.post("/units", json={"name": "no code"}).status_code == 422

    # 3. Listed in code order
    client.post("/units", json={"id": "BIO 1001", "name": "Biology"})
    assert [u["id"] for u in client.get("/units").json()] == ["BIO 1001", "CSC 2101"]

    # 4. Personal: another student can have the exact same code, independently; no cross-visibility
    other = f"Dev {uuid4()}"
    client.headers["Authorization"] = other
    assert client.get("/units").json() == []
    assert client.post("/units", json={"id": "CSC 2101", "name": "Someone Else's"}).status_code == 201
    assert [u["id"] for u in client.get("/units").json()] == ["CSC 2101"]
    for path in ("/transcripts", "/papers?unit_id=CSC%202101", "/topics?unit_id=CSC%202101"):
        if path == "/transcripts":
            assert client.post(path, json={"unit_id": "BIO 1001"}).status_code == 404  # owner's code, not theirs
        else:
            assert client.get(path).status_code == 200  # their own CSC 2101, not owner's
    assert client.post("/ask", json={"question": "x", "unit_id": "BIO 1001"}).status_code == 404
    assert client.delete("/units/BIO 1001").status_code == 404  # not theirs
    client.headers["Authorization"] = f"Dev {settings.DEV_STUDENT_ID}"

    # 5. Delete: a busy lecture blocks it; once free, the unit and everything under it is gone
    transcript_id = client.post("/transcripts", json={"unit_id": "BIO 1001"}).json()["id"]
    job = add_segment(transcript_id, 0, ".wav")
    with connection() as db:
        db.execute(update(Job).where(Job.id == job["id"]).values(status="processing"))
    assert client.delete("/units/bio 1001").status_code == 409
    with connection() as db:
        db.execute(update(Job).where(Job.id == job["id"]).values(status="queued"))
    finish_audio_job(job["id"], transcript_id, 0, 1000, [{"idx": 0, "duration_ms": 900, "size_bytes": 10, "transcript": "hi"}])
    assert client.delete("/units/bio 1001").status_code == 204
    assert client.get(f"/transcripts/{transcript_id}").status_code == 404
    assert [u["id"] for u in client.get("/units").json()] == ["CSC 2101"]
    assert client.delete("/units/bio 1001").status_code == 404  # already gone, idempotent
print("ok")
