from datetime import timedelta

from sqlalchemy import and_, case, func, select, update

from services.db.engine import connection
from services.db.models import Job, Transcript
from services.jobs.add import add_chunks
from services.notes.add import add_transcript_chunks
from services.transcripts.update import rebuild_transcript

MAX_ATTEMPTS = 3  # a job that keeps killing its worker is failed instead of retried forever


def mark_uploaded(job_id: str) -> bool:
    # uploading -> queued, once: a second confirm (or two racing ones) changes nothing
    stmt = update(Job).where(Job.id == job_id, Job.status == "uploading").values(status="queued").returning(Job.id)
    with connection() as db:
        return db.execute(stmt).first() is not None


def claim_job(kind: str = "audio") -> dict | None:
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
        .returning(Job.id, Job.object_key, Job.transcript_id, Job.seq, Job.paper_id, Job.claimed_at)
    )
    with connection() as db:
        row = db.execute(claim).mappings().first()
    return dict(row) if row else None


def active_claim(job: dict):
    return and_(Job.id == job["id"], Job.status == "processing", Job.claimed_at == job["claimed_at"])


def finish_audio_job(job_id: str, transcript_id: str, seq: int, duration_ms: int, rows: list[dict]) -> None:
    # One transaction: the chunks, the lecture text and the job's status change together or not at all
    with connection() as db:
        # Serialize completion before writing rows that reference the lecture or its jobs.
        db.execute(select(Transcript.id).where(Transcript.id == transcript_id).with_for_update(key_share=True))
        # 1. Chunk rows and their text as note chunks
        add_chunks(db, job_id, rows)
        add_transcript_chunks(db, transcript_id, seq, rows)

        # 2. The job is done, with its measured length (later segments' positions depend on it)
        db.execute(update(Job).where(Job.id == job_id).values(status="done", chunks=len(rows), duration_ms=duration_ms))

        # 3. Positions in the lecture and the full text
        rebuild_transcript(db, transcript_id)

        # 4. A finished lecture can start notes once every audio segment is done.
        from services.notes.finish import queue_notes

        queue_notes(db, transcript_id)


def fail_job(job_id: str, *, claim: dict | None = None) -> None:
    condition = Job.id == job_id if claim is None else active_claim(claim)
    with connection() as db:
        db.execute(update(Job).where(condition).values(status="failed"))


def retry_job(job_id: str, *, claim: dict | None = None) -> None:
    # Upstream 5xx/timeouts are worth another run; a job that keeps failing is not.
    condition = Job.id == job_id if claim is None else active_claim(claim)
    stmt = update(Job).where(condition).values(
        status=case((Job.attempts >= MAX_ATTEMPTS, "failed"), else_="queued"))
    with connection() as db:
        db.execute(stmt)


def requeue_stale(stale_seconds: int) -> int:
    # A worker that died mid-job leaves it 'processing'. Put it back, or fail it after MAX_ATTEMPTS.
    stmt = (
        update(Job)
        .where(Job.status == "processing", Job.claimed_at < func.now() - timedelta(seconds=stale_seconds))
        .values(status=case((Job.attempts >= MAX_ATTEMPTS, "failed"), else_="queued"))
    )
    with connection() as db:
        return db.execute(stmt).rowcount
