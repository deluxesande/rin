from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import settings
from services.auth.student import CurrentStudent, current_student
from services.jobs.add import add_segment
from services.storage.s3 import presign_upload
from services.transcripts.add import add_transcript
from services.transcripts.get import has_transcript
from services.units.add import check_unit_text, normalize_code

router = APIRouter()


class TranscriptIn(BaseModel):
    unit_id: str


class SegmentIn(BaseModel):
    seq: int  # position in the lecture: 0, 1, 2...
    filename: str  # only its suffix is used, to check the file type


@router.post("", status_code=201)
async def add_new_transcript(body: TranscriptIn, student: CurrentStudent = Depends(current_student)):
    if error := check_unit_text(body.unit_id):
        return JSONResponse({"error": error}, status_code=400)
    transcript_id = await run_in_threadpool(add_transcript, normalize_code(body.unit_id), student.id)
    if transcript_id is None:
        return JSONResponse({"error": "Unit not found"}, status_code=404)
    return {"id": transcript_id}


@router.post("/{transcript_id}/segments")
async def add_new_segment(transcript_id: str, body: SegmentIn, student: CurrentStudent = Depends(current_student)):
    # 1. Validate the file type and the position
    suffix = Path(body.filename).suffix.lower()
    if suffix not in settings.ALLOWED_SUFFIXES:
        return JSONResponse({"error": "Please upload an audio file"}, status_code=400)
    if not 0 <= body.seq < settings.MAX_SEGMENTS:
        return JSONResponse({"error": f"seq must be between 0 and {settings.MAX_SEGMENTS - 1}"}, status_code=400)

    # 2. The transcript must exist
    if not await run_in_threadpool(has_transcript, transcript_id, student.id):
        return JSONResponse({"error": "Transcript not found"}, status_code=404)

    # 3. Register the segment (a retried seq gets its existing job back)
    job = await run_in_threadpool(add_segment, transcript_id, body.seq, suffix)

    # 4. Not uploaded yet: hand out a fresh upload URL. Already uploaded: nothing to send.
    upload = await run_in_threadpool(presign_upload, job["object_key"]) if job["status"] == "uploading" else None
    return {"job_id": job["id"], "status": job["status"], "upload": upload}
