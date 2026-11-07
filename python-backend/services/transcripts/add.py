from uuid import uuid4

from sqlalchemy import insert

import settings
from services.db.engine import connection
from services.db.models import Transcript
from services.storage.keys import transcript_prefix
from services.storage.s3 import folder_url
from services.units.get import get_unit


def add_transcript(unit_id: str) -> str | None:
    # None when the unit doesn't exist (the foreign key is the real guard; this gives a clear 404 first)
    if get_unit(unit_id) is None:
        return None
    transcript_id = str(uuid4())
    stmt = insert(Transcript).values(
        id=transcript_id,
        student_id=settings.DEV_STUDENT_ID,
        unit_id=unit_id,
        audio_file_url=folder_url(transcript_prefix(transcript_id)),
    )
    with connection() as db:
        db.execute(stmt)
    return transcript_id
