from sqlalchemy import case, func, select

from services.corrections.get import get_matcher
from services.db.engine import connection
from services.db.ids import valid_uuid
from services.db.models import Chunk, CourseUnit, Job, NoteChunk, Transcript


def get_transcript(transcript_id: str, student_id: str | None = None) -> dict | None:
    # The lecture's text so far, its segments in order, and how much of it is done
    if not valid_uuid(transcript_id):
        return None
    # unit_id in the response is the student's own code (external contract), not the internal id
    stmt = select(CourseUnit.code, Transcript.student_id, Transcript.audio_file_url, Transcript.full_text).join(
        CourseUnit, CourseUnit.id == Transcript.unit_id,
    ).where(Transcript.id == transcript_id)
    if student_id is not None:
        stmt = stmt.where(Transcript.student_id == student_id)
    with connection() as db:
        row = db.execute(stmt).first()
        if row is None:
            return None
        segments = db.execute(
            select(Job.seq, Job.id, Job.status).where(Job.transcript_id == transcript_id, Job.kind == "audio").order_by(Job.seq)
        ).all()
        failed = db.execute(
            select(func.count())
            .select_from(Chunk)
            .join(Job, Job.id == Chunk.job_id)
            .where(Job.transcript_id == transcript_id, Chunk.transcript.is_(None))
        ).scalar_one()
    full_text = get_matcher(student_id).apply(row[3]) if student_id is not None else row[3]
    return {
        "id": transcript_id,
        "unit_id": row[0],
        "student_id": row[1],
        "audio_file_url": row[2],
        "full_text": full_text,
        "failed_chunks": failed,
        "segments_done": sum(s[2] == "done" for s in segments),
        "segments_total": len(segments),
        "segments": [{"seq": s[0], "job_id": s[1], "status": s[2]} for s in segments],
    }


def get_note_chunks(transcript_id: str, student_id: str | None = None) -> list[dict] | None:
    # The lecture's text chunk by chunk, with where each starts in the whole lecture (None until earlier segments are done)
    if not valid_uuid(transcript_id):
        return None
    stmt = select(Transcript.id).where(Transcript.id == transcript_id)
    if student_id is not None:
        stmt = stmt.where(Transcript.student_id == student_id)
    with connection() as db:
        if db.execute(stmt).first() is None:
            return None
        rows = db.execute(
            select(NoteChunk.seq, NoteChunk.idx, NoteChunk.start_time, NoteChunk.content)
            .where(NoteChunk.transcript_id == transcript_id)
            .order_by(NoteChunk.seq, NoteChunk.idx)
        ).all()
    matcher = get_matcher(student_id) if student_id is not None else None
    return [{"seq": r[0], "idx": r[1], "start_time": r[2],
             "content": matcher.apply(r[3]) if matcher else r[3]} for r in rows]


def has_transcript(transcript_id: str, student_id: str | None = None) -> bool:
    if not valid_uuid(transcript_id):
        return False
    stmt = select(Transcript.id).where(Transcript.id == transcript_id)
    if student_id is not None:
        stmt = stmt.where(Transcript.student_id == student_id)
    with connection() as db:
        return db.execute(stmt).first() is not None


def get_transcripts(student_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    # 1. Page only the caller's lectures, newest first, with a small preview instead of the full document.
    # unit_id is the student's own code (external contract).
    audio_failed = select(Job.id).where(
        Job.transcript_id == Transcript.id, Job.kind == "audio", Job.status == "failed",
    ).exists()
    notes_status = select(Job.status).where(Job.transcript_id == Transcript.id, Job.kind == "text").scalar_subquery()
    status = case((audio_failed, "failed"), else_=func.coalesce(notes_status, "none")).label("status")
    preview = func.left(func.coalesce(func.nullif(Transcript.summary, ""), Transcript.notes), 500).label("preview")
    with connection() as db:
        rows = db.execute(
            select(Transcript.id, CourseUnit.code.label("unit_id"), Transcript.title, Transcript.created_at,
                   Transcript.finished_at, status, preview)
            .join(CourseUnit, CourseUnit.id == Transcript.unit_id)
            .where(Transcript.student_id == student_id)
            .order_by(Transcript.created_at.desc(), Transcript.id.desc())
            .limit(limit).offset(offset)
        ).mappings().all()
    return [dict(row) for row in rows]
