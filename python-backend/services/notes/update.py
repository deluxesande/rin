from sqlalchemy import delete, insert, select, update

from services.ai import gemini
from services.ai.notes import generate_notes
from services.corrections.get import list_corrections
from services.db.engine import connection
from services.db.models import LecturerHint, NoteChunk, Topic, Transcript
from services.topics.update import recompute_stats


def update_notes(transcript_id: str) -> None:
    # 1. Snapshot sources, then release the transaction before calling Gemini.
    with connection() as db:
        lecture = db.execute(select(Transcript.unit_id, Transcript.full_text, Transcript.student_id).where(
            Transcript.id == transcript_id)).one()
        chunks = [dict(row) for row in db.execute(select(
            NoteChunk.id, NoteChunk.seq, NoteChunk.idx, NoteChunk.content, NoteChunk.start_time,
        ).where(NoteChunk.transcript_id == transcript_id).order_by(NoteChunk.seq, NoteChunk.idx)).mappings()]
        topics = dict(db.execute(select(Topic.name, Topic.id).where(Topic.unit_id == lecture.unit_id)).tuples().all())
    result = generate_notes(lecture.full_text, chunks, list(topics), list_corrections(lecture.student_id))
    names = {name.lower(): topic_id for name, topic_id in topics.items()}
    positions = {(row["seq"], row["idx"]): row["id"] for row in chunks}

    # 2. Replace derived notes and hints together; model-supplied positions must belong to this lecture.
    with connection() as db:
        db.execute(update(Transcript).where(Transcript.id == transcript_id).values(
            title=result.title, summary=result.summary, notes=result.notes_markdown,
        ))
        db.execute(delete(LecturerHint).where(LecturerHint.transcript_id == transcript_id))
        db.execute(update(NoteChunk).where(NoteChunk.transcript_id == transcript_id).values(topic_id=None))
        hints = []
        for hint in result.hints:
            if hint.chunk_idx >= len(chunks) or not hint.quote.strip():
                continue
            chunk = chunks[hint.chunk_idx]
            if " ".join(hint.quote.lower().split()) not in " ".join(chunk["content"].lower().split()):
                continue
            hints.append({"transcript_id": transcript_id, "topic_id": names.get(hint.topic.lower()),
                "quote": hint.quote, "start_time": chunk["start_time"]})
        if hints:
            db.execute(insert(LecturerHint), hints)
        for topic in result.chunk_topics:
            chunk_id = positions.get((topic.seq, topic.idx))
            topic_id = names.get(topic.topic.lower())
            if chunk_id and topic_id:
                db.execute(update(NoteChunk).where(NoteChunk.id == chunk_id).values(topic_id=topic_id))

    # 3. Embed bounded batches outside transactions, including chunks left by an interrupted attempt.
    while True:
        with connection() as db:
            missing = db.execute(select(NoteChunk.id, NoteChunk.content).where(
                NoteChunk.transcript_id == transcript_id, NoteChunk.embedding.is_(None),
            ).order_by(NoteChunk.id).limit(gemini.EMBED_BATCH)).all()
        if not missing:
            break
        vectors = gemini.embed([row.content for row in missing])
        if len(vectors) != len(missing):
            raise RuntimeError("Wrong number of note embeddings")
        with connection() as db:
            for row, vector in zip(missing, vectors):
                db.execute(update(NoteChunk).where(NoteChunk.id == row.id, NoteChunk.content == row.content).values(embedding=vector))
    recompute_stats(lecture.unit_id)
