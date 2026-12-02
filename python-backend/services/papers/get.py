from sqlalchemy import select

from services.db.engine import connection
from services.db.models import Job, Paper, Topic
from services.units.get import resolve_unit


def get_papers(unit_code: str, student_id: str, limit: int = 50, offset: int = 0) -> list[dict] | None:
    # None when this student has no such unit (unknown code, or someone else's)
    unit_id = resolve_unit(unit_code, student_id)
    if unit_id is None:
        return None
    with connection() as db:
        rows = db.execute(select(
            Paper.id, Paper.year, Paper.title, Paper.created_at, Job.id.label("job_id"), Job.status,
        ).outerjoin(Job, Job.paper_id == Paper.id).where(Paper.unit_id == unit_id)
          .order_by(Paper.year.desc(), Paper.created_at.desc(), Paper.id).limit(limit).offset(offset)).mappings().all()
    return [dict(row) for row in rows]


def get_paper(paper_id: str) -> dict | None:
    with connection() as db:
        row = db.execute(select(Paper.unit_id, Paper.year).where(Paper.id == paper_id)).mappings().first()
        if row is None:
            return None
        names = db.execute(select(Topic.name).where(Topic.unit_id == row["unit_id"]).order_by(Topic.name)).scalars().all()
    return {**row, "topics": list(names)}
