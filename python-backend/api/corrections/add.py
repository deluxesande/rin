from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from services.auth.student import CurrentStudent, current_student
from services.corrections.add import add_correction, check_correction_text

router = APIRouter()


class CorrectionIn(BaseModel):
    wrong: str = Field(min_length=1, max_length=100)
    right: str = Field(min_length=1, max_length=100)


@router.post("")
async def add_new_correction(body: CorrectionIn, student: CurrentStudent = Depends(current_student)):
    if error := check_correction_text(body.wrong, body.right):
        return JSONResponse({"error": error}, status_code=400)
    return await run_in_threadpool(add_correction, student.id, body.wrong, body.right)
