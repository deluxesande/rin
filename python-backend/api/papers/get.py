from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.papers.get import get_paper_questions, get_papers
from services.units.add import check_unit_text

router = APIRouter()


@router.get("")
async def get_paper_list(unit_id: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                         student: CurrentStudent = Depends(current_student)):
    if error := check_unit_text(unit_id):
        raise HTTPException(400, error)
    papers = await run_in_threadpool(get_papers, unit_id, student.id, limit, offset)
    if papers is None:
        raise HTTPException(404, "Unit not found")
    return papers


@router.get("/{paper_id}/questions")
async def get_questions(paper_id: str, limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0),
                        student: CurrentStudent = Depends(current_student)):
    paper = await run_in_threadpool(get_paper_questions, paper_id, student.id, limit, offset)
    if paper is None:
        raise HTTPException(404, "Paper not found")
    if paper["status"] != "done":
        raise HTTPException(409, "Paper is not ready")
    return paper
