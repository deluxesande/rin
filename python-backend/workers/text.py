import traceback

from sqlalchemy import update

from services.db.engine import connection
from services.db.models import Job
from services.jobs.update import claim_job, fail_job
from services.notes.update import update_notes


def process_next() -> bool:
    # 1. Claim once; all generation runs outside database transactions.
    job = claim_job("text")
    if job is None:
        return False
    try:
        update_notes(job["transcript_id"])
        with connection() as db:
            db.execute(update(Job).where(Job.id == job["id"]).values(status="done"))
    except Exception:
        traceback.print_exc()
        fail_job(job["id"])
    return True
