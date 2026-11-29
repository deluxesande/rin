from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from services.auth.student import CurrentStudent, current_student
from services.transcripts.get import get_note_chunks, get_transcript, get_transcripts

router = APIRouter()


@router.get("/{transcript_id}")
async def get_transcript_detail(transcript_id: str, student: CurrentStudent = Depends(current_student)):
    transcript = await run_in_threadpool(get_transcript, transcript_id, student.id)
    if transcript is None:
        return JSONResponse({"error": "Transcript not found"}, status_code=404)
    return transcript


@router.get("/{transcript_id}/chunks")
async def get_transcript_chunks(transcript_id: str, student: CurrentStudent = Depends(current_student)):
    chunks = await run_in_threadpool(get_note_chunks, transcript_id, student.id)
    if chunks is None:
        return JSONResponse({"error": "Transcript not found"}, status_code=404)
    return chunks


@router.get("")
async def get_transcript_list(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    student: CurrentStudent = Depends(current_student),
):
    return await run_in_threadpool(get_transcripts, student.id, limit, offset)
