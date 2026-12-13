from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.corrections.delete import delete_correction

router = APIRouter()


@router.delete("/{correction_id}", status_code=204, response_class=Response)
async def delete_one_correction(correction_id: UUID, student: CurrentStudent = Depends(current_student)) -> Response:
    if not await run_in_threadpool(delete_correction, str(correction_id), student.id):
        raise HTTPException(404, "Correction not found")
    return Response(status_code=204)
