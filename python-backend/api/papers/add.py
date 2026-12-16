from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

import settings
from services.auth.student import CurrentStudent, current_student
from services.papers.add import add_paper
from services.papers.retry import retry_paper
from services.storage.s3 import presign_upload
from services.units.add import check_unit_text

router = APIRouter()


class PaperIn(BaseModel):
    unit_id: str = Field(min_length=1, max_length=100)
    year: int
    filename: str = Field(min_length=1, max_length=255)


@router.post("", status_code=201)
async def add_new_paper(body: PaperIn, student: CurrentStudent = Depends(current_student)):
    # 1. Validate metadata before registering an upload.
    if error := check_unit_text(body.unit_id):
        raise HTTPException(400, error)
    if Path(body.filename).suffix.lower() not in settings.PAPER_SUFFIXES or "\x00" in body.filename:
        raise HTTPException(400, "Please upload a PDF file")
    if not 1990 <= body.year <= datetime.now(timezone.utc).year + 1:
        raise HTTPException(400, "Year must be between 1990 and next year")
    paper = await run_in_threadpool(add_paper, body.unit_id, student.id, body.year, Path(body.filename).name)
    if paper is None:
        raise HTTPException(404, "Unit not found")
    # 2. Storage enforces the paper-specific limit.
    upload = await run_in_threadpool(presign_upload, paper["object_key"], settings.MAX_PAPER_BYTES)
    return {"paper_id": paper["paper_id"], "job_id": paper["job_id"], "upload": upload}


@router.post("/{paper_id}/retry")
async def recover_paper(paper_id: str, student: CurrentStudent = Depends(current_student)):
    attempt = await run_in_threadpool(retry_paper, paper_id, student.id)
    if attempt is None:
        raise HTTPException(404, "Paper not found")
    if attempt["status"] == "changed":
        raise HTTPException(409, "Paper status changed; refresh and try again")
    return attempt
