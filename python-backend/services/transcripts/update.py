from sqlalchemy import Connection, func, literal, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by

from services.db.models import Chunk, Job, NoteChunk, Transcript


def rebuild_transcript(db: Connection, transcript_id: str) -> None:
    # Runs inside the transaction that finished a segment. Locking the transcript row first means two segments
    # finishing at once take turns, and the second one sees the first one's chunks.
    db.execute(select(Transcript.id).where(Transcript.id == transcript_id).with_for_update())

    # 1. Each segment starts where the ones before it end. Stop at the first missing or unfinished segment:
    #    everything after it has no known position yet.
    segments = db.execute(
        select(Job.seq, Job.id, Job.status, Job.duration_ms).where(Job.transcript_id == transcript_id).order_by(Job.seq)
    ).all()
    offset = 0
    for expected, (seq, job_id, status, duration_ms) in enumerate(segments):
        if seq != expected or status != "done" or duration_ms is None:
            break
        db.execute(
            update(NoteChunk)
            .where(NoteChunk.transcript_id == transcript_id, NoteChunk.seq == seq)
            .where(Chunk.job_id == job_id, Chunk.idx == NoteChunk.idx)
            .values(start_time=offset + Chunk.start_ms)
        )
        offset += duration_ms

    # 2. The full text is every chunk's text in lecture order
    joined = (
        select(func.string_agg(NoteChunk.content, aggregate_order_by(literal(" "), NoteChunk.seq, NoteChunk.idx)))
        .where(NoteChunk.transcript_id == transcript_id)
        .scalar_subquery()
    )
    db.execute(update(Transcript).where(Transcript.id == transcript_id).values(full_text=func.coalesce(joined, "")))
