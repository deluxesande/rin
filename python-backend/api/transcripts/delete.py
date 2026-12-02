from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from services.auth.student import CurrentStudent, current_student
from services.transcripts.delete import delete_transcripts

router = APIRouter()


class BulkDeleteIn(BaseModel):
    transcript_ids: list[UUID] = Field(min_length=1, max_length=100)


@router.post("/bulk-delete", status_code=204, response_class=Response)
async def bulk_delete(body: BulkDeleteIn, student: CurrentStudent = Depends(current_student)) -> Response:
    if not await run_in_threadpool(delete_transcripts, body.transcript_ids, student.id):
        return JSONResponse({"error": "A transcript is busy. Try again shortly."}, status_code=409)
    return Response(status_code=204)
