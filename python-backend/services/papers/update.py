from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from services.db.engine import connection
from services.db.models import Job, Paper, Question, Topic


def replace_questions(paper_id: str, unit_id: str, year: int, questions: list[dict]) -> list[str]:
    # 1. Reuse topic names case-insensitively, including on retries.
    with connection() as db:
        names = {q["topic"].lower(): q["topic"] for q in questions}
        if names:
            db.execute(pg_insert(Topic).values([
                {"unit_id": unit_id, "name": names[name]} for name in sorted(names)
            ]).on_conflict_do_nothing(index_elements=[Topic.unit_id, func.lower(Topic.name)]))
        topics = dict(db.execute(select(func.lower(Topic.name), Topic.id).where(Topic.unit_id == unit_id)).all())
        # 2. Replace in one transaction so a failed extraction never erases the previous result.
        db.execute(delete(Question).where(Question.paper_id == paper_id))
        if not questions:
            return []
        rows = [{"paper_id": paper_id, "unit_id": unit_id, "past_paper_year": year,
                 "topic_id": topics[q["topic"].lower()], **{k: v for k, v in q.items() if k != "topic"}}
                for q in questions]
        return list(db.execute(insert(Question).returning(Question.id, sort_by_parameter_order=True), rows).scalars())


def store_embeddings(question_ids: list[str], vectors: list[list[float]]) -> None:
    if len(question_ids) != len(vectors):
        raise ValueError("Wrong number of question embeddings")
    with connection() as db:
        for question_id, vector in zip(question_ids, vectors):
            db.execute(update(Question).where(Question.id == question_id).values(embedding=vector))


def record_route(paper_id: str, detected: str | None, route: str, marks: str) -> None:
    # Visible per paper: a paper whose marks never reconciled is worse than a missing question.
    with connection() as db:
        db.execute(update(Paper).where(Paper.id == paper_id).values(
            detected_route=detected, extraction_route=route, marks_check=marks))


def finish_paper_job(job_id: str) -> None:
    with connection() as db:
        db.execute(update(Job).where(Job.id == job_id).values(status="done"))
