from sqlalchemy import select

from services.db.engine import connection
from services.db.ids import valid_uuid
from services.db.models import Chunk, CourseUnit, Job, Paper, Transcript

CHUNK_COLUMNS = ["idx", "duration_ms", "size_bytes", "start_ms", "pause_before_ms", "loudness_db", "transcript"]


def get_job(job_id: str, student_id: str | None = None, *, confirm_upload: bool = False) -> dict | None:
    if not valid_uuid(job_id):
        return None
    stmt = select(Job.status, Job.chunks, Job.object_key, Job.transcript_id, Job.seq).where(Job.id == job_id)
    if student_id is not None:
        papers = select(Paper.id).join(CourseUnit, CourseUnit.id == Paper.unit_id).where(CourseUnit.owner_id == student_id)
        if confirm_upload:
            papers = papers.where(Paper.student_id == student_id)
        stmt = stmt.where(
            Job.paper_id.in_(papers) | Job.transcript_id.in_(
                select(Transcript.id).where(Transcript.student_id == student_id)
            )
        )
    with connection() as db:
        row = db.execute(stmt).first()
    if row is None:
        return None
    return {"status": row[0], "chunks": row[1], "object_key": row[2], "transcript_id": row[3], "seq": row[4]}


def get_chunks(job_id: str) -> list[dict]:
    stmt = select(*[getattr(Chunk, c) for c in CHUNK_COLUMNS]).where(Chunk.job_id == job_id).order_by(Chunk.idx)
    with connection() as db:
        rows = db.execute(stmt).all()
    return [dict(zip(CHUNK_COLUMNS, r)) for r in rows]


def get_job_text(job_id: str) -> dict:
    # One segment's text: chunks in order; a failed one (None) is skipped and counted, one with no speech ("") adds nothing
    texts = [c["transcript"] for c in get_chunks(job_id)]
    return {"text": " ".join(t for t in texts if t), "failed_chunks": sum(t is None for t in texts)}
