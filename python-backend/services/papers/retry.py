import settings
from sqlalchemy import select, update

from services.db.engine import connection
from services.db.ids import valid_uuid
from services.db.models import CourseUnit, Job, Paper
from services.storage import s3


def retry_paper(paper_id: str, student_id: str) -> dict | None:
    if not valid_uuid(paper_id):
        return None
    lookup = (select(Job.id, Job.status, Job.object_key, Job.claimed_at)
              .join(Paper, Paper.id == Job.paper_id)
              .join(CourseUnit, CourseUnit.id == Paper.unit_id)
              .where(Paper.id == paper_id, Paper.student_id == student_id, CourseUnit.owner_id == student_id))
    for _ in range(3):
        with connection() as db:
            job = db.execute(lookup).one_or_none()
        if job is None:
            return None
        result = {"paper_id": paper_id, "job_id": job.id}
        if job.status not in ("failed", "uploading"):
            return {**result, "status": job.status}

        size = s3.get_size(job.object_key)
        retained = size is not None and 1 <= size <= settings.MAX_PAPER_BYTES
        status = "queued" if retained else "uploading"
        # Do not overwrite a worker claim or a confirmation that won during the storage check.
        with connection() as db:
            changed = db.execute(update(Job).where(
                Job.id == job.id, Job.status == job.status, Job.claimed_at.is_not_distinct_from(job.claimed_at),
            ).values(status=status, attempts=0).returning(Job.id)).scalar_one_or_none()
        if changed is None:
            continue
        if retained:
            return {**result, "status": "queued"}
        return {**result, "status": "reselect", "upload": s3.presign_upload(job.object_key, settings.MAX_PAPER_BYTES)}
    return {**result, "status": "changed"}
