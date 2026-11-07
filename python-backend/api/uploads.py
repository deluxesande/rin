import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Form, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

import settings
from services.jobs.queue import add_job, find_segment, get_lecture

router = APIRouter()


def save_upload(src, dest: Path) -> None:
    with dest.open("wb") as out:
        shutil.copyfileobj(src, out, 1024 * 1024)


# Shortcut: no auth or per-user scoping yet. Add before exposing beyond the dev client.
# Shortcut: Starlette spools the body to a temp file before this runs. Cap it at the proxy (client_max_body_size 50m) too.
@router.post("/upload")
async def add_upload(file: UploadFile, lecture_id: str | None = Form(None), seq: int | None = Form(None)):
    # 1. Verify the file type
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in settings.ALLOWED_SUFFIXES:
        return JSONResponse({"error": "Please upload an audio file"}, status_code=400)

    # 2. Verify the size (measured while parsing, so nothing is written yet)
    if (file.size or 0) > settings.MAX_UPLOAD_BYTES:
        return JSONResponse(
            {"error": "Segment too large. Upload in 5-10 minute segments"},
            status_code=413,
        )

    # 3. Verify the lecture fields: both or neither, in range, and the lecture exists
    if (lecture_id is None) != (seq is None):
        return JSONResponse({"error": "Send both lecture_id and seq, or neither"}, status_code=400)
    if lecture_id is not None and seq is not None:
        if not 0 <= seq < settings.MAX_SEGMENTS:
            return JSONResponse({"error": f"seq must be between 0 and {settings.MAX_SEGMENTS - 1}"}, status_code=400)
        if await run_in_threadpool(get_lecture, lecture_id) is None:
            return JSONResponse({"error": "Lecture not found"}, status_code=404)
        # A retry of a segment we already have gets the original job back
        if existing := await run_in_threadpool(find_segment, lecture_id, seq):
            return {"id": existing}

    # 4. Save under a server-generated name (never trust the client's filename)
    dest = settings.UPLOAD_DIR / f"{uuid4().hex}{suffix}"
    # Blocking copy runs in a worker thread so other requests keep being served
    await run_in_threadpool(save_upload, file.file, dest)

    # 5. Queue it for the workers (python -m workers) and answer right away
    try:
        job_id = await run_in_threadpool(add_job, dest, "audio", lecture_id, seq)
    except IntegrityError:
        # Two requests for the same segment raced: keep the first job, drop this copy
        dest.unlink(missing_ok=True)
        if lecture_id is not None and seq is not None:
            return {"id": await run_in_threadpool(find_segment, lecture_id, seq)}
        raise
    return {"id": job_id}
