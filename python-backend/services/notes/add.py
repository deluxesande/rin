import hashlib

from sqlalchemy import Connection, select
from sqlalchemy.dialects.postgresql import insert

from services.db.models import NoteChunk, Transcript


def add_transcript_chunks(db: Connection, transcript_id: str, seq: int, rows: list[dict]) -> None:
    # One note chunk per chunk that has text. No speech ("") and failed (None) chunks add nothing.
    # Runs inside the transaction that finishes the segment; start_time is filled in by rebuild_transcript.
    texts = [(row["idx"], row["transcript"]) for row in rows if row["transcript"]]
    if not texts:
        return
    student = select(Transcript.student_id).where(Transcript.id == transcript_id).scalar_subquery()
    stmt = insert(NoteChunk).values([
        {
            "student_id": student,
            "transcript_id": transcript_id,
            "seq": seq,
            "idx": idx,
            "source_type": "transcript",
            "content": text,
            "content_hash": hashlib.sha256(text.encode()).hexdigest(),
        }
        for idx, text in texts
    ])
    # A segment processed again replaces its text instead of adding copies
    stmt = stmt.on_conflict_do_update(
        index_elements=[NoteChunk.transcript_id, NoteChunk.seq, NoteChunk.idx],
        set_={"content": stmt.excluded.content, "content_hash": stmt.excluded.content_hash},
    )
    db.execute(stmt)
