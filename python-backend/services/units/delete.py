from uuid import UUID

from sqlalchemy import delete, select

from services.db.engine import connection
from services.db.models import CourseUnit, Transcript
from services.transcripts.delete import delete_transcripts
from services.units.get import resolve_unit


def delete_unit(code: str, student_id: str) -> bool | None:
    # None: not this student's unit (whether it doesn't exist or belongs to someone else). False: busy,
    # nothing deleted, safe to retry. True: the unit, its transcripts and everything under it are gone.
    unit_id = resolve_unit(code, student_id)
    if unit_id is None:
        return None
    with connection() as db:
        transcript_ids = [UUID(id_) for id_ in db.scalars(
            select(Transcript.id).where(Transcript.unit_id == unit_id, Transcript.student_id == student_id)
        )]
    if not delete_transcripts(transcript_ids, student_id):
        return False
    with connection() as db:
        # topics/papers/questions/topic_stats cascade; transcripts are already gone from the step above.
        db.execute(delete(CourseUnit).where(CourseUnit.id == unit_id, CourseUnit.owner_id == student_id))
    return True
