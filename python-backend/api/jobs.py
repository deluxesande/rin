from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

import settings
from services.jobs.queue import get_chunks, get_job, join_transcripts

router = APIRouter(prefix="/jobs")


@router.get("/{job_id}")
async def get_job_status(job_id: str):
    job = await run_in_threadpool(get_job, job_id)
    if job is None:
        return JSONResponse({"error": "Job not found"}, status_code=404)
    return job


@router.get("/{job_id}/chunks")
async def get_job_chunks(job_id: str):
    job = await run_in_threadpool(get_job, job_id)
    if job is None:
        return JSONResponse({"error": "Job not found"}, status_code=404)
    if job["status"] != "done":
        return JSONResponse({"error": "Job is not finished yet"}, status_code=409)
    return await run_in_threadpool(get_chunks, job_id)


@router.get("/{job_id}/transcript")
async def get_job_transcript(job_id: str):
    job = await run_in_threadpool(get_job, job_id)
    if job is None:
        return JSONResponse({"error": "Job not found"}, status_code=404)
    if job["status"] != "done":
        return JSONResponse({"error": "Job is not finished yet"}, status_code=409)
    chunks = await run_in_threadpool(get_chunks, job_id)
    return join_transcripts([c["transcript"] for c in chunks])


@router.get("/{job_id}/chunks/{idx}")
async def get_job_chunk(job_id: str, idx: int):
    # Only a chunk the database lists is served, and the path is built from the validated id and an int
    job = await run_in_threadpool(get_job, job_id)
    chunks = await run_in_threadpool(get_chunks, job_id) if job else []
    if idx not in {c["idx"] for c in chunks}:
        return JSONResponse({"error": "Chunk not found"}, status_code=404)
    return FileResponse(settings.PROCESSED_DIR / job_id / f"{idx:04d}.ogg", media_type="audio/ogg")
