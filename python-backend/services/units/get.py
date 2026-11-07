from sqlalchemy import select

from services.db.engine import connection
from services.db.models import CourseUnit

# Shortcut: units are listed whole. Paginate once a deployment holds more than a few hundred.


def get_units() -> list[dict]:
    with connection() as db:
        rows = db.execute(select(CourseUnit.id, CourseUnit.name).order_by(CourseUnit.id)).all()
    return [{"id": r[0], "name": r[1]} for r in rows]


def get_unit(unit_id: str) -> dict | None:
    with connection() as db:
        row = db.execute(select(CourseUnit.id, CourseUnit.name).where(CourseUnit.id == unit_id)).first()
    return {"id": row[0], "name": row[1]} if row else None
