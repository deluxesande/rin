import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

import settings
from services.jobs.queue import add_job

router = APIRouter()


def save_upload(src, dest: Path) -> None:
    with dest.open("wb") as out:
        shutil.copyfileobj(src, out, 1024 * 1024)


# Shortcut: no auth or per-user scoping yet. Add before exposing beyond the dev client.
# Shortcut: Starlette spools the body to a temp file before this runs. Cap it at the proxy (client_max_body_size 50m) too.
@router.post("/upload")
async def add_upload(file: UploadFile):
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

    # 3. Save under a server-generated name (never trust the client's filename)
    dest = settings.UPLOAD_DIR / f"{uuid4().hex}{suffix}"
    # Blocking copy runs in a worker thread so other requests keep being served
    await run_in_threadpool(save_upload, file.file, dest)

    # 4. Queue it for the workers (python -m workers) and answer right away
    job_id = await run_in_threadpool(add_job, dest)
    return {"id": job_id}
