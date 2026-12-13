from uuid import uuid4

from sqlalchemy import insert

from services.db.engine import connection
from services.db.models import Transcript
from services.storage.keys import transcript_prefix
from services.storage.s3 import folder_url
from services.units.get import resolve_unit


def add_transcript(unit_code: str, student_id: str) -> str | None:
    # None when this student has no such unit (unknown code, or someone else's) — the foreign key is
    # the real guard against a race; this gives a clear 404 first.
    unit_id = resolve_unit(unit_code, student_id)
    if unit_id is None:
        return None
    transcript_id = str(uuid4())
    stmt = insert(Transcript).values(
        id=transcript_id,
        student_id=student_id,
        unit_id=unit_id,
        audio_file_url=folder_url(transcript_prefix(transcript_id)),
    )
    with connection() as db:
        db.execute(stmt)
    return transcript_id
