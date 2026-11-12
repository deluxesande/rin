from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from services.auth.student import current_student
from services.papers.get import get_papers
from services.units.add import check_unit_text, normalize_code

router = APIRouter(dependencies=[Depends(current_student)])


@router.get("")
async def get_paper_list(unit_id: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    if error := check_unit_text(unit_id):
        raise HTTPException(400, error)
    return await run_in_threadpool(get_papers, normalize_code(unit_id), limit, offset)
