"""services/units/personalize.py: the part-B migration script, run against a crafted pre-split fixture."""

import os
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url

from services.db.engine import close_db, connection, open_db
from services.db.models import Paper, Question, Student, Topic, Transcript
from services.units import personalize


@contextmanager
def db_at(revision: str):
    # Like tests.testdb.test_db, but stops at a chosen revision instead of forcing head —
    # needed here because personalize.py only runs strictly between parts A and C.
    admin_url = os.environ["DATABASE_URL"]
    name = f"rin_test_{uuid4().hex[:8]}"
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    os.environ["DATABASE_URL"] = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    try:
        command.upgrade(Config("alembic.ini"), revision)
        yield
    finally:
        os.environ["DATABASE_URL"] = admin_url
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


with db_at("00c25932e7cb"):  # before part A: the real pre-migration shape (plain text unit codes)
    open_db()

    # 1. Seed a pre-personalization fixture: one still-shared INBOX (with transcripts from two
    #    students) and one still-shared CSC 2101 (with a topic, paper and question, no transcripts).
    #    Seeded here, before part A runs, so part A's own backfill covers these rows exactly like
    #    it would cover real pre-existing data — not a fixture-only shortcut.
    with connection() as db:
        alice, bob = str(uuid4()), str(uuid4())
        db.execute(text("INSERT INTO students (id, name) VALUES (:a, 'Alice'), (:b, 'Bob')"), {"a": alice, "b": bob})
        db.execute(text("INSERT INTO course_units (id, name) VALUES ('INBOX', 'Inbox'), ('CSC 2101', 'Data Structures')"))
        topic = db.execute(text(
            "INSERT INTO topics (unit_id, name) VALUES ('CSC 2101', 'Stacks') RETURNING id"
        )).scalar_one()
        paper_id = db.execute(text(
            "INSERT INTO papers (unit_id, student_id, year, title) VALUES ('CSC 2101', :a, 2024, 'p1') RETURNING id"
        ), {"a": alice}).scalar_one()
        db.execute(text(
            "INSERT INTO questions (unit_id, topic_id, paper_id, past_paper_year, marks, question_type, content) "
            "VALUES ('CSC 2101', :t, :p, 2024, 5, 'essay', 'Q1')"
        ), {"t": topic, "p": paper_id})
        # Alice's transcript is earlier, so she keeps the original INBOX row.
        db.execute(text("INSERT INTO transcripts (student_id, unit_id, created_at) "
            "VALUES (:a, 'INBOX', now() - interval '1 hour'), (:b, 'INBOX', now())"), {"a": alice, "b": bob})
    close_db()

    # Now apply part A: this is where the transitional new_id/new_unit_id columns are backfilled
    # from the real pre-existing rows above — the exact mechanism a real migration run relies on.
    command.upgrade(Config("alembic.ini"), "4f1a6c2e9d31")
    open_db()

    # 2. plan() is read-only and reports the exact row counts before anything is touched.
    report = personalize.plan()
    assert report["students"] == 3  # Alice, Bob, plus the seeded dev student (a1f3c9d2e7b4)
    assert report["shared_units"] == 2
    assert report["course_units_created"] == 2 * 2  # 2 copies (one per non-keeper student) per unit
    assert report["topics_duplicated"] == 1 * 2  # CSC 2101's one topic, duplicated for its 2 non-keepers
    assert report["papers_duplicated"] == 1 * 2
    assert report["questions_duplicated"] == 1 * 2
    assert report["transcripts_reassigned"] == 1  # only Bob's INBOX transcript moves; Alice keeps the original row
    with connection() as db:
        unchanged = db.scalar(select(func.count()).select_from(Student))
    assert unchanged == 3  # plan() truly changed nothing

    # 3. migrate() does the split.
    result = personalize.migrate()
    assert result["units_split"] == 2 and result["copies_created"] == 4 and result["transcripts_reassigned"] == 1
    with connection() as db:
        # Every course_units row now has an owner: 3 students, each with their own INBOX and CSC 2101.
        owners = list(db.scalars(text("SELECT owner_id FROM course_units")))
        assert len(owners) == 6 and len(set(owners)) == 3
        assert db.scalar(select(func.count()).select_from(Student)) == 3
        assert db.scalar(select(func.count()).select_from(Topic)) == 1 + 2  # original + 2 duplicates
        assert db.scalar(select(func.count()).select_from(Paper)) == 1 + 2
        assert db.scalar(select(func.count()).select_from(Question)) == 1 + 2
        # Alice's transcript stayed on the original INBOX row; Bob's moved to his own copy.
        alice_unit, bob_unit = (db.execute(text(
            "SELECT new_unit_id FROM transcripts WHERE student_id = :s"
        ), {"s": sid}).scalar_one() for sid in (alice, bob))
        assert alice_unit != bob_unit
        original_inbox = db.execute(text("SELECT new_id FROM course_units WHERE code = 'INBOX' AND owner_id = :a"),
                                     {"a": alice}).scalar()
        assert alice_unit == original_inbox

    # 4. Idempotent: a second run, full or partial, is a no-op.
    assert personalize.plan() == {"students": 3, "shared_units": 0, "course_units_created": 0,
        "topics_duplicated": 0, "papers_duplicated": 0, "questions_duplicated": 0,
        "transcripts_reassigned": 0, "per_unit": []}
    before = personalize.migrate()
    assert before == {"units_split": 0, "copies_created": 0, "transcripts_reassigned": 0, "copied_unit_ids": [],
        "next_step": before["next_step"]}

    close_db()

print("ok")
