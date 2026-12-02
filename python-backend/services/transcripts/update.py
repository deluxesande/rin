from sqlalchemy import Connection, column, func, literal, select, update, values
from sqlalchemy.dialects.postgresql import aggregate_order_by

from services.db.models import Chunk, Job, NoteChunk, Transcript


def rebuild_transcript(db: Connection, transcript_id: str) -> None:
    # The audio completion transaction already holds the lecture lock.
    # 1. Each segment starts where the ones before it end. Stop at the first missing or unfinished segment:
    #    everything after it has no known position yet.
    segments = db.execute(
        select(Job.seq, Job.id, Job.status, Job.duration_ms).where(Job.transcript_id == transcript_id).order_by(Job.seq)
    ).all()
    offset = 0
    offsets = []
    for expected, (seq, job_id, status, duration_ms) in enumerate(segments):
        if seq != expected or status != "done" or duration_ms is None:
            break
        offsets.append((seq, job_id, offset))
        offset += duration_ms
    if offsets:
        positions = values(column("seq", Job.seq.type), column("job_id", Job.id.type),
            column("start_ms", Job.duration_ms.type), name="positions").data(offsets)
        start_time = positions.c.start_ms + Chunk.start_ms
        db.execute(update(NoteChunk).where(NoteChunk.transcript_id == transcript_id,
            NoteChunk.seq == positions.c.seq, Chunk.job_id == positions.c.job_id, Chunk.idx == NoteChunk.idx,
            NoteChunk.start_time.is_distinct_from(start_time)).values(start_time=start_time))

    # 2. The full text is every chunk's text in lecture order
    joined = (
        select(func.string_agg(NoteChunk.content, aggregate_order_by(literal(" "), NoteChunk.seq, NoteChunk.idx)))
        .where(NoteChunk.transcript_id == transcript_id)
        .scalar_subquery()
    )
    db.execute(update(Transcript).where(Transcript.id == transcript_id).values(full_text=func.coalesce(joined, "")))
