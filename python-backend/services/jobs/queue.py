from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import case, delete, func, insert, select, update

from services.db.engine import connection
from services.db.models import Chunk, Job

MAX_ATTEMPTS = 3  # a job that keeps killing its worker is failed instead of retried forever


def add_job(path: Path, kind: str = "audio") -> str:
    with connection() as db:
        return db.execute(insert(Job).values(kind=kind, path=str(path)).returning(Job.id)).scalar_one()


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


def add_chunks(job_id: str, rows: list[tuple[int, int, int]]) -> None:
    # rows are (idx, duration_ms, size_bytes), saved in one round trip
    with connection() as db:
        db.execute(
            insert(Chunk),
            [{"job_id": job_id, "idx": i, "duration_ms": d, "size_bytes": s} for i, d, s in rows],
        )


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
    stmt = select(Chunk.idx, Chunk.duration_ms, Chunk.size_bytes).where(Chunk.job_id == job_id).order_by(Chunk.idx)
    with connection() as db:
        rows = db.execute(stmt).all()
    return [{"idx": r[0], "duration_ms": r[1], "size_bytes": r[2]} for r in rows]


def get_job(job_id: str) -> dict | None:
    try:
        UUID(job_id)
    except ValueError:
        return None
    with connection() as db:
        row = db.execute(select(Job.status, Job.chunks).where(Job.id == job_id)).first()
    return {"status": row[0], "chunks": row[1]} if row else None
