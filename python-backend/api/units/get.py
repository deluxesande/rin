from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.units.get import get_units

router = APIRouter()


@router.get("")
async def get_unit_list(student: CurrentStudent = Depends(current_student)):
    return await run_in_threadpool(get_units, student.id)
