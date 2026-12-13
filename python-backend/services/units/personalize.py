"""Part B of the personal-units migration (see alembic/versions/4f1a6c2e9d31 and 8d3b7f0a1c44).

Splits each still-shared course_units row (owner_id IS NULL, left that way by part A) into one
row per existing student: the student with the earliest transcript under that unit keeps the
original row (same topics/papers/questions, just stamped with an owner); every other student
gets a fresh, independent copy (new topics/papers/questions rows).

This runs strictly between parts A and C, while course_units/topics/papers/questions/transcripts
each carry both their old column (course_units.id, {table}.unit_id — both still text, still the
original 1:1 shared shape) and their new one (course_units.new_id, {table}.new_unit_id — both
uuid, already correct 1:1 copies of the old shape from part A). This file is written entirely in
raw SQL against those explicit transitional column names, deliberately not through the ORM
models, which already describe the *final* (post-C) shape and would silently target the wrong
physical column if used here.

topic_stats for each copy is left for a plain `recompute_stats()` call after part C renames the
columns (see the final line of migrate()'s report) — stats are a recomputable cache, not source
data, so there's no need to duplicate recompute_stats's query against transitional column names.

Usage, from python-backend/:
    uv run --env-file .env python -m services.units.personalize --dry-run   # prints counts, changes nothing
    uv run --env-file .env python -m services.units.personalize             # applies it
"""

import argparse
import json
from uuid import uuid4

from sqlalchemy import text

from services.db.engine import connection


def _shared_units(db) -> list[str]:
    # Returns new_id (uuid): the stable transitional handle for a still-shared unit throughout this file.
    return list(db.scalars(text("SELECT new_id FROM course_units WHERE owner_id IS NULL ORDER BY new_id")))


def _students(db) -> list[str]:
    return list(db.scalars(text("SELECT id FROM students ORDER BY created_at, id")))


def _count(db, table: str, column: str, unit_id: str) -> int:
    return db.execute(text(f"SELECT count(*) FROM {table} WHERE {column} = :u"), {"u": unit_id}).scalar_one()


def plan() -> dict:
    with connection() as db:
        unit_ids = _shared_units(db)
        students = _students(db)
        copies_per_unit = max(len(students) - 1, 0)
        per_unit = []
        for unit_id in unit_ids:
            topics = _count(db, "topics", "new_unit_id", unit_id)
            papers = _count(db, "papers", "new_unit_id", unit_id)
            questions = _count(db, "questions", "new_unit_id", unit_id)
            transcripts = _count(db, "transcripts", "new_unit_id", unit_id)
            keeper = _keeper(db, unit_id, students) if students else None
            moving = transcripts - _count_for_student(db, unit_id, keeper) if keeper else 0
            per_unit.append({"unit_id": unit_id, "existing_topics": topics, "existing_papers": papers,
                "existing_questions": questions, "existing_transcripts": transcripts,
                "copies_created": copies_per_unit, "topics_duplicated": topics * copies_per_unit,
                "papers_duplicated": papers * copies_per_unit, "questions_duplicated": questions * copies_per_unit,
                "transcripts_reassigned": moving})
        return {"students": len(students), "shared_units": len(unit_ids),
            "course_units_created": len(unit_ids) * copies_per_unit,
            "topics_duplicated": sum(u["topics_duplicated"] for u in per_unit),
            "papers_duplicated": sum(u["papers_duplicated"] for u in per_unit),
            "questions_duplicated": sum(u["questions_duplicated"] for u in per_unit),
            "transcripts_reassigned": sum(u["transcripts_reassigned"] for u in per_unit),
            "per_unit": per_unit}


def _count_for_student(db, unit_id: str, student_id: str) -> int:
    return db.execute(text(
        "SELECT count(*) FROM transcripts WHERE new_unit_id = :u AND student_id = :s"
    ), {"u": unit_id, "s": student_id}).scalar_one()


def _keeper(db, unit_id: str, students: list[str]) -> str:
    # Whoever has the earliest transcript under this (still shared) unit; otherwise the earliest student overall.
    earliest = db.execute(text(
        "SELECT student_id FROM transcripts WHERE new_unit_id = :u ORDER BY created_at, id LIMIT 1"
    ), {"u": unit_id}).scalar()
    return earliest or students[0]


