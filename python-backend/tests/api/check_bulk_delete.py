from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, update

import main
from services.db.engine import connection
from services.db.models import Chunk, Job, LecturerHint, NoteChunk, Transcript, TranscriptStorageCleanup
from services.storage import s3
from services.storage.keys import chunk_key
from services.transcripts.delete import clean_deleted_transcript_storage
from tests.testdb import test_db
from tests.teststorage import object_names, test_bucket

with test_db(), test_bucket(), TestClient(main.app) as client, TemporaryDirectory() as temp:
    path = "/transcripts/bulk-delete"
    owner, other = (f"Dev {uuid4()}" for _ in range(2))
    unit = "BULK 101"
    assert client.post(path, json={"transcript_ids": [str(uuid4())]}).status_code == 401
    client.headers["Authorization"] = owner
    assert client.post("/units", json={"id": unit, "name": "Bulk deletion"}).status_code == 201

    def transcript() -> str:
        response = client.post("/transcripts", json={"unit_id": unit})
        assert response.status_code == 201
        return response.json()["id"]

    def delete_ids(ids: list[str]):
        return client.post(path, json={"transcript_ids": ids})

    assert delete_ids([]).status_code == delete_ids(["not-a-uuid"]).status_code == 422
    assert delete_ids([str(uuid4()) for _ in range(101)]).status_code == 422
    own = [transcript() for _ in range(100)]
    client.headers["Authorization"] = other
    assert client.post("/units", json={"id": unit, "name": "Someone else's"}).status_code == 201
    foreign = transcript()
    client.headers["Authorization"] = owner

    segment_path = f"/transcripts/{own[0]}/segments"
    segment = client.post(segment_path, json={"seq": 0, "filename": "a.wav"}).json()
    job_id = segment["job_id"]
    original = segment["upload"]["fields"]["key"]
    chunk = chunk_key(own[0], 0, 0)
    orphan = chunk_key(own[0], 0, 1)
    foreign_audio = chunk_key(foreign, 0, 0)
    audio = Path(temp) / "fixture.wav"
    audio.write_bytes(b"test object")
    for key in (original, chunk, orphan, foreign_audio):
        s3.upload(audio, key, "audio/wav")
    with connection() as db:
        db.execute(insert(Chunk).values(job_id=job_id, idx=0, duration_ms=1000, size_bytes=12))
        db.execute(insert(NoteChunk).values(transcript_id=own[0], student_id=owner.removeprefix("Dev "),
            content="recorded text", content_hash="fixture", source_type="transcript"))
        db.execute(insert(LecturerHint).values(transcript_id=own[0], quote="review this"))
        db.execute(update(Job).where(Job.id == job_id).values(status="processing"))
    assert delete_ids(own).status_code == 409
    assert client.get(f"/transcripts/{own[-1]}").status_code == 200  # All-or-nothing.
    with connection() as db:
        assert db.scalar(select(func.count()).select_from(TranscriptStorageCleanup)) == 0
        db.execute(update(Job).where(Job.id == job_id).values(status="queued"))
        db.execute(select(Job.id).where(Job.id == job_id).with_for_update())
        assert delete_ids(own).status_code == 409  # A concurrent claimant holds the job lock.
        db.execute(update(Job).where(Job.id == job_id).values(status="uploading"))

    assert delete_ids(own).status_code == 204
    assert delete_ids([own[0], own[0], foreign, str(uuid4())]).status_code == 204
    assert client.get(f"/transcripts/{own[0]}").status_code == 404
    assert client.post(segment_path, json={"seq": 0, "filename": "a.wav"}).status_code == 404
    with connection() as db:
        assert db.scalars(select(Transcript.id)).all() == [foreign]
        for table in (Job, Chunk, NoteChunk, LecturerHint):
            assert db.scalar(select(func.count()).select_from(table)) == 0
        target = TranscriptStorageCleanup.transcript_id == own[0]
        assert db.execute(select(TranscriptStorageCleanup.upload_keys, TranscriptStorageCleanup.ready_at > func.now())
            .where(target)).one() == ([original], True)
        # Keep only the target eligible during this storage retry check.
        db.execute(update(TranscriptStorageCleanup).values(ready_at=func.now() + timedelta(minutes=60)))
    clean_deleted_transcript_storage()
    assert set(object_names()) == {original, chunk, orphan, foreign_audio}

    def make_due():
        with connection() as db:
            db.execute(update(TranscriptStorageCleanup).where(target).values(ready_at=func.now()))

    make_due()
    with patch.object(s3, "delete_transcript_objects", side_effect=RuntimeError("storage unavailable")):
        try:
            clean_deleted_transcript_storage()
        except RuntimeError:
            pass
        else:
            raise AssertionError("storage failure was not surfaced")
    with connection() as db:
        assert db.scalar(select(TranscriptStorageCleanup.ready_at > func.now()).where(target)) is True
    make_due()
    clean_deleted_transcript_storage()
    assert object_names() == [foreign_audio]
    with connection() as db:
        assert db.scalar(select(TranscriptStorageCleanup.transcript_id).where(target)) is None

print("ok")
