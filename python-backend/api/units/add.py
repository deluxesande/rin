from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from services.auth.student import CurrentStudent, current_student
from services.units.add import add_unit, check_unit_text, normalize_code

router = APIRouter()


class UnitIn(BaseModel):
    id: str  # the unit code, e.g. "CSC 2101"
    name: str


@router.post("", status_code=201)
async def add_new_unit(body: UnitIn, student: CurrentStudent = Depends(current_student)):
    # 1. Validate: a code and a name, both bounded
    if error := check_unit_text(body.id, body.name):
        return JSONResponse({"error": error}, status_code=400)
    code = normalize_code(body.id)
    name = body.name.strip()
    if not 1 <= len(code) <= 20:
        return JSONResponse({"error": "Unit code must be 1-20 characters"}, status_code=400)
    if not 1 <= len(name) <= 200:
        return JSONResponse({"error": "Unit name must be 1-200 characters"}, status_code=400)

    # 2. Add (the database refuses a duplicate code for this student; another student can have the same one)
    if not await run_in_threadpool(add_unit, student.id, code, name):
        return JSONResponse({"error": "You already have a unit with that code"}, status_code=409)
    return {"id": code, "name": name}