def _copy_unit(db, unit_id: str, owner_id: str, code: str, code_normalized: str, name: str) -> str:
    # The old text id/unit_id columns are still NOT NULL (and still FK-linked to each other) until part C
    # drops them; give every row in this copy the same throwaway placeholder so those constraints are met.
    placeholder = str(uuid4())
    new_unit = db.execute(text(
        "INSERT INTO course_units (id, owner_id, code, code_normalized, name) "
        "VALUES (:id, :owner, :code, :code_normalized, :name) RETURNING new_id"
    ), {"id": placeholder, "owner": owner_id, "code": code, "code_normalized": code_normalized,
        "name": name}).scalar_one()

    topic_map: dict[str, str] = {}
    for old_id, name_, description in db.execute(text(
        "SELECT id, name, description FROM topics WHERE new_unit_id = :u"
    ), {"u": unit_id}).all():
        new_id = db.execute(text(
            "INSERT INTO topics (unit_id, new_unit_id, name, description) "
            "VALUES (:placeholder, :u, :name, :description) RETURNING id"
        ), {"placeholder": placeholder, "u": new_unit, "name": name_, "description": description}).scalar_one()
        topic_map[old_id] = new_id

    paper_map: dict[str, str] = {}
    for old_id, year, title in db.execute(text(
        "SELECT id, year, title FROM papers WHERE new_unit_id = :u"
    ), {"u": unit_id}).all():
        new_id = db.execute(text(
            "INSERT INTO papers (unit_id, new_unit_id, student_id, year, title) "
            "VALUES (:placeholder, :u, :owner, :year, :title) RETURNING id"
        ), {"placeholder": placeholder, "u": new_unit, "owner": owner_id, "year": year,
            "title": title}).scalar_one()
        paper_map[old_id] = new_id

    questions = db.execute(text(
        "SELECT topic_id, paper_id, number, past_paper_year, marks, question_type, content, embedding "
        "FROM questions WHERE new_unit_id = :u"
    ), {"u": unit_id}).all()
    for q in questions:
        # embedding round-trips as pgvector's own text form ('[0.1,0.2,...]'), cast explicitly since no
        # psycopg-level vector adapter is registered for raw text() queries (only the ORM column type has one).
        db.execute(text(
            "INSERT INTO questions (unit_id, new_unit_id, topic_id, paper_id, number, past_paper_year, marks, "
            "question_type, content, embedding) VALUES "
            "(:placeholder, :u, :topic_id, :paper_id, :number, :year, :marks, :qtype, :content, CAST(:embedding AS vector))"
        ), {"placeholder": placeholder, "u": new_unit, "topic_id": topic_map.get(q.topic_id),
            "paper_id": paper_map.get(q.paper_id), "number": q.number, "year": q.past_paper_year,
            "marks": q.marks, "qtype": q.question_type, "content": q.content, "embedding": q.embedding})
    return new_unit


def migrate() -> dict:
    report = {"units_split": 0, "copies_created": 0, "transcripts_reassigned": 0, "copied_unit_ids": []}
    with connection() as db:
        unit_ids = _shared_units(db)
        students = _students(db)
        for unit_id in unit_ids:
            code, code_normalized, name = db.execute(text(
                "SELECT code, code_normalized, name FROM course_units WHERE new_id = :u"
            ), {"u": unit_id}).one()
            if not students:
                continue
            keeper = _keeper(db, unit_id, students)
            db.execute(text("SELECT 1 FROM course_units WHERE new_id = :u FOR UPDATE"), {"u": unit_id})
            db.execute(text("UPDATE course_units SET owner_id = :owner WHERE new_id = :u"),
                       {"owner": keeper, "u": unit_id})
            for student_id in students:
                if student_id == keeper:
                    continue
                new_unit = _copy_unit(db, unit_id, student_id, code, code_normalized, name)
                moved = db.execute(text(
                    "UPDATE transcripts SET new_unit_id = :new WHERE new_unit_id = :old AND student_id = :sid"
                ), {"new": new_unit, "old": unit_id, "sid": student_id}).rowcount
                report["copies_created"] += 1
                report["transcripts_reassigned"] += moved
                report["copied_unit_ids"].append(new_unit)
            report["units_split"] += 1
    report["next_step"] = ("Run alembic upgrade head (part C), then call "
        "services.topics.update.recompute_stats(unit_id) for each id in copied_unit_ids.")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    from services.db.engine import open_db
    open_db()
    print(json.dumps(plan() if args.dry_run else migrate(), indent=2, default=str))


if __name__ == "__main__":
    main()
