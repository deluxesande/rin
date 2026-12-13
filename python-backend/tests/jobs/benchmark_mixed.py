"""Measure paper/notes queue wait with both audio workers occupied (no live Gemini calls)."""

import argparse
import json
import multiprocessing
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, insert, select, update

import settings
from services.ai import gemini
from services.ai.notes import LectureNotes
from services.db.engine import close_db, connection, open_db
from services.db.models import Job, Student
from services.jobs.add import add_segment
from services.jobs.update import finish_audio_job
from services.notes.finish import finish_transcript
from services.papers.add import add_paper
from services.storage import s3
from services.transcripts.add import add_transcript
from services.units.add import add_unit
from tests.benchmark_events import emit, phase
from tests.testdb import test_db
from tests.teststorage import test_bucket
from workers import __main__ as worker
from workers.paper import PaperExtraction, PaperQuestion

WORKERS = 2
POLL_SECONDS = 0.2
GEMINI_SECONDS = 0.25
UNIT = "BENCH 101"


def generate(prompt, schema, **kwargs):
    time.sleep(GEMINI_SECONDS)
    if schema is PaperExtraction:
        return PaperExtraction(questions=[PaperQuestion(number="1", marks=5, question_type="essay",
            content="Describe a tree.", topic="Trees")])
    if schema is LectureNotes:
        return LectureNotes(title="Trees", summary="Tree lecture", notes_markdown="# Trees", hints=[], chunk_topics=[])
    raise ValueError(f"Unexpected generation schema: {schema}")


def embed(texts, **kwargs):
    time.sleep(GEMINI_SECONDS)
    return [[1.0] + [0.0] * (settings.EMBED_DIM - 1) for _ in texts]


def run_worker(bucket, ready, kind="mixed"):
    settings.S3_BUCKET = bucket
    if kind == "audio":
        worker.HANDLERS = [worker.audio.process_next]
    elif kind == "non-audio":
        worker.HANDLERS = [worker.paper.process_next, worker.text.process_next]
        worker.check_model = lambda: None  # This worker never transcribes audio.
    worker.check_gemini = ready.set
    gemini.generate = generate
    gemini.embed = embed
    worker.run_worker()


def seed(audio):
    student = str(uuid4())
    with connection() as db:
        db.execute(insert(Student).values(id=student, name="Benchmark"))
    add_unit(student, UNIT, "Mixed queue benchmark")
    audio_ids = []
    for _ in range(WORKERS):
        lecture = add_transcript(UNIT, student)
        assert lecture is not None
        job = add_segment(lecture, 0, ".m4a")
        s3.upload(audio, job["object_key"], "audio/mp4")
        audio_ids.append(job["id"])
    paper = add_paper(UNIT, student, datetime.now(timezone.utc).year, "exam.pdf")
    assert paper is not None
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "exam.pdf"
        pdf.write_bytes(b"%PDF-1.7\nbenchmark fixture for the stubbed extractor")
        s3.upload(pdf, paper["object_key"], "application/pdf")
    notes_lecture = add_transcript(UNIT, student)
    assert notes_lecture is not None
    notes_audio = add_segment(notes_lecture, 0, ".m4a")
    finish_audio_job(notes_audio["id"], notes_lecture, 0, 1000, [
        {"idx": 0, "duration_ms": 900, "size_bytes": 10, "start_ms": 100, "transcript": "A lecture about trees."},
    ])
    return student, audio_ids, paper["job_id"], notes_lecture


def queue_audio(ids):
    with connection() as db:
        queued_at = db.scalar(select(func.clock_timestamp()))
        db.execute(update(Job).where(Job.id.in_(ids)).values(status="queued"))
    return queued_at


