from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.papers.get import get_paper_questions, get_papers
from services.papers.source import (MAX_SOURCE_PAGES, PreviewBusy, SourceUnavailable, ready_question_source,
                                    ready_source_key, render_source_page)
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


@router.get("/{paper_id}/source-pages/{page}", response_class=Response)
async def get_source_page(paper_id: str, page: int = Path(ge=1, le=MAX_SOURCE_PAGES),
                          student: CurrentStudent = Depends(current_student)):
    key = await run_in_threadpool(ready_source_key, paper_id, student.id)
    if key is None:
        raise HTTPException(404, "Source preview not found")
    return await source_preview_response(key, page=page)


@router.get("/{paper_id}/questions/{question_id}/source-page", response_class=Response)
async def get_question_source_page(paper_id: str, question_id: str, student: CurrentStudent = Depends(current_student)):
    source = await run_in_threadpool(ready_question_source, paper_id, question_id, student.id)
    if source is None:
        raise HTTPException(404, "Source preview not found")
    key, quote = source
    return await source_preview_response(key, quote=quote)


async def source_preview_response(key: str, page: int | None = None, quote: str | None = None):
    try:
        preview = await run_in_threadpool(render_source_page, key, page, quote=quote)
    except PreviewBusy:
        raise HTTPException(503, "Source previews are busy; try again") from None
    except SourceUnavailable:
        raise HTTPException(422, "This paper's source could not be previewed") from None
    private_headers = {"Cache-Control": "private, no-store"}
    if preview is None:
        if quote is not None:
            return Response(status_code=204, headers=private_headers)
        raise HTTPException(404, "Source page not found")
    image, count, number = preview
    return Response(image, media_type="image/png", headers={
        **private_headers, "X-Source-Page-Count": str(count), "X-Source-Page": str(number),
    })
