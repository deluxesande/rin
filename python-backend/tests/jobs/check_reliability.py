import tempfile
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, update

import settings
from services.db.engine import close_db, connection, open_db
from services.db.models import Job
from services.jobs.add import add_segment
from services.jobs.get import get_job
from services.jobs.update import MAX_ATTEMPTS, claim_job, fail_job, finish_audio_job, mark_uploaded, requeue_stale, retry_job
from services.storage import s3
from services.transcripts.add import add_transcript
from services.units.add import add_unit
from tests.testdb import test_db
from tests.teststorage import object_names, test_bucket
from workers import maintenance


def backdate(job_id: str, column: str, age: timedelta) -> None:
    # Test-only helper: pretend the job's timestamp is older
    with connection() as db:
        db.execute(update(Job).where(Job.id == job_id).values({column: func.now() - age}))


with test_db(), test_bucket():
    open_db()
    add_unit(settings.DEV_STUDENT_ID, "CSC 2101", "Data Structures")
    transcript_id = add_transcript("CSC 2101", settings.DEV_STUDENT_ID)
    assert transcript_id is not None
    seqs = iter(range(100))

    def new_job(uploaded: bool = True, tid: str = transcript_id) -> dict:
        job = add_segment(tid, next(seqs), ".m4a")
        if uploaded:
            source = Path(tempfile.mkdtemp()) / "a.m4a"
            source.write_bytes(b"x")
            s3.upload(source, job["object_key"], "audio/mp4")
            mark_uploaded(job["id"])
        return job

    # 1. A job whose worker died goes back in the queue, and fails after MAX_ATTEMPTS
    stuck = new_job()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        claimed = claim_job()
        assert claimed is not None and claimed["id"] == stuck["id"]
        assert requeue_stale(900) == 0  # still fresh, left alone
        backdate(stuck["id"], "claimed_at", timedelta(hours=1))
        assert requeue_stale(900) == 1
        expected = "queued" if attempt < MAX_ATTEMPTS else "failed"
        status = get_job(stuck["id"])
        assert status is not None and status["status"] == expected
    assert claim_job() is None  # a failed job is not retried

    # 1b. A job that dies mid-run (Gemini 5xx) is requeued, and only fails once attempts run out
    flaky = new_job()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        claimed = claim_job()
        assert claimed is not None and claimed["id"] == flaky["id"]
        retry_job(flaky["id"])
        expected = "queued" if attempt < MAX_ATTEMPTS else "failed"
        status = get_job(flaky["id"])
        assert status is not None and status["status"] == expected
    assert claim_job() is None

    # 2. Old failed jobs and abandoned uploads are removed with their files; finished, fresh and queued ones stay
    backdate(stuck["id"], "created_at", timedelta(days=8))
    abandoned = new_job(uploaded=False)
    backdate(abandoned["id"], "created_at", timedelta(hours=25))
    fresh_failed = new_job()
    claim_job()
    fail_job(fresh_failed["id"])
    done = new_job()
    claimed = claim_job()
    assert claimed is not None and claimed["id"] == done["id"]
    finish_audio_job(done["id"], transcript_id, claimed["seq"], 1000, [])
    backdate(done["id"], "created_at", timedelta(days=400))
    queued = new_job()
    backdate(queued["id"], "created_at", timedelta(days=8))

    maintenance.maintain(failed_days=7)
    assert get_job(stuck["id"]) is None and get_job(abandoned["id"]) is None
    assert stuck["object_key"] not in object_names()
    assert get_job(fresh_failed["id"]) is not None and fresh_failed["object_key"] in object_names()
    assert get_job(done["id"]) is not None  # finished jobs are kept forever
    assert get_job(queued["id"]) is not None  # old but still waiting: never deleted
    close_db()
print("ok")
