from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse

from services.auth.student import CurrentStudent, current_student
from services.jobs.get import get_chunks, get_job, get_job_text
from services.storage.keys import chunk_key
from services.storage.s3 import presign_download

router = APIRouter()


@router.get("/{job_id}")
async def get_job_status(job_id: str, student: CurrentStudent = Depends(current_student)):
    job = await run_in_threadpool(get_job, job_id, student.id)
    if job is None:
        return JSONResponse({"error": "Job not found"}, status_code=404)
    return {"status": job["status"], "chunks": job["chunks"], "transcript_id": job["transcript_id"], "seq": job["seq"]}


@router.get("/{job_id}/chunks")
async def get_job_chunks(job_id: str, student: CurrentStudent = Depends(current_student)):
    job = await run_in_threadpool(get_job, job_id, student.id)
    if job is None:
        return JSONResponse({"error": "Job not found"}, status_code=404)
    if job["status"] != "done":
        return JSONResponse({"error": "Job is not finished yet"}, status_code=409)
    return await run_in_threadpool(get_chunks, job_id)


@router.get("/{job_id}/transcript")
async def get_job_transcript(job_id: str, student: CurrentStudent = Depends(current_student)):
    job = await run_in_threadpool(get_job, job_id, student.id)
    if job is None:
        return JSONResponse({"error": "Job not found"}, status_code=404)
    if job["status"] != "done":
        return JSONResponse({"error": "Job is not finished yet"}, status_code=409)
    return await run_in_threadpool(get_job_text, job_id)


@router.get("/{job_id}/chunks/{idx}")
async def get_job_chunk(job_id: str, idx: int, student: CurrentStudent = Depends(current_student)):
    # Only a chunk the database lists is served: a short-lived download link straight from storage (307),
    # so the audio never passes through the API
    job = await run_in_threadpool(get_job, job_id, student.id)
    chunks = await run_in_threadpool(get_chunks, job_id) if job else []
    if job is None or idx not in {c["idx"] for c in chunks}:
        return JSONResponse({"error": "Chunk not found"}, status_code=404)
    return RedirectResponse(await run_in_threadpool(presign_download, chunk_key(job["transcript_id"], job["seq"], idx)), status_code=307)
