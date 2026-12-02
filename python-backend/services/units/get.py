from sqlalchemy import select

from services.db.engine import connection
from services.db.models import CourseUnit
from services.units.add import normalize_code


def get_units(owner_id: str) -> list[dict]:
    with connection() as db:
        rows = db.execute(select(CourseUnit.code, CourseUnit.name).where(CourseUnit.owner_id == owner_id)
            .order_by(CourseUnit.code)).all()
    return [{"id": r[0], "name": r[1]} for r in rows]


def resolve_unit(code: str, owner_id: str) -> str | None:
    # The internal id for this student's own unit with this code; None if they have no such unit
    # (whether the code doesn't exist at all, or belongs to someone else — indistinguishable on purpose).
    with connection() as db:
        return db.execute(select(CourseUnit.id).where(
            CourseUnit.owner_id == owner_id, CourseUnit.code_normalized == normalize_code(code),
        )).scalar()


def get_unit(code: str, owner_id: str) -> dict | None:
    with connection() as db:
        row = db.execute(select(CourseUnit.id, CourseUnit.code, CourseUnit.name).where(
            CourseUnit.owner_id == owner_id, CourseUnit.code_normalized == normalize_code(code),
        )).first()
    return {"id": row[0], "code": row[1], "name": row[2]} if row else None
