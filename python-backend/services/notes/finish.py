from sqlalchemy import Connection, func, select, update
from sqlalchemy.dialects.postgresql import insert

from services.db.engine import connection
from services.db.models import Job, Transcript


def queue_notes(db: Connection, transcript_id: str) -> None:
    # 1. Serialize finish requests with audio completion on the lecture row.
    finished, expected = db.execute(select(Transcript.finished_at, Transcript.expected_segments)
        .where(Transcript.id == transcript_id).with_for_update(key_share=True)).one()
    if finished is None:
        return
    segments = db.execute(
        select(Job.seq, Job.status).where(Job.transcript_id == transcript_id, Job.kind == "audio").order_by(Job.seq)
    ).all()
    if expected is not None and len(segments) != expected:
        return
    if any(seq != i or status != "done" for i, (seq, status) in enumerate(segments)):
        return
    # 2. Repeated finish calls cannot reset an active or completed worker.
    db.execute(insert(Job).values(kind="text", object_key="", transcript_id=transcript_id, status="queued", attempts=0)
        .on_conflict_do_update(
            index_elements=[Job.transcript_id], index_where=Job.kind == "text",
            set_={"status": "queued", "attempts": 0, "claimed_at": None}, where=Job.status == "failed",
        ))


def finish_transcript(transcript_id: str, student_id: str, expected_segments: int | None = None) -> bool | None:
    # None means the declaration conflicts; False means the lecture was not found.
    with connection() as db:
        row = db.execute(select(Transcript.finished_at, Transcript.expected_segments).where(
            Transcript.id == transcript_id, Transcript.student_id == student_id,
        ).with_for_update(key_share=True)).first()
        if row is None:
            return False
        if row.finished_at is not None:
            if expected_segments is not None and row.expected_segments != expected_segments:
                return None
        else:
            last_seq = db.scalar(select(func.max(Job.seq)).where(Job.transcript_id == transcript_id, Job.kind == "audio"))
            registered_count = last_seq + 1 if last_seq is not None else 0
            count = registered_count if expected_segments is None else expected_segments
            if count < registered_count:
                return None
            db.execute(update(Transcript).where(Transcript.id == transcript_id).values(
                finished_at=func.now(), expected_segments=count,
            ))
        queue_notes(db, transcript_id)
    return True
