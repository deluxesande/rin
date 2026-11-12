from uuid import uuid4

from sqlalchemy import insert, select

from services.db.engine import connection
from services.db.models import CourseUnit, Job, Paper
from services.storage.keys import paper_key


def add_paper(unit_id: str, student_id: str, year: int, filename: str) -> dict | None:
    # 1. Register the paper and its upload job together.
    job_id = str(uuid4())
    key = paper_key(job_id)
    with connection() as db:
        if db.execute(select(CourseUnit.id).where(CourseUnit.id == unit_id)).first() is None:
            return None
        paper_id = db.execute(insert(Paper).values(
            unit_id=unit_id, student_id=student_id, year=year, title=filename,
        ).returning(Paper.id)).scalar_one()
        db.execute(insert(Job).values(id=job_id, kind="paper", paper_id=paper_id, object_key=key))
    return {"paper_id": paper_id, "job_id": job_id, "object_key": key}
