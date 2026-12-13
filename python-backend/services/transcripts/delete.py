from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import DBAPIError

import settings
from services.db.engine import connection
from services.db.models import Job, Transcript, TranscriptStorageCleanup
from services.storage import s3
from services.storage.keys import transcript_prefix


def delete_transcripts(transcript_ids: list[UUID], student_id: str) -> bool:
    try:
        with connection() as db:
            owned = list(db.scalars(select(Transcript.id).where(
                Transcript.student_id == student_id, Transcript.id.in_([str(id_) for id_ in transcript_ids]),
            ).order_by(Transcript.id).with_for_update(nowait=True)))
            if not owned:
                return True
            jobs = db.execute(select(Job.transcript_id, Job.kind, Job.status, Job.object_key).where(
                Job.transcript_id.in_(owned),
            ).with_for_update(nowait=True)).all()
            if any(job.status == "processing" for job in jobs):
                return False

            uploads: dict[str, list[str]] = {id_: [] for id_ in owned}
            for job in jobs:
                if job.kind == "audio" and job.transcript_id is not None and job.object_key.startswith("uploads/"):
                    uploads[job.transcript_id].append(job.object_key)
            # A signed POST cannot be revoked. Give outstanding upload policies time to expire.
            now = db.execute(select(func.clock_timestamp())).scalar_one()
            after_uploads_expire = now + timedelta(minutes=settings.UPLOAD_URL_MINUTES + 1)
            db.execute(insert(TranscriptStorageCleanup), [
                {"transcript_id": id_, "upload_keys": keys, "ready_at": after_uploads_expire if keys else now}
                for id_, keys in uploads.items()
            ])
            db.execute(delete(Transcript).where(Transcript.student_id == student_id, Transcript.id.in_(owned)))
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) == "55P03":
            return False  # A job was being claimed/completed or the transcript was being changed.
        raise
    return True


def clean_deleted_transcript_storage() -> bool:
    candidate = (select(TranscriptStorageCleanup.transcript_id)
        .where(TranscriptStorageCleanup.ready_at <= func.now())
        .order_by(TranscriptStorageCleanup.ready_at, TranscriptStorageCleanup.transcript_id)
        .limit(1).with_for_update(skip_locked=True).scalar_subquery())
    with connection() as db:
        item = db.execute(update(TranscriptStorageCleanup)
            .where(TranscriptStorageCleanup.transcript_id == candidate)
            .values(ready_at=func.now() + timedelta(minutes=5))
            .returning(TranscriptStorageCleanup.transcript_id, TranscriptStorageCleanup.upload_keys)).first()
    if item is None:
        return False
    transcript_id, upload_keys = item
    # The lease makes a storage error or worker crash retryable; deleting missing objects is safe.
    s3.delete_transcript_objects(transcript_prefix(transcript_id), upload_keys)
    with connection() as db:
        db.execute(delete(TranscriptStorageCleanup).where(TranscriptStorageCleanup.transcript_id == transcript_id))
    return True
