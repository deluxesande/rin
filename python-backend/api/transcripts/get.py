from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from services.transcripts.get import get_note_chunks, get_transcript

router = APIRouter()


@router.get("/{transcript_id}")
async def get_transcript_detail(transcript_id: str):
    transcript = await run_in_threadpool(get_transcript, transcript_id)
    if transcript is None:
        return JSONResponse({"error": "Transcript not found"}, status_code=404)
    return transcript


@router.get("/{transcript_id}/chunks")
async def get_transcript_chunks(transcript_id: str):
    chunks = await run_in_threadpool(get_note_chunks, transcript_id)
    if chunks is None:
        return JSONResponse({"error": "Transcript not found"}, status_code=404)
    return chunks
