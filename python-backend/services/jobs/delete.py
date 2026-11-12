from datetime import timedelta

from sqlalchemy import and_, delete, func, or_, select

from services.db.engine import connection
from services.db.models import Job


def delete_expired_jobs(failed_days: int, abandoned_hours: int) -> list[str]:
    # Remove failed jobs after failed_days, and segments registered but never uploaded after abandoned_hours.
    # Finished jobs are kept forever (their chunks and text are). Returns the upload keys for the caller to delete.
    # Bounded batch, and SKIP LOCKED so two workers never expire the same job
    old = (
        select(Job.id)
        .where(Job.kind != "paper")  # Keep paper PDFs and their jobs as the record, even on failure.
        .where(or_(
            and_(Job.status == "failed", Job.created_at < func.now() - timedelta(days=failed_days)),
            and_(Job.status == "uploading", Job.created_at < func.now() - timedelta(hours=abandoned_hours)),
        ))
        .limit(100)
        .with_for_update(skip_locked=True)
    )  # fmt: skip
    with connection() as db:
        rows = db.execute(delete(Job).where(Job.id.in_(old)).returning(Job.object_key)).all()
    return [r[0] for r in rows]
