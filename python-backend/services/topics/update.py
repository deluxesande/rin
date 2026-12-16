from contextlib import nullcontext

from sqlalchemy import Connection, select, text

from services.db.engine import connection
from services.db.models import CourseUnit


def recompute_stats(unit_id: str, transaction: Connection | None = None) -> None:
    # 1. Serialize recomputes for this unit; the following statement sees the latest committed work.
    with (connection() if transaction is None else nullcontext(transaction)) as db:
        db.execute(select(CourseUnit.id).where(CourseUnit.id == unit_id).with_for_update())
        # 2. Count each paper once per topic; hints saturate at five.
        db.execute(text("""
            WITH papers_in_unit AS (
                SELECT id, 1.0 / (1 + GREATEST(EXTRACT(YEAR FROM CURRENT_DATE) - year, 0)) AS weight
                FROM papers WHERE unit_id = :unit_id
            ), totals AS (
                SELECT count(*) AS papers, COALESCE(sum(weight), 0) AS weight FROM papers_in_unit
            ), appearances AS (
                SELECT DISTINCT q.topic_id, p.id, p.weight
                FROM questions q JOIN papers_in_unit p ON p.id = q.paper_id
                WHERE q.unit_id = :unit_id
            ), frequency AS (
                SELECT topic_id, count(*) AS n, sum(weight) AS weight FROM appearances GROUP BY topic_id
            ), marks AS (
                SELECT topic_id, sum(marks) AS n FROM questions WHERE unit_id = :unit_id GROUP BY topic_id
            ), hints AS (
                SELECT h.topic_id, count(*) AS n FROM lecturer_hints h
                JOIN topics t ON t.id = h.topic_id WHERE t.unit_id = :unit_id GROUP BY h.topic_id
            )
            INSERT INTO topic_stats (topic_id, frequency, lecturer_hint_count, likely_score)
            SELECT t.id, COALESCE(f.n, 0), COALESCE(h.n, 0),
                LEAST(1.0, GREATEST(0.0,
                    0.5 * COALESCE(f.n::float / NULLIF(total.papers, 0), 0) +
                    0.3 * COALESCE(f.weight / NULLIF(total.weight, 0), 0) +
                    0.1 * COALESCE(m.n::float / NULLIF((SELECT sum(n) FROM marks), 0), 0) +
                    0.1 * LEAST(COALESCE(h.n, 0) / 5.0, 1.0)))
            FROM topics t CROSS JOIN totals total
            LEFT JOIN frequency f ON f.topic_id = t.id
            LEFT JOIN marks m ON m.topic_id = t.id
            LEFT JOIN hints h ON h.topic_id = t.id
            WHERE t.unit_id = :unit_id
            ON CONFLICT (topic_id) DO UPDATE SET frequency = EXCLUDED.frequency,
                lecturer_hint_count = EXCLUDED.lecturer_hint_count, likely_score = EXCLUDED.likely_score
        """), {"unit_id": unit_id})
