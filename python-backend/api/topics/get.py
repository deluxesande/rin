from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from services.auth.student import current_student
from services.topics.get import get_topic, get_topics
from services.units.add import check_unit_text, normalize_code

router = APIRouter(dependencies=[Depends(current_student)])


@router.get("")
async def get_topic_list(unit_id: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    if error := check_unit_text(unit_id):
        raise HTTPException(400, error)
    return await run_in_threadpool(get_topics, normalize_code(unit_id), limit, offset)


@router.get("/{topic_id}")
async def get_topic_detail(topic_id: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    topic = await run_in_threadpool(get_topic, topic_id, limit, offset)
    if topic is None:
        raise HTTPException(404, "Topic not found")
    return topic
