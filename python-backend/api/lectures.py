from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from services.jobs.queue import add_lecture, get_lecture, get_lecture_transcript

router = APIRouter(prefix="/lectures")


# Shortcut: no auth or per-user scoping yet (same as /upload).
@router.post("", status_code=201)
async def add_new_lecture():
    return {"id": await run_in_threadpool(add_lecture)}


@router.get("/{lecture_id}")
async def get_lecture_status(lecture_id: str):
    lecture = await run_in_threadpool(get_lecture, lecture_id)
    if lecture is None:
        return JSONResponse({"error": "Lecture not found"}, status_code=404)
    return lecture


@router.get("/{lecture_id}/transcript")
async def get_lecture_text(lecture_id: str):
    transcript = await run_in_threadpool(get_lecture_transcript, lecture_id)
    if transcript is None:
        return JSONResponse({"error": "Lecture not found"}, status_code=404)
    return transcript
