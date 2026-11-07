from sqlalchemy import func, select

from services.db.engine import connection
from services.db.ids import valid_uuid
from services.db.models import Chunk, Job, NoteChunk, Transcript


def get_transcript(transcript_id: str) -> dict | None:
    # The lecture's text so far, its segments in order, and how much of it is done
    if not valid_uuid(transcript_id):
        return None
    with connection() as db:
        row = db.execute(
            select(Transcript.unit_id, Transcript.student_id, Transcript.audio_file_url, Transcript.full_text)
            .where(Transcript.id == transcript_id)
        ).first()
        if row is None:
            return None
        segments = db.execute(
            select(Job.seq, Job.id, Job.status).where(Job.transcript_id == transcript_id).order_by(Job.seq)
        ).all()
        failed = db.execute(
            select(func.count())
            .select_from(Chunk)
            .join(Job, Job.id == Chunk.job_id)
            .where(Job.transcript_id == transcript_id, Chunk.transcript.is_(None))
        ).scalar_one()
    return {
        "id": transcript_id,
        "unit_id": row[0],
        "student_id": row[1],
        "audio_file_url": row[2],
        "full_text": row[3],
        "failed_chunks": failed,
        "segments_done": sum(s[2] == "done" for s in segments),
        "segments_total": len(segments),
        "segments": [{"seq": s[0], "job_id": s[1], "status": s[2]} for s in segments],
    }


def get_note_chunks(transcript_id: str) -> list[dict] | None:
    # The lecture's text chunk by chunk, with where each starts in the whole lecture (None until earlier segments are done)
    if not valid_uuid(transcript_id):
        return None
    with connection() as db:
        if db.execute(select(Transcript.id).where(Transcript.id == transcript_id)).first() is None:
            return None
        rows = db.execute(
            select(NoteChunk.seq, NoteChunk.idx, NoteChunk.start_time, NoteChunk.content)
            .where(NoteChunk.transcript_id == transcript_id)
            .order_by(NoteChunk.seq, NoteChunk.idx)
        ).all()
    return [{"seq": r[0], "idx": r[1], "start_time": r[2], "content": r[3]} for r in rows]


def has_transcript(transcript_id: str) -> bool:
    if not valid_uuid(transcript_id):
        return False
    with connection() as db:
        return db.execute(select(Transcript.id).where(Transcript.id == transcript_id)).first() is not None