def queue_probes(audio_ids, paper_id, notes_lecture, student, deadline, audio_workers):
    while time.monotonic() < deadline:
        with connection() as db:
            statuses = db.execute(select(Job.status).where(Job.id.in_(audio_ids))).scalars().all()
        if statuses.count("processing") == audio_workers:
            with connection() as db:
                paper_at = db.scalar(select(func.clock_timestamp()))
                db.execute(update(Job).where(Job.id == paper_id).values(status="queued"))
            with connection() as db:
                notes_at = db.scalar(select(func.clock_timestamp()))
            if not finish_transcript(notes_lecture, student):
                raise RuntimeError("Failed to queue benchmark lecture notes")
            with connection() as db:
                notes_id = db.execute(select(Job.id).where(Job.kind == "text", Job.transcript_id == notes_lecture)).scalar_one()
            return {paper_id: paper_at, notes_id: notes_at}
        if any(status in {"done", "failed"} for status in statuses):
            raise RuntimeError("Audio workers must be busy; check the worker logs or use a longer recording")
        time.sleep(POLL_SECONDS)
    raise TimeoutError("Audio workers did not reach saturation")


def collect(queued_at, workers, deadline):
    done = {}
    while time.monotonic() < deadline:
        if any(not process.is_alive() for process in workers):
            raise RuntimeError("A benchmark worker exited early")
        with connection() as db:
            rows = db.execute(select(Job.id, Job.kind, Job.status, Job.claimed_at, Job.attempts)
                .where(Job.id.in_(queued_at.keys() - done.keys()))).all()
            now = db.scalar(select(func.clock_timestamp()))
        active = []
        for job_id, kind, status, claimed_at, attempts in rows:
            if status == "failed" or attempts > 1:
                raise RuntimeError(f"Benchmark {kind} job failed or retried")
            elapsed = round((now - queued_at[job_id]).total_seconds(), 3)
            wait = round((claimed_at - queued_at[job_id]).total_seconds(), 3) if claimed_at else None
            if status != "done":
                active.append({"kind": kind, "status": status, "queue_seconds": elapsed if status == "queued" else wait,
                    "elapsed_seconds": elapsed})
                continue
            done[job_id] = {"kind": kind, "queue_seconds": wait, "observed_total_seconds": elapsed}
        emit("jobs", rows=active + [{"kind": job["kind"], "status": "done", "queue_seconds": job["queue_seconds"],
            "elapsed_seconds": job["observed_total_seconds"]} for job in done.values()])
        if len(done) == len(queued_at):
            return [done[job_id] for job_id in queued_at]
        time.sleep(POLL_SECONDS)
    raise TimeoutError("Mixed queue did not drain in time")


def benchmark(audio, mode="mixed"):
    emit("progress", label=f"Mixed queue · {mode} mode · {WORKERS} workers · Gemini stubbed")
    ctx = multiprocessing.get_context("spawn")
    with test_db(), test_bucket():
        workers = []
        open_db()
        try:
            with phase("Seed jobs and upload fixtures"):
                student, audio_ids, paper_id, notes_lecture = seed(audio)
            with phase("Start workers"):
                ready = [ctx.Event() for _ in range(WORKERS)]
                kinds = ["mixed", "mixed"] if mode == "mixed" else ["audio", "non-audio"]
                for event, kind in zip(ready, kinds):
                    process = ctx.Process(target=run_worker, args=(settings.S3_BUCKET, event, kind))
                    process.start()
                    workers.append(process)
                if not all(event.wait(15) for event in ready):
                    raise RuntimeError("Benchmark workers did not load the Vosk model")
            deadline = time.monotonic() + 900
            with phase("Wait for audio worker saturation"):
                queued_at = dict.fromkeys(audio_ids, queue_audio(audio_ids))
                queued_at.update(queue_probes(audio_ids, paper_id, notes_lecture, student, deadline,
                    WORKERS if mode == "mixed" else 1))
            with phase("Drain job queue"):
                return collect(queued_at, workers, deadline)
        finally:
            for process in workers:
                process.terminate()
            for process in workers:
                process.join(timeout=5)
                if process.is_alive():
                    process.kill()
                    process.join()
            close_db()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True, help="An M4A recording for both audio jobs")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--mode", choices=["mixed", "split"], default="mixed",
        help="Two mixed workers, or one audio and one paper/notes worker (experiment only)")
    args = parser.parse_args()
    if not args.audio.is_file() or args.audio.suffix != ".m4a":
        parser.error("--audio must be an existing .m4a file")
    report = {"audio": args.audio.name, "workers": WORKERS, "mode": args.mode,
        "stub_seconds_per_gemini_call": GEMINI_SECONDS,
        "completion_poll_seconds": POLL_SECONDS, "jobs": benchmark(args.audio, args.mode)}
    output = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
