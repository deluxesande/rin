from sqlalchemy import func, select

from services.db.engine import connection
from services.db.ids import valid_uuid
from services.db.models import CourseUnit, Question, Topic, TopicStats
from services.units.get import resolve_unit


def get_topics(unit_code: str, student_id: str, limit: int = 50, offset: int = 0) -> list[dict] | None:
    # None when this student has no such unit (unknown code, or someone else's)
    unit_id = resolve_unit(unit_code, student_id)
    if unit_id is None:
        return None
    counts = select(Question.topic_id, func.count().label("n")).where(
        Question.unit_id == unit_id,
    ).group_by(Question.topic_id).subquery()
    with connection() as db:
        rows = db.execute(select(
            Topic.id, Topic.name, Topic.description,
            func.coalesce(TopicStats.frequency, 0).label("frequency"),
            func.coalesce(TopicStats.likely_score, 0).label("likely_score"),
            func.coalesce(TopicStats.lecturer_hint_count, 0).label("lecturer_hint_count"),
            func.coalesce(counts.c.n, 0).label("question_count"),
        ).outerjoin(TopicStats, TopicStats.topic_id == Topic.id).outerjoin(counts, counts.c.topic_id == Topic.id)
          .where(Topic.unit_id == unit_id).order_by(func.coalesce(TopicStats.likely_score, 0).desc(), Topic.name, Topic.id)
          .limit(limit).offset(offset)).mappings().all()
    return [dict(row) for row in rows]


def get_topic(topic_id: str, student_id: str, limit: int = 50, offset: int = 0) -> dict | None:
    if not valid_uuid(topic_id):
        return None
    with connection() as db:
        # unit_id in the response is the student's own code (external contract), not the internal id
        topic = db.execute(select(Topic.id, CourseUnit.code.label("unit_id"), Topic.name, Topic.description)
                           .join(CourseUnit, CourseUnit.id == Topic.unit_id)
                           .where(Topic.id == topic_id, CourseUnit.owner_id == student_id)).mappings().first()
        if topic is None:
            return None
        questions = db.execute(select(
            Question.id, Question.paper_id, Question.past_paper_year.label("year"), Question.number,
            Question.marks, Question.question_type, Question.content,
        ).where(Question.topic_id == topic_id)
          .order_by(Question.past_paper_year.desc(), Question.number, Question.id).limit(limit).offset(offset)).mappings().all()
    return {**topic, "questions": [dict(q) for q in questions]}
