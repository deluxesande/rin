from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from services.auth.student import CurrentStudent, current_student
from services.jobs.get import get_job
from services.jobs.update import mark_uploaded
from services.storage.s3 import get_size

router = APIRouter()


@router.post("/{job_id}/uploaded")
async def confirm_upload(job_id: str, student: CurrentStudent = Depends(current_student)):
    # The client calls this after sending the file to its upload URL; only then is the job queued
    # 1. The job must exist
    job = await run_in_threadpool(get_job, job_id, student.id, confirm_upload=True)
    if job is None:
        return JSONResponse({"error": "Job not found"}, status_code=404)

    # 2. Already confirmed: answer with its status (a retried confirm is fine)
    if job["status"] != "uploading":
        return {"status": job["status"]}

    # 3. The file must be in storage (MinIO already refused anything over the size cap)
    if await run_in_threadpool(get_size, job["object_key"]) is None:
        return JSONResponse({"error": "Upload not found. Send the file to the upload URL first"}, status_code=400)

    # 4. Queue it for the workers (once, even if two confirms race)
    await run_in_threadpool(mark_uploaded, job_id)
    return {"status": "queued"}
