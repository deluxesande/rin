from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from services.db.engine import connection
from services.db.models import CourseUnit, Job, Paper, Question, Topic
from services.jobs.update import active_claim
from services.topics.update import recompute_stats


def finish_paper_job(job: dict, paper: dict, questions: list[dict], vectors: list[list[float]],
                     detected: str | None, route: str, marks: str) -> None:
    if len(questions) != len(vectors):
        raise ValueError("Wrong number of question embeddings")
    paper_id = job["paper_id"]
    unit_id = paper["unit_id"]
    with connection() as db:
        db.execute(select(CourseUnit.id).where(CourseUnit.id == unit_id).with_for_update())
        # Extraction happens outside the transaction; a stale worker cannot publish after requeue.
        if db.execute(update(Job).where(active_claim(job)).values(status="done")).rowcount == 0:
            return
        names = {q["topic"].lower(): q["topic"] for q in questions}
        if names:
            db.execute(pg_insert(Topic).values([
                {"unit_id": unit_id, "name": names[name]} for name in sorted(names)
            ]).on_conflict_do_nothing(index_elements=[Topic.unit_id, func.lower(Topic.name)]))
        topics = dict(db.execute(select(func.lower(Topic.name), Topic.id).where(Topic.unit_id == unit_id)).all())
        db.execute(delete(Question).where(Question.paper_id == paper_id))
        rows = [{"paper_id": paper_id, "unit_id": unit_id, "past_paper_year": paper["year"],
                 "topic_id": topics[q["topic"].lower()], "embedding": vector,
                 **{k: v for k, v in q.items() if k != "topic"}}
                for q, vector in zip(questions, vectors)]
        if rows:
            db.execute(insert(Question), rows)
        recompute_stats(unit_id, db)
        db.execute(update(Paper).where(Paper.id == paper_id).values(
            detected_route=detected, extraction_route=route, marks_check=marks))
