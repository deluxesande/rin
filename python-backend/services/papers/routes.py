"""Read-only report of how papers were routed, for comparing recorded routes with real uploads.

Run from python-backend/: uv run --env-file .env python -m services.papers.routes
"""

from sqlalchemy import func, select

from services.db.engine import connection
from services.db.models import Paper


def route_counts() -> list[dict]:
    # One row per (detected, taken, marks check). Null columns are papers extracted before routing existed.
    with connection() as db:
        rows = db.execute(
            select(Paper.detected_route, Paper.extraction_route, Paper.marks_check, func.count())
            .group_by(Paper.detected_route, Paper.extraction_route, Paper.marks_check)
            .order_by(func.count().desc())
        ).all()
    return [
        {"detected": detected, "taken": taken, "marks": marks, "papers": count}
        for detected, taken, marks, count in rows
    ]


def failed_marks(limit: int = 20) -> list[dict]:
    # Papers whose marks never reconciled: wrong marks are worse than a missing question.
    with connection() as db:
        rows = db.execute(
            select(Paper.id, Paper.title, Paper.year, Paper.extraction_route)
            .where(Paper.marks_check == "failed")
            .order_by(Paper.created_at.desc())
            .limit(limit)
        ).all()
    return [{"id": paper_id, "title": title, "year": year, "taken": taken} for paper_id, title, year, taken in rows]


if __name__ == "__main__":
    print("detected | taken | marks | papers")
    for row in route_counts():
        print(f"{row['detected']} | {row['taken']} | {row['marks']} | {row['papers']}")
    for row in failed_marks():
        print("marks failed:", row)
