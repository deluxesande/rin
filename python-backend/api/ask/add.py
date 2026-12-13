import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from services.auth.student import CurrentStudent, current_student
from services.notes.ask import ask_notes
from services.units.add import check_unit_text

router = APIRouter()
logger = logging.getLogger(__name__)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    unit_id: str | None = Field(default=None, min_length=1, max_length=100)
    limit: int = Field(default=8, ge=1, le=8)

    @field_validator("question")
    @classmethod
    def check_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a question")
        return value.strip()


@router.post("")
async def ask(body: AskIn, student: CurrentStudent = Depends(current_student)):
    if error := check_unit_text(body.unit_id):
        raise HTTPException(400, error)
    try:
        result = await run_in_threadpool(ask_notes, body.question, student.id, body.unit_id, body.limit)
        if result is None:
            raise HTTPException(404, "Unit not found")
        return result
    except HTTPException:
        raise
    except Exception:
        logger.error("Ask notes failed")
        raise HTTPException(502, "Could not answer right now; try again") from None
