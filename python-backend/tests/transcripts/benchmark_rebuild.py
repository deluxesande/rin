"""Measure PostgreSQL transcript rebuild time after a gap closes in a segmented lecture."""

import argparse
import json
import statistics
import time
from uuid import uuid4

from sqlalchemy import event, insert, select

import settings
from services.db.engine import close_db, connection, open_db
from services.db.models import Chunk, Job, NoteChunk, Transcript
from services.transcripts.update import rebuild_transcript
from services.units.add import add_unit
from services.units.get import get_unit
from tests.testdb import test_db


def measure(segment_count: int, repetitions: int) -> dict:
    code = "BENCH REBUILD"
    add_unit(settings.DEV_STUDENT_ID, code, "Transcript rebuild benchmark")
    unit = get_unit(code, settings.DEV_STUDENT_ID)
    assert unit is not None
    with connection() as db:
        lecture = db.execute(insert(Transcript).values(student_id=settings.DEV_STUDENT_ID, unit_id=unit["id"])
            .returning(Transcript.id)).scalar_one()
        jobs = [str(uuid4()) for _ in range(segment_count)]
        db.execute(insert(Job), [{"id": job, "object_key": "", "transcript_id": lecture,
            "seq": seq, "status": "done", "duration_ms": 120_000} for seq, job in enumerate(jobs)])
        db.execute(insert(Chunk), [{"job_id": job, "idx": idx, "duration_ms": 29_000, "size_bytes": 1,
            "start_ms": idx * 30_000} for job in jobs for idx in range(4)])
        db.execute(insert(NoteChunk), [{"transcript_id": lecture, "student_id": settings.DEV_STUDENT_ID,
            "seq": seq, "idx": idx, "content": "benchmark words", "content_hash": "fixture",
            "source_type": "transcript"} for seq in range(segment_count) for idx in range(4)])
    timings = []
    statements = []
    with connection() as db:
        count = 0

        def count_statement(*_args):
            nonlocal count
            count += 1

        event.listen(db, "before_cursor_execute", count_statement)
        for _ in range(repetitions + 1):
            savepoint = db.begin_nested()
            count = 0
            started = time.perf_counter()
            rebuild_transcript(db, lecture)
            timings.append(1000 * (time.perf_counter() - started))
            statements.append(count)
            last = db.scalar(select(NoteChunk.start_time).where(NoteChunk.transcript_id == lecture,
                NoteChunk.seq == segment_count - 1, NoteChunk.idx == 3))
            assert last == (segment_count - 1) * 120_000 + 90_000
            savepoint.rollback()
    return {"segments": segment_count, "chunks_per_segment": 4, "repetitions": repetitions,
        "median_ms": round(statistics.median(timings[1:]), 2), "statements_per_rebuild": statements[1:]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segments", type=int, default=60)
    parser.add_argument("--runs", type=int, default=9)
    args = parser.parse_args()
    if not 1 <= args.segments <= settings.MAX_SEGMENTS or not 1 <= args.runs <= 100:
        parser.error("Use 1–500 segments and 1–100 repetitions")
    with test_db():
        open_db()
        try:
            print(json.dumps(measure(args.segments, args.runs), indent=2))
        finally:
            close_db()


if __name__ == "__main__":
    main()
