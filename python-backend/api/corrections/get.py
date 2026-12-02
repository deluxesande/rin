from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.corrections.get import list_corrections

router = APIRouter()


@router.get("")
async def get_correction_list(student: CurrentStudent = Depends(current_student)):
    return await run_in_threadpool(list_corrections, student.id)
