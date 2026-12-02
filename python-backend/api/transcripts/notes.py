from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import settings
from services.auth.student import CurrentStudent, current_student
from services.notes.finish import finish_transcript
from services.notes.get import get_notes

router = APIRouter()


class FinishIn(BaseModel):
    expected_segments: int = Field(strict=True, ge=0, le=settings.MAX_SEGMENTS)


@router.post("/{transcript_id}/finish")
async def finish(transcript_id: UUID, body: FinishIn | None = None, student: CurrentStudent = Depends(current_student)):
    finished = await run_in_threadpool(finish_transcript, str(transcript_id), student.id,
        body.expected_segments if body else None)
    if finished is False:
        raise HTTPException(404, "Transcript not found")
    if finished is None:
        return JSONResponse({"error": "Segment count conflicts with the lecture"}, status_code=409)
    return await run_in_threadpool(get_notes, str(transcript_id), student.id)


@router.get("/{transcript_id}/notes")
async def notes(transcript_id: UUID, student: CurrentStudent = Depends(current_student)):
    result = await run_in_threadpool(get_notes, str(transcript_id), student.id)
    if result is None:
        raise HTTPException(404, "Transcript not found")
    return result
