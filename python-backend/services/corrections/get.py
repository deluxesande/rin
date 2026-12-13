from sqlalchemy import select

from services.corrections.match import Correction, Matcher, build_matcher
from services.db.engine import connection
from services.db.models import Correction as CorrectionRow


def list_corrections(student_id: str) -> list[dict]:
    with connection() as db:
        rows = db.execute(
            select(CorrectionRow.id, CorrectionRow.wrong, CorrectionRow.right, CorrectionRow.created_at)
            .where(CorrectionRow.student_id == student_id)
            .order_by(CorrectionRow.wrong_normalized)
        ).all()
    return [{"id": r[0], "wrong": r[1], "right": r[2], "created_at": r[3]} for r in rows]


def get_matcher(student_id: str) -> Matcher:
    with connection() as db:
        rows = db.execute(
            select(CorrectionRow.id, CorrectionRow.wrong, CorrectionRow.right)
            .where(CorrectionRow.student_id == student_id)
        ).all()
    return build_matcher([Correction(id=r[0], wrong=r[1], right=r[2]) for r in rows])
