import tempfile
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, update

import settings
from workers import audio as audio_worker
from workers import maintenance
from services.jobs import queue as jobs
from services.db.engine import close_db, connection, open_db
from services.db.models import Job
from tests.testdb import test_db


def backdate(job_id: str, column: str, age: timedelta) -> None:
    # Test-only helper: pretend the job's timestamp is older
    with connection() as db:
        db.execute(update(Job).where(Job.id == job_id).values({column: func.now() - age}))


folder = Path(tempfile.mkdtemp())
settings.PROCESSED_DIR = folder / "processed"

with test_db():
    open_db()

    # 1. A job whose worker died goes back in the queue, and fails after MAX_ATTEMPTS
    job_id = jobs.add_job(folder / "a.m4a")
    for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
        claimed = jobs.claim_job()
        assert claimed is not None and claimed[0] == job_id
        assert jobs.requeue_stale(900) == 0  # still fresh, left alone
        backdate(job_id, "claimed_at", timedelta(hours=1))
        assert jobs.requeue_stale(900) == 1
        expected = "queued" if attempt < jobs.MAX_ATTEMPTS else "failed"
        stale = jobs.get_job(job_id)
        assert stale is not None and stale["status"] == expected
    assert jobs.claim_job() is None  # a failed job is not retried

    # 2. Old finished jobs are removed with their files; fresh and queued ones stay
    def make_done(name: str) -> tuple[str, Path, Path]:
        upload = folder / f"{name}.m4a"
        upload.write_bytes(b"x")
        jid = jobs.add_job(upload)
        jobs.claim_job()
        out = settings.PROCESSED_DIR / jid
        out.mkdir(parents=True)
        (out / "0000.ogg").write_bytes(b"x")
        jobs.add_chunks(jid, [(0, 1000, 1)])
        jobs.finish_job(jid, 1)
        return jid, upload, out

    old_id, old_upload, old_out = make_done("old")
    fresh_id, _, fresh_out = make_done("fresh")
    queued_id = jobs.add_job(folder / "q.m4a")
    backdate(old_id, "created_at", timedelta(days=8))
    backdate(queued_id, "created_at", timedelta(days=8))

    maintenance.maintain(retention_days=7)
    assert jobs.get_job(old_id) is None and not old_out.exists() and not old_upload.exists()
    assert jobs.get_chunks(old_id) == []  # chunk rows went with the job
    assert jobs.get_job(fresh_id) is not None and fresh_out.exists()
    assert jobs.get_job(queued_id) is not None  # old but still waiting: never deleted
    close_db()
print("ok")
