import re

from sqlalchemy.dialects.postgresql import insert

from services.db.engine import connection
from services.db.models import CourseUnit


def normalize_code(code: str) -> str:
    # One spelling per unit: "csc  2101" and "CSC 2101" are the same unit
    return re.sub(r"\s+", " ", code).strip().upper()


def add_unit(unit_id: str, name: str) -> bool:
    # False when the code is already taken; the primary key decides, so two racing requests can't both win
    stmt = insert(CourseUnit).values(id=unit_id, name=name).on_conflict_do_nothing().returning(CourseUnit.id)
    with connection() as db:
        return db.execute(stmt).first() is not None
