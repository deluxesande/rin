from fastapi import APIRouter, Depends

from services.auth.student import CurrentStudent, current_student

router = APIRouter()


@router.get("")
async def get_me(student: CurrentStudent = Depends(current_student)):
    return {"id": student.id, "name": student.name}
