from sqlalchemy import Connection, func, select, update
from sqlalchemy.dialects.postgresql import insert

from services.db.engine import connection
from services.db.models import Job, Transcript


def queue_notes(db: Connection, transcript_id: str) -> None:
    # 1. Serialize finish requests with audio completion on the lecture row.
    finished = db.execute(
        select(Transcript.finished_at).where(Transcript.id == transcript_id).with_for_update()
    ).scalar_one()
    if finished is None:
        return
    # Shortcut: clients must register all segments before finish; enforce closure when segment admission is extended.
    segments = db.execute(
        select(Job.seq, Job.status).where(Job.transcript_id == transcript_id, Job.kind == "audio").order_by(Job.seq)
    ).all()
    if any(seq != i or status != "done" for i, (seq, status) in enumerate(segments)):
        return
    # 2. Repeated finish calls cannot reset an active or completed worker.
    db.execute(insert(Job).values(kind="text", object_key="", transcript_id=transcript_id, status="queued", attempts=0)
        .on_conflict_do_update(
            index_elements=[Job.transcript_id], index_where=Job.kind == "text",
            set_={"status": "queued", "attempts": 0, "claimed_at": None}, where=Job.status == "failed",
        ))


def finish_transcript(transcript_id: str, student_id: str) -> bool:
    with connection() as db:
        row = db.execute(select(Transcript.id).where(
            Transcript.id == transcript_id, Transcript.student_id == student_id,
        ).with_for_update()).first()
        if row is None:
            return False
        db.execute(update(Transcript).where(Transcript.id == transcript_id).values(
            finished_at=func.coalesce(Transcript.finished_at, func.now()),
        ))
        queue_notes(db, transcript_id)
    return True
