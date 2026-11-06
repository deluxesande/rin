import shutil
from pathlib import Path

import settings
from services.jobs.queue import expire_jobs, requeue_stale

STALE_SECONDS = 15 * 60  # a 10 minute segment takes about a minute, so 15 minutes means the worker died
RETENTION_DAYS = 7  # processed chunks stay fetchable this long


def maintain(stale_seconds: int = STALE_SECONDS, retention_days: int = RETENTION_DAYS) -> None:
    # 1. Recover jobs whose worker died
    requeue_stale(stale_seconds)

    # 2. Remove expired jobs and their files
    for job_id, path in expire_jobs(retention_days):
        shutil.rmtree(settings.PROCESSED_DIR / job_id, ignore_errors=True)
        Path(path).unlink(missing_ok=True)
