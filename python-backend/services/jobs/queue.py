from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import case, delete, func, insert, select, update

from services.db.engine import connection
from services.db.models import Chunk, Job, Lecture

MAX_ATTEMPTS = 3  # a job that keeps killing its worker is failed instead of retried forever


def valid_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def add_lecture() -> str:
    with connection() as db:
        return db.execute(insert(Lecture).returning(Lecture.id)).scalar_one()


def get_lecture(lecture_id: str) -> dict | None:
    # The lecture and its segments in order, so a client can see what has arrived and what is done
    if not valid_uuid(lecture_id):
        return None
    with connection() as db:
        if db.execute(select(Lecture.id).where(Lecture.id == lecture_id)).first() is None:
            return None
        rows = db.execute(
            select(Job.seq, Job.id, Job.status).where(Job.lecture_id == lecture_id).order_by(Job.seq)
        ).all()
    return {"id": lecture_id, "segments": [{"seq": r[0], "job_id": r[1], "status": r[2]} for r in rows]}


def find_segment(lecture_id: str, seq: int) -> str | None:
    # The job already created for this segment, if any (a client retry sends the same segment again)
    if not valid_uuid(lecture_id):
        return None
    with connection() as db:
        return db.execute(select(Job.id).where(Job.lecture_id == lecture_id, Job.seq == seq)).scalar_one_or_none()


def add_job(path: Path, kind: str = "audio", lecture_id: str | None = None, seq: int | None = None) -> str:
    stmt = insert(Job).values(kind=kind, path=str(path), lecture_id=lecture_id, seq=seq).returning(Job.id)
    with connection() as db:
        return db.execute(stmt).scalar_one()


def claim_job(kind: str = "audio") -> tuple[str, str] | None:
    # SKIP LOCKED: workers never wait on each other, each job goes to exactly one of them
    next_job = (
        select(Job.id)
        .where(Job.status == "queued", Job.kind == kind)
        .order_by(Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    claim = (
        update(Job)
        .where(Job.id == next_job)
        .values(status="processing", claimed_at=func.now(), attempts=Job.attempts + 1)
        .returning(Job.id, Job.path)
    )
    with connection() as db:
        row = db.execute(claim).first()
    return (row[0], row[1]) if row else None


def add_chunks(job_id: str, rows: list[dict]) -> None:
    # Each row has the chunk columns (idx, duration_ms, size_bytes, start_ms, pause_before_ms, loudness_db, transcript); one round trip
    with connection() as db:
        db.execute(insert(Chunk), [{"job_id": job_id, **row} for row in rows])


def finish_job(job_id: str, chunks: int) -> None:
    with connection() as db:
        db.execute(update(Job).where(Job.id == job_id).values(status="done", chunks=chunks))


def fail_job(job_id: str) -> None:
    with connection() as db:
        db.execute(update(Job).where(Job.id == job_id).values(status="failed"))


def requeue_stale(stale_seconds: int) -> int:
    # A worker that died mid-job leaves it 'processing'. Put it back, or fail it after MAX_ATTEMPTS.
    stmt = (
        update(Job)
        .where(Job.status == "processing", Job.claimed_at < func.now() - timedelta(seconds=stale_seconds))
        .values(status=case((Job.attempts >= MAX_ATTEMPTS, "failed"), else_="queued"))
    )
    with connection() as db:
        return db.execute(stmt).rowcount


def expire_jobs(days: int) -> list[tuple[str, str]]:
    # Delete finished jobs older than `days` (their chunk rows go with them); the caller removes the files
    # Bounded batch, and SKIP LOCKED so two workers never expire the same job
    old = (
        select(Job.id)
        .where(Job.status.in_(["done", "failed"]), Job.created_at < func.now() - timedelta(days=days))
        .limit(100)
        .with_for_update(skip_locked=True)
    )
    with connection() as db:
        rows = db.execute(delete(Job).where(Job.id.in_(old)).returning(Job.id, Job.path)).all()
    return [(r[0], r[1]) for r in rows]


def get_chunks(job_id: str) -> list[dict]:
    stmt = (
        select(
            Chunk.idx, Chunk.duration_ms, Chunk.size_bytes, Chunk.start_ms, Chunk.pause_before_ms, Chunk.loudness_db,
            Chunk.transcript,
        )
        .where(Chunk.job_id == job_id)
        .order_by(Chunk.idx)
    )  # fmt: skip
    with connection() as db:
        rows = db.execute(stmt).all()
    keys = ["idx", "duration_ms", "size_bytes", "start_ms", "pause_before_ms", "loudness_db", "transcript"]
    return [dict(zip(keys, r)) for r in rows]


def get_job(job_id: str) -> dict | None:
    if not valid_uuid(job_id):
        return None
    with connection() as db:
        row = db.execute(select(Job.status, Job.chunks).where(Job.id == job_id)).first()
    return {"status": row[0], "chunks": row[1]} if row else None


def join_transcripts(texts: list[str | None]) -> dict:
    # Chunks in order; one that failed (None) is skipped and counted, one with no speech ("") adds nothing
    return {"text": " ".join(t for t in texts if t), "failed_chunks": sum(t is None for t in texts)}


def get_lecture_transcript(lecture_id: str) -> dict | None:
    # The text of every finished segment in order, plus how many segments are done, so a client can show progress
    lecture = get_lecture(lecture_id)
    if lecture is None:
        return None
    stmt = (
        select(Chunk.transcript)
        .join(Job, Job.id == Chunk.job_id)
        .where(Job.lecture_id == lecture_id, Job.status == "done")
        .order_by(Job.seq, Chunk.idx)
    )
    with connection() as db:
        texts = [r[0] for r in db.execute(stmt).all()]
    done = sum(s["status"] == "done" for s in lecture["segments"])
    return {**join_transcripts(texts), "segments_done": done, "segments_total": len(lecture["segments"])}
