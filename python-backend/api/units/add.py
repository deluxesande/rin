from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from services.units.add import add_unit, normalize_code

router = APIRouter()


class UnitIn(BaseModel):
    id: str  # the unit code, e.g. "CSC 2101"
    name: str


# Shortcut: no auth yet, anyone on the LAN can add units. Restrict to admins when auth lands.
@router.post("", status_code=201)
async def add_new_unit(body: UnitIn):
    # 1. Validate: a code and a name, both bounded
    code = normalize_code(body.id)
    name = body.name.strip()
    if not 1 <= len(code) <= 20:
        return JSONResponse({"error": "Unit code must be 1-20 characters"}, status_code=400)
    if not 1 <= len(name) <= 200:
        return JSONResponse({"error": "Unit name must be 1-200 characters"}, status_code=400)

    # 2. Add (the database refuses a duplicate code)
    if not await run_in_threadpool(add_unit, code, name):
        return JSONResponse({"error": "That unit code already exists"}, status_code=409)
    return {"id": code, "name": name}
