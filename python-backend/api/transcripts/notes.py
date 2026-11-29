from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.notes.finish import finish_transcript
from services.notes.get import get_notes

router = APIRouter()


@router.post("/{transcript_id}/finish")
async def finish(transcript_id: UUID, student: CurrentStudent = Depends(current_student)):
    if not await run_in_threadpool(finish_transcript, str(transcript_id), student.id):
        raise HTTPException(404, "Transcript not found")
    return await run_in_threadpool(get_notes, str(transcript_id), student.id)


@router.get("/{transcript_id}/notes")
async def notes(transcript_id: UUID, student: CurrentStudent = Depends(current_student)):
    result = await run_in_threadpool(get_notes, str(transcript_id), student.id)
    if result is None:
        raise HTTPException(404, "Transcript not found")
    return result
