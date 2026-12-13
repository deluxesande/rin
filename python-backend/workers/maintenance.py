import logging

import settings
from services.jobs.delete import delete_expired_jobs
from services.jobs.update import requeue_stale
from services.storage import s3
from services.transcripts.delete import clean_deleted_transcript_storage

STALE_SECONDS = 15 * 60  # a 10 minute segment takes about a minute, so 15 minutes means the worker died
FAILED_RETENTION_DAYS = 7  # a failed upload is kept this long so it can be inspected


def maintain(stale_seconds: int = STALE_SECONDS, failed_days: int = FAILED_RETENTION_DAYS) -> None:
    # 1. Recover jobs whose worker died
    requeue_stale(stale_seconds)

    # 2. Remove failed and abandoned jobs and their uploaded originals.
    for key in delete_expired_jobs(failed_days, settings.ABANDONED_UPLOAD_HOURS):
        s3.delete(key)

    # 3. A failed storage batch stays queued for a later maintenance run.
    for _ in range(10):
        try:
            if not clean_deleted_transcript_storage():
                break
        except Exception:
            logging.getLogger(__name__).warning("Transcript storage cleanup failed; will retry")
            break
