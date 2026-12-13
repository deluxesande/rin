from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import insert, update

import main
from services.db.engine import connection
from services.db.models import Job, Transcript
from tests.testdb import test_db

with test_db(), TestClient(main.app) as client:
    # 1. Every existing resource requires an authenticated caller.
    for method, path, body in [
        ("GET", "/me", None), ("GET", "/units", None),
        ("POST", "/units", {"id": "AUTH 1", "name": "Auth"}),
        ("GET", "/transcripts", None),
        ("POST", "/transcripts", {"unit_id": "AUTH 1"}),
        ("GET", "/transcripts/nope", None), ("GET", "/transcripts/nope/chunks", None),
        ("POST", "/transcripts/nope/segments", {"seq": 0, "filename": "a.wav"}),
        ("GET", "/jobs/nope", None), ("GET", "/jobs/nope/chunks", None),
        ("GET", "/jobs/nope/transcript", None), ("GET", "/jobs/nope/chunks/0", None),
        ("POST", "/jobs/nope/uploaded", None),
    ]:
        assert client.request(method, path, json=body).status_code == 401, path
    assert client.get("/me", headers={"Authorization": "Bearer invalid"}).status_code == 401

    # 2. Ownership comes from the session, and lists are bounded and scoped.
    owner, other = str(uuid4()), str(uuid4())
    client.headers["Authorization"] = f"Dev {owner}"
    assert client.get("/me").json() == {"id": owner, "name": "Dev Student"}
    assert client.post("/units", json={"id": "AUTH 1", "name": "Auth"}).status_code == 201
    first = client.post("/transcripts", json={"unit_id": "AUTH 1"}).json()["id"]
    second = client.post("/transcripts", json={"unit_id": "AUTH 1"}).json()["id"]
    assert client.get(f"/transcripts/{first}").json()["student_id"] == owner
    assert [row["id"] for row in client.get("/transcripts").json()] == [second, first]
    assert client.get("/transcripts?limit=1&offset=1").json()[0]["id"] == first
    with connection() as db:
        db.execute(update(Transcript).where(Transcript.id == first).values(title="Finished note", summary="", notes="x" * 700))
        db.execute(insert(Job).values(kind="text", object_key="", transcript_id=first, status="done"))
    pending, ready = client.get("/transcripts").json()
    assert (pending["status"], pending["preview"]) == ("none", None)
    assert (ready["title"], ready["status"], ready["preview"]) == ("Finished note", "done", "x" * 500)
    for query in ("limit=101", "limit=0", "offset=-1"):
        assert client.get(f"/transcripts?{query}").status_code == 422
    job = client.post(f"/transcripts/{first}/segments", json={"seq": 0, "filename": "a.wav"}).json()["job_id"]
    client.headers["Authorization"] = f"Dev {other}"
    assert client.get("/transcripts").json() == []
    assert client.get("/units").status_code == 200
    for path in (f"/transcripts/{first}", f"/transcripts/{first}/chunks",
                 f"/jobs/{job}", f"/jobs/{job}/chunks", f"/jobs/{job}/transcript", f"/jobs/{job}/chunks/0"):
        assert client.get(path, follow_redirects=False).status_code == 404, path
    assert client.post(f"/jobs/{job}/uploaded").status_code == 404
    assert client.post(f"/transcripts/{first}/segments", json={"seq": 0, "filename": "a.wav"}).status_code == 404

    # 3. Paper jobs are shared, including confirmation; text jobs stay private.
    paper_job, text_job = str(uuid4()), str(uuid4())
    with connection() as db:
        db.execute(insert(Job).values(id=paper_job, kind="paper", object_key="test.pdf", status="done"))
        db.execute(insert(Job).values(id=text_job, kind="text", object_key="", transcript_id=second, status="done"))
    assert client.get(f"/jobs/{paper_job}").status_code == 200
    assert client.post(f"/jobs/{paper_job}/uploaded").json() == {"status": "done"}
    assert client.get(f"/jobs/{text_job}").status_code == 404
print("ok: auth and ownership")
