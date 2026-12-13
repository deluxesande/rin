import re

from sqlalchemy.dialects.postgresql import insert

from services.db.engine import connection
from services.db.models import CourseUnit


def normalize_code(code: str) -> str:
    # One spelling per unit: "csc  2101" and "CSC 2101" are the same unit
    return re.sub(r"\s+", " ", code).strip().upper()


def check_unit_text(*values: str | None) -> str | None:
    if any(value is not None and "\x00" in value for value in values):
        return "Unit codes and names must not contain NUL characters"
    return None


def add_unit(owner_id: str, code: str, name: str) -> bool:
    # False when this student already has a unit with this code; the unique index decides,
    # so two racing requests from the same student can't both win (each student's own codes only).
    stmt = insert(CourseUnit).values(owner_id=owner_id, code=code, code_normalized=normalize_code(code), name=name,
        ).on_conflict_do_nothing(index_elements=[CourseUnit.owner_id, CourseUnit.code_normalized]).returning(CourseUnit.id)
    with connection() as db:
        return db.execute(stmt).first() is not None
