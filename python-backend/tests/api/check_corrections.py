from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select, update

import main
import settings
from services.ai.notes import ChunkTopic, Hint, LectureNotes
from services.db.engine import connection
from services.db.models import Job, NoteChunk, Transcript
from services.jobs.add import add_segment
from services.jobs.update import finish_audio_job
from services.notes.finish import finish_transcript
from tests.testdb import test_db
from workers.text import process_next

with test_db(), TestClient(main.app) as client:
    owner, other = (f"Dev {uuid4()}" for _ in range(2))
    path = "/corrections"

    # 1. Auth required; empty, too-long, identical and NUL-containing pairs are rejected
    assert client.post(path, json={"wrong": "recieve", "right": "receive"}).status_code == 401
    client.headers["Authorization"] = owner
    assert client.get(path).json() == []
    for body in [{"wrong": "", "right": "x"}, {"wrong": "x" * 101, "right": "y"},
                 {"wrong": "Recieve", "right": "recieve"}, {"wrong": "a\x00b", "right": "c"}]:
        response = client.post(path, json=body)
        assert response.status_code in (400, 422), body

    # 2. Add, list, and upsert-by-wrong (resubmitting updates "right" and keeps the same row)
    first = client.post(path, json={"wrong": "recieve", "right": "receive"}).json()
    assert first["wrong"] == "recieve" and first["right"] == "receive"
    again = client.post(path, json={"wrong": "RECIEVE", "right": "receives"}).json()
    assert again["id"] == first["id"] and again["right"] == "receives" and again["created_at"] == first["created_at"]
    second = client.post(path, json={"wrong": "eigenvalue", "right": "eigenvector"}).json()
    assert {row["id"] for row in client.get(path).json()} == {again["id"], second["id"]}

    # 3. Delete: success, then idempotent 404; never another student's correction
    client.headers["Authorization"] = other
    assert client.delete(f"{path}/{again['id']}").status_code == 404  # not owned by this student
    client.headers["Authorization"] = owner
    assert client.delete(f"{path}/{again['id']}").status_code == 204
    assert client.delete(f"{path}/{again['id']}").status_code == 404
    assert [row["id"] for row in client.get(path).json()] == [second["id"]]

    # 4. Applied at read time to a transcript's text and chunks, scoped per student, never rewriting storage
    client.post("/units", json={"id": "CORR 101", "name": "Corrections"})
    lecture = client.post("/transcripts", json={"unit_id": "CORR 101"}).json()["id"]
    job = add_segment(lecture, 0, ".wav")
    finish_audio_job(job["id"], lecture, 0, 1000, [{"idx": 0, "duration_ms": 900, "size_bytes": 10,
        "transcript": "the eigenvalue of this matrix and the determinant and the trace of a square matrix "
        "all appear in the exam so revise them carefully before the test"}])
    detail = client.get(f"/transcripts/{lecture}").json()
    assert detail["full_text"].startswith("the eigenvector of this matrix and")
    chunks = client.get(f"/transcripts/{lecture}/chunks").json()
    assert chunks[0]["content"].startswith("the eigenvector of this matrix and the determinant")
    with connection() as db:
        stored = db.scalar(select(Transcript.full_text).where(Transcript.id == lecture))
        assert stored is not None and stored.startswith("the eigenvalue of this matrix and")
        note = db.scalar(select(NoteChunk.content).where(NoteChunk.transcript_id == lecture))
        assert note is not None and note.startswith("the eigenvalue of this matrix and")
    client.headers["Authorization"] = other
    assert client.get(f"/transcripts/{lecture}").status_code == 404  # ownership unaffected by corrections

    # 5. Applied to existing (past) notes too, without regenerating them, including hint quotes.
    # Generate with no correction active yet, so this is a genuine before/after on the same stored notes.
    client.headers["Authorization"] = owner
    client.delete(f"{path}/{second['id']}")
    assert client.get(path).json() == []

    def generate(prompt, schema, **kwargs):
        if schema is LectureNotes:
            return LectureNotes(title="The eigenvalue lecture", summary="Covers the eigenvalue.",
                notes_markdown="# The eigenvalue", hints=[Hint(quote="the eigenvalue of this matrix", topic="x", chunk_idx=0)],
                chunk_topics=[ChunkTopic(seq=0, idx=0, topic="x")])
        raise AssertionError("unexpected schema")

    vector = [1.0] + [0.0] * (settings.EMBED_DIM - 1)
    with patch("services.ai.gemini.generate", side_effect=generate), \
         patch("services.ai.gemini.embed", side_effect=lambda texts, **kwargs: [vector for _ in texts]):
        assert finish_transcript(lecture, owner.removeprefix("Dev "))
        assert process_next()
    before = client.get(f"/transcripts/{lecture}/notes").json()
    assert before["title"] == "The eigenvalue lecture" and before["hints"][0]["quote"] == "the eigenvalue of this matrix"

    client.post(path, json={"wrong": "eigenvalue", "right": "eigenvector"})  # added after these notes already exist
    after = client.get(f"/transcripts/{lecture}/notes").json()
    assert after["title"] == "The eigenvector lecture"
    assert after["summary"] == "Covers the eigenvector."
    assert after["notes"] == "# The eigenvector"
    assert after["hints"][0]["quote"] == "the eigenvector of this matrix"
    with connection() as db:
        assert db.scalar(select(Transcript.title).where(Transcript.id == lecture)) == "The eigenvalue lecture"

    # 6. The dictionary reaches the notes-generation prompt for new notes
    with connection() as db:
        db.execute(update(Job).where(Job.kind == "text", Job.transcript_id == lecture).values(status="failed"))
    captured = {}

    def generate_checks_prompt(prompt, schema, system="", **kwargs):
        if schema is LectureNotes:
            captured["system"] = system
            return LectureNotes(title="t", summary="s", notes_markdown="n", hints=[], chunk_topics=[])
        raise AssertionError("unexpected schema")

    with patch("services.ai.gemini.generate", side_effect=generate_checks_prompt), \
         patch("services.ai.gemini.embed", side_effect=lambda texts, **kwargs: [vector for _ in texts]):
        assert finish_transcript(lecture, owner.removeprefix("Dev "))
        assert process_next()
    assert "'eigenvalue' -> 'eigenvector'" in captured["system"]

print("ok")
