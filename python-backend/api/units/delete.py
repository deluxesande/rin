from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.units.add import check_unit_text
from services.units.delete import delete_unit

router = APIRouter()


@router.delete("/{unit_id}", status_code=204, response_class=Response)
async def delete_one_unit(unit_id: str, student: CurrentStudent = Depends(current_student)) -> Response:
    if error := check_unit_text(unit_id):
        raise HTTPException(400, error)
    result = await run_in_threadpool(delete_unit, unit_id, student.id)
    if result is None:
        raise HTTPException(404, "Unit not found")
    if not result:
        raise HTTPException(409, "A lecture in this unit is busy. Try again shortly.")
    return Response(status_code=204)
