from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from services.units.get import get_units

router = APIRouter()


@router.get("")
async def get_unit_list():
    return await run_in_threadpool(get_units)
