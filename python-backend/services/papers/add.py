from uuid import uuid4

from sqlalchemy import insert

from services.db.engine import connection
from services.db.models import Job, Paper
from services.storage.keys import paper_key
from services.units.get import resolve_unit


def add_paper(unit_code: str, student_id: str, year: int, filename: str) -> dict | None:
    # None when this student has no such unit (unknown code, or someone else's)
    unit_id = resolve_unit(unit_code, student_id)
    if unit_id is None:
        return None
    # 1. Register the paper and its upload job together.
    job_id = str(uuid4())
    key = paper_key(job_id)
    with connection() as db:
        paper_id = db.execute(insert(Paper).values(
            unit_id=unit_id, student_id=student_id, year=year, title=filename,
        ).returning(Paper.id)).scalar_one()
        db.execute(insert(Job).values(id=job_id, kind="paper", paper_id=paper_id, object_key=key))
    return {"paper_id": paper_id, "job_id": job_id, "object_key": key}
