from sqlalchemy import func, select

from services.db.engine import connection
from services.db.models import Job, Paper, Question, Topic
from services.units.get import resolve_unit


def get_papers(unit_code: str, student_id: str, limit: int = 50, offset: int = 0) -> list[dict] | None:
    # None when this student has no such unit (unknown code, or someone else's)
    unit_id = resolve_unit(unit_code, student_id)
    if unit_id is None:
        return None
    # Return only a short excerpt from this paper's own extracted questions, never a PDF or another paper's text.
    leading_number = func.substring(Question.number, "^[0-9]+")
    preview = (select(func.substr(Question.content, 1, 280))
               .where(Question.paper_id == Paper.id, Question.unit_id == unit_id, func.trim(Question.content) != "")
               .order_by(func.length(leading_number).nulls_last(), leading_number, Question.number, Question.id)
               .limit(1).correlate(Paper).scalar_subquery())
    with connection() as db:
        rows = db.execute(select(
            Paper.id, Paper.year, Paper.title, Paper.created_at, Job.id.label("job_id"), Job.status, preview.label("preview"),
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
