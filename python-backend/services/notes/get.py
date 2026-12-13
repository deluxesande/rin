from sqlalchemy import select

from services.corrections.get import get_matcher
from services.db.engine import connection
from services.db.models import Job, LecturerHint, Topic, Transcript


def get_notes(transcript_id: str, student_id: str) -> dict | None:
    with connection() as db:
        lecture = db.execute(select(Transcript.title, Transcript.summary, Transcript.notes).where(
            Transcript.id == transcript_id, Transcript.student_id == student_id,
        )).mappings().first()
        if lecture is None:
            return None
        status = db.execute(select(Job.status).where(Job.transcript_id == transcript_id, Job.kind == "text")).scalar()
        hints = db.execute(select(LecturerHint.quote, LecturerHint.start_time, Topic.name.label("topic"))
            .outerjoin(Topic, Topic.id == LecturerHint.topic_id)
            .where(LecturerHint.transcript_id == transcript_id).order_by(LecturerHint.start_time, LecturerHint.id)
        ).mappings().all()
    matcher = get_matcher(student_id)
    corrected = {key: (matcher.apply(value) if isinstance(value, str) else value) for key, value in lecture.items()}
    corrected_hints = [{**hint, "quote": matcher.apply(hint["quote"])} for hint in hints]
    return {"status": status or "none", **corrected, "hints": corrected_hints}
