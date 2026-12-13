from sqlalchemy import delete

from services.db.engine import connection
from services.db.models import Correction


def delete_correction(correction_id: str, student_id: str) -> bool:
    stmt = delete(Correction).where(Correction.id == correction_id, Correction.student_id == student_id).returning(Correction.id)
    with connection() as db:
        return db.execute(stmt).first() is not None
