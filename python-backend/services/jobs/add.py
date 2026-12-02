from uuid import uuid4

from sqlalchemy import Connection, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert

from services.db.engine import connection
from services.db.models import Chunk, Job, Transcript
from services.storage.keys import upload_key
from services.storage.s3 import presign_upload


def register_segment(transcript_id: str, seq: int, suffix: str, student_id: str) -> tuple[int, dict | None]:
    with connection() as db:
        # Serialize admission with finish without blocking foreign-key checks on the lecture.
        lecture = db.execute(select(Transcript.finished_at, Transcript.expected_segments).where(
            Transcript.id == transcript_id, Transcript.student_id == student_id,
        ).with_for_update(key_share=True)).first()
        if lecture is None:
            return 404, None
        if lecture.finished_at is not None and (lecture.expected_segments is None or seq >= lecture.expected_segments):
            existing = get_segment(db, transcript_id, seq)
            return (200, existing) if existing is not None else (409, None)
        return 200, insert_segment(db, transcript_id, seq, suffix)


def add_segment(transcript_id: str, seq: int, suffix: str) -> dict:
    with connection() as db:
        return insert_segment(db, transcript_id, seq, suffix)


def register_segment(transcript_id: str, seq: int, suffix: str, student_id: str) -> tuple[int, dict | None]:
    with connection() as db:
        # Serialize admission with finish and delete. Key-share keeps foreign-key checks on the lecture unblocked,
        # and a delete's FOR UPDATE still waits for, or is refused by, this lock.
        lecture = db.execute(select(Transcript.finished_at, Transcript.expected_segments).where(
            Transcript.id == transcript_id, Transcript.student_id == student_id,
        ).with_for_update(key_share=True)).first()
        if lecture is None:
            return 404, None
        if lecture.finished_at is not None and (lecture.expected_segments is None or seq >= lecture.expected_segments):
            job = get_segment(db, transcript_id, seq)
            if job is None:
                return 409, None
        else:
            job = insert_segment(db, transcript_id, seq, suffix)
        # Signing is local and happens under the lock: a delete that waits for it must see every upload policy handed out.
        upload = presign_upload(job["object_key"]) if job["status"] == "uploading" else None
        return 200, {**job, "upload": upload}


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
        existing = get_segment(db, transcript_id, seq)
        if existing is None:
            raise RuntimeError("Conflicting segment disappeared during registration")
        return existing
    return {"id": job_id, "status": "uploading", "object_key": key}


def get_segment(db: Connection, transcript_id: str, seq: int) -> dict | None:
    row = db.execute(select(Job.id, Job.status, Job.object_key).where(
        Job.transcript_id == transcript_id, Job.seq == seq,
    )).first()
    return {"id": row.id, "status": row.status, "object_key": row.object_key} if row else None


def add_chunks(db: Connection, job_id: str, rows: list[dict]) -> None:
    # Each row has the chunk columns (idx, duration_ms, size_bytes, start_ms, pause_before_ms, loudness_db, transcript); one round trip
    if rows:
        db.execute(insert(Chunk), [{"job_id": job_id, **row} for row in rows])
