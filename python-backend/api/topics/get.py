from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from services.auth.student import CurrentStudent, current_student
from services.topics.get import get_topic, get_topics
from services.units.add import check_unit_text

router = APIRouter()


@router.get("")
async def get_topic_list(unit_id: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                          student: CurrentStudent = Depends(current_student)):
    if error := check_unit_text(unit_id):
        raise HTTPException(400, error)
    topics = await run_in_threadpool(get_topics, unit_id, student.id, limit, offset)
    if topics is None:
        raise HTTPException(404, "Unit not found")
    return topics


@router.get("/{topic_id}")
async def get_topic_detail(topic_id: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                            student: CurrentStudent = Depends(current_student)):
    topic = await run_in_threadpool(get_topic, topic_id, student.id, limit, offset)
    if topic is None:
        raise HTTPException(404, "Topic not found")
    return topic
