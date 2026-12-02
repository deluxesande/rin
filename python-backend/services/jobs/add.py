from uuid import uuid4

from sqlalchemy import Connection, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert

from services.db.engine import connection
from services.db.models import Chunk, Job, Transcript
from services.storage.keys import upload_key
from services.storage.s3 import presign_upload


def add_segment(transcript_id: str, seq: int, suffix: str) -> dict:
    with connection() as db:
        return insert_segment(db, transcript_id, seq, suffix)


def register_segment(transcript_id: str, seq: int, suffix: str, student_id: str) -> dict | None:
    with connection() as db:
        owned = db.execute(select(Transcript.id).where(
            Transcript.id == transcript_id, Transcript.student_id == student_id,
        ).with_for_update()).first()
        if owned is None:
            return None
        job = insert_segment(db, transcript_id, seq, suffix)
        # Signing is local. Hold the transcript lock so deletion cannot miss a fresh upload policy.
        upload = presign_upload(job["object_key"]) if job["status"] == "uploading" else None
        return {"job_id": job["id"], "status": job["status"], "upload": upload}


def insert_segment(db: Connection, transcript_id: str, seq: int, suffix: str) -> dict:
    # The job for one segment of a lecture. New jobs start 'uploading' until the client confirms its upload.
    # A retried seq gets the existing job back: the unique (transcript_id, seq) index decides, so racing requests can't make two.
    job_id = str(uuid4())
    key = upload_key(job_id, suffix)
    stmt = (
        upsert(Job)
        .values(id=job_id, kind="audio", object_key=key, transcript_id=transcript_id, seq=seq)
        .on_conflict_do_nothing(index_elements=[Job.transcript_id, Job.seq])
        .returning(Job.id)
    )
    if db.execute(stmt).first() is None:
        row = db.execute(
            select(Job.id, Job.status, Job.object_key).where(Job.transcript_id == transcript_id, Job.seq == seq)
        ).one()
        return {"id": row[0], "status": row[1], "object_key": row[2]}
    return {"id": job_id, "status": "uploading", "object_key": key}


def add_chunks(db: Connection, job_id: str, rows: list[dict]) -> None:
    # Each row has the chunk columns (idx, duration_ms, size_bytes, start_ms, pause_before_ms, loudness_db, transcript); one round trip
    if rows:
        db.execute(insert(Chunk), [{"job_id": job_id, **row} for row in rows])
