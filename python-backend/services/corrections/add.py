from sqlalchemy.dialects.postgresql import insert

from services.corrections.match import normalize
from services.db.engine import connection
from services.db.models import Correction


def check_correction_text(wrong: str, right: str) -> str | None:
    if "\x00" in wrong or "\x00" in right:
        return "Corrections must not contain NUL characters"
    if not wrong.strip() or not right.strip():
        return "wrong and right must not be empty"
    if normalize(wrong) == normalize(right):
        return "wrong and right must be different"
    return None


def add_correction(student_id: str, wrong: str, right: str) -> dict:
    # Upsert by (student_id, normalized wrong): resubmitting the same spelling just updates "right"
    wrong, right = wrong.strip(), right.strip()
    stmt = (
        insert(Correction)
        .values(student_id=student_id, wrong=wrong, wrong_normalized=normalize(wrong), right=right)
        .on_conflict_do_update(
            index_elements=[Correction.student_id, Correction.wrong_normalized],
            set_={"wrong": wrong, "right": right},  # created_at is left untouched on update
        )
        .returning(Correction.id, Correction.wrong, Correction.right, Correction.created_at)
    )
    with connection() as db:
        row = db.execute(stmt).one()
    return {"id": row[0], "wrong": row[1], "right": row[2], "created_at": row[3]}
